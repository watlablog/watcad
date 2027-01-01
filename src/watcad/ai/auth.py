"""Public-client ChatGPT plan OAuth. No API keys or credentials from external tools."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass, field
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
from threading import Event
from time import monotonic, time
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from PySide6.QtCore import QObject, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from .credentials import KeychainError, SecretService, ServiceUnavailable, SessionStore, default_store

# https://developers.openai.com/siwc/token-sharing-open-source/sign-in
ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
AUTHORIZE = "/api/accounts/authorize"
TOKEN = "/api/accounts/oauth/token"
PLAN = "chatgpt.tokens.use.direct"
SCOPES = "openid profile email offline_access resource.invoke " + PLAN
REGISTER = "dynamic_agent_client"
CALLBACK = "/auth/callback"
REFRESH_MARGIN = 60
_REVOKED = {"invalid_grant", "invalid_refresh_token", "token_expired",
            "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"}


class AuthError(Exception):
    """Only locally defined messages may reach the UI."""


class InvalidGrant(AuthError):
    pass


def _request(path, form=None, *, revoke=False):
    # HTTPSConnection does not follow redirects. Never forward codes or tokens
    # to another origin, including through error handling.
    connection = HTTPSConnection("auth.openai.com", timeout=10)
    try:
        if form is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, urlencode(form),
                               {"Content-Type": "application/x-www-form-urlencoded"})
        response = connection.getresponse()
        raw = response.read(1_048_576)
        if response.status == 200:
            return None if revoke else json.loads(raw)
        if response.status in (400, 401):
            error = json.loads(raw).get("error")
            code = error.get("code") if isinstance(error, dict) else error
            if code in _REVOKED:
                raise InvalidGrant("ChatGPT authorization expired. Sign in again.")
        if response.status >= 500:
            raise OSError
        raise AuthError("ChatGPT rejected this authorization request.")
    finally:
        connection.close()


def _endpoint(name):
    config = _request("/.well-known/openid-configuration")
    url = urlsplit(config[name])
    if (config["issuer"] != ISSUER or url.scheme != "https" or url.netloc != "auth.openai.com"
            or not url.path.startswith("/") or url.fragment or url.query):
        raise AuthError("Unable to verify ChatGPT sign-in configuration.")
    return url.path


def _identity(token, client_id, nonce):
    header = jwt.get_unverified_header(token)
    kid = header.get("kid")
    if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid.strip():
        raise AuthError("Invalid ChatGPT signing header.")
    keys = _request(_endpoint("jwks_uri"))["keys"]
    matches = [k for k in keys if k.get("kid") == kid]
    if (len(matches) != 1
            or matches[0]["kty"] != "RSA" or matches[0].get("use", "sig") != "sig"
            or matches[0].get("alg", "RS256") != "RS256"):
        raise AuthError("Unable to verify the ChatGPT signing key.")
    key = jwt.PyJWK.from_dict(matches[0], algorithm="RS256")
    claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=ISSUER, audience=client_id,
                        options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
                        leeway=5)
    if (not isinstance(claims["sub"], str) or not claims["sub"].strip()
            or not isinstance(claims["nonce"], str)
            or not secrets.compare_digest(claims["nonce"].encode(), nonce.encode())
            or ("sid" in claims and (not isinstance(claims["sid"], str) or not claims["sid"].strip()))):
        raise AuthError("Unable to verify the ChatGPT account.")
    return claims


def _callback(path, state, client_id):
    url = urlsplit(path)
    params = parse_qs(url.query, keep_blank_values=True, max_num_fields=16)
    if (url.path != CALLBACK or url.netloc or url.scheme or url.fragment
            or params.get("iss", [ISSUER]) != [ISSUER]
            or any(len(values) != 1 for values in params.values())
            or not secrets.compare_digest(params.get("state", [""])[0], state)):
        raise AuthError("Unexpected sign-in callback.")
    if "error" in params:
        raise AuthError("ChatGPT sign-in was declined or cancelled.")
    issued = params.get("client_id", [client_id])[0]
    code = params.get("code", [""])[0]
    if not code or not issued or issued == REGISTER or (client_id and client_id != issued):
        raise AuthError("ChatGPT registration did not match the selected account.")
    return issued, code


def _authorize(host, client_id, profile, launch, cancel, remember):
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    result = None

    class Callback(BaseHTTPRequestHandler):
        timeout = 1

        def log_message(self, *args):
            pass  # Never log a request target containing an authorization code.

        def do_GET(self):
            nonlocal result
            if self.headers.get("Host") != address or self.path.partition("?")[0] != CALLBACK:
                self.send_error(404)
                return
            try:
                result = _callback(self.path, state, client_id)
            except (TypeError, ValueError, AuthError):
                result = False
            self.send_response(200 if result else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(b"Return to WATCAD to check your sign-in status.")

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        address = f"127.0.0.1:{server.server_port}"
        uri = f"http://{address}{CALLBACK}"
        query = dict(client_id=client_id or REGISTER, ext_agent_host_id=host,
                     response_type="code", redirect_uri=uri, scope=SCOPES, resource=RESOURCE,
                     state=state, nonce=nonce, code_challenge=challenge, code_challenge_method="S256")
        if not client_id:
            query["agent_name_hint"] = "WATCAD"
        old = profile.get("tokens")
        if old:
            query["id_token_hint"] = old["id_token"]
            if PLAN not in old["scopes"]:
                query["prompt"] = "consent"
        server.timeout = .2
        launch(ISSUER + AUTHORIZE + "?" + urlencode(query))
        deadline = monotonic() + 180
        while result is None and not cancel.is_set() and monotonic() < deadline:
            server.handle_request()
    if cancel.is_set() or result is None:
        raise AuthError("ChatGPT sign-in cancelled or timed out.")
    if not result:
        raise AuthError("ChatGPT sign-in declined or callback invalid.")
    issued, code = result
    if not client_id:
        remember(issued)
    response = _request(TOKEN, dict(grant_type="authorization_code", code=code,
                                    client_id=issued, redirect_uri=uri,
                                    resource=RESOURCE, code_verifier=verifier))
    claims = _identity(response["id_token"], issued, nonce)
    return issued, dict(sub=claims["sub"], email=claims.get("email"),
                        tokens=_tokens(response))


def _tokens(response, previous=None):
    old = previous or {}
    expiry = response["expires_in"]
    access = response["access_token"]
    if (response["token_type"].lower() != "bearer" or not isinstance(access, str)
            or not access or not access.isascii() or not access.isprintable()
            or not isinstance(expiry, int) or expiry <= 0):
        raise AuthError("ChatGPT returned invalid credentials.")
    return dict(access=access, expires=time() + expiry,
                refresh=response.get("refresh_token", old.get("refresh")),
                # Retain the ID token whose identity was verified during sign-in.
                id_token=old.get("id_token", response.get("id_token")),
                # An omitted scope on an OAuth refresh retains the existing grant.
                scopes=response["scope"].split() if "scope" in response else old.get("scopes", []))


def _revoke(key, refresh, cancel):
    for attempt in range(2):
        try:
            _request(_endpoint("revocation_endpoint"),
                     dict(client_id=key, token=refresh, token_type_hint="refresh_token"), revoke=True)
            return True
        except (OSError, HTTPException):
            if attempt or cancel.wait(.5):
                return False
        except Exception:
            return False


@dataclass
class _Status:
    accounts: list = field(default_factory=list)
    active: str | None = None
    token: str | None = field(default=None, repr=False)
    expires: float = 0
    warning: str = ""

    @classmethod
    def from_record(cls, record, warning=""):
        profiles = record["profiles"]
        labels = []
        for n, (key, profile) in enumerate(profiles.items(), 1):
            name = profile.get("email") or ("ChatGPT" if profile.get("sub") else "Pending sign-in")
            if len(name) > 22:
                name = name[:12] + "…" + name[-9:]
            labels.append((key, f"{name} ({n})"))
        active = record["active"]
        tokens = profiles.get(active, {}).get("tokens")
        if not tokens:
            return cls(labels, warning=warning)
        token = tokens["access"] if PLAN in tokens["scopes"] else None
        return cls(labels, active, token, tokens["expires"], warning)


class _Accounts:
    """Blocking sign-in, restore, renewal and sign-out. Run only on a worker."""

    def __init__(self, store):
        self.store = store

    def sign_in(self, key, active, launch, cancel):
        with self.store.locked():
            record = self.store.load()
            existing = record["profiles"][key] if key else {}
            if key and key != active and existing.get("tokens"):
                return self._resume(record, key)
            self.store.save(record)  # Persist the new host ID before first authorization.

        def remember(issued):
            # An exchange can fail after registration. Preserve the issued ID
            # for reauthorization without binding it to an unverified identity.
            with self.store.locked():
                current = self.store.load()
                if issued in current["profiles"] or current["host"] != record["host"]:
                    raise AuthError("Please sign in using the saved ChatGPT registration.")
                current["profiles"][issued] = {}
                self.store.save(current)
                record["profiles"][issued] = {}

        try:
            issued, profile = _authorize(record["host"], key, existing, launch, cancel, remember)
        except (AuthError, OSError, HTTPException, jwt.PyJWTError) as exc:
            # Preserve the previously selected registration on errors. Newly
            # issued IDs remain selectable for recovery without a restart.
            record["active"] = active
            warning = str(exc) if isinstance(exc, AuthError) else "ChatGPT sign-in failed. Try again."
            return _Status.from_record(record, warning)
        if cancel.is_set():
            raise AuthError("ChatGPT sign-in cancelled.")
        with self.store.locked():
            updated = self.store.load()
            saved = updated["profiles"].get(issued)
            if (record["host"] != updated["host"] or (saved and saved["sub"] != profile["sub"])
                    or record["profiles"].get(issued) != saved):
                raise AuthError("The selected ChatGPT registration changed. Sign in again.")
            updated["profiles"][issued] = profile
            updated["active"] = issued
            self.store.save(updated)
            return _Status.from_record(updated)

    def restore(self, key=None):
        with self.store.locked():
            record = self.store.load()
            try:
                return self._resume(record, key or record["active"])
            except (OSError, HTTPException):
                # Keep the protected credentials for a later retry. Avoid an
                # automatic refresh loop if this was the initial restoration.
                record["active"] = None
                return _Status.from_record(record, "Cannot renew ChatGPT now. Check your connection.")

    def _resume(self, record, key):
        profile = record["profiles"].get(key)
        if not profile or not profile.get("tokens"):
            record["active"] = None
            return _Status.from_record(record)
        tokens = profile["tokens"]
        warning = ""
        if tokens["expires"] <= time() + REFRESH_MARGIN:
            try:
                if not tokens.get("refresh"):
                    raise InvalidGrant("Sign in again to renew your ChatGPT session.")
                data = _request(TOKEN, dict(grant_type="refresh_token", client_id=key,
                                            resource=RESOURCE, refresh_token=tokens["refresh"]))
                profile["tokens"] = _tokens(data, tokens)
            except InvalidGrant as exc:
                profile.pop("tokens")
                key = None
                warning = str(exc)
        elif record["active"] == key:
            return _Status.from_record(record)
        record["active"] = key
        self.store.save(record)
        return _Status.from_record(record, warning)

    def sign_out(self, key, cancel):
        with self.store.locked():
            record = self.store.load()
            profile = record["profiles"][key]
            refresh = profile.pop("tokens", {}).get("refresh")
            warning = ""
            if refresh and not _revoke(key, refresh, cancel):
                warning = ("Signed out locally. Remote revocation was not confirmed. "
                           "Disconnect WATCAD in ChatGPT settings.")
            if record["active"] == key:
                record["active"] = None
            self.store.save(record)
            record["active"] = None
            return _Status.from_record(record, warning)


class AuthManager(QObject):
    """Expose only the active grant to the controller; browser actions run on the GUI thread."""

    changed = Signal()
    error = Signal(str)
    _done = Signal(object, str, object)
    _browser = Signal(str)

    def __init__(self, parent=None, *, store=None):
        super().__init__(parent)
        self._accounts = _Accounts(store if store is not None else default_store())
        self.storage_error = None
        self._status = _Status()
        self._cancel = Event()
        self._closed = self.busy = self.signing_in = False
        self._done.connect(self._finish)
        self._browser.connect(self._launch)

    @property
    def accounts(self):
        return self._status.accounts

    @property
    def active(self):
        return self._status.active

    @property
    def token(self):
        return self._status.token if self._status.expires > time() + REFRESH_MARGIN else None

    @property
    def granted(self):
        return self._status.token is not None

    @property
    def session_only(self):
        return isinstance(self._accounts.store, SessionStore)

    @property
    def can_use_session(self):
        return (self.storage_error is ServiceUnavailable
                and isinstance(self._accounts.store, SecretService)
                and not (self._closed or self.busy or self.active))

    @Slot(str)
    def _launch(self, url):
        if not self._closed and not self._cancel.is_set() and not QDesktopServices.openUrl(QUrl(url)):
            self._cancel.set()

    def _start(self, operation, signing_in=False):
        if self._closed or self.busy:
            return
        self._cancel.clear()
        self.busy = True
        self.signing_in = signing_in
        self.changed.emit()

        def work():
            status, error, storage_error = None, "", None
            try:
                status = operation()
            except AuthError as exc:
                error = str(exc)
            except KeychainError as exc:
                # Pass only local error identifiers. A traceback may contain secrets.
                storage_error = type(exc)
                error = exc.message
            except (OSError, HTTPException):
                error = "Cannot connect to ChatGPT. Check your connection and try again."
            except Exception:
                error = "Unable to verify ChatGPT credentials. Sign in again."
            if not self._closed:
                self._done.emit(status, error, storage_error)

        QThreadPool.globalInstance().start(work)

    @Slot(object, str, object)
    def _finish(self, status, error, storage_error):
        if self._closed:
            return
        self.busy = self.signing_in = False
        self.storage_error = storage_error
        if storage_error:
            self._status = _Status()
        elif status:
            self._status = status
            error = status.warning
        self.changed.emit()
        if error:
            self.error.emit(error)

    def restore(self):
        self._start(self._accounts.restore)

    def sign_in_for_session(self):
        if self.can_use_session:
            self._accounts = _Accounts(SessionStore())
            self.storage_error = None
            self.sign_in()

    def sign_in(self, key=None):
        self._start(lambda: self._accounts.sign_in(key, self.active, self._browser.emit, self._cancel),
                    signing_in=True)

    def cancel_sign_in(self):
        if self.signing_in:
            self._cancel.set()

    def sign_out(self):
        if self.active and not self.busy:
            key = self.active
            self._status = _Status(self.accounts)
            self._start(lambda: self._accounts.sign_out(key, self._cancel))

    def ensure_valid(self):
        if self._closed or self.busy or not self.active:
            return False
        if self._status.expires <= time() + REFRESH_MARGIN:
            self._start(lambda: self._accounts.restore(self.active))
            return False
        return self.granted

    def shutdown(self):
        self._closed = True
        self._cancel.set()
        self._status = _Status()
        if self.session_only:
            self._accounts.store.clear()
