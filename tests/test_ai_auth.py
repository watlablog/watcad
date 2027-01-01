"""Isolated OAuth tests. No system browser, network to OpenAI or OS credential access."""

import copy
from contextlib import nullcontext
from http.client import HTTPConnection
import json
import sys
from threading import Event, Thread
from time import monotonic, sleep, time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

pytest.importorskip("PySide6")
jwt = pytest.importorskip("jwt")
from PySide6.QtWidgets import QApplication
from cryptography.hazmat.primitives.asymmetric import rsa

from watcad.ai import auth
from watcad.ai.credentials import Keychain, KeychainError


class MemoryStore:
    def __init__(self):
        self.record = {"host": "urn:uuid:test", "profiles": {}, "active": None}

    def locked(self):
        return nullcontext()

    def load(self):
        return copy.deepcopy(self.record)

    def save(self, data):
        self.record = copy.deepcopy(data)


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected real credential or network operation")

    monkeypatch.setattr(auth, "HTTPSConnection", forbidden)
    monkeypatch.setattr(auth, "default_store", forbidden)
    monkeypatch.setattr(auth.QDesktopServices, "openUrl", forbidden)


def tokens(**fields):
    return dict(dict(access_token="access", id_token="id", token_type="Bearer", scope=auth.PLAN,
                     refresh_token="refresh", expires_in=3600), **fields)


def profile(**fields):
    return dict(tokens=auth._tokens(tokens(**fields)), email="test@example.invalid", sub="subject1")


def saved():
    store = MemoryStore()
    store.record.update(active="client", profiles={"client": profile()})
    return store


@pytest.mark.parametrize("query, expected", [
    ("code=abc&client_id=issued&state=a", ("issued", "abc")),
    ("code=abc&state=a", None),
    ("code=abc&client_id=dynamic_agent_client&state=a", None),
    ("code=abc&client_id=issued&state=b", None),
    ("code=abc&client_id=issued&state=a&state=a", None),
    ("code=abc&client_id=issued&state=a&iss=https%3A%2F%2Finvalid.example", None),
    ("error=access_denied&code=abc&client_id=issued&state=a", None),
])
def test_first_callback(query, expected):
    if expected:
        assert auth._callback(auth.CALLBACK + "?" + query, "a", None) == expected
    else:
        with pytest.raises(auth.AuthError):
            auth._callback(auth.CALLBACK + "?" + query, "a", None)


def test_existing_client_cannot_be_replaced():
    path = auth.CALLBACK + "?code=abc&state=s"
    assert auth._callback(path, "s", "client") == ("client", "abc")
    with pytest.raises(auth.AuthError):
        auth._callback(path + "&client_id=different", "s", "client")


def test_loopback_pkce_scope_and_signout(monkeypatch):
    store = MemoryStore()
    accounts = auth._Accounts(store)
    launches = []
    requests = []
    cancel = Event()

    def browser(url):
        parsed = urlsplit(url)
        assert parsed.netloc == "auth.openai.com" and parsed.scheme == "https"
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        launches.append(query)
        assert query["ext_agent_host_id"] == store.record["host"]
        assert query["code_challenge_method"] == "S256" and query["resource"] == auth.RESOURCE
        callback = urlsplit(query["redirect_uri"])
        assert callback.hostname == "127.0.0.1" and callback.path == "/auth/callback"
        params = dict(state=query["state"], code="abc", scope=auth.PLAN)
        if query["client_id"] == auth.REGISTER:
            params["client_id"] = "issued"

        def respond():
            connection = HTTPConnection(callback.hostname, callback.port, timeout=2)
            connection.request("GET", callback.path + "?" + urlencode(params))
            requests.append(connection.getresponse().read())
            connection.close()

        Thread(target=respond).start()

    def exchange(path, form):
        assert path == auth.TOKEN
        assert form["resource"] == auth.RESOURCE and form["client_id"] == "issued"
        assert "issued" in store.record["profiles"]
        assert form["redirect_uri"] == launches[-1]["redirect_uri"]
        digest = auth.sha256(form["code_verifier"].encode()).digest()
        assert auth.urlsafe_b64encode(digest).rstrip(b"=").decode() == launches[-1]["code_challenge"]
        assert "client_secret" not in form
        return tokens(scope="openid" if len(launches) == 1 else auth.PLAN)

    def identity(token, key, nonce):
        assert token == "id" and key == "issued" and nonce == launches[-1]["nonce"]
        return {"sub": "subject1", "email": "test@example.invalid"}

    monkeypatch.setattr(auth, "_identity", identity)
    monkeypatch.setattr(auth, "_request", exchange)
    first = accounts.sign_in(None, None, browser, cancel)
    assert launches[0]["client_id"] == auth.REGISTER and launches[0]["agent_name_hint"] == "WATCAD"
    assert first.active == "issued" and not first.token  # Ignore callback scope.
    second = accounts.sign_in("issued", first.active, browser, cancel)
    assert second.token == "access" and launches[1]["client_id"] == "issued"
    assert "agent_name_hint" not in launches[1] and launches[1]["prompt"] == "consent"
    assert launches[1]["id_token_hint"] == "id"
    monkeypatch.setattr(auth, "_revoke", lambda *args: True)
    assert not accounts.sign_out("issued", cancel).active
    assert "tokens" not in store.record["profiles"]["issued"]
    accounts.sign_in("issued", None, browser, cancel)
    assert "id_token_hint" not in launches[2]
    for name in ("state", "nonce", "code_challenge"):
        assert len({q[name] for q in launches}) == 3


def test_failed_exchange_keeps_pending_id(monkeypatch):
    store = MemoryStore()

    def exchange(*args):
        args[-1]("pending")
        raise auth.InvalidGrant("Expired.")

    monkeypatch.setattr(auth, "_authorize", exchange)
    status = auth._Accounts(store).sign_in(None, None, lambda url: None, Event())
    assert not status.active and status.accounts[0][0] == "pending"
    assert store.record["profiles"]["pending"] == {}


def test_wrong_identity_does_not_overwrite_existing_credentials(monkeypatch):
    store = saved()
    wrong = dict(profile(), sub="other")
    monkeypatch.setattr(auth, "_authorize", lambda *args: ("client", wrong))
    with pytest.raises(auth.AuthError):
        auth._Accounts(store).sign_in("client", "client", lambda url: None, Event())
    assert store.record["profiles"]["client"]["sub"] == "subject1"


def test_signature_and_identity_claims(monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
    jwk.update(kid="test", use="sig", alg="RS256")

    def request(path):
        if path == "/.well-known/openid-configuration":
            return {"issuer": auth.ISSUER, "jwks_uri": auth.ISSUER + "/.well-known/jwks.json"}
        assert path == "/.well-known/jwks.json"
        return {"keys": [jwk]}

    monkeypatch.setattr(auth, "_request", request)
    claims = dict(iss=auth.ISSUER, aud="app", sub="subject", nonce="once", iat=int(time()), exp=int(time())+120)

    def encode(**kwargs):
        return jwt.encode(claims | kwargs, private, algorithm="RS256", headers={"kid": "test"})

    assert auth._identity(encode(), "app", "once")["sub"] == "subject"
    for bad in (dict(iss="other"), dict(sub=""), dict(exp=1), dict(aud="other"), dict(nonce="bad"),
                dict(iat=int(time())+300), dict(sid="")):
        with pytest.raises((auth.AuthError, jwt.PyJWTError)):
            auth._identity(encode(**bad), "app", "once")
    with pytest.raises((auth.AuthError, jwt.PyJWTError)):
        auth._identity(encode()[:-5] + "abc12", "app", "once")


def test_no_discovery_redirection_to_different_origin(monkeypatch):
    monkeypatch.setattr(auth, "_request", lambda path: dict(
        issuer=auth.ISSUER, revocation_endpoint="https://auth.openai.com.evil.invalid/revoke"))
    with pytest.raises(auth.AuthError):
        auth._endpoint("revocation_endpoint")


def test_renewal_replaces_rotating_token_and_scope_once(monkeypatch):
    store = saved()
    store.record["profiles"]["client"]["tokens"]["expires"] = 0
    requests = []

    def refresh(path, form):
        requests.append(form)
        return tokens(access_token="new", refresh_token="replacement", scope="openid")

    monkeypatch.setattr(auth, "_request", refresh)
    manager = auth._Accounts(store)
    renewed = manager.restore()
    assert renewed.active == "client" and not renewed.token
    assert not manager.restore().token and requests == [dict(client_id="client", refresh_token="refresh",
                                                            resource=auth.RESOURCE, grant_type="refresh_token")]
    updated = store.record["profiles"]["client"]["tokens"]
    assert updated["refresh"] == "replacement" and updated["access"] == "new"


def test_refresh_error_transient_and_terminal(monkeypatch):
    store = saved()
    store.record["profiles"]["client"]["tokens"]["expires"] = 0

    def refresh(*args):
        raise OSError()

    monkeypatch.setattr(auth, "_request", refresh)
    status = auth._Accounts(store).restore()
    assert status.warning and not status.active
    assert store.record["profiles"]["client"]["tokens"]["refresh"] == "refresh"

    def expired(*args):
        raise auth.InvalidGrant("Expired.")

    monkeypatch.setattr(auth, "_request", expired)
    status = auth._Accounts(store).restore()
    assert not status.active and status.warning
    assert "tokens" not in store.record["profiles"]["client"]


def test_signout_unknown_revocation_preserves_other_registration(monkeypatch):
    store = saved()
    store.record["profiles"]["other"] = profile()
    manager = auth._Accounts(store)
    requests = []

    def request(path, form=None, **kwargs):
        if not form:
            return dict(issuer=auth.ISSUER, revocation_endpoint=auth.ISSUER + "/revoke")
        assert path == "/revoke"
        requests.append(form)
        raise OSError("secret")

    monkeypatch.setattr(auth, "_request", request)
    status = manager.sign_out("client", Event())
    assert not status.active and "not confirmed" in status.warning
    assert len(requests) == 2 and requests[0] == dict(token="refresh", client_id="client",
                                                      token_type_hint="refresh_token")
    assert "tokens" not in store.record["profiles"]["client"]
    assert len(set(label for key, label in status.accounts)) == 2
    assert manager.sign_in("other", None, None, Event()).active == "other"


def test_lazy_async_restore_and_safe_errors(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-auth"])
    store = saved()
    manager = auth.AuthManager(store=store)
    messages = []
    manager.error.connect(messages.append)

    def wait():
        deadline = monotonic() + 3
        while manager.busy and monotonic() < deadline:
            app.processEvents()
            sleep(.005)
        assert not manager.busy

    assert not manager.granted and manager.active is None
    manager.restore()
    assert manager.busy
    wait()
    assert manager.active == "client" and manager.token == "access" and manager.ensure_valid()

    def failure(*args):
        raise RuntimeError("Bearer TOKEN-SECRET")

    monkeypatch.setattr(auth, "_authorize", failure)
    manager.sign_in()
    wait()
    assert manager.active == "client" and messages and "TOKEN-SECRET" not in messages[0]
    manager.shutdown()
    assert not manager.token


def test_protected_single_record_update_no_plaintext_fallback(monkeypatch):
    data = {}

    def update(query, fields):
        if not data:
            return -1
        data.update(fields)
        return 0

    def add(fields, result):
        data.update(fields)
        return 0, None

    sec = SimpleNamespace(kSecClass="class", kSecClassGenericPassword="generic",
                          kSecAttrService="service", kSecAttrAccount="account",
                          kSecValueData="data", kSecReturnData="return",
                          errSecItemNotFound=-1, errSecSuccess=0,
                          SecItemCopyMatching=lambda query, out: (0, data["data"]) if data else (-1, None),
                          SecItemUpdate=update, SecItemAdd=add)
    monkeypatch.setitem(sys.modules, "Security", sec)
    store = Keychain()
    empty = store.load()
    assert empty["host"].startswith("urn:uuid:") and empty["profiles"] == {}
    store.save(empty)
    assert data["service"].startswith("WATCAD.") and store.load() == empty
    store.save(saved().record)
    assert json.loads(data["data"])["profiles"]["client"]["tokens"]["access"] == "access"
    sec.SecItemCopyMatching = lambda query, out: (-2, None)
    sec.SecItemUpdate = lambda query, fields: -2
    with pytest.raises(KeychainError):
        store.load()
    with pytest.raises(KeychainError):
        store.save(empty)
