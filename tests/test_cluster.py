import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from controller import cluster  # noqa: E402
from controller.node import Follower, Node  # noqa: E402


def write_config(folder, nodes=3):
    ids = ["a", "b", "c", "d"][:nodes]
    config = {
        "central_port": 18765, "central_url": "http://127.0.0.1:18765", "websocket_port": 18767,
        "edge_ids": ids, "central_edge_id": "a", "secrets_file": "secrets.json", "database_file": "central.sqlite3",
        "cluster": {"nodes": [{"id": node_id, "central_port": 18765 + 10 * i, "websocket_port": 18767 + 10 * i,
                               "node_port": 18790 + i} for i, node_id in enumerate(ids)], "failover_seconds": 4},
    }
    (folder / "config.json").write_text(json.dumps(config), encoding="utf-8")
    (folder / "secrets.json").write_text(json.dumps({"edge_tokens": {node_id: "token-" + node_id for node_id in ids}}),
                                         encoding="utf-8")
    return folder / "config.json", config


def database_image(rows):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE t (v TEXT)")
    db.executemany("INSERT INTO t VALUES (?)", [(row,) for row in rows])
    db.commit()
    return db.serialize()


class ClusterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name).resolve()  # macOS: /var is a link to /private/var

    def tearDown(self):
        self.temp.cleanup()

    def test_config(self):
        _, config = write_config(self.folder, 3)
        settings = cluster.cluster_config(config)
        self.assertTrue(settings["automatic"])
        self.assertEqual(settings["failover_seconds"], 4)
        _, two = write_config(self.folder, 2)
        self.assertFalse(cluster.cluster_config(two)["automatic"], "two nodes cannot hold a majority vote")
        plain = {"central_port": 1, "websocket_port": 2}
        self.assertEqual(cluster.cluster_config(plain)["nodes"], [])
        duplicate = dict(config, cluster={"nodes": [config["cluster"]["nodes"][0]] * 2})
        with self.assertRaises(ValueError):
            cluster.cluster_config(duplicate)

    def test_data_paths(self):
        path, config = write_config(self.folder)
        own = cluster.data_paths(path, config, "a")
        self.assertEqual(own["db"], self.folder / "central.sqlite3", "the original central keeps its files")
        other = cluster.data_paths(path, config, "b")
        self.assertEqual(other["db"], self.folder / "cluster-data" / "b" / "george-home.sqlite3")

    def test_bundle_round_trip(self):
        path, config = write_config(self.folder)
        bundle = cluster.make_bundle(database_image(["x", "y"]), b"mail-key", {"a": "t"}, 3, 7, "a", 100.0)
        json.dumps(bundle)  # goes over the WebSocket as JSON
        paths = cluster.data_paths(path, config, "b")
        meta = cluster.store_bundle(paths, bundle)
        self.assertEqual(meta, {"epoch": 3, "seq": 7, "central": "a", "created_at": 100.0})
        self.assertEqual(cluster.replica_meta(paths)["seq"], 7)
        db = sqlite3.connect(paths["db"])
        try:
            self.assertEqual([row[0] for row in db.execute("SELECT v FROM t")], ["x", "y"])
        finally:
            db.close()
        self.assertEqual(paths["mail_key"].read_bytes(), b"mail-key")
        self.assertEqual(json.loads(paths["tokens"].read_text(encoding="utf-8")), {"a": "t"})
        for broken in ({**bundle, "format": "other"}, {**bundle, "seq": -1}, {**bundle, "db": "AAAA"},
                       {**bundle, "edge_tokens": {"a": 1}}):
            with self.assertRaises(Exception):  # noqa: B017 (each broken part fails in its own way)
                cluster.check_bundle(broken)

    def test_follower_refuses_an_older_central(self):
        _, config = write_config(self.folder)
        follower = Follower(config, "b")
        self.assertTrue(follower.accept("a", 2, True))
        self.assertTrue(follower.connected)
        follower.lost()
        self.assertFalse(follower.accept("c", 1, True), "a central with a lower epoch is left over")
        self.assertTrue(follower.accept("c", 3, True))
        self.assertEqual(follower.candidates()[0][0], "c", "the last central is tried first")

    def test_votes(self):
        path, config = write_config(self.folder)
        voter = Node(path, "b", say=lambda text: None)
        voter.accept("a", 1, True)
        self.assertEqual(voter.vote("c", 2, [1, 5])["reason"], "connected", "no vote while the central is reachable")
        voter.lost()
        voter.lost_since -= 10
        self.assertTrue(voter.vote("c", 2, [1, 5])["granted"])
        self.assertEqual(voter.vote("d", 2, [1, 5])["reason"], "stale_epoch", "one vote per epoch")
        cluster.store_bundle(voter.paths, cluster.make_bundle(database_image([]), None, {}, 1, 9, "a", 1.0))
        self.assertEqual(voter.vote("c", 3, [1, 5])["reason"], "older_data", "a candidate with older data loses")
        self.assertTrue(voter.vote("c", 3, [1, 9])["granted"])
        # What it saw survives a restart.
        again = Node(path, "b", say=lambda text: None)
        self.assertEqual(again.voted_epoch, 3)

    def test_handover_needs_the_announced_copy(self):
        path, config = write_config(self.folder)
        target = Node(path, "b", say=lambda text: None)
        started = []
        target.promote = lambda epoch, reason: started.append((epoch, reason))
        cluster.store_bundle(target.paths, cluster.make_bundle(database_image([]), None, {}, 1, 4, "a", 1.0))
        self.assertFalse(target.handover(2, 3), "the last copy did not arrive")
        self.assertTrue(target.handover(2, 4))
        self.assertEqual(started, [(2, "handover")])

    def test_not_standby_drops_the_copy(self):
        path, config = write_config(self.folder)
        node = Node(path, "b", say=lambda text: None)
        node.store_replica(cluster.make_bundle(database_image([]), b"k", {}, 1, 1, "a", 1.0))
        self.assertIsNotNone(node.data_version())
        node.standby_changed(False)
        self.assertIsNone(node.data_version())
        self.assertFalse(node.paths["mail_key"].exists())
        self.assertIsNone(node.store_replica(cluster.make_bundle(database_image([]), None, {}, 1, 2, "a", 1.0)))


if __name__ == "__main__":
    unittest.main()
