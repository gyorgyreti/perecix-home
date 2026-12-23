"""docs/meghajtok-allapota.md is what devtool/python/status_table.py makes from the repository (models, tests,
quality levels, the feature list) and docs/meghajtok-allapota.json: when a model, a test or a feature changes, the
table is made again (python devtool/python/status_table.py --write), so it never goes stale."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtool" / "python"))

import status_table  # noqa: E402


class StatusTableTest(unittest.TestCase):
    def test_the_table_is_current(self):
        self.assertEqual(status_table.TARGET.read_text(encoding="utf-8"), status_table.make(),
                         "docs/meghajtok-allapota.md is stale: python devtool/python/status_table.py --write")

    def test_every_model_has_a_row_and_a_readiness(self):
        text = status_table.make()
        for driver, models in status_table.drivers().items():
            for model in models:
                with self.subTest(driver=driver, model=model):
                    row = next(line for line in text.splitlines() if line.startswith("| %s | %s |" % (driver, model)))
                    self.assertRegex(row.split(" | ")[2], r"^\d+%$", "its driver has no section in docs/eszkozok-es-funkciok.md")


if __name__ == "__main__":
    unittest.main()
