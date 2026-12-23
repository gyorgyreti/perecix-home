"""The e2e's check of a stale web UI build (tests/ui_build.py): newer sources, the bundled driver files, no build."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui_build import stale  # noqa: E402


class UiBuildTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def file(self, name, when):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        os.utime(path, (when, when))

    def test_a_missing_build_is_told(self):
        self.file("central/src/App.tsx", 100)
        self.assertIn("npm run build", stale(self.root))

    def test_a_build_newer_than_every_source_is_fresh(self):
        self.file("central/src/App.tsx", 100)
        self.file("drivers/deye/manifest.json", 150)
        self.file("central/dist/index.html", 200)
        self.file("edge/frontend/dist/index.html", 200)
        self.assertIsNone(stale(self.root))

    def test_a_newer_source_or_bundled_driver_file_makes_it_stale(self):
        self.file("central/dist/index.html", 200)
        self.file("edge/frontend/dist/index.html", 200)
        self.file("shared/ui/src/capabilities/capabilityViews.tsx", 100)
        self.file("drivers/deye/manifest.json", 300)  # a driver's new field: bundled into the UI
        self.assertIn("drivers/deye/manifest.json", stale(self.root))
        self.file("drivers/deye/driver.py", 400)  # Python is not in the UI: no rebuild needed for it
        self.assertIn("drivers/deye/manifest.json", stale(self.root))

    def test_the_older_of_the_two_builds_counts(self):
        self.file("central/dist/index.html", 300)
        self.file("edge/frontend/dist/index.html", 100)
        self.file("edge/frontend/src/main.tsx", 200)
        self.assertIn("edge/frontend/src/main.tsx", stale(self.root))


if __name__ == "__main__":
    unittest.main()
