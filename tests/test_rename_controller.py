"""tools/rename_controller.py: the simulated controllers' old Hungarian ids get their new names with their data."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from controller.controller_log import log_path
from controller.real_common import registry_path
from tools import rename_controller


def ask(path, sql):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


class RenameTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.config = self.base / "config.json"
        self.config.write_text(json.dumps({
            "edge_ids": ["edge-otthon", "edge-otthon-2", "edge-dev"], "central_edge_id": "edge-otthon",
            "secrets_file": "secrets.json", "database_file": "home.sqlite3", "mock_state_dir": "state",
            "central_port": 1, "websocket_port": 2,
            "cluster": {"nodes": [{"id": "edge-otthon-2", "central_port": 1, "websocket_port": 2}]}}), encoding="utf-8")
        (self.base / "secrets.json").write_text(json.dumps(
            {"edge_tokens": {"edge-otthon": "a", "edge-otthon-2": "b", "edge-dev": "c"}}), encoding="utf-8")
        with closing(sqlite3.connect(self.base / "home.sqlite3")) as db, db:
            db.execute("CREATE TABLE scenes (target TEXT, steps TEXT)")
            db.executemany("INSERT INTO scenes VALUES (?, ?)", [
                ("edge-otthon", '[{"target":"edge-otthon"},{"key":"edge-otthon-2"}]'), ("edge-dev", '["edge-otthon/lamp"]')])
        folder = self.base / "cluster-data" / "edge-otthon-2"
        folder.mkdir(parents=True)
        (folder / "node.json").write_text('{"leader": "edge-otthon"}', encoding="utf-8")
        for path in self.controller_files("edge-otthon"):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE kept (word TEXT)")
                db.execute("INSERT INTO kept VALUES ('lamp')")

    def controller_files(self, edge_id):
        config = {"mock_state_dir": "state"}
        return registry_path(self.config, config, edge_id), log_path(self.config, config, edge_id)

    def test_old_names_get_the_new_ones_with_their_data(self):
        with patch.object(rename_controller, "ports_free"):
            self.assertEqual(rename_controller.migrate_old_names(self.config), ["edge-otthon", "edge-otthon-2"])
            self.assertEqual(rename_controller.migrate_old_names(self.config), [], "the second start has nothing to do")
        config = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(config["edge_ids"], ["edge-home", "edge-home-2", "edge-dev"])
        self.assertEqual((config["central_edge_id"], config["cluster"]["nodes"][0]["id"]), ("edge-home", "edge-home-2"))
        self.assertEqual(json.loads((self.base / "secrets.json").read_text(encoding="utf-8"))["edge_tokens"],
                         {"edge-home": "a", "edge-home-2": "b", "edge-dev": "c"})
        self.assertEqual(ask(self.base / "home.sqlite3", "SELECT target, steps FROM scenes"), [
            ("edge-home", '[{"target":"edge-home"},{"key":"edge-home-2"}]'), ("edge-dev", '["edge-home/lamp"]')])
        self.assertEqual((self.base / "cluster-data" / "edge-home-2" / "node.json").read_text(encoding="utf-8"), '{"leader": "edge-home"}')
        for path in self.controller_files("edge-home"):
            self.assertEqual(ask(path, "SELECT word FROM kept"), [("lamp",)], path.name)


if __name__ == "__main__":
    unittest.main()
