"""A controller that can also be the central (see cluster.py).

The node always runs its controller. When it holds the central role it also runs `central.py --serve` as a
child process; stepping down simply ends that process. Between nodes a small HTTP service answers
"what is your state" and "do you vote for me": an automatic takeover needs a majority of all nodes, so a
controller that is merely cut off from the others can never start a second central.
"""

import os
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from controller import cluster
from controller.cluster import edge_port
from controller.shared import Handler, LocalServer, load_config, local_url, request

PEER_TIMEOUT = 0.8


class Follower:
    """What a controller knows about the central: where to look for it and the highest epoch seen.
    A controller that is not a node uses this alone; a node (below) also keeps a copy of the central's data."""

    def __init__(self, config, edge_id, config_path=None):
        self.config, self.edge_id, self.config_path = config, edge_id, config_path
        self._ssl = None
        self.cluster = cluster.cluster_config(config)
        self.lock = threading.Lock()
        self.epoch = 0
        self.connected = False
        self.lost_since = time.monotonic()
        self.last_central = None

    def candidates(self):
        """WebSocket URLs of every node that may be the central; the last one that was, first. A node with a
        "host" is on another machine: it is reached over the encrypted link (its own port, a pinned certificate)."""
        host = urlsplit(local_url(self.config["central_url"])).hostname
        nodes = sorted(self.cluster["nodes"], key=lambda node: node["id"] != self.last_central) or [
            {"id": None, "websocket_port": self.config["websocket_port"]}]  # a plain central (no cluster)
        query = urlencode({"id": self.edge_id})
        return [(node["id"], "wss://%s:%s/edge?%s" % (node["host"], edge_port(node), query) if node.get("host")
                 else "ws://%s:%s/edge?%s" % (host, node["websocket_port"], query)) for node in nodes]

    def ssl_context(self):
        """For the encrypted link: only the central's own certificate (pinned when paired) is trusted."""
        if self._ssl is None and self.config.get("central_certificate"):
            path = Path(self.config_path).resolve().parent / self.config["central_certificate"] if self.config_path                 else Path(self.config["central_certificate"])
            context = ssl.create_default_context(cadata=path.read_text(encoding="ascii"))
            context.check_hostname = False  # the certificate itself is pinned; its name does not matter
            self._ssl = context
        return self._ssl

    def accept(self, central, epoch, standby):
        """Called on every answer of a central. False: it is an older central than one already seen (refused)."""
        with self.lock:
            if epoch < self.epoch:
                return False
            raised = epoch > self.epoch
            self.epoch = epoch
            self.connected, self.last_central = True, central
        if raised:
            self.saved()
        self.standby_changed(standby)
        return True

    def lost(self):
        with self.lock:
            if self.connected:
                self.lost_since = time.monotonic()
            self.connected = False

    def lost_for(self):
        with self.lock:
            if not self.connected and time.monotonic() < getattr(self, "hold_until", 0):
                return 0.0  # the central is updating itself: it is back soon, no takeover meanwhile
            return 0.0 if self.connected else time.monotonic() - self.lost_since

    def hold_failover(self, seconds):
        """The central asks for no takeover for a while (it restarts into a new version)."""
        if type(seconds) in (int, float) and 0 < seconds <= 300:
            with self.lock:
                self.hold_until = time.monotonic() + seconds

    # Hooks for a node.
    def saved(self):
        pass

    def standby_changed(self, standby):
        pass

    def store_replica(self, bundle, done=None):
        return None

    def handover(self, epoch, seq):
        return False


class Node(Follower):
    def __init__(self, config_path, node_id, lan_address=None, say=print):
        self.config_path = Path(config_path).resolve()
        config = load_config(self.config_path)
        super().__init__(config, node_id, self.config_path)
        self.entry = cluster.node_entry(config, node_id)
        if self.entry is None:
            raise ValueError("%s is not a cluster node" % node_id)
        self.node_id, self.lan_address, self.say = node_id, lan_address, say
        self.peers = [node for node in self.cluster["nodes"] if node["id"] != node_id]
        secrets = load_config(self.config_path.parent / config["secrets_file"])
        self.key = cluster.cluster_key(secrets)
        self.paths = cluster.data_paths(self.config_path, config, node_id)
        saved = cluster.read_json(self.paths["state"], {})
        self.epoch = int(saved.get("epoch", 0))
        self.voted_epoch = int(saved.get("voted_epoch", 0))
        self.standby = bool(saved.get("standby", True))
        self.child = None
        self.child_epoch = None
        # Copies are written by a thread of their own: the controller's loop must not wait for the disk.
        self.pending_replica = None
        self.replica_ready = threading.Event()
        threading.Thread(target=self.write_replicas, daemon=True, name="replica-writer").start()

    def log(self, text):
        self.say("[%s] [cluster] %s" % (time.strftime("%H:%M:%S"), text))

    # --- state ------------------------------------------------------------------------------------

    def saved(self):
        with self.lock:
            value = {"epoch": self.epoch, "voted_epoch": self.voted_epoch, "standby": self.standby}
        cluster.write_json(self.paths["state"], value)

    def standby_changed(self, standby):
        with self.lock:
            different = standby != self.standby
            self.standby = standby
        if different:
            self.saved()
            self.log("standby central: %s" % ("yes" if standby else "no"))
        if different and not standby and self.paths["dir"] != self.config_path.parent:
            # No longer a standby: its copy (with the central's secrets) is not needed here any more.
            for path in (self.paths["db"], self.paths["mail_key"], self.paths["tokens"],
                         self.paths["state"].with_name("replica.json")):
                Path(path).unlink(missing_ok=True)
            self.log("central data copy removed")

    def data_version(self):
        """(epoch, seq) of this node's copy of the central's data, or None if it has none."""
        meta = cluster.replica_meta(self.paths)
        if not meta or not self.paths["db"].is_file():
            return None
        return [int(meta.get("epoch") or 0), int(meta.get("seq") or 0)]

    def is_central(self):
        with self.lock:
            return self.child is not None and self.child.poll() is None

    def status(self):
        with self.lock:
            connected = self.connected
            lost = 0.0 if connected else time.monotonic() - self.lost_since
            central = self.child is not None and self.child.poll() is None
            value = {"id": self.node_id, "role": "central" if central else "edge", "epoch": self.epoch,
                     "connected": connected, "lost_for": round(lost, 1), "standby": self.standby,
                     "central_port": self.entry["central_port"]}
        value["replica"] = self.data_version()
        value["plugins_ok"] = not self.essential_missing()
        return value

    def essential_missing(self):
        """The turned-on essential plugins this node lacks (controller/plugins.py)."""
        from controller import plugins
        return plugins.essential_missing(self.paths["db"], plugins.folder_for(self.config_path, self.config, self.node_id))

    # --- replication (called by this node's controller) --------------------------------------------

    def store_replica(self, bundle, done=None):
        """Keeps the central's latest copy. With `done`, it is written in the background (only the newest of
        copies arriving meanwhile) and `done(seq)` is called once it is on disk; without, right away."""
        if not self.standby or self.is_central():
            return None
        if done is None:
            return cluster.store_bundle(self.paths, bundle)["seq"]
        with self.lock:
            self.pending_replica = (bundle, done)
        self.replica_ready.set()
        return None

    def write_replicas(self):
        while True:
            self.replica_ready.wait()
            self.replica_ready.clear()
            with self.lock:
                pending, self.pending_replica = self.pending_replica, None
            if pending is None or not self.standby or self.is_central():
                continue
            bundle, done = pending
            try:
                seq = cluster.store_bundle(self.paths, bundle)["seq"]
            except (OSError, ValueError) as error:
                self.log("central data copy rejected: %s" % error)
                continue
            try:
                done(seq)
            except Exception:  # the connection may be gone meanwhile; the next copy is acknowledged
                pass

    def handover(self, epoch, seq):
        """The central hands its role to this node: it has just sent its last state (seq)."""
        version = self.data_version()
        with self.lock:
            fresh = epoch > self.epoch
        if not fresh or version is None or version[1] != seq or not self.standby:
            self.log("handover refused (epoch %s, seq %s, have %s)" % (epoch, seq, version))
            return False
        self.promote(epoch, "handover")
        return True

    # --- votes -------------------------------------------------------------------------------------

    def vote(self, candidate, epoch, version):
        """Grants a vote only if this node has lost the central too and the candidate's data is not older."""
        lost = self.lost_for()
        mine = self.data_version()
        with self.lock:
            central = self.child is not None and self.child.poll() is None
            if central:
                return {"granted": False, "reason": "central"}
            if self.connected or lost < self.cluster["failover_seconds"] / 2:
                return {"granted": False, "reason": "connected"}
            if epoch <= max(self.epoch, self.voted_epoch):
                return {"granted": False, "reason": "stale_epoch"}
            if mine is not None and (version is None or list(version) < mine):
                return {"granted": False, "reason": "older_data"}
            self.voted_epoch = epoch
        self.saved()
        self.log("voted for %s (epoch %s)" % (candidate, epoch))
        return {"granted": True}

    def peer_call(self, peer, path, data=None):
        if not peer.get("node_port"):
            return None
        try:
            return request("http://127.0.0.1:%s%s" % (peer["node_port"], path), data, timeout=PEER_TIMEOUT,
                           headers={"Authorization": "Bearer " + self.key})
        except (OSError, ValueError):
            return None

    def peer_statuses(self):
        results = {}
        threads = []

        def ask(peer):
            results[peer["id"]] = self.peer_call(peer, "/node/status")

        for peer in self.peers:
            thread = threading.Thread(target=ask, args=(peer,), daemon=True)
            thread.start()
            threads.append(thread)
        for thread in threads:
            thread.join(PEER_TIMEOUT + 0.5)
        return {key: value for key, value in results.items() if value}

    # --- central role ------------------------------------------------------------------------------

    def promote(self, epoch, reason):
        with self.lock:
            if self.child is not None and self.child.poll() is None:
                return
            self.epoch = max(self.epoch, epoch)
            self.voted_epoch = max(self.voted_epoch, epoch)
            epoch = self.epoch
        self.saved()
        self.log("taking the central role (epoch %s, %s)" % (epoch, reason))
        command = [sys.executable, str(Path(__file__).resolve().parent.parent / "central.py"), "--config", str(self.config_path),
                   "--serve", "--node-id", self.node_id, "--epoch", str(epoch), "--reason", reason]
        if self.lan_address:
            command += ["--lan-address", self.lan_address]
        # The central reads its stdin: when this process ends, even if killed, the pipe closes and so does the central.
        child = subprocess.Popen(command, stdin=subprocess.PIPE, cwd=str(self.config_path.parent))
        with self.lock:
            self.child, self.child_epoch = child, epoch

    def step_down(self, why):
        with self.lock:
            child = self.child
        if child is not None and child.poll() is None:
            self.log("stepping down: %s" % why)
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()

    def start_up(self, prefer_central):
        """At start: the configured central takes the role unless another central runs or has newer data."""
        if not prefer_central:
            return
        statuses = self.peer_statuses()
        running = [status for status in statuses.values() if status["role"] == "central"]
        if running:
            self.log("%s is the central already (epoch %s); starting as a controller" % (running[0]["id"], running[0]["epoch"]))
            return
        mine = self.data_version() or [0, 0]
        newer = [status for status in statuses.values() if status.get("replica") and status["replica"] > mine]
        if newer and mine != [0, 0]:
            self.log("%s has newer central data; leaving the role to the vote" % newer[0]["id"])
            return
        epoch = max([self.epoch, self.voted_epoch] + [status["epoch"] for status in statuses.values()]) + 1
        self.promote(epoch, "startup")

    def election(self):
        """One attempt at an automatic takeover. Only the best placed node (newest data, then config order)
        asks for votes; it takes the role with a majority of all nodes, itself included."""
        version = self.data_version()
        if not self.standby or version is None:
            return
        statuses = self.peer_statuses()
        if any(status["role"] == "central" and status["epoch"] >= self.epoch for status in statuses.values()):
            return  # a central runs; this controller will find it
        order = [node["id"] for node in self.cluster["nodes"]]
        # A node with every essential plugin first (one lacking any takes the role only when no other could).
        eligible = [(not self.essential_missing(), version, -order.index(self.node_id), self.node_id)]
        for peer_id, status in statuses.items():
            if status["standby"] and status.get("replica") and not status["connected"]:
                eligible.append((status.get("plugins_ok", True), status["replica"], -order.index(peer_id), peer_id))
        best = max(eligible)
        if best[2] != self.node_id:
            return
        epoch = max([self.epoch, self.voted_epoch] + [status["epoch"] for status in statuses.values()]) + 1
        mine = self.vote(self.node_id, epoch, version)
        if not mine["granted"]:
            return
        votes = 1
        for peer in self.peers:
            if peer["id"] in statuses:
                answer = self.peer_call(peer, "/node/vote", {"candidate": self.node_id, "epoch": epoch, "replica": version})
                votes += 1 if answer and answer.get("granted") else 0
        total = len(self.cluster["nodes"])
        if votes * 2 > total:
            self.log("central lost for %.0f s; %d of %d votes" % (self.lost_for(), votes, total))
            self.promote(epoch, "failover")
        else:
            self.log("no majority for a takeover (%d of %d votes)" % (votes, total))

    def monitor(self):
        next_peer_check = 0
        while True:
            time.sleep(0.5)
            with self.lock:
                child = self.child
            if child is not None:
                code = child.poll()
                if code is None:
                    if time.monotonic() >= next_peer_check:
                        next_peer_check = time.monotonic() + 3
                        # After a network split: the central with the lower epoch steps down.
                        for status in self.peer_statuses().values():
                            if status["role"] == "central" and status["epoch"] > (self.child_epoch or 0):
                                self.step_down("%s is the central with a newer epoch" % status["id"])
                    continue
                with self.lock:
                    self.child = None
                    self.connected = False
                    self.lost_since = time.monotonic()
                if code == cluster.EXIT_UPDATE:
                    # The central updates itself: this node restarts into the new code and takes the role again
                    # (the controllers hold their failover meanwhile).
                    self.log("the central is updating: restarting this node into the new code")
                    reload = getattr(self, "reload_for_update", None)
                    if reload:
                        reload()
                    os._exit(cluster.EXIT_UPDATE)
                self.log("central role ended (%s)" % (
                    "handed over or stepped down" if code == cluster.EXIT_STEPPED_DOWN else "exit code %s" % code))
                continue
            if self.cluster["automatic"] and self.lost_for() >= self.cluster["failover_seconds"]:
                try:
                    self.election()
                except Exception as error:  # one failed round must not stop the watch
                    self.log("election failed: %s" % error)
                time.sleep(1)

    def serve_peers(self):
        node = self

        class PeerHandler(Handler):
            def log_message(self, format, *args):
                pass

            def handle_get(self):
                if not cluster.authorized(self.headers.get("Authorization"), node.key):
                    return self.send(401, {"error": "unauthorized"})
                if self.path == "/node/status":
                    return self.send(200, node.status())
                self.send(404, {"error": "Not found"})

            def handle_post(self, data):
                if not cluster.authorized(self.headers.get("Authorization"), node.key):
                    return self.send(401, {"error": "unauthorized"})
                if self.path == "/node/vote":
                    epoch, version = data.get("epoch"), data.get("replica")
                    if type(epoch) is not int or not isinstance(data.get("candidate"), str) or not (
                            version is None or (isinstance(version, list) and len(version) == 2)):
                        raise ValueError("Invalid vote request")
                    return self.send(200, node.vote(data["candidate"], epoch, version))
                self.send(404, {"error": "Not found"})

        server = LocalServer(("127.0.0.1", int(self.entry["node_port"])), PeerHandler)
        threading.Thread(target=server.serve_forever, daemon=True, name="cluster-peers").start()


def run_node(config_path, node_id, prefer_central=False, lan_address=None, prefix=""):
    """Runs one node: the peer service, the controller and, when it has the role, the central."""
    import edge as edge_agent

    node = Node(config_path, node_id, lan_address, say=lambda text: print(prefix + text, flush=True))
    if node.entry.get("node_port"):
        node.serve_peers()
    node.log("node started (epoch %s, %s)" % (node.epoch, "prefers the central role" if prefer_central else "controller"))
    node.start_up(prefer_central)
    threading.Thread(target=edge_agent.run, args=(config_path, node_id, prefix, node), daemon=True,
                     name="controller").start()
    try:
        node.monitor()
    finally:
        node.step_down("node stopped")
