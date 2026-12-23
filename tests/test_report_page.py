"""tools/report_page.py: a Markdown report becomes one self-contained HTML page (the reports' claude.ai copies)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import report_page  # noqa: E402

SAMPLE = """# A plan

Cover text with a [link](https://example.invalid/a) and `code`.

## First

| A | B |
|---|---|
| **x** | <y> |

1. one
2. two
   wrapped
   1. nested
- loose ~~old~~

## Second

### Detail

Plain text.
"""


class ReportPageTest(unittest.TestCase):
    def test_what_the_reports_use(self):
        parts = report_page.convert(SAMPLE)
        self.assertEqual(parts["title"], "A plan")
        self.assertIn('<a href="https://example.invalid/a">link</a>', parts["cover"])
        self.assertIn("<code>code</code>", parts["cover"])
        self.assertEqual(parts["sections"], [("s1", "First"), ("s2", "Second")])
        body = parts["body"]
        self.assertIn("<th>A</th>", body)
        self.assertIn("<td><strong>x</strong></td><td>&lt;y&gt;</td>", body, "cells escaped")
        self.assertIn("<ol><li>one</li><li>two wrapped</li><ol><li>nested</li></ol></ol>", body, "nested numbered list")
        self.assertIn("<ul><li>loose <s>old</s></li></ul>", body)
        self.assertIn('<h3 id="', body)

    def test_the_page(self):
        text = report_page.page(SAMPLE, "reports/sample.md")
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertIn("<title>A plan</title>", text)
        self.assertIn('<meta name="claude:search" content="Cover text with a link and code.">', text)
        self.assertIn('<a href="#s1">First</a>', text)
        self.assertIn("Forrás a repóban: <code>reports/sample.md</code>", text)
        self.assertIn("Source in the repository", report_page.page(SAMPLE, "reports/sample.md", lang="en"))


if __name__ == "__main__":
    unittest.main()
