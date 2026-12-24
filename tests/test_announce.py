"""Spoken announcements on a speaker (CAST-13): the central says "say:<text>" in its voice, sends the sound to the
speaker's controller ("media_clip") and the play command then names that clip."""

import base64
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SPEAKER = {"id": "speaker", "name": "Kitchen", "kind": "media_player", "on": False, "online": True, "driver": "cast",
           "channels": [{"index": 1, "capabilities": [{"type": "media", "device_class": "speaker", "state": {"on": False}}]}]}


def play(text):
    return {"target": "one", "device_id": "speaker", "action": "capability",
            "params": {"channel": 1, "capability": "media", "instance": 1, "action": "play_media",
                       "args": {"url": "say:" + text, "title": ""}}}


def report(central, version):
    """The fake controller tells its version (what the central checks before it sends a clip)."""
    central.controller.send(json.dumps({"type": "heartbeat", "devices": central.devices, "results": [], "epoch": 0,
                                        "system": {"version": version, "platform": "Test", "started_at": time.time()}}))
    time.sleep(0.3)


class AnnounceTest(unittest.TestCase):
    def test_an_announcement_goes_to_the_controller_as_a_clip(self):
        from tests.central_harness import Central
        with Central([SPEAKER]) as central:
            status, body = central.call("/api/command", play("Dinner is ready"))
            self.assertEqual((status, body.get("code")), (409, "controller_outdated"), "no self-report: an old one")
            report(central, "0.109.0")
            self.assertEqual(central.call("/api/command", play("Dinner is ready"))[1].get("code"), "controller_outdated")
            report(central, "0.110.0")
            self.assertEqual(central.call("/api/command", play(""))[0], 400)
            self.assertEqual(central.call("/api/command", play("a" * 191))[0], 400)
            status, body = central.call("/api/command", play("Dinner is ready"))
            if sys.platform != "darwin":  # no Piper plugin and no machine voice here: said so
                self.assertEqual((status, body.get("code")), (409, "announce_no_voice"))
                return
            self.assertEqual(status, 202, body)
            self.assertEqual(len(central.clips), 1)
            clip = central.clips[0]
            data = base64.b64decode(clip["data"])
            self.assertEqual((data[:4], data[8:12], clip["content_type"]), (b"RIFF", b"WAVE", "audio/wav"))
            self.assertRegex(clip["clip"], r"^[0-9a-f]{32}$")
            for _ in range(50):
                if central.commands:
                    break
                time.sleep(0.1)
            args = central.commands[0]["params"]["args"]
            self.assertEqual(args, {"url": "clip:" + clip["clip"], "title": "Dinner is ready"})


if __name__ == "__main__":
    unittest.main()
