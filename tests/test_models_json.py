"""tools/models_json.py: a channel numbers its capabilities by type; `number` fixes only the clashing ones."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from drivers._core.catalog import default_catalog  # noqa: E402
from drivers._core.schema import check_models  # noqa: E402
from tools.models_json import Channel, number, write  # noqa: E402


class ChannelTest(unittest.TestCase):
    def test_capabilities_are_numbered_by_type(self):
        channel = Channel(1, "Inverter")
        channel.add("switch", label="Inverter running", driver={"write": "running"})
        for name in ("PV1 voltage", "PV1 current", "PV2 voltage"):
            channel.add("number", label=name, category="diagnostic", access=["read"], driver={"reading": name})
        spec = channel.spec()
        self.assertEqual([(item["type"], item.get("instance", 1)) for item in spec["capabilities"]],
                         [("switch", 1), ("number", 1), ("number", 2), ("number", 3)])
        self.assertNotIn("instance", spec["capabilities"][0], "a lone one needs no instance (it is 1)")
        self.assertEqual(spec["capabilities"][1]["instance"], 1, "one of several says its number")
        self.assertEqual(list(spec["capabilities"][1])[0], "type", "the type first, as models.json keeps it")

    def test_a_given_instance_is_kept_and_a_clash_refused(self):
        channel = Channel(2)
        channel.add("number", instance=5, label="Kept at 5")
        self.assertEqual(channel.add("number", label="Next free")["instance"], 1)
        with self.assertRaises(ValueError):
            channel.add("number", instance=5)

    def test_the_written_file_passes_the_schema(self):
        channel = Channel(1, "Meter")
        for name in ("L1 power", "L2 power"):
            channel.add("number", label=name, category="diagnostic", access=["read"], unit="W")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "models.json"
            write(path, {"models": [{"match": {"model": "meter"}, "name": "Example meter", "channels": [channel.spec()]}]})
            self.assertTrue(path.read_text(encoding="utf-8").endswith("}\n"))
            check_models(json.loads(path.read_text(encoding="utf-8")), default_catalog())


class NumberTest(unittest.TestCase):
    def test_only_the_clashing_ones_move(self):
        data = {"models": [{"name": "M", "channels": [{"channel": 1, "capabilities": [
            {"type": "number", "label": "A"},                  # #1: kept
            {"type": "number", "label": "B", "instance": 3},   # #3: kept
            {"type": "number", "label": "C"},                  # #1 again: the next free, #2
            {"type": "number", "label": "D", "instance": 3},   # #3 again: the next free, #4
            {"type": "switch", "label": "E"}]}]}]}
        changes = number(data)
        self.assertEqual([item.get("instance", 1) for item in data["models"][0]["channels"][0]["capabilities"]],
                         [1, 3, 2, 4, 1])
        self.assertEqual(len(changes), 2)
        self.assertEqual(number(data), [], "a second run finds nothing")


if __name__ == "__main__":
    unittest.main()
