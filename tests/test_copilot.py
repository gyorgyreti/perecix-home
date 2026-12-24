"""GitHub Copilot in the chat (server/copilot.py, server/ai_chat.py), without GitHub: the plugin's pinned runtime (its
version is the SDK's, an archive with another checksum is refused, the state follows the plugin), the errors told as the chat's, and the chat's Copilot path
with a stand-in bridge (the user's own fine-grained token, actions shown, the runtime prepared when turned on)."""

import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import ai_chat, copilot  # noqa: E402
from server.api_tokens import ApiTokens  # noqa: E402

TOKEN = "github_pat_" + "A1b2" * 20


def has_sdk():
    try:
        import copilot as sdk  # noqa: F401
        return True
    except ImportError:
        return False


class RuntimeTest(unittest.TestCase):
    def test_the_plugin_carries_the_sdks_pinned_runtime_for_every_machine_type(self):
        import json
        definition = json.loads((ROOT / "plugins" / "copilot" / "plugin.json").read_text(encoding="utf-8"))
        self.assertIn("microsoft-copilot-sdk==2.0.11", definition["python"])
        self.assertNotIn("microsoft-copilot-sdk", (ROOT / "requirements.txt").read_text(encoding="utf-8"))  # a plugin only
        self.assertEqual(set(copilot.RUNTIME_SHA256), set(copilot.RUNTIME_PLATFORM.values()))
        for platform, items in definition["sources"].items():
            runtime = copilot.RUNTIME_PLATFORM[platform]
            self.assertEqual((items[0]["sha256"], items[0]["into"]), (copilot.RUNTIME_SHA256[runtime], "runtime"))
            self.assertTrue(items[0]["url"].endswith("github-copilot-%s-%s.tgz" % (copilot.RUNTIME_VERSION, runtime)))
        if has_sdk():
            from copilot._cli_version import CLI_VERSION
            self.assertEqual(copilot.RUNTIME_VERSION, CLI_VERSION)

    def test_the_state_follows_the_plugin(self):
        with tempfile.TemporaryDirectory() as folder:
            plugin, enabled = [None], [False]
            runtime = copilot.Runtime(Path(folder) / "data", plugin=lambda: plugin[0], enabled=lambda: enabled[0], log=lambda *_: None)
            if copilot.machine() is None:
                self.assertEqual(runtime.status()["state"], "unsupported")
                return
            self.assertEqual(runtime.status()["state"], "plugin_off")
            enabled[0] = True
            self.assertEqual(runtime.status()["state"], "installing")
            with self.assertRaises(copilot.CopilotError) as failed:
                copilot.Bridge(runtime)._ready()
            self.assertEqual(failed.exception.code, "ai_preparing")
            enabled[0] = False
            with self.assertRaises(copilot.CopilotError) as failed:
                copilot.Bridge(runtime)._ready()
            self.assertEqual(failed.exception.code, "ai_plugin_off")
            plugin[0] = Path(folder) / "plugin"
            self.assertEqual(runtime.status()["state"], "missing")

    def test_an_archive_with_another_checksum_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            platform = copilot.machine()
            if platform is None:
                self.skipTest("no Copilot runtime for this machine type")
            plugin = Path(folder) / "plugin"
            (plugin / "runtime").mkdir(parents=True)
            (plugin / "runtime" / ("github-copilot-%s-%s.tgz" % (copilot.RUNTIME_VERSION, platform))).write_bytes(b"not the runtime")
            runtime = copilot.Runtime(Path(folder) / "data", plugin=lambda: plugin, enabled=lambda: True, log=lambda *_: None)
            runtime.sdk = lambda: True
            self.assertIn(runtime.prepare()["state"], ("preparing", "failed"))  # the check may already have refused it
            for _ in range(50):
                if runtime.status()["state"] != "preparing":
                    break
                time.sleep(0.05)
            self.assertEqual(runtime.status()["state"], "failed")
            self.assertIn("checksum", runtime.status()["error"])
            self.assertIsNone(runtime.path())

    def test_an_unpacked_runtime_of_another_version_is_not_used(self):
        with tempfile.TemporaryDirectory() as folder:
            platform = copilot.machine()
            if platform is None:
                self.skipTest("no Copilot runtime for this machine type")
            data = Path(folder) / "data"
            prebuilt = data / "runtime" / "prebuilds" / platform
            prebuilt.mkdir(parents=True)
            for name in ("copilot-runtime.exe" if sys.platform == "win32" else "copilot-runtime", "runtime.node", ".hostless-runtime-assets-v2"):
                (prebuilt / name).write_bytes(b"x")
            runtime = copilot.Runtime(data, plugin=lambda: Path(folder), enabled=lambda: True, log=lambda *_: None)
            self.assertIsNone(runtime.path())  # no version mark
            (data / "runtime" / "version.txt").write_text("0.0.1")
            self.assertIsNone(runtime.path())
            (data / "runtime" / "version.txt").write_text(copilot.RUNTIME_VERSION)
            self.assertIsNotNone(runtime.path())
            runtime.remove()  # the plugin turned off: the unpacked copy goes
            self.assertFalse((data / "runtime").exists())

    def test_errors_are_told_as_the_chats(self):
        cases = (("Request session.create failed: 401 Unauthorized: Bad credentials", "ai_key_invalid"),
                 ("Request models.list failed with message: Not authenticated. Please authenticate first.", "ai_key_invalid"),
                 ("403 Forbidden: the user does not have access to Copilot", "ai_no_subscription"),
                 ("Model gpt-x not found", "ai_model_unknown"),
                 ("429 rate limit exceeded", "ai_busy"))
        for text, code in cases:
            with self.subTest(text=text):
                self.assertEqual(copilot._failure(RuntimeError(text)).code, code)


class FakeBridge:
    """The Copilot bridge's stand-in: calls one tool, then answers."""

    def __init__(self):
        self.asked, self.forgotten, self.prepared = [], [], 0
        self.runtime = self

    def status(self):
        return {"state": "ready", "error": None}

    def prepare(self):
        self.prepared += 1
        return self.status()

    def models(self, token):
        return ["claude-sonnet-5.5", "gpt-5"]

    def ask(self, key, token, model, system, text, tools, call):
        self.asked.append((key, token, model, text, [tool["name"] for tool in tools]))
        call("control_device", {"device_id": "one:plug", "capability": "switch", "set": {"on": True}})
        return "I asked for it to be turned on.\n"

    def forget(self, key):
        self.forgotten.append(key)


def store():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    lock = threading.RLock()
    tokens = ApiTokens(db, lock)
    key = Fernet(Fernet.generate_key())
    bridge = FakeBridge()
    return ai_chat.AiChat(db, lock, lambda: key, tokens, copilot=bridge), tokens, bridge


class CopilotChatTest(unittest.TestCase):
    def test_copilot_is_the_first_provider_and_takes_a_fine_grained_token_only(self):
        chat, _tokens, bridge = store()
        self.assertEqual(next(iter(chat.settings("u1")["providers"])), "copilot")
        for wrong, code in (("ghp_" + "x" * 36, "ai_key_classic"), ("not a token", "ai_key_invalid")):
            with self.subTest(wrong=wrong), self.assertRaises(ai_chat.ChatError) as refused:
                chat.save("u1", {"provider": "copilot", "model": "auto", "api_key": wrong})
            self.assertEqual(refused.exception.code, code)
        self.assertEqual(chat.check("u1", {"provider": "copilot", "model": "auto", "api_key": TOKEN})["models"],
                         ["claude-sonnet-5.5", "gpt-5"])
        shown = chat.save("u1", {"provider": "copilot", "model": "auto", "api_key": TOKEN, "name": "Copilot a chatben"})
        self.assertEqual((shown["provider"], shown["key_hint"], shown["copilot"]["state"], bridge.prepared),
                         ("copilot", TOKEN[-4:], "ready", 1))

    def test_a_question_goes_to_copilot_with_the_users_token(self):
        chat, _tokens, bridge = store()
        chat.save("u1", {"provider": "copilot", "model": "auto", "api_key": TOKEN})
        answer = chat.ask("u1", "turn on the balcony", "hu", None, lambda name, arguments: ({"status": "waiting_for_approval"}, False),
                          lambda name, arguments, value: {"name": "Balcony socket", "status": "waiting"})
        self.assertEqual((answer["text"], answer["provider"], answer["actions"]),
                         ("I asked for it to be turned on.", "GitHub Copilot", [{"name": "Balcony socket", "status": "waiting"}]))
        key, token, model, text, tools = bridge.asked[0]
        self.assertEqual((key, token, model, text), (answer["conversation_id"], TOKEN, None, "turn on the balcony"))
        self.assertIn("control_device", tools)
        # The next question goes to the same Copilot session; removing the AI ends it.
        chat.ask("u1", "thanks", "hu", answer["conversation_id"], lambda *_: ({}, False))
        self.assertEqual(bridge.asked[1][0], answer["conversation_id"])
        chat.remove("u1")
        self.assertIn(answer["conversation_id"], bridge.forgotten)

    def test_copilots_errors_reach_the_chat(self):
        chat, _tokens, bridge = store()
        chat.save("u1", {"provider": "copilot", "model": "auto", "api_key": TOKEN})

        def preparing(*_):
            raise copilot.CopilotError("ai_preparing")
        bridge.ask = preparing
        with self.assertRaises(ai_chat.ChatError) as failed:
            chat.ask("u1", "szia", "hu", None, lambda *_: ({}, False))
        self.assertEqual(failed.exception.code, "ai_preparing")


if __name__ == "__main__":
    unittest.main()
