"""The central answers in English; its web UI shows these errors in the user's language, by their English text
(central/src/data/errorTexts.ts). When a text changes in the code, its Hungarian must follow."""
import ast
import re
import unittest
from pathlib import Path

from server import device_directory

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "central" / "src" / "data"
STRING = r"""(?:'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)")"""


def texts(pattern, source):
    return {(one or two).replace("\\'", "'") for one, two in re.findall(pattern, source)}


def remote_messages():
    """central.py's REMOTE_MESSAGES, read from its source (importing it would read the command line)."""
    tree = ast.parse((ROOT / "central.py").read_text(encoding="utf-8"))
    return next(ast.literal_eval(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "REMOTE_MESSAGES")


class ErrorTextsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        table = (UI / "errorTexts.ts").read_text(encoding="utf-8")
        cls.translated = texts(r"(?m)^  " + STRING + ": ", table)
        cls.source = (UI / "CentralDataSource.ts").read_text(encoding="utf-8")

    def test_the_messages_by_code_have_their_hungarian(self):
        for messages in (device_directory.MESSAGES, remote_messages()):
            self.assertEqual(sorted(set(messages.values()) - self.translated), [])

    def test_the_data_source_s_own_texts_have_their_hungarian(self):
        own = texts(r"errorText\(" + STRING, self.source)
        for line in self.source.splitlines():
            if "new ApiError(" in line:  # its text is translated where it is made
                own |= {text for text in texts(STRING, line) if " " in text}
        self.assertGreater(len(own), 5)
        self.assertEqual(sorted(own - self.translated), [])

    def test_every_translated_text_is_still_in_the_code(self):
        files = [ROOT / "central.py", *(ROOT / "server").rglob("*.py"), *(ROOT / "controller").rglob("*.py"), UI / "CentralDataSource.ts"]
        code = "\n".join(path.read_text(encoding="utf-8") for path in files)
        self.assertGreater(len(self.translated), 50)
        self.assertEqual(sorted(text for text in self.translated if text not in code and text.replace("'", "\\'") not in code), [])


if __name__ == "__main__":
    unittest.main()
