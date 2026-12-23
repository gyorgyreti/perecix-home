"""The controller's short-lived announcement clips (drivers/_core/clips.py, CAST-13)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from drivers._core import clips  # noqa: E402

ID = "0123456789abcdef0123456789abcdef"


class ClipsTest(unittest.TestCase):
    def setUp(self):
        clips.clear()

    def tearDown(self):
        clips.clear()

    def test_kept_for_a_while(self):
        clips.put(ID, b"wav", now=1000)
        self.assertEqual(clips.get(ID, now=1000 + clips.KEEP_SECONDS), ("audio/wav", b"wav"))
        self.assertIsNone(clips.get(ID, now=1001 + clips.KEEP_SECONDS))
        self.assertIsNone(clips.get("f" * 32))

    def test_wrong_ones_refused(self):
        for clip_id, data, kind in ((ID.upper(), b"x", "audio/wav"), ("../etc", b"x", "audio/wav"), (ID, b"", "audio/wav"),
                                    (ID, b"x" * (clips.MAX_BYTES + 1), "audio/wav"), (ID, b"x", "text/html"),
                                    (ID, "text", "audio/wav")):
            with self.assertRaises(ValueError):
                clips.put(clip_id, data, kind)

    def test_only_the_newest_few(self):
        for index in range(clips.MAX_CLIPS + 3):
            clips.put("%032x" % index, b"x", now=1000 + index)
        self.assertIsNone(clips.get("%032x" % 0, now=1100))
        self.assertIsNotNone(clips.get("%032x" % (clips.MAX_CLIPS + 2), now=1100))


if __name__ == "__main__":
    unittest.main()
