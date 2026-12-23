"""An AI app's sign-in from the internet (server/ai_oauth.py): only known apps' return addresses, PKCE, one-time
codes, short access tokens, rotating refresh tokens (an old one used again ends the connection), limits; and the
whole way on a real central: the 401 that sends the app to sign in, the metadata, the consent, the MCP with the
access token, and the disconnect."""

import base64
import hashlib
import json
import secrets
import sqlite3
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import ai_oauth  # noqa: E402
from server.api_tokens import ApiTokens  # noqa: E402

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
BASE = "https://abc.example"


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class Clock:
    def __init__(self):
        self.value = 1_000_000.0

    def __call__(self):
        return self.value


def store(clock, fetch=None):
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    lock = threading.RLock()
    tokens = ApiTokens(db, lock, now=clock)
    return ai_oauth.AiOAuth(db, lock, tokens, now=clock, fetch=fetch or (lambda url: {})), tokens


def query(**values):
    return {key: [value] for key, value in values.items()}


class AiOAuthTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.oauth, self.tokens = store(self.clock)

    def sign_in(self, client_id, redirect=CLAUDE, read_only=False, camera=False):
        verifier, challenge = pkce()
        request_id = self.oauth.authorize(query(client_id=client_id, redirect_uri=redirect, response_type="code",
                                                code_challenge=challenge, code_challenge_method="S256", state="s1",
                                                resource=BASE + "/api/v1/mcp"), BASE, "1.2.3.4")
        back, _request = self.oauth.decide(request_id, "u1", True, read_only, camera, "Claude (telefon)")
        values = parse_qs(urlsplit(back).query)
        self.assertEqual((values["state"], values["iss"]), (["s1"], [BASE]))
        return values["code"][0], verifier

    def test_only_known_apps_register(self):
        for uris in (["https://evil.example/callback"], [CLAUDE, "https://evil.example/cb"], [], "x",
                     ["https://claude.ai/api/mcp/auth_callback/../x"]):
            with self.subTest(uris=uris), self.assertRaises(ai_oauth.OAuthError) as refused:
                self.oauth.register({"redirect_uris": uris}, "9.9.9.%d" % len(str(uris)))
            self.assertEqual(refused.exception.status, 400)
        client = self.oauth.register({"redirect_uris": [CLAUDE], "client_name": "Anything"}, "1.1.1.1")
        self.assertEqual((client["client_name"], client["token_endpoint_auth_method"]), ("Claude", "none"))
        local = self.oauth.register({"redirect_uris": ["http://localhost/callback"], "client_name": "Claude Code"}, "1.1.1.1")
        self.assertEqual(local["client_name"], "Claude Code")  # a program on this computer names itself
        with self.assertRaises(ai_oauth.OAuthError):  # a secret-holding client is not for us
            self.oauth.register({"redirect_uris": [CLAUDE], "token_endpoint_auth_method": "client_secret_basic"}, "1.1.1.2")

    def test_the_whole_way_and_its_checks(self):
        client = self.oauth.register({"redirect_uris": [CLAUDE]}, "1.1.1.1")["client_id"]
        # A return address other than the app's is told in the browser, never sent on.
        with self.assertRaises(ai_oauth.OAuthError):
            self.oauth.authorize(query(client_id=client, redirect_uri="https://evil.example/cb", response_type="code",
                                       code_challenge=pkce()[1], code_challenge_method="S256"), BASE, "1.2.3.4")
        # No PKCE (or plain): told at the app's return address.
        with self.assertRaises(ai_oauth.Redirect) as back:
            self.oauth.authorize(query(client_id=client, redirect_uri=CLAUDE, response_type="code", state="x",
                                       code_challenge="a" * 43, code_challenge_method="plain"), BASE, "1.2.3.4")
        self.assertIn("error=invalid_request", back.exception.url)
        self.assertTrue(back.exception.url.startswith(CLAUDE + "?"))
        with self.assertRaises(ai_oauth.Redirect):  # another resource
            self.oauth.authorize(query(client_id=client, redirect_uri=CLAUDE, response_type="code",
                                       code_challenge=pkce()[1], code_challenge_method="S256",
                                       resource="https://other.example/api/v1/mcp"), BASE, "1.2.3.4")

        code, verifier = self.sign_in(client, camera=True)
        form = query(grant_type="authorization_code", code=code, client_id=client, redirect_uri=CLAUDE, code_verifier="x" * 43)
        with self.assertRaises(ai_oauth.OAuthError):  # a wrong verifier: and the code is gone with it
            self.oauth.token(form, "5.5.5.5")
        code, verifier = self.sign_in(client, camera=True)
        form = query(grant_type="authorization_code", code=code, client_id=client, redirect_uri=CLAUDE, code_verifier=verifier)
        body, event = self.oauth.token(form, "5.5.5.5")
        self.assertEqual((body["token_type"], body["expires_in"], event["kind"], event["app"]), ("Bearer", 3600, "connected", "Claude"))
        with self.assertRaises(ai_oauth.OAuthError):  # a code works once
            self.oauth.token(form, "5.5.5.5")
        connection = self.oauth.details(body["access_token"])
        self.assertEqual((connection["user_id"], connection["scope"], connection["name"]), ("u1", "ai", "Claude (telefon)"))
        self.assertEqual(connection["options"], {"read_only": False, "camera": True, "via": "oauth", "app": "Claude"})
        listed = self.tokens.list("u1")[0]
        self.assertEqual((listed["options"]["via"], listed["expires_at"]), ("oauth", self.clock.value + 90 * 86400))

        # The access token lasts an hour; the refresh token gives new ones and moves the connection's expiry on.
        self.clock.value += 3601
        self.assertIsNone(self.oauth.details(body["access_token"]))
        renewed, _ = self.oauth.token(query(grant_type="refresh_token", refresh_token=body["refresh_token"], client_id=client), "5.5.5.5")
        self.assertIsNotNone(self.oauth.details(renewed["access_token"]))
        self.assertEqual(self.tokens.list("u1")[0]["expires_at"], self.clock.value + 90 * 86400)
        # The old refresh token again: someone else has it; the connection ends, every token with it.
        none, event = self.oauth.token(query(grant_type="refresh_token", refresh_token=body["refresh_token"]), "5.5.5.5")
        self.assertEqual((none, event["kind"]), (None, "reused"))
        self.assertIsNone(self.oauth.details(renewed["access_token"]))
        self.assertEqual(self.tokens.list("u1"), [])
        with self.assertRaises(ai_oauth.OAuthError):
            self.oauth.token(query(grant_type="refresh_token", refresh_token=renewed["refresh_token"]), "5.5.5.5")

    def test_codes_and_requests_expire_and_a_refusal_goes_back(self):
        client = self.oauth.register({"redirect_uris": [CLAUDE]}, "1.1.1.1")["client_id"]
        code, verifier = self.sign_in(client)
        self.clock.value += 301
        with self.assertRaises(ai_oauth.OAuthError):
            self.oauth.token(query(grant_type="authorization_code", code=code, client_id=client, redirect_uri=CLAUDE,
                                   code_verifier=verifier), "6.6.6.6")
        request_id = self.oauth.authorize(query(client_id=client, redirect_uri=CLAUDE, response_type="code",
                                                code_challenge=pkce()[1], code_challenge_method="S256"), BASE, "1.2.3.4")
        self.assertEqual(self.oauth.describe(request_id, "u1")["app"], "Claude")
        back, _ = self.oauth.decide(request_id, "u1", False)
        self.assertIn("error=access_denied", back)
        with self.assertRaises(LookupError):  # answered once
            self.oauth.decide(request_id, "u1", True, name="X")
        request_id = self.oauth.authorize(query(client_id=client, redirect_uri=CLAUDE, response_type="code",
                                                code_challenge=pkce()[1], code_challenge_method="S256"), BASE, "1.2.3.4")
        self.clock.value += 601
        with self.assertRaises(LookupError):
            self.oauth.describe(request_id, "u1")

    def test_too_many_failures_are_refused_for_a_while(self):
        for _ in range(ai_oauth.FAILURES):
            with self.assertRaises(ai_oauth.OAuthError):
                self.oauth.token(query(grant_type="authorization_code", code="nope"), "7.7.7.7")
        with self.assertRaises(ai_oauth.OAuthError) as refused:
            self.oauth.token(query(grant_type="authorization_code", code="nope"), "7.7.7.7")
        self.assertEqual(refused.exception.status, 429)
        self.oauth.check_address("7.7.7.8")  # another address is not hit
        self.clock.value += ai_oauth.FAILURE_WINDOW + 1
        self.oauth.check_address("7.7.7.7")

    def test_client_id_metadata_documents_only_from_known_makers(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return {"client_id": url, "client_name": "Claude", "redirect_uris": [CLAUDE]}

        oauth, _tokens = store(self.clock, fetch)
        document = "https://claude.ai/oauth/mcp-client-metadata"
        self.assertEqual(oauth.client(document)["redirect_uris"], [CLAUDE])
        for url in ("https://evil.example/oauth/x", "https://claude.ai:8443/x", "https://claude.ai/", "http://claude.ai/x"):
            self.assertIsNone(oauth.client(url), url)
        self.assertEqual(asked, [document])  # nothing else was fetched

        oauth, _tokens = store(self.clock, lambda url: {"client_id": url, "redirect_uris": ["https://evil.example/cb"]})
        self.assertIsNone(oauth.client(document))  # its return addresses must be known ones too

    def test_the_consent_shows_the_wizards_choices(self):
        client = self.oauth.register({"redirect_uris": [CLAUDE]}, "1.1.1.1")["client_id"]
        self.oauth.prepare("u1", True, False, "Claude (telefon)")
        request_id = self.oauth.authorize(query(client_id=client, redirect_uri=CLAUDE, response_type="code",
                                                code_challenge=pkce()[1], code_challenge_method="S256"), BASE, "1.2.3.4")
        shown = self.oauth.describe(request_id, "u1")
        self.assertEqual((shown["read_only"], shown["camera"], shown["name"], shown["returns_to"], shown["known"]),
                         (True, False, "Claude (telefon)", "claude.ai", True))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class SignInOnCentralTest(unittest.TestCase):
    """The way an app takes on a real central (here on its local address; through the relay the same, on HTTPS)."""

    def test_the_app_signs_in_and_uses_the_mcp(self):
        from tests.central_harness import Central
        from tests.test_mcp import DEVICES

        with Central(DEVICES) as central:
            def raw(path, data=None, headers=None):
                request = urllib.request.Request(central.base + path, data=data, headers=headers or {})
                try:
                    with urllib.request.build_opener(NoRedirect).open(request, timeout=8) as response:
                        return response.status, dict(response.headers), response.read()
                except urllib.error.HTTPError as error:
                    return error.code, dict(error.headers), error.read()

            mcp = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
            status, headers, _ = raw("/api/v1/mcp", mcp, {"Content-Type": "application/json"})
            self.assertEqual(status, 401)
            self.assertIn('resource_metadata="%s/.well-known/oauth-protected-resource/api/v1/mcp"' % central.base,
                          headers["WWW-Authenticate"])
            resource = json.loads(raw("/.well-known/oauth-protected-resource/api/v1/mcp")[2])
            self.assertEqual((resource["resource"], resource["authorization_servers"]), (central.base + "/api/v1/mcp", [central.base]))
            server = json.loads(raw("/.well-known/oauth-authorization-server")[2])
            self.assertEqual((server["code_challenge_methods_supported"], server["token_endpoint_auth_methods_supported"],
                              server["client_id_metadata_document_supported"]), (["S256"], ["none"], True))

            status, _, body = raw("/oauth/register", json.dumps({"redirect_uris": ["https://evil.example/cb"]}).encode(),
                                  {"Content-Type": "application/json"})
            self.assertEqual((status, json.loads(body)["error"]), (400, "invalid_redirect_uri"))
            status, _, body = raw("/oauth/register", json.dumps({"redirect_uris": [CLAUDE]}).encode(), {"Content-Type": "application/json"})
            self.assertEqual(status, 201)
            client = json.loads(body)["client_id"]

            verifier, challenge = pkce()
            asked = urlencode({"client_id": client, "redirect_uri": CLAUDE, "response_type": "code", "state": "st",
                               "code_challenge": challenge, "code_challenge_method": "S256",
                               "resource": central.base + "/api/v1/mcp", "scope": "ai"})
            status, headers, _ = raw("/oauth/authorize?" + asked)
            self.assertEqual(status, 302)
            self.assertTrue(headers["Location"].startswith("/#/ai-engedely/"))
            request_id = headers["Location"].rsplit("/", 1)[1]
            status, body = central.call("/api/ai/oauth/request?id=" + request_id)
            self.assertEqual((status, body["app"], body["returns_to"]), (200, "Claude", "claude.ai"))
            status, body = central.call("/api/ai/oauth/decide", {"id": request_id, "allow": True, "read_only": False,
                                                                 "camera": False, "name": "Claude (telefon)"})
            self.assertEqual(status, 200)
            code = parse_qs(urlsplit(body["redirect"]).query)["code"][0]

            form = urlencode({"grant_type": "authorization_code", "code": code, "client_id": client,
                              "redirect_uri": CLAUDE, "code_verifier": verifier}).encode()
            status, _, body = raw("/oauth/token", form, {"Content-Type": "application/json"})
            self.assertEqual(status, 400)  # a form only (and the code is still good)
            status, headers, body = raw("/oauth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})
            self.assertEqual(status, 200, body)
            self.assertEqual(headers["Cache-Control"], "no-store")
            tokens = json.loads(body)

            status, _, body = raw("/api/v1/mcp", mcp, {"Content-Type": "application/json",
                                                       "Authorization": "Bearer " + tokens["access_token"]})
            self.assertEqual(status, 200)
            self.assertIn("control_device", [tool["name"] for tool in json.loads(body)["result"]["tools"]])
            # Only the MCP and the API's AI part: never the web UI's own endpoints.
            self.assertEqual(central.call("/api/account/tokens", token=tokens["access_token"])[0], 401)

            connection = next(item for item in central.call("/api/account/tokens")[1]["tokens"] if item["scope"] == "ai")
            self.assertEqual((connection["name"], connection["options"]["via"]), ("Claude (telefon)", "oauth"))
            status, body = central.call("/api/admin/events?kind=ai")
            self.assertIn("connected", [item["action"] for item in body["events"]])
            # Disconnected in Perecix Home: the app is out at once (and its refresh token is dead).
            self.assertEqual(central.call("/api/account/tokens/revoke", {"id": connection["id"]})[0], 200)
            status, headers, _ = raw("/api/v1/mcp", mcp, {"Content-Type": "application/json",
                                                          "Authorization": "Bearer " + tokens["access_token"]})
            self.assertEqual(status, 401)
            status, _, body = raw("/oauth/token", urlencode({"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}).encode(),
                                  {"Content-Type": "application/x-www-form-urlencoded"})
            self.assertEqual((status, json.loads(body)["error"]), (400, "invalid_grant"))


if __name__ == "__main__":
    unittest.main()
