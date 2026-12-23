"""Every model of every driver has its app e2e (CLAUDE.md, the KÉSZ-lista): tests/e2e_smoke.py MOCK_DEVICES adds it
from the UI as a simulated device and tries its main features. A model without one is listed in STILL_MISSING
until it gets one; the list may only shrink, and it is kept exact both ways."""
import ast
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

STILL_MISSING = set()  # empty since 0.78.0: every model has its app e2e


def e2e_models():
    """(driver, model) of MOCK_DEVICES in tests/e2e_smoke.py, read without importing it (it needs Playwright)."""
    tree = ast.parse((ROOT / "tests" / "e2e_smoke.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "MOCK_DEVICES":
            return {(entry.elts[0].value, entry.elts[1].value) for entry in node.value.elts}
    raise AssertionError("no MOCK_DEVICES in tests/e2e_smoke.py")


def driver_models():
    return {(folder.name, model["name"])
            for folder in sorted((ROOT / "drivers").iterdir()) if (folder / "models.json").exists()
            for model in json.loads((folder / "models.json").read_text(encoding="utf-8"))["models"]}


class E2eCoverageTest(unittest.TestCase):
    def test_every_model_has_an_app_e2e(self):
        models, tested = driver_models(), e2e_models()
        self.assertEqual(sorted(tested - models), [], "an e2e entry names a model no models.json has")
        self.assertEqual(sorted(models - tested - STILL_MISSING), [],
                         "a model without an app e2e: add it to MOCK_DEVICES in tests/e2e_smoke.py")
        self.assertEqual(sorted(STILL_MISSING & tested), [], "it has an e2e now: take it off STILL_MISSING")
        self.assertEqual(sorted(STILL_MISSING - models), [], "no such model any more: take it off STILL_MISSING")


if __name__ == "__main__":
    unittest.main()
