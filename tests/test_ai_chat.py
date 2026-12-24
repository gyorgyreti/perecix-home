"""The user's own AI in the chat (server/ai_chat.py), with simulated model endpoints (no real AI): the settings (the
key encrypted, never given back), the Claude Messages API's and the OpenAI-compatible API's tool loop, what the AI did,
errors, and the whole way on a real central (the chat's AI connection under the same gate as the MCP)."""

import json
import sqlite3
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import ai_chat  # noqa: E402
from server.api_tokens import ApiTokens  # noqa: E402


class Script:
    """A model endpoint's answers in order; it keeps what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, method, url, headers, body=None, timeout=None):
        self.asked.append({"method": method, "url": url, "headers": headers, "body": json.loads(json.dumps(body))})
        return self.answers.pop(0)


def store(http):
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    lock = threading.RLock()
    tokens = ApiTokens(db, lock)
    key = Fernet(Fernet.generate_key())
    return ai_chat.AiChat(db, lock, lambda: key, tokens, http=http), tokens, db


def claude(content, stop="end_turn"):
    return 200, {"content": content, "stop_reason": stop, "model": "claude-opus-5-5"}


class SettingsTest(unittest.TestCase):
    def test_the_key_is_kept_encrypted_and_never_given_back(self):
        chat, tokens, db = store(Script())
        with self.assertRaises(ValueError):  # Claude needs a key
            chat.save("u1", {"provider": "anthropic", "model": "claude-opus-5-5"})
        with self.assertRaises(ValueError):  # and one of its models
            chat.save("u1", {"provider": "anthropic", "model": "gpt-x", "api_key": "sk-ant-secret-1234"})
        shown = chat.save("u1", {"provider": "anthropic", "model": "claude-opus-5-5", "api_key": "sk-ant-secret-1234",
                                 "read_only": True, "name": "Claude a chatben"})
        self.assertEqual((shown["key_hint"], shown["mode"], shown["read_only"], shown["connected"]), ("1234", "fallback", True, True))
        self.assertNotIn("sk-ant-secret", json.dumps(shown))
        stored = db.execute("SELECT api_key FROM ai_chat").fetchone()["api_key"]
        self.assertNotIn("sk-ant-secret", stored)
        connection = tokens.list("u1")[0]
        self.assertEqual((connection["name"], connection["options"]),
                         ("Claude a chatben", {"read_only": True, "camera": False, "via": "chat", "app": "Claude"}))
        # Saved again without a key: the one stored stays; the rights change on the same connection.
        again = chat.save("u1", {"provider": "anthropic", "model": "claude-haiku-5-5", "camera": True})
        self.assertEqual((again["model"], again["key_hint"], again["camera"], len(tokens.list("u1"))), ("claude-haiku-5-5", "1234", True, 1))
        self.assertEqual(chat.set_mode("u1", "all")["mode"], "all")
        chat.remove("u1")
        self.assertEqual((chat.settings("u1")["configured"], tokens.list("u1")), (False, []))

    def test_a_local_model_needs_no_key_but_an_address(self):
        chat, _tokens, _db = store(Script())
        with self.assertRaises(ValueError):
            chat.save("u1", {"provider": "ollama", "model": "llama3.2", "base_url": "ftp://x"})
        shown = chat.save("u1", {"provider": "ollama", "model": "llama3.2:3b", "base_url": "http://192.168.0.20:11434/v1/"})
        self.assertEqual((shown["base_url"], shown["key_hint"]), ("http://192.168.0.20:11434/v1", None))
        # A cloud provider's address cannot be changed (the key goes only to its own address).
        chat.save("u2", {"provider": "openai", "model": "some-model", "api_key": "sk-1", "base_url": "http://evil.example"})
        self.assertEqual(chat._row("u2")["base_url"], "https://api.openai.com/v1")


class ClaudeLoopTest(unittest.TestCase):
    def test_tools_round_trip_and_what_it_did(self):
        script = Script(
            claude([{"type": "thinking", "thinking": "", "signature": "sig"},
                    {"type": "tool_use", "id": "t1", "name": "list_devices", "input": {"query": "lamp"}}], "tool_use"),
            claude([{"type": "tool_use", "id": "t2", "name": "control_device",
                     "input": {"device_id": "one:lamp", "capability": "light", "set": {"on": True}}},
                    {"type": "tool_use", "id": "t3", "name": "get_camera_picture", "input": {"device_id": "one:cam"}}], "tool_use"),
            claude([{"type": "text", "text": "I turned on the living room lamp."}]))
        chat, _tokens, _db = store(script)
        chat.save("u1", {"provider": "anthropic", "model": "claude-opus-5-5", "api_key": "sk-ant-key-9999"})
        ran = []

        def run_tool(name, arguments):
            ran.append(name)
            if name == "get_camera_picture":
                return {"image": {"data": "iVBOR", "mime": "image/png", "note": "Entrance, now"}}, False
            return ({"devices": [{"id": "one:lamp"}]} if name == "list_devices" else {"status": "sent"}), False

        answer = chat.ask("u1", "turn on the lamp", "hu", None, run_tool,
                          lambda name, arguments, value: {"name": arguments["device_id"], "status": value["status"]})
        self.assertEqual((answer["text"], answer["rounds"], answer["actions"]),
                         ("I turned on the living room lamp.", 3, [{"name": "one:lamp", "status": "sent"}]))
        self.assertEqual(ran, ["list_devices", "control_device", "get_camera_picture"])
        first = script.asked[0]
        self.assertEqual(first["url"], "https://api.anthropic.com/v1/messages")
        self.assertEqual((first["headers"]["x-api-key"], first["headers"]["anthropic-version"], first["headers"]["anthropic-beta"]),
                         ("sk-ant-key-9999", "2026-10-21", "server-side-fallback-2026-07-01"))
        body = first["body"]
        self.assertEqual((body["model"], body["fallbacks"], body["output_config"], "thinking" in body, "temperature" in body),
                         ("claude-opus-5-5", "default", {"effort": "low"}, False, False))
        self.assertIn("control_device", [tool["name"] for tool in body["tools"]])
        self.assertIn("input_schema", body["tools"][0])
        self.assertIn("Hungarian", body["system"])
        # The model's own blocks go back unchanged; one round's results in one user message.
        second = script.asked[1]["body"]["messages"]
        self.assertEqual(second[1]["content"][0], {"type": "thinking", "thinking": "", "signature": "sig"})
        self.assertEqual([block["tool_use_id"] for block in script.asked[2]["body"]["messages"][-1]["content"]], ["t2", "t3"])
        picture = script.asked[2]["body"]["messages"][-1]["content"][1]["content"][0]
        self.assertEqual(picture["type"], "image")

        # The next question continues the same conversation (append-only).
        script.answers.append(claude([{"type": "text", "text": "You are welcome."}]))
        later = chat.ask("u1", "thanks", "hu", answer["conversation_id"], run_tool)
        self.assertEqual(later["conversation_id"], answer["conversation_id"])
        self.assertEqual(len(script.asked[-1]["body"]["messages"]), 7)

    def test_haiku_has_no_fallback_and_errors_are_told(self):
        script = Script((401, {"error": {"type": "authentication_error", "message": "invalid x-api-key"}}),
                        claude([{"type": "text", "text": ""}], "refusal"))
        chat, _tokens, _db = store(script)
        chat.save("u1", {"provider": "anthropic", "model": "claude-haiku-5-5", "api_key": "sk-ant-x"})
        with self.assertRaises(ai_chat.ChatError) as failed:
            chat.ask("u1", "szia", "hu", None, lambda *_: ({}, False))
        self.assertEqual(failed.exception.code, "ai_key_invalid")
        self.assertNotIn("anthropic-beta", script.asked[0]["headers"])
        self.assertNotIn("fallbacks", script.asked[0]["body"])
        with self.assertRaises(ai_chat.ChatError) as declined:
            chat.ask("u1", "szia", "hu", None, lambda *_: ({}, False))
        self.assertEqual(declined.exception.code, "ai_declined")
        # A failed question leaves nothing in the conversation: the next one starts clean.
        conversation = next(iter(chat.conversations.values()))
        self.assertEqual(conversation["messages"], [])

    def test_an_organization_wide_key_is_told(self):
        script = Script((400, {"error": {"type": "invalid_request_error",
                                         "message": "anthropic-workspace-id header is required for this key"}}))
        chat, _tokens, _db = store(script)
        chat.save("u1", {"provider": "anthropic", "model": "claude-opus-5-5", "api_key": "sk-ant-org"})
        with self.assertRaises(ai_chat.ChatError) as failed:
            chat.ask("u1", "szia", "hu", None, lambda *_: ({}, False))
        self.assertEqual(failed.exception.code, "ai_key_workspace")

    def test_not_set_up_or_disconnected(self):
        chat, tokens, _db = store(Script())
        with self.assertRaises(ai_chat.ChatError) as missing:
            chat.ask("u1", "szia", "hu", None, lambda *_: ({}, False))
        self.assertEqual(missing.exception.code, "ai_not_configured")
        chat.save("u1", {"provider": "anthropic", "model": "claude-opus-5-5", "api_key": "sk-ant-x"})
        tokens.revoke("u1", chat.settings("u1")["connection_id"])  # disconnected in Your own AI
        with self.assertRaises(ai_chat.ChatError) as cut:
            chat.ask("u1", "szia", "hu", None, lambda *_: ({}, False))
        self.assertEqual(cut.exception.code, "ai_disconnected")


class OpenAiLoopTest(unittest.TestCase):
    def test_function_calls_and_tool_messages(self):
        script = Script(
            (200, {"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "list_scenes", "arguments": "{}"}},
                {"id": "c2", "type": "function", "function": {"name": "run_scene", "arguments": "not json"}}]}}]}),
            (200, {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Done."}}]}))
        chat, _tokens, _db = store(script)
        chat.save("u1", {"provider": "lmstudio", "model": "qwen", "base_url": "http://10.0.0.5:1234/v1"})
        answer = chat.ask("u1", "esti jelenet", "hu", None, lambda name, arguments: ({"scenes": []}, False))
        self.assertEqual(answer["text"], "Done.")
        first = script.asked[0]
        self.assertEqual((first["url"], "Authorization" in first["headers"]), ("http://10.0.0.5:1234/v1/chat/completions", False))
        self.assertEqual(first["body"]["messages"][0]["role"], "system")
        self.assertEqual(first["body"]["tools"][0]["type"], "function")
        tool_messages = [item for item in script.asked[1]["body"]["messages"] if item["role"] == "tool"]
        self.assertEqual([item["tool_call_id"] for item in tool_messages], ["c1", "c2"])
        self.assertIn("invalid_arguments", tool_messages[1]["content"])

    def test_the_check_lists_models_without_asking_one(self):
        script = Script((200, {"data": [{"id": "b-model"}, {"id": "a-model"}]}))
        chat, _tokens, _db = store(script)
        found = chat.check("u1", {"provider": "openai", "model": "x", "api_key": "sk-test"})
        self.assertEqual((found["models"], script.asked[0]["url"], script.asked[0]["headers"]["Authorization"]),
                         (["a-model", "b-model"], "https://api.openai.com/v1/models", "Bearer sk-test"))


class FakeModel(BaseHTTPRequestHandler):
    """An OpenAI-compatible endpoint (a local model): switches the first switch it finds, then says so."""

    def log_message(self, *_):
        pass

    def do_GET(self):
        self._send({"data": [{"id": "fake-model"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        tools = [item for item in body["messages"] if item["role"] == "tool"]
        if not tools:
            call = {"name": "list_devices", "arguments": json.dumps({"kind": "switch"})}
        elif len(tools) == 1:
            device = json.loads(tools[0]["content"])["devices"][0]["id"]
            call = {"name": "control_device", "arguments": json.dumps({"device_id": device, "capability": "switch",
                                                                       "set": {"on": True}})}
        else:
            return self._send({"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Asked."}}]})
        self._send({"choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None,
                                                                           "tool_calls": [{"id": "c%d" % len(tools), "type": "function", "function": call}]}}]})

    def _send(self, value):
        data = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ChatOnCentralTest(unittest.TestCase):
    def test_the_chat_uses_the_home_under_the_ai_rules(self):
        from tests.central_harness import Central
        from tests.test_mcp import PLUG

        model = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        try:
            with Central([PLUG]) as central:
                address = "http://127.0.0.1:%d/v1" % model.server_address[1]
                status, body = central.call("/api/ai/chat/ask", {"text": "hello", "language": "en"})
                self.assertEqual((status, body["code"]), (409, "ai_not_configured"))
                status, found = central.call("/api/ai/chat/check", {"provider": "ollama", "model": "x", "base_url": address})
                self.assertEqual((status, found["models"]), (200, ["fake-model"]))
                status, settings = central.call("/api/ai/chat/settings", {"provider": "ollama", "model": "fake-model",
                                                                          "base_url": address, "mode": "fallback",
                                                                          "name": "Helyi AI a chatben"})
                self.assertEqual((status, settings["connected"]), (200, True))
                status, answer = central.call("/api/ai/chat/ask", {"text": "turn on the balcony", "language": "en"})
                self.assertEqual(status, 200, answer)
                self.assertEqual((answer["text"], answer["provider"]), ("Asked.", "Ollama"))
                # An outlet with nothing said about what is plugged in asks first: the same gate as the MCP.
                self.assertEqual([(item["name"], item["status"]) for item in answer["actions"]], [("Balcony socket", "waiting")])
                pending = central.call("/api/ai/approvals")[1]["pending"]
                self.assertEqual(len(pending), 1)
                # The connection is listed with the others (and can be disconnected there).
                listed = [item for item in central.call("/api/account/tokens")[1]["tokens"] if item["scope"] == "ai"]
                self.assertEqual([(item["name"], item["options"]["via"]) for item in listed], [("Helyi AI a chatben", "chat")])
                activity = central.call("/api/ai/activity?since=0")[1]["events"]
                self.assertIn("pending", [item["action"] for item in activity])
                central.call("/api/ai/stop", {"on": True})
                status, body = central.call("/api/ai/chat/ask", {"text": "hello", "language": "en"})
                self.assertEqual((status, body["code"]), (403, "ai_stopped"))
        finally:
            model.shutdown()
            model.server_close()


if __name__ == "__main__":
    unittest.main()
