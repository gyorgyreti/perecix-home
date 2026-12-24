"""The documents: each English one has its Hungarian twin with the same content (the same headings, code
blocks and tables), and every relative link and anchor in them leads somewhere."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATED = {ROOT / "docs" / "driver-status.md"}  # made by devtool/python/status_table.py, in English only
# English document -> its Hungarian twin. A driver from outside may come with English notes only.
TWINS = {path: path.with_suffix(".hu.md")
         for path in [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "docs" / "dev").glob("*.md")]
         if not path.name.endswith(".hu.md") and path not in GENERATED}
TWINS.update({path.with_name("NOTES.md"): path for path in (ROOT / "drivers").glob("*/NOTES.hu.md")})
LINK = re.compile(r"\]\(([^)\s]+)\)")


def outline(text):
    """What the two languages share: each heading's level, the code blocks' count, each table's row count."""
    text = re.sub(r"```.*?```", "```", text, flags=re.S)
    headings = [len(match.group(1)) for match in re.finditer(r"^(#{1,6}) ", text, re.M)]
    tables = [len(block.splitlines()) for block in re.findall(r"(?:^ *\|.*\n?)+", text, re.M)]
    return {"headings": headings, "code blocks": text.count("```"), "tables": tables,
            "checkboxes": text.count("- [ ]")}


def anchors(text):
    """GitHub's anchors of a document's headings (lower case, punctuation dropped, spaces to hyphens)."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return {re.sub(r"[^\w\- ]", "", match.group(1).strip().lower()).replace(" ", "-")
            for match in re.finditer(r"^#{1,6} (.+)$", text, re.M)}


class DocsTest(unittest.TestCase):
    def test_every_english_document_has_its_hungarian_twin_with_the_same_outline(self):
        self.assertGreaterEqual(len(TWINS), 30)
        for english, hungarian in TWINS.items():
            with self.subTest(document=str(english.relative_to(ROOT))):
                self.assertTrue(hungarian.exists(), "%s has no Hungarian twin" % english.name)
                self.assertEqual(outline(english.read_text(encoding="utf-8")), outline(hungarian.read_text(encoding="utf-8")),
                                 "the English and the Hungarian version differ in their outline")
                self.assertIn(hungarian.name, english.read_text(encoding="utf-8"), "links to its twin")
                self.assertIn(english.name, hungarian.read_text(encoding="utf-8"), "links to its twin")

    def test_links_and_anchors_lead_somewhere(self):
        for path in [*TWINS, *TWINS.values()]:
            text = path.read_text(encoding="utf-8")
            for target in LINK.findall(text):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                with self.subTest(document=str(path.relative_to(ROOT)), link=target):
                    file_part, _, anchor = target.partition("#")
                    linked = (path.parent / file_part).resolve() if file_part else path
                    self.assertTrue(linked.exists(), "no such file")
                    if anchor and linked.suffix == ".md":
                        self.assertIn(anchor, anchors(linked.read_text(encoding="utf-8")), "no such heading")

    def test_the_guides_commands_exist(self):
        """The new-device guide's tools are where it says."""
        for module in ("tools/new_driver.py", "tools/dev.py", "tests/quick.py", "tests/e2e_smoke.py", "tests/e2e_devtool.py",
                       "devtool/python/status_table.py", "devtool/python/schemas.py", "tests/fixtures/catalog_baseline.json",
                       "shared/ui/src/capabilities/messages.ts", ".github/pull_request_template.md"):
            self.assertTrue((ROOT / module).exists(), module)


if __name__ == "__main__":
    unittest.main()
