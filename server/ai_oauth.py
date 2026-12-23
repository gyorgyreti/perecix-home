"""Sign-in for the user's own AI from the internet (OAuth 2.1): the Claude app on a phone or on the web reaches the
central's MCP (`/api/v1/mcp`) through remote access (the relay only passes the encrypted connection on; TLS ends
here), and the user lets it in on Perecix Home's own page.

How it goes (MCP authorization, RFC 9728 / 8414 / 7636 / 7591, and client ID metadata documents):

1. The AI calls the MCP without a token: 401 with `WWW-Authenticate: Bearer resource_metadata="…"`; the protected
   resource metadata names this central as its authorization server, whose metadata lists the endpoints.
2. The AI identifies itself: by a client ID metadata document on a known AI maker's site (Claude), or by dynamic
   registration. Either way only **known AI apps' return addresses** are taken (`KNOWN_APPS`), and a program on the
   user's own computer (a loopback address, as Claude Code uses); anything else is refused.
3. The browser opens `/oauth/authorize`: the request is checked (PKCE S256 only) and kept for ten minutes; the user
   signs in to Perecix Home (as always, with the two-step code if turned on) and sees the app, where it returns to and
   the rights (ask and switch / ask only, camera pictures), and allows or refuses it.
4. The app exchanges the one-time code (five minutes, with its PKCE verifier) for an access token (one hour) and a
   refresh token (30 days, a new one at every use; an old one used again ends the connection: it was stolen).

The connection itself is an AI token (`api_tokens`, scope "ai") made at the exchange: it is listed with the user's
AI connections, can be disconnected there, and its expiry (90 days) moves on with every refresh. Its own secret is
never given out; the app holds only the short access token and the refresh token. Every call goes through the same
gate as any AI token (AI levels, approvals, limits, emergency stop). Failed attempts are limited per address.
"""

import base64
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.request
import uuid
from urllib.parse import urlencode, urlsplit

from drivers._core.tls import public_context
from server.api_tokens import AI_DAYS, token_hash

# Known AI apps: their return addresses, and the sites whose client ID metadata documents are taken.
KNOWN_APPS = (
    {"name": "Claude", "redirects": ("https://claude.ai/api/mcp/auth_callback", "https://claude.com/api/mcp/auth_callback"),
     "metadata_hosts": ("claude.ai", "claude.com")},
    {"name": "ChatGPT", "redirects": ("https://chatgpt.com/connector_platform_oauth_redirect",), "metadata_hosts": ()},
)
LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "[::1]")
LOOPBACK_APP = "A program on this computer"

MCP_PATH = "/api/v1/mcp"
SCOPE = "ai"
REQUEST_SECONDS = 600        # a sign-in request waits this long for the user
CODE_SECONDS = 300           # a one-time code is exchanged within this
ACCESS_SECONDS = 3600        # an access token
REFRESH_SECONDS = 30 * 86400  # a refresh token (a new one at every use)
MAX_REQUESTS = 200           # sign-in requests kept at once (the oldest go first)
MAX_CLIENTS = 500            # registered apps kept (the least recently used go first)
FAILURES, FAILURE_WINDOW = 10, 600  # failed attempts per address in the window, then refused for a while
REGISTRATIONS, REGISTRATION_WINDOW = 10, 3600
METADATA_BYTES = 10000
CHALLENGE = re.compile(r"[A-Za-z0-9._~-]{43,128}")
NAME = re.compile(r"[^\x00-\x1f\x7f]{1,60}")


class OAuthError(Exception):
    """An OAuth error answer: its HTTP status, its code (RFC 6749) and a description."""

    def __init__(self, status, code, description):
        super().__init__(description)
        self.status, self.code, self.description = status, code, description

    def body(self):
        return {"error": self.code, "error_description": self.description}


class Redirect(Exception):
    """An error told to the app at its own (checked) return address."""

    def __init__(self, url):
        super().__init__(url)
        self.url = url


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _loopback(uri):
    parts = urlsplit(uri)
    host = (parts.hostname or "").lower()
    host = "[%s]" % host if ":" in host else host
    return parts.scheme == "http" and host in LOOPBACK_HOSTS and not parts.username and not parts.fragment


def app_of(uri):
    """The known app a return address belongs to (its name), LOOPBACK_APP for this computer, or None."""
    if not isinstance(uri, str) or len(uri) > 300:
        return None
    for app in KNOWN_APPS:
        if uri in app["redirects"]:
            return app["name"]
    return LOOPBACK_APP if _loopback(uri) else None


def _matches(registered, uri):
    """A return address the app registered: exactly, or a loopback one with any port (RFC 8252)."""
    if uri in registered:
        return True
    if not _loopback(uri):
        return False
    asked = urlsplit(uri)
    return any(_loopback(item) and urlsplit(item).hostname == asked.hostname and urlsplit(item).path == asked.path
               and urlsplit(item).query == asked.query for item in registered)


def fetch_metadata(url):
    """A client ID metadata document (JSON), from a known AI maker's site only, small and quick."""
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "GeorgeHome-OAuth"})
    # The public certificate authorities (a Mac's Python has no list of its own: drivers/_core/tls.py).
    with urllib.request.urlopen(request, timeout=5, context=public_context()) as response:  # noqa: S310 - https, known host
        data = response.read(METADATA_BYTES + 1)
    if len(data) > METADATA_BYTES:
        raise ValueError("too large")
    return json.loads(data)


class AiOAuth:
    def __init__(self, db, lock, tokens, now=time.time, fetch=fetch_metadata):
        self.db, self.lock, self.tokens, self.now, self.fetch = db, lock, tokens, now, fetch
        self.requests, self.codes, self.prepared = {}, {}, {}
        self.failures, self.registrations, self.documents = {}, {}, {}
        self.memory = threading.Lock()
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS oauth_clients (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, redirect_uris TEXT NOT NULL, created_at REAL NOT NULL,
                last_used_at REAL NOT NULL)""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS oauth_tokens (
                token_hash TEXT PRIMARY KEY, kind TEXT NOT NULL, connection_id TEXT NOT NULL, client_id TEXT NOT NULL,
                expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0)""")

    # --- metadata -------------------------------------------------------------------------------------------------

    @staticmethod
    def resource_metadata(base):
        """RFC 9728: what the MCP is and who signs in for it (this central)."""
        return {"resource": base + MCP_PATH, "authorization_servers": [base], "scopes_supported": [SCOPE],
                "bearer_methods_supported": ["header"], "resource_name": "Perecix Home"}

    @staticmethod
    def server_metadata(base):
        """RFC 8414: the endpoints; public apps only (no secret), PKCE S256, client ID metadata documents too."""
        return {"issuer": base, "authorization_endpoint": base + "/oauth/authorize", "token_endpoint": base + "/oauth/token",
                "registration_endpoint": base + "/oauth/register", "scopes_supported": [SCOPE],
                "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
                "token_endpoint_auth_methods_supported": ["none"], "code_challenge_methods_supported": ["S256"],
                "client_id_metadata_document_supported": True, "authorization_response_iss_parameter_supported": True}

    # --- limits ---------------------------------------------------------------------------------------------------

    def _count(self, table, key, window):
        now = self.now()
        with self.memory:
            times = [moment for moment in table.get(key, ()) if now - moment < window]
            table[key] = times
            return len(times)

    def _note(self, table, key):
        with self.memory:
            table.setdefault(key, []).append(self.now())

    def check_address(self, ip):
        """Too many failed attempts from this address lately: refused for a while (429)."""
        if self._count(self.failures, ip, FAILURE_WINDOW) >= FAILURES:
            raise OAuthError(429, "slow_down", "Too many failed attempts; try again later")

    def failed(self, ip):
        self._note(self.failures, ip)

    # --- apps -----------------------------------------------------------------------------------------------------

    def register(self, data, ip):
        """Dynamic client registration (RFC 7591): only known AI apps' return addresses, no secret."""
        self.check_address(ip)
        if self._count(self.registrations, ip, REGISTRATION_WINDOW) >= REGISTRATIONS:
            raise OAuthError(429, "slow_down", "Too many registrations; try again later")
        uris = data.get("redirect_uris") if isinstance(data, dict) else None
        if not isinstance(uris, list) or not 1 <= len(uris) <= 5 or not all(isinstance(uri, str) for uri in uris):
            self.failed(ip)
            raise OAuthError(400, "invalid_redirect_uri", "redirect_uris: one to five addresses")
        apps = {app_of(uri) for uri in uris}
        if None in apps or len(apps) != 1:
            self.failed(ip)
            raise OAuthError(400, "invalid_redirect_uri", "Perecix Home takes known AI apps only (e.g. Claude)")
        method = data.get("token_endpoint_auth_method", "none")
        if method != "none":
            self.failed(ip)
            raise OAuthError(400, "invalid_client_metadata", "Public clients only (token_endpoint_auth_method: none)")
        app = apps.pop()
        given = data.get("client_name")
        name = given.strip() if app == LOOPBACK_APP and isinstance(given, str) and NAME.fullmatch(given.strip()) else app
        client = {"id": "c-" + uuid.uuid4().hex, "name": name, "redirect_uris": uris}
        with self.lock, self.db:
            self.db.execute("INSERT INTO oauth_clients (id, name, redirect_uris, created_at, last_used_at) VALUES (?, ?, ?, ?, ?)",
                            (client["id"], name, json.dumps(uris), self.now(), self.now()))
            self.db.execute("""DELETE FROM oauth_clients WHERE id IN (SELECT id FROM oauth_clients
                ORDER BY last_used_at DESC LIMIT -1 OFFSET ?)""", (MAX_CLIENTS,))
        self._note(self.registrations, ip)
        return {"client_id": client["id"], "client_name": name, "redirect_uris": uris,
                "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"], "client_id_issued_at": int(self.now())}

    def client(self, client_id):
        """{"id", "name", "redirect_uris"} of a registered app or of a known maker's metadata document, or None."""
        if not isinstance(client_id, str) or not 0 < len(client_id) <= 300:
            return None
        if client_id.startswith("https://"):
            return self._document(client_id)
        with self.lock:
            row = self.db.execute("SELECT * FROM oauth_clients WHERE id = ?", (client_id,)).fetchone()
        return None if row is None else {"id": row["id"], "name": row["name"], "redirect_uris": json.loads(row["redirect_uris"])}

    def _document(self, url):
        parts = urlsplit(url)
        app = next((item for item in KNOWN_APPS if parts.hostname in item["metadata_hosts"]), None)
        if app is None or parts.port or parts.username or parts.query or parts.fragment or not parts.path.strip("/"):
            return None
        cached = self.documents.get(url)
        if cached and self.now() - cached[0] < 86400:
            return cached[1]
        try:
            document = self.fetch(url)
        except Exception:  # unreachable, too large, not JSON: not this app
            return None
        uris = document.get("redirect_uris") if isinstance(document, dict) else None
        if document.get("client_id") != url or not isinstance(uris, list) or not uris \
                or not all(app_of(uri) in (app["name"], LOOPBACK_APP) for uri in uris):
            return None
        name = document.get("client_name") if isinstance(document.get("client_name"), str) else app["name"]
        found = {"id": url, "name": name[:60] or app["name"], "redirect_uris": uris}
        with self.memory:
            self.documents[url] = (self.now(), found)
        return found

    # --- the browser's part ---------------------------------------------------------------------------------------

    def authorize(self, query, base, ip):
        """The app's sign-in request (the browser at /oauth/authorize) -> its id, kept for the user's decision.
        A wrong app or return address is told here (OAuthError, never sent on); anything else at the return address
        (Redirect)."""
        self.check_address(ip)
        value = {key: (values[0] if values else "") for key, values in query.items()}
        client = self.client(value.get("client_id"))
        uri = value.get("redirect_uri", "")
        if client is None:
            self.failed(ip)
            raise OAuthError(400, "invalid_client", "Not a known AI app")
        if len(client["redirect_uris"]) == 1 and not uri:
            uri = client["redirect_uris"][0]
        if not _matches(client["redirect_uris"], uri) or app_of(uri) is None:
            self.failed(ip)
            raise OAuthError(400, "invalid_request", "This return address is not the app's")
        state = value.get("state", "")

        def refuse(code, description):
            self.failed(ip)
            raise Redirect(self._back(uri, base, {"error": code, "error_description": description, "state": state}))

        if len(state) > 500:
            refuse("invalid_request", "state is too long")
        if value.get("response_type") != "code":
            refuse("unsupported_response_type", "code only")
        if value.get("code_challenge_method") != "S256" or not CHALLENGE.fullmatch(value.get("code_challenge", "")):
            refuse("invalid_request", "PKCE with S256 is required")
        resource = value.get("resource")
        if resource and resource.rstrip("/") not in (base + MCP_PATH, base):
            refuse("invalid_target", "The resource is this Perecix Home's MCP")
        scopes = set(value.get("scope", SCOPE).split()) - {"offline_access"}
        if scopes - {SCOPE}:
            refuse("invalid_scope", "The scope is ai")
        request_id = secrets.token_urlsafe(18)
        with self.memory:
            self.requests = {key: item for key, item in self.requests.items() if item["expires_at"] > self.now()}
            while len(self.requests) >= MAX_REQUESTS:
                self.requests.pop(next(iter(self.requests)))
            self.requests[request_id] = {"client": client, "redirect_uri": uri, "state": state, "base": base,
                                         "challenge": value["code_challenge"], "resource": resource or base + MCP_PATH,
                                         "expires_at": self.now() + REQUEST_SECONDS, "app": app_of(uri)}
        return request_id

    def _request(self, request_id):
        with self.memory:
            request = self.requests.get(request_id) if isinstance(request_id, str) else None
        if request is None or request["expires_at"] <= self.now():
            raise LookupError(request_id)
        return request

    def describe(self, request_id, user_id):
        """What the consent page shows: the app, where it returns, the rights proposed (the wizard's, if any)."""
        request = self._request(request_id)
        prepared = self._prepared(user_id) or {}
        host = urlsplit(request["redirect_uri"]).hostname
        return {"app": request["client"]["name"], "known": request["app"] != LOOPBACK_APP,
                "local": request["app"] == LOOPBACK_APP, "returns_to": host, "expires_at": request["expires_at"],
                "read_only": prepared.get("read_only", False), "camera": prepared.get("camera", False),
                "name": prepared.get("name")}  # none: the page names it in the user's language

    def prepare(self, user_id, read_only, camera, name):
        """The wizard's choices, offered on the consent page for half an hour."""
        if type(read_only) is not bool or type(camera) is not bool or not (isinstance(name, str) and NAME.fullmatch(name.strip())):
            raise ValueError("read_only and camera are true or false, the name 1-60 characters")
        with self.memory:
            self.prepared[user_id] = {"read_only": read_only, "camera": camera, "name": name.strip(),
                                      "until": self.now() + 1800}

    def _prepared(self, user_id):
        with self.memory:
            found = self.prepared.get(user_id)
        return found if found and found["until"] > self.now() else None

    def decide(self, request_id, user_id, allow, read_only=False, camera=False, name=None):
        """The user's answer -> (the address the browser goes back to, the app's name). Allowed: a one-time code."""
        if type(allow) is not bool or type(read_only) is not bool or type(camera) is not bool:
            raise ValueError("allow, read_only and camera are true or false")
        name = (name or "").strip() if isinstance(name, str) else ""
        if allow and not NAME.fullmatch(name):
            raise ValueError("The connection needs a name (1-60 characters)")
        with self.memory:
            request = self.requests.pop(request_id, None) if isinstance(request_id, str) else None
        if request is None or request["expires_at"] <= self.now():
            raise LookupError(request_id)
        if not allow:
            return self._back(request["redirect_uri"], request["base"], {
                "error": "access_denied", "error_description": "The user did not allow it", "state": request["state"]}), request
        code = secrets.token_urlsafe(32)
        with self.memory:
            self.codes = {key: item for key, item in self.codes.items() if item["expires_at"] > self.now()}
            self.codes[token_hash(code)] = {**request, "user_id": user_id, "read_only": read_only, "camera": camera,
                                            "name": name, "expires_at": self.now() + CODE_SECONDS}
            self.prepared.pop(user_id, None)
        return self._back(request["redirect_uri"], request["base"], {"code": code, "state": request["state"]}), request

    @staticmethod
    def _back(uri, base, values):
        values = {key: value for key, value in values.items() if value}
        values["iss"] = base
        return uri + ("&" if "?" in uri else "?") + urlencode(values)

    # --- the app's part -------------------------------------------------------------------------------------------

    def token(self, form, ip):
        """The token endpoint (a form): a code or a refresh token -> tokens. Returns (body, event or None): the event
        tells the central what to log ({"kind": "connected" | "reused", "user_id", "connection_id", "app"})."""
        self.check_address(ip)
        value = {key: (values[0] if values else "") for key, values in form.items()}
        try:
            grant = value.get("grant_type")
            if grant == "authorization_code":
                return self._exchange(value)
            if grant == "refresh_token":
                return self._refresh(value)
            raise OAuthError(400, "unsupported_grant_type", "authorization_code or refresh_token")
        except OAuthError:
            self.failed(ip)
            raise

    def _exchange(self, value):
        with self.memory:
            found = self.codes.pop(token_hash(value.get("code", "")), None)
        if found is None or found["expires_at"] <= self.now():
            raise OAuthError(400, "invalid_grant", "The code is wrong, used or expired")
        if value.get("client_id") != found["client"]["id"] or value.get("redirect_uri", found["redirect_uri"]) != found["redirect_uri"]:
            raise OAuthError(400, "invalid_grant", "The code was given to another app or return address")
        verifier = value.get("code_verifier", "")
        if not CHALLENGE.fullmatch(verifier) or _b64(hashlib.sha256(verifier.encode("ascii")).digest()) != found["challenge"]:
            raise OAuthError(400, "invalid_grant", "PKCE: the verifier does not fit")
        if value.get("resource") and value["resource"].rstrip("/") not in (found["resource"], found["base"]):
            raise OAuthError(400, "invalid_target", "Another resource than the one asked for")
        try:
            record, _secret = self.tokens.create(found["user_id"], found["name"], "ai", days=AI_DAYS,
                                                 options={"read_only": found["read_only"], "camera": found["camera"]},
                                                 origin={"via": "oauth", "app": found["client"]["name"][:60]})
        except ValueError as error:  # at most so many tokens per user
            raise OAuthError(400, "invalid_grant", str(error))
        with self.lock, self.db:
            self.db.execute("UPDATE oauth_clients SET last_used_at = ? WHERE id = ?", (self.now(), found["client"]["id"]))
        body = self._issue(record["id"], found["client"]["id"])
        return body, {"kind": "connected", "user_id": found["user_id"], "connection_id": record["id"],
                      "app": found["client"]["name"], "name": found["name"]}

    def _refresh(self, value):
        presented = value.get("refresh_token", "")
        with self.lock:
            row = self.db.execute("SELECT * FROM oauth_tokens WHERE token_hash = ? AND kind = 'refresh'",
                                  (token_hash(presented),)).fetchone()
        if row is None or row["expires_at"] <= self.now() or value.get("client_id", row["client_id"]) != row["client_id"]:
            raise OAuthError(400, "invalid_grant", "The refresh token is wrong or expired")
        owner = self.tokens.owner(row["connection_id"])
        if owner is None:  # disconnected or expired
            raise OAuthError(400, "invalid_grant", "The connection was ended in Perecix Home")
        if row["used"]:  # an old one again: someone else has it too; the connection ends
            self.end(row["connection_id"])
            self.tokens.revoke(owner, row["connection_id"])
            return None, {"kind": "reused", "user_id": owner, "connection_id": row["connection_id"]}
        with self.lock, self.db:
            self.db.execute("UPDATE oauth_tokens SET used = 1 WHERE token_hash = ?", (row["token_hash"],))
        self.tokens.renew(owner, row["connection_id"], AI_DAYS)
        return self._issue(row["connection_id"], row["client_id"]), None

    def _issue(self, connection_id, client_id):
        access, refresh = "gh_at_" + secrets.token_urlsafe(32), "gh_rt_" + secrets.token_urlsafe(32)
        with self.lock, self.db:
            self.db.execute("DELETE FROM oauth_tokens WHERE expires_at <= ?", (self.now(),))
            self.db.executemany("INSERT INTO oauth_tokens (token_hash, kind, connection_id, client_id, expires_at) VALUES (?, ?, ?, ?, ?)",
                                [(token_hash(access), "access", connection_id, client_id, self.now() + ACCESS_SECONDS),
                                 (token_hash(refresh), "refresh", connection_id, client_id, self.now() + REFRESH_SECONDS)])
        return {"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_SECONDS,
                "refresh_token": refresh, "scope": SCOPE}

    def details(self, token):
        """An access token's connection, as api_tokens.details gives it, or None (wrong, expired, disconnected)."""
        if not isinstance(token, str) or not token.startswith("gh_at_") or len(token) > 100:
            return None
        with self.lock:
            row = self.db.execute("SELECT * FROM oauth_tokens WHERE token_hash = ? AND kind = 'access'",
                                  (token_hash(token),)).fetchone()
        if row is None or row["expires_at"] <= self.now():
            return None
        return self.tokens.details_by_id(row["connection_id"])

    def end(self, connection_id):
        """Every token of a connection stops (it was disconnected, or a refresh token was used twice)."""
        with self.lock, self.db:
            self.db.execute("DELETE FROM oauth_tokens WHERE connection_id = ?", (connection_id,))


def mcp_challenge(base):
    """The 401's header that sends an app to the sign-in (RFC 9728)."""
    return 'Bearer resource_metadata="%s/.well-known/oauth-protected-resource%s", scope="%s"' % (base, MCP_PATH, SCOPE)


def valid_base(scheme, host):
    """This central's address as the request reached it (the relay's HTTPS name, or a local one), or None."""
    if scheme not in ("http", "https") or not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9.\-]{1,253}(:\d{1,5})?|\[[0-9a-fA-F:]+\](:\d{1,5})?", host):
        return None
    return "%s://%s" % (scheme, host.lower())
