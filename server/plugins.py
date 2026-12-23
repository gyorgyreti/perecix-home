"""Plugins on the central (controller/plugins.py has the definition, the requirements and a controller's store).

- **What is turned on** is in the database (`plugin_state`), so the standby controllers' copy has it too: an
  essential plugin's absence keeps a controller from taking the central role (controller/node.py).
- **Where each goes**, per controller, from the definition: `criticality: essential` -> every controller (a copy on
  each disk survives a shared power cut); otherwise by `runs_on`: the central's machine, the controllers whose devices
  need it, or every controller. A controller where its requirements fail gets nothing and the reason is shown.
- **The packages** are the release's (`dist/<platform>/plugins/<id>-<sha16>.tar.gz`, made by
  devtool/python/build_plugins.py; their hashes in `plugins/<id>/packages.json`, part of the release). A central
  without one asks the project's own release host for it (never the maker), and takes it only with that hash.
- **Sent** only to a controller that told it knows the plugin messages (old ones close the link on an unknown message).
"""

import base64
import hashlib
import json
import threading
import time
import urllib.request
from pathlib import Path

from controller import plugins as standard

CHUNK_BYTES = standard.CHUNK_BYTES
OFFER_SECONDS = 120   # a package not taken is offered again after this
RELEASE_URL = "https://github.com/gyorgyreti/perecix-home/releases/download/plugins/{name}"
MAX_FETCH = standard.MAX_PACKAGE_BYTES


class PluginRefused(Exception):
    """An admin request refused: its code (the UI says it) and what it concerns."""

    def __init__(self, code, **details):
        super().__init__(code)
        self.code, self.details = code, details


def _fetch(url):
    from drivers._core.tls import public_context
    request = urllib.request.Request(url, headers={"User-Agent": "GeorgeHome"})
    with urllib.request.urlopen(request, timeout=60, context=public_context()) as response:  # noqa: S310 - our host
        data = response.read(MAX_FETCH + 1)
    if len(data) > MAX_FETCH:
        raise ValueError("too large")
    return data


class Plugins:
    def __init__(self, db, lock, roots, dist, app_version, log=print, fetch=_fetch, release_url=RELEASE_URL):
        """`roots`: folders of plugin definitions (the project's `plugins/`, a test's own); `dist`: the release's
        package folder (`dist/`)."""
        self.db, self.lock, self.roots, self.dist = db, lock, [Path(root) for root in roots], Path(dist)
        self.app_version, self.log, self.fetch, self.release_url = app_version, log, fetch, release_url
        self.offered = {}    # (controller, id) -> (sha256, when)
        self.removed = {}    # (controller, id) -> when
        self.fetching = {}   # (id, platform) -> "fetching" | "failed: …"
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS plugin_state (
                id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0, licence_accepted TEXT, settings TEXT,
                changed_at REAL, changed_by TEXT, essential INTEGER NOT NULL DEFAULT 0)""")

    # --- definitions and state ------------------------------------------------------------------------------------

    def definitions(self):
        found = {}
        for root in self.roots:
            found.update(standard.load(root))
        return found

    def rows(self):
        """Each plugin's stored row (on or off, licence, settings, who changed it last and when)."""
        return self._rows()

    def _rows(self):
        with self.lock:
            return {row["id"]: dict(row) for row in self.db.execute("SELECT * FROM plugin_state")}

    def enabled(self):
        definitions = self.definitions()
        return {pid for pid, row in self._rows().items() if row["enabled"] and pid in definitions}

    def essential_enabled(self):
        definitions = self.definitions()
        return sorted(pid for pid in self.enabled() if definitions[pid].get("criticality") == "essential")

    def enable(self, user_id, pid, accept=False, with_requirements=False):
        """Turns a plugin on (and, asked, the plugins it needs). Its licence is accepted at the first install."""
        definitions = self.definitions()
        definition = definitions.get(pid)
        if definition is None:
            raise PluginRefused("unknown_plugin")
        if definition.get("stage") == "deprecated":
            raise PluginRefused("deprecated")
        enabled = self.enabled()
        conflicts = [name for name in enabled if name in (definition.get("conflicts") or [])
                     or pid in ((definitions.get(name) or {}).get("conflicts") or [])]
        if conflicts:
            raise PluginRefused("conflict", plugins=conflicts)
        missing = [name for name in standard.needs(pid, definitions) if name not in enabled]
        if missing and not with_requirements:
            raise PluginRefused("needs_plugins", plugins=missing)
        rows = self._rows()
        for name in missing + [pid]:
            item = definitions[name]
            licence = item.get("licence") or {}
            mark = "%s/%s" % (licence.get("name"), item.get("version"))
            if licence.get("accept") and (rows.get(name) or {}).get("licence_accepted") != mark and not accept:
                raise PluginRefused("licence_not_accepted", plugin=name, licence=licence.get("name"))
        with self.lock, self.db:
            for name in missing + [pid]:
                item = definitions[name]
                licence = item.get("licence") or {}
                mark = "%s/%s" % (licence.get("name"), item.get("version")) if licence.get("accept") else None
                # `essential` is kept here too: a standby controller reads it from its copy (controller/node.py).
                self.db.execute("""INSERT INTO plugin_state (id, enabled, licence_accepted, changed_at, changed_by, essential)
                    VALUES (?, 1, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET enabled = 1,
                    licence_accepted = COALESCE(excluded.licence_accepted, plugin_state.licence_accepted),
                    changed_at = excluded.changed_at, changed_by = excluded.changed_by, essential = excluded.essential""",
                                (name, mark, time.time(), user_id, int(item.get("criticality") == "essential")))
        self.offered.clear()
        return missing + [pid]

    def disable(self, user_id, pid):
        definitions = self.definitions()
        if pid not in definitions:
            raise PluginRefused("unknown_plugin")
        blocking = standard.dependents(pid, definitions, self.enabled())
        if blocking:
            raise PluginRefused("needed_by", plugins=blocking)
        with self.lock, self.db:
            self.db.execute("""INSERT INTO plugin_state (id, enabled, changed_at, changed_by) VALUES (?, 0, ?, ?)
                ON CONFLICT(id) DO UPDATE SET enabled = 0, changed_at = excluded.changed_at,
                changed_by = excluded.changed_by""", (pid, time.time(), user_id))

    def settings(self, pid):
        definition = self.definitions().get(pid) or {}
        stored = json.loads((self._rows().get(pid) or {}).get("settings") or "{}")
        return {key: stored.get(key, spec.get("default")) for key, spec in (definition.get("settings") or {}).items()}

    def set_settings(self, user_id, pid, values):
        definition = self.definitions().get(pid)
        if definition is None:
            raise PluginRefused("unknown_plugin")
        clean = {}
        for key, value in (values or {}).items():
            spec = (definition.get("settings") or {}).get(key)
            if spec is None:
                raise PluginRefused("unknown_setting", setting=key)
            kind = spec["type"]
            ok = (kind == "string" and isinstance(value, str) and len(value) <= 200) or \
                (kind == "boolean" and type(value) is bool) or \
                (kind == "integer" and type(value) is int) or \
                (kind == "number" and type(value) in (int, float)) or \
                (kind == "enum" and value in spec.get("values", []))
            if ok and kind in ("integer", "number"):
                ok = spec.get("min", value) <= value <= spec.get("max", value)
            if not ok:
                raise PluginRefused("invalid_setting", setting=key)
            clean[key] = value
        merged = json.dumps({**self.settings(pid), **clean})  # read before the lock: the central's lock is not reentrant
        with self.lock, self.db:
            self.db.execute("""INSERT INTO plugin_state (id, enabled, settings, changed_at, changed_by) VALUES (?, 0, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET settings = excluded.settings, changed_at = excluded.changed_at,
                changed_by = excluded.changed_by""", (pid, merged, time.time(), user_id))
        return self.settings(pid)

    # --- where each plugin goes -------------------------------------------------------------------------------------

    @staticmethod
    def node(edge, system, app_version):
        """A controller as the requirements see it (its facts, version, disk, hardware, machine type)."""
        system = system or {}
        report = system.get("plugins") or {}
        facts = report.get("facts") or {}
        caps = (system.get("machine") or {}).get("capabilities") or {}
        install = system.get("install") or {}
        return {"facts": facts, "app": system.get("version") or app_version, "disk_free_gb": system.get("disk_free_gb"),
                "hardware": {name: bool(value) for name, value in caps.items()},
                "platform": install.get("platform") or standard.platform_name(facts.get("os"), facts.get("machine")),
                "protocol": report.get("protocol"), "installed": report.get("installed") or {},
                "busy": report.get("busy") or {}}

    def wanted_on(self, definition, edge, central_id):
        """Whether a turned-on plugin belongs on this controller."""
        if definition.get("criticality") == "essential" or definition.get("runs_on") == "every_controller":
            return True
        if definition.get("runs_on") == "central":
            return edge["id"] == central_id
        drivers = (definition.get("provides") or {}).get("driver")
        drivers = [drivers] if isinstance(drivers, str) else drivers or []
        return any(device.get("driver") in drivers for device in edge.get("devices") or [])

    def plan(self, edge, system, central_id):
        """{id: ("install" | "keep" | "remove" | "not_possible" | "not_here", detail)} for one controller."""
        definitions, enabled = self.definitions(), self.enabled()
        node = self.node(edge, system, self.app_version)
        found = {}
        for pid, definition in definitions.items():
            here = node["installed"].get(pid)
            if pid not in enabled or not self.wanted_on(definition, edge, central_id):
                found[pid] = ("remove", None) if here else ("not_here", None)
                continue
            reasons = standard.problems(definition, node, enabled)
            if reasons:
                found[pid] = ("not_possible", reasons)
                continue
            package = (definition.get("_packages") or {}).get(node["platform"]) or (definition.get("_packages") or {}).get("any")
            if package is None:
                found[pid] = ("not_possible", [("no_package", node["platform"] or "?")])
            elif here and here.get("sha256") == package["sha256"]:
                found[pid] = ("keep", None)
            else:
                found[pid] = ("install", package)
        return found

    def tick(self, edge, system, central_id, send):
        """Offers what a controller lacks and removes what it should not have (called with its heartbeat)."""
        node = self.node(edge, system, self.app_version)
        if node["protocol"] is None:
            return  # an older controller: it knows no plugin message
        now = time.time()
        for pid, (action, detail) in self.plan(edge, system, central_id).items():
            key = (edge["id"], pid)
            if action == "install":
                if node["busy"].get(pid, {}).get("state") in ("downloading", "installing"):
                    continue
                last = self.offered.get(key)
                if last and last[0] == detail["sha256"] and now - last[1] < OFFER_SECONDS:
                    continue
                platform = node["platform"] if node["platform"] in ((self.definitions()[pid].get("_packages") or {})) else "any"
                if self._package_path(pid, platform, detail) is None:
                    continue  # not here yet (fetched from the release host in the background)
                self.offered[key] = (detail["sha256"], now)
                version = self.definitions()[pid]["version"]
                send({"type": "plugin_offer", "id": pid, "version": version, "sha256": detail["sha256"], "size": detail["size"]})
            elif action == "remove":
                if now - self.removed.get(key, 0) >= 30:
                    self.removed[key] = now
                    send({"type": "plugin_remove", "id": pid})

    # --- packages ---------------------------------------------------------------------------------------------------

    def _package_file(self, pid, platform, package):
        return self.dist / platform / "plugins" / ("%s-%s.tar.gz" % (pid, package["sha256"][:16]))

    def _package_path(self, pid, platform, package):
        """The package's file here, or None (then it is fetched from the release host in the background)."""
        path = self._package_file(pid, platform, package)
        if path.is_file() and path.stat().st_size == package["size"]:
            return path
        key = (pid, platform)
        if self.fetching.get(key) != "fetching":
            self.fetching[key] = "fetching"
            threading.Thread(target=self._fetch_package, args=(pid, platform, package, path), daemon=True).start()
        return None

    def _fetch_package(self, pid, platform, package, path):
        key = (pid, platform)
        try:
            data = self.fetch(self.release_url.format(name=path.name))
            if hashlib.sha256(data).hexdigest() != package["sha256"]:
                raise ValueError("its SHA-256 does not match")
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".part")
            temporary.write_bytes(data)
            temporary.replace(path)
            self.fetching.pop(key, None)
            self.log("plugin %s: package for %s fetched from the release host" % (pid, platform))
        except Exception as error:  # no internet, not published: told, tried again later
            self.fetching[key] = "failed: %s" % str(error)[:80]
            self.log("plugin %s: the package for %s could not be fetched (%s)" % (pid, platform, error))
            threading.Timer(60, lambda: self.fetching.pop(key, None) if self.fetching.get(key, "").startswith("failed") else None).start()

    def chunk(self, edge, system, message):
        """The answer to a controller's `plugin_chunk_request` ({"id", "sha256", "offset"})."""
        pid, sha, offset = message.get("id"), message.get("sha256"), message.get("offset")
        reply = {"type": "plugin_chunk", "id": pid, "sha256": sha, "offset": offset}
        definition = self.definitions().get(pid)
        node = self.node(edge, system, self.app_version)
        packages = (definition or {}).get("_packages") or {}
        platform = node["platform"] if node["platform"] in packages else "any"
        package = packages.get(platform)
        if package is None or package["sha256"] != sha or type(offset) is not int or not 0 <= offset < package["size"]:
            return dict(reply, error="invalid_request")
        path = self._package_file(pid, platform, package)
        try:
            with open(path, "rb") as file:
                file.seek(offset)
                data = file.read(CHUNK_BYTES)
        except OSError:
            return dict(reply, error="not_here")
        return dict(reply, data=base64.b64encode(data).decode("ascii"))

    # --- what the UI shows ------------------------------------------------------------------------------------------

    def overview(self, edges, systems, central_id):
        """Every plugin: what it is (in both languages), on or off, and per controller its state with the reason."""
        definitions, enabled, rows = self.definitions(), self.enabled(), self._rows()
        found = []
        for pid, definition in sorted(definitions.items(), key=lambda item: item[1].get("name", "")):
            hu = definition.get("_hu") or {}
            licence = definition.get("licence") or {}
            per = []
            for edge in edges:
                system = systems.get(edge["id"]) or {}
                node = self.node(edge, system, self.app_version)
                action, detail = self.plan(edge, system, central_id).get(pid, ("not_here", None))
                busy = node["busy"].get(pid) or {}
                state = {"keep": "installed", "install": busy.get("state") or "waiting", "remove": "removing",
                         "not_here": "not_here", "not_possible": "not_possible"}[action]
                if node["protocol"] is None and action in ("install", "keep"):
                    # An offline controller told nothing yet: it gets it when it is back (if its version knows plugins).
                    state = "offline" if edge.get("online") is False else "too_old"
                per.append({"controller": edge["id"], "name": edge.get("name") or edge["id"], "online": edge.get("online"),
                            "central": edge["id"] == central_id, "state": state, "progress": busy.get("progress"),
                            "error": busy.get("error"),
                            "reasons": [{"code": code, "detail": text} for code, text in detail] if action == "not_possible" else []})
            found.append({
                "id": pid, "name": definition["name"], "name_hu": hu.get("name") or definition["name"],
                "description": definition["description"], "description_hu": hu.get("description") or definition["description"],
                "kind": definition.get("kind"), "provides": definition.get("provides"), "criticality": definition.get("criticality"),
                "runs_on": definition.get("runs_on"), "stage": definition.get("stage", "stable"), "access": definition.get("access") or [],
                "requires": {key: value for key, value in (definition.get("requires") or {}).items()},
                "conflicts": definition.get("conflicts") or [], "size": definition.get("size") or {},
                "licence": {"name": licence.get("name"), "accept": bool(licence.get("accept")),
                            "accepted": (rows.get(pid) or {}).get("licence_accepted") == "%s/%s" % (licence.get("name"), definition.get("version")), "has_text": bool(licence.get("file"))},
                "enabled": pid in enabled, "needs": standard.needs(pid, definitions),
                "needed_by": standard.dependents(pid, definitions, enabled),
                "settings_schema": {key: dict(spec, label_hu=(hu.get("settings") or {}).get(key) or spec.get("label") or key,
                                              titles_hu=(hu.get("titles") or {}).get(key) or spec.get("titles"))
                                    for key, spec in (definition.get("settings") or {}).items()}, "settings": self.settings(pid), "controllers": per})
        return found

    def licence_text(self, pid):
        definition = self.definitions().get(pid)
        licence = (definition or {}).get("licence") or {}
        if not licence.get("file"):
            return None
        return (Path(definition["_folder"]) / licence["file"]).read_text(encoding="utf-8")

    def central_notice(self, edges, systems, central_id):
        """Turned-on optional plugins that should run on the central but are not there (yet): what everyone sees in
        the bar: [{"id", "name", "state": installing | waiting | no_internet | not_possible, "progress", "reasons"}]."""
        definitions = self.definitions()
        edge = next((item for item in edges if item["id"] == central_id), None)
        if edge is None:
            return []
        system = systems.get(central_id) or {}
        node = self.node(edge, system, self.app_version)
        found = []
        for pid, (action, detail) in self.plan(edge, system, central_id).items():
            definition = definitions[pid]
            if definition.get("runs_on") != "central" or action not in ("install", "not_possible"):
                continue
            busy = node["busy"].get(pid) or {}
            platform = node["platform"] if node["platform"] in (definition.get("_packages") or {}) else "any"
            fetching = self.fetching.get((pid, platform), "")
            state = "not_possible" if action == "not_possible" else "installing" if busy.get("state") in ("downloading", "installing") \
                else "no_internet" if fetching.startswith("failed") else "waiting"
            found.append({"id": pid, "name": definition["name"], "name_hu": (definition.get("_hu") or {}).get("name"),
                          "state": state, "progress": busy.get("progress"),
                          "reasons": [{"code": code, "detail": text} for code, text in detail] if action == "not_possible" else []})
        return found
