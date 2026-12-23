"""GitHub Copilot as the chat's AI (server/ai_chat.py): the user's own Copilot subscription, through the Copilot SDK.

- **A plugin** (`plugins/copilot`, controller/plugins.py): the Copilot SDK (`microsoft-copilot-sdk`, MIT, with its
  pinned packages) and the **Copilot runtime**, a native program of GitHub's (licence: "GitHub Copilot CLI License":
  redistribution allowed unmodified, as part of an application; its text is in the plugin and accepted by the admin
  who turns it on). Both are big and not everyone's, so they are not in every update: an admin turns the plugin on,
  and the central's own controller gets it through our update channel (never from GitHub at run time). The runtime's
  archive is in the plugin as GitHub published it (pinned version RUNTIME_VERSION, checked against the SHA-256 written
  here); the SDK unpacks it into the central's data folder at the first use. The SDK itself never downloads anything
  (COPILOT_SKIP_CLI_DOWNLOAD) and never updates the runtime.
- **Each user signs in as themselves:** a fine-grained personal access token of their own GitHub account with the
  "Copilot Requests" permission (classic `ghp_` tokens do not work). It is given to each Copilot session of that
  user only (never to the runtime as a whole), so one user's subscription never answers another's questions.
- **Only Perecix Home's tools:** the client runs in the SDK's "empty" mode (no file, shell or web tools), and the
  session gets the MCP's tools (server/mcp.py), which go through the AI gate like any AI connection's calls.
- The SDK is asynchronous: one event loop in a thread of its own runs it; the central's threads wait for it.
"""

import asyncio
import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path

from controller import plugins as standard

PLUGIN = "copilot"
RUNTIME_VERSION = "1.0.124"  # what microsoft-copilot-sdk 2.0.11 is made for (copilot._cli_version.CLI_VERSION)
RUNTIME_SHA256 = {  # from the release's SHA256SUMS.txt (v1.0.124), written here so a changed file is refused
    "darwin-arm64": "119a8f5f0648a500baa74a055519519279c20999e1a465a580e926f8e4412718",
    "darwin-x64": "24ea1bc436941ca4cf996cc2cfef14cde550352f8c7bb35c25e396cdd71a4adb",
    "linux-arm64": "b49189854654692e2f9b6fcc03a45bc86fd798527a656b6e949f36551addbd7d",
    "linux-x64": "70d45cf4c5a45f5c17d6801cc1571059e0446fb3536c5886c1f26f0c11b34458",
    "win32-x64": "59db2e4d89fb0ef3416492ae8105aa1b748ab560c513d3d18d3ad71af02201cb",
}
# Our machine types -> the runtime's
RUNTIME_PLATFORM = {"macos-arm64": "darwin-arm64", "macos-x64": "darwin-x64", "linux-arm64": "linux-arm64",
                    "linux-x64": "linux-x64", "windows-x64": "win32-x64"}
ANSWER_SECONDS = 120      # one question, its tool rounds included
SESSION_SECONDS = 1800    # a conversation's Copilot session is kept this long after its last question


class CopilotError(Exception):
    """A Copilot failure with the chat's error code (ai_chat.ChatError takes it)."""

    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


def machine():
    """This machine's runtime platform (e.g. darwin-arm64), or None when Copilot has no runtime for it."""
    found = RUNTIME_PLATFORM.get(standard.platform_name() or "")
    return found if found in RUNTIME_SHA256 else None


class Runtime:
    """The Copilot runtime on the central: from the plugin, unpacked at the first use. Its state: unsupported (no runtime
    for this machine type), plugin_off (no admin turned the plugin on), installing (on, on its way to the central),
    preparing (being unpacked), ready, failed."""

    def __init__(self, folder, plugin=lambda: None, enabled=lambda: False, log=print):
        """`folder`: the central's data folder for Copilot; `plugin()`: the plugin's folder on this machine, or None;
        `enabled()`: whether the plugin is turned on."""
        self.folder, self.plugin, self.enabled, self.log = Path(folder), plugin, enabled, log
        self.lock = threading.Lock()
        self.state = {"state": "missing", "error": None}
        os.environ["COPILOT_CLI_EXTRACT_DIR"] = str(self.folder / "runtime")  # the SDK's cache: ours, never ~/
        os.environ["COPILOT_SKIP_CLI_DOWNLOAD"] = "1"  # the SDK never downloads on its own

    def status(self):
        with self.lock:
            busy = dict(self.state)
        if machine() is None:
            return {"state": "unsupported", "error": None}
        if self.plugin() is None:
            return {"state": "installing" if self.enabled() else "plugin_off", "error": None}
        if self.path():
            return {"state": "ready", "error": None}
        return busy if busy["state"] in ("preparing", "failed") else {"state": "missing", "error": None}

    def sdk(self):
        """The plugin's Python packages made importable here (the SDK); False without the plugin."""
        found = self.plugin()
        return found is not None and (standard.activate_python(found) or _importable())

    def path(self):
        """The runtime program, when it is unpacked here, complete and of this version."""
        platform = machine()
        if platform is None:
            return None
        folder = self.folder / "runtime" / "prebuilds" / platform
        wrapper = folder / ("copilot-runtime.exe" if os.name == "nt" else "copilot-runtime")
        try:
            same = (self.folder / "runtime" / "version.txt").read_text(encoding="ascii").strip() == RUNTIME_VERSION
        except OSError:
            same = False
        complete = same and all(path.is_file() and path.stat().st_size > 0
                                for path in (wrapper, folder / "runtime.node", folder / ".hostless-runtime-assets-v2"))
        return str(wrapper) if complete else None

    def prepare(self):
        """Starts unpacking the plugin's runtime (once; again after a failure). Returns the state."""
        state = self.status()
        if state["state"] != "missing" and state["state"] != "failed":
            return state
        with self.lock:
            if self.state["state"] == "preparing":
                return dict(self.state)
            self.state.update(state="preparing", error=None)
        threading.Thread(target=self._unpack, daemon=True, name="copilot-runtime").start()
        return self.status()

    def _unpack(self):
        platform = machine()
        try:
            if not self.sdk():
                raise RuntimeError("the Copilot SDK is not in the plugin")
            archive = Path(self.plugin()) / "runtime" / ("github-copilot-%s-%s.tgz" % (RUNTIME_VERSION, platform))
            data = archive.read_bytes()
            if hashlib.sha256(data).hexdigest() != RUNTIME_SHA256[platform]:
                raise RuntimeError("the runtime's checksum does not match")
            from copilot import _cli_download
            # The SDK unpacks it into its cache (our folder) as its own download would, from the checked bytes
            # (its own fetching is swapped for them, just for this call).
            shutil.rmtree(self.folder / "runtime", ignore_errors=True)
            fetch, skip = _cli_download._fetch_verified_release_package, _cli_download._should_skip_download
            _cli_download._fetch_verified_release_package = lambda version, runtime_platform: data
            _cli_download._should_skip_download = lambda: False
            try:
                path = _cli_download.ensure_runtime_wrapper(RUNTIME_VERSION)
            finally:
                _cli_download._fetch_verified_release_package, _cli_download._should_skip_download = fetch, skip
            (self.folder / "runtime" / "version.txt").write_text(RUNTIME_VERSION, encoding="ascii")
            self.log("copilot: runtime %s ready (%s)" % (RUNTIME_VERSION, path))
            with self.lock:
                self.state.update(state="ready", error=None)
        except Exception as error:  # told in the UI; tried again when asked
            self.log("copilot: the runtime could not be prepared: %s" % error)
            with self.lock:
                self.state.update(state="failed", error=str(error)[:200])

    def remove(self):
        """The unpacked runtime goes (the plugin was turned off)."""
        if (self.folder / "runtime").exists():
            shutil.rmtree(self.folder / "runtime", ignore_errors=True)
            self.log("copilot: the unpacked runtime removed (the plugin is off)")
        with self.lock:
            self.state.update(state="missing", error=None)


def _importable():
    try:
        import copilot  # noqa: F401
        return True
    except ImportError:
        return False


def _failure(error):
    """An SDK error -> CopilotError with the chat's code."""
    text = str(error)
    lowered = text.lower()
    if "not authenticated" in lowered or "401" in lowered or "unauthorized" in lowered or "bad credentials" in lowered:
        return CopilotError("ai_key_invalid", text[:300])
    if "403" in lowered or "not have access" in lowered or "no copilot" in lowered or "subscription" in lowered:
        return CopilotError("ai_no_subscription", text[:300])
    if "model" in lowered and ("not found" in lowered or "not available" in lowered or "unsupported" in lowered):
        return CopilotError("ai_model_unknown", text[:300])
    if "429" in lowered or "rate limit" in lowered or "quota" in lowered:
        return CopilotError("ai_busy", text[:300])
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return CopilotError("ai_busy", "no answer in time")
    return CopilotError("ai_provider_down", text[:300])


class Bridge:
    """The SDK's client and the conversations' sessions, on an event loop of their own."""

    def __init__(self, runtime, log=print):
        self.runtime, self.log = runtime, log
        self.loop, self.client, self.sessions = None, None, {}
        self.lock = threading.Lock()

    def _run(self, coroutine, timeout):
        with self.lock:
            if self.loop is None:
                self.loop = asyncio.new_event_loop()
                threading.Thread(target=self.loop.run_forever, daemon=True, name="copilot-loop").start()
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def _ready(self):
        state = self.runtime.status()["state"]
        if state == "unsupported":
            raise CopilotError("ai_unsupported_machine")
        if state in ("plugin_off", "installing"):
            self.stop()
            raise CopilotError("ai_plugin_off" if state == "plugin_off" else "ai_preparing")
        path = self.runtime.path()
        if not path or not self.runtime.sdk():
            self.runtime.prepare()
            raise CopilotError("ai_preparing")
        return path

    def stop(self):
        """The plugin is gone: the runtime stopped, its unpacked copy removed."""
        with self.lock:
            client, self.client, sessions, self.sessions = self.client, None, self.sessions, {}
        if self.loop is not None:
            for found in sessions.values():
                asyncio.run_coroutine_threadsafe(_quietly(found[0].disconnect()), self.loop)
            if client is not None:
                asyncio.run_coroutine_threadsafe(_quietly(client.stop()), self.loop).result(15)
        self.runtime.remove()

    def _connection(self, path):
        from copilot import RuntimeConnection
        env = {**os.environ, "COPILOT_TELEMETRY_DISABLED": "true"}
        return RuntimeConnection.for_spawned_stdio(path=path, env=env, working_directory=str(self.runtime.folder),
                                                   base_directory=str(self.runtime.folder / "home"))

    async def _client(self, path):
        from copilot import CopilotClient
        if self.client is None:
            # No token of its own: each session carries its user's (and nothing falls back to a signed-in user).
            self.client = CopilotClient(mode="empty", github={"use_logged_in_user": False}, runtime=self._connection(path))
            await self.client.start()
        return self.client

    def models(self, token):
        """The models this user's Copilot offers (their ids), with their token."""
        path = self._ready()

        async def listed():
            from copilot import CopilotClient
            client = CopilotClient(mode="empty", github={"token": token, "use_logged_in_user": False},
                                   runtime=self._connection(path))
            await client.start()
            try:
                return sorted(model.id for model in await client.list_models())
            finally:
                await client.stop()
        try:
            return self._run(listed(), 60)
        except CopilotError:
            raise
        except Exception as error:
            raise _failure(error)

    def ask(self, key, token, model, system, text, tools, call):
        """One question in the conversation `key` (a session per conversation, its user's token) -> the answer's text.
        `tools`: [{"name", "description", "inputSchema"}]; `call(name, arguments)` -> (value, failed)."""
        path = self._ready()

        async def asked():
            from copilot.session import PermissionHandler  # noqa: F401 - the SDK is there
            from copilot.tools import Tool, ToolBinaryResult, ToolResult

            def handler_of(name):
                async def handle(invocation):
                    value, failed = await asyncio.to_thread(call, name, invocation.arguments or {})
                    if isinstance(value, dict) and value.get("image"):
                        picture = value["image"]
                        return ToolResult(text_result_for_llm=picture["note"], result_type="success",
                                          binary_results_for_llm=[ToolBinaryResult(data=picture["data"], mime_type=picture["mime"],
                                                                                   type="image", description=picture["note"])])
                    return ToolResult(text_result_for_llm=json.dumps(value, ensure_ascii=False),
                                      result_type="failure" if failed else "success")
                return handle

            client = await self._client(path)
            now = time.time()
            for old in [name for name, (_, used) in self.sessions.items() if now - used > SESSION_SECONDS]:
                session, _ = self.sessions.pop(old)
                await _quietly(session.disconnect())
            found = self.sessions.get(key)
            if found is None:
                session = await client.create_session(
                    model=model or None, github={"token": token},
                    system_message={"mode": "customize", "content": system,
                                    "sections": {"code_change_rules": {"action": "remove"},
                                                 "environment_context": {"action": "remove"}}},
                    tools={"available_tools": ["custom:" + tool["name"] for tool in tools],  # ours only, no built-in
                           "definitions": [Tool(name=tool["name"], description=tool["description"], parameters=tool["inputSchema"],
                                                handler=handler_of(tool["name"]), skip_permission=True) for tool in tools]},
                    permissions={"on_request": _deny})
            else:
                session = found[0]
            self.sessions[key] = (session, now)
            event = await session.send_and_wait(text, timeout=ANSWER_SECONDS)
            content = getattr(getattr(event, "data", None), "content", None) if event is not None else None
            return content if isinstance(content, str) else ""
        try:
            return self._run(asked(), ANSWER_SECONDS + 10)
        except CopilotError:
            raise
        except Exception as error:
            self.forget(key)  # a failed session is not kept: the next question starts a new one
            raise _failure(error)

    def forget(self, key):
        with self.lock:
            found = self.sessions.pop(key, None)
        if found is not None and self.loop is not None:
            asyncio.run_coroutine_threadsafe(_quietly(found[0].disconnect()), self.loop)


def _deny(_request, _invocation):
    """Nothing of the runtime's own needs permission here (empty mode, our tools skip it): anything else is refused."""
    from copilot.rpc import PermissionDecisionReject
    return PermissionDecisionReject(feedback="Only Perecix Home's own tools are available here.")


async def _quietly(awaitable):
    try:
        await awaitable
    except Exception:  # a session already gone
        pass

