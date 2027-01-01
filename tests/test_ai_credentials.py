"""No browser, real credentials, desktop, global settings or external network access."""

import json
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from watcad.ai import auth, credentials as stores


@pytest.fixture
def keyring(tmp_path, monkeypatch):
    def forbidden(*args):
        pytest.fail("Unexpected browser, network or credential access")

    monkeypatch.setattr(stores, "_directory", lambda: tmp_path)
    monkeypatch.setattr(auth, "HTTPSConnection", forbidden)
    monkeypatch.setattr(auth, "_authorize", forbidden)
    monkeypatch.setattr(auth.QDesktopServices, "openUrl", forbidden)
    monkeypatch.setitem(sys.modules, "Security", None)
    collection = Mock()
    collection.is_locked.return_value = False
    collection.search_items.return_value = []
    service = SimpleNamespace(
        dbus_init=Mock(), get_collection_by_alias=Mock(return_value=collection),
        SecretServiceNotAvailableException=type("Missing", (Exception,), {}),
        ItemNotFoundException=type("NoItem", (Exception,), {}),
        LockedException=type("Locked", (Exception,), {}),
    )
    monkeypatch.setitem(sys.modules, "secretstorage", service)
    return service, collection


def test_store_selection_is_lazy(keyring, monkeypatch):
    service, _ = keyring
    for platform, backend in (("linux", stores.SecretService), ("darwin", stores.Keychain)):
        monkeypatch.setattr(stores, "sys", SimpleNamespace(platform=platform))
        assert isinstance(stores.default_store(), backend)
    monkeypatch.setattr(stores, "sys", SimpleNamespace(platform="win32"))
    with pytest.raises(stores.UnsupportedStore):
        auth._Accounts(stores.default_store()).restore()
    service.dbus_init.assert_not_called()


def test_secret_service_record_and_rotation(keyring, tmp_path, monkeypatch):
    service, collection = keyring
    store = stores.SecretService()
    with store.locked():
        data = store.load()
        host = data["host"]
        assert UUID(host).version == 4 and UUID(host).urn == host
        assert data["profiles"] == {}
        data["active"] = "client"
        data["profiles"]["client"] = dict(sub="user", tokens=dict(
            access="old", refresh="original", expires=0, scopes=[auth.PLAN]))
        store.save(data)
    label, attributes, secret = collection.create_item.call_args.args
    assert "WATCAD" in label and attributes == {"service": "WATCAD.SignInWithChatGPT",
                                                "account": "registrations.v1"}
    assert json.loads(secret) == data
    service.get_collection_by_alias.assert_called_with(service.dbus_init.return_value, "default")
    collection.search_items.assert_called_with(attributes)
    item = Mock()
    item.is_locked.return_value = False
    item.get_secret.return_value = secret
    collection.search_items.return_value = [item]
    monkeypatch.setattr(auth, "_request", lambda *_: dict(access_token="new", token_type="Bearer",
                                                         refresh_token="rotated", expires_in=900))
    assert auth._Accounts(stores.SecretService()).restore().token == "new"
    assert json.loads(item.set_secret.call_args.args[0])["profiles"]["client"]["tokens"]["refresh"] == "rotated"
    collection.create_item.assert_called_once()
    assert service.dbus_init.call_count == service.dbus_init.return_value.close.call_count
    assert [p.read_text() for p in tmp_path.iterdir()] == [host]


@pytest.mark.parametrize("problem, error", [
    ("dbus", stores.ServiceUnavailable), ("socket", stores.ServiceUnavailable),
    ("no-default", stores.ServiceUnavailable), ("locked", stores.ServiceLocked),
    ("item-locked", stores.ServiceLocked), ("lock-race", stores.ServiceLocked),
    ("duplicates", stores.ServiceError), ("corrupt", stores.ServiceError),
    ("denied", stores.ServiceError), ("item-removed", stores.ServiceError),
])
def test_keyring_failure_does_not_fallback_or_overwrite(keyring, tmp_path, problem, error):
    service, collection = keyring
    item = Mock()
    item.is_locked.return_value = problem == "item-locked"
    item.get_secret.return_value = b"malformed record"
    collection.is_locked.return_value = problem == "locked"
    collection.search_items.return_value = [item] * (2 if problem == "duplicates" else 1)
    if problem == "dbus":
        service.dbus_init.side_effect = service.SecretServiceNotAvailableException
    elif problem == "socket":
        service.dbus_init.side_effect = FileNotFoundError
    elif problem == "no-default":
        service.get_collection_by_alias.side_effect = service.ItemNotFoundException
    elif problem == "lock-race":
        item.get_secret.side_effect = service.LockedException
    elif problem == "denied":
        item.get_secret.side_effect = PermissionError("sensitive error details")
    elif problem == "item-removed":
        item.get_secret.side_effect = service.ItemNotFoundException
    accounts = auth._Accounts(stores.SecretService())
    with pytest.raises(error) as exc:
        accounts.sign_in(None, None, None, Event())
    assert "sensitive" not in exc.value.message
    assert not list(tmp_path.iterdir())
    collection.create_item.assert_not_called()
    collection.unlock.assert_not_called()
    item.set_secret.assert_not_called()


def test_failed_write_cannot_start_login(keyring, monkeypatch):
    service, collection = keyring
    collection.create_item.side_effect = PermissionError
    with pytest.raises(stores.ServiceError):
        auth._Accounts(stores.SecretService()).sign_in(None, None, None, Event())
    assert service.dbus_init.call_count == service.dbus_init.return_value.close.call_count
    monkeypatch.setitem(sys.modules, "secretstorage", None)
    with pytest.raises(stores.ServiceUnavailable):
        auth._Accounts(stores.SecretService()).sign_in(None, None, None, Event())


def test_invalid_local_host_stops_before_login(keyring, tmp_path):
    path = tmp_path / "chatgpt-host-id"
    path.write_text("not a random installation ID")
    for store in (stores.SessionStore(), stores.SecretService()):
        with pytest.raises(stores.KeychainError):
            auth._Accounts(store).sign_in(None, None, None, Event())
    assert path.read_text() == "not a random installation ID"


def test_host_cannot_switch_silently(keyring, tmp_path):
    _, collection = keyring
    item = Mock()
    item.is_locked.return_value = False
    data = {"host": uuid4().urn, "profiles": {}, "active": None}
    item.get_secret.return_value = json.dumps(data).encode()
    collection.search_items.return_value = [item]
    assert not auth._Accounts(stores.SecretService()).restore().active
    path = tmp_path / "chatgpt-host-id"
    assert path.read_text() == data["host"]
    path.write_text(uuid4().urn)
    with pytest.raises(stores.KeychainError):
        auth._Accounts(stores.SecretService()).restore()
    item.set_secret.assert_not_called()


def test_explicit_session_only_sign_in_and_retry(keyring, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from watcad.ai import client, controller, panel

    app = QApplication.instance() or QApplication(["watcad-auth"])
    service, collection = keyring
    # No window is shown, no background callbacks or external requests are needed.
    monkeypatch.setattr(auth, "QThreadPool", SimpleNamespace(
        globalInstance=lambda: SimpleNamespace(start=lambda work: work())))
    monkeypatch.setattr(client, "QNetworkAccessManager", Mock())
    monkeypatch.setattr(client.ResponsesClient, "list_models", Mock())
    manager = auth.AuthManager(store=stores.SecretService())
    ui = panel.ChatPanel(controller=controller.ChatController(auth=manager))
    assert ui.isHidden() and ui.session_sign_in.isHidden()
    manager.sign_in_for_session()
    assert not manager.session_only
    collection.is_locked.return_value = True
    ui.start()
    assert ui.session_sign_in.isHidden() and "locked" in ui.error.text()
    assert ui.sign_in.text() == "Retry"
    collection.is_locked.return_value = False
    ui.sign_in.click()
    assert not manager.storage_error and ui.sign_in.text() == "Continue with ChatGPT"
    service.dbus_init.side_effect = service.SecretServiceNotAvailableException("private details")
    ui.sign_in.click()
    assert not ui.session_sign_in.isHidden() and not manager.session_only
    assert "private details" not in ui.error.text()

    def authorize(host, key, profile, launch, cancel, remember):
        assert host == (tmp_path / "chatgpt-host-id").read_text()
        remember("client")
        return "client", dict(sub="user", tokens=dict(
            access="credential", refresh="refresh", expires=10**10, scopes=[auth.PLAN]))

    monkeypatch.setattr(auth, "_authorize", authorize)
    service.dbus_init.side_effect = None
    ui.session_sign_in.click()
    assert manager.session_only and manager.token == "credential"
    assert ui.session_sign_in.isHidden() and "Session only" in ui.status.text()
    assert not ui.control.confirmed and not ui.control.ready
    collection.create_item.assert_not_called()
    store = manager._accounts.store
    with store.locked():
        in_flight = store.load()
    ui.shutdown()
    with store.locked():
        with pytest.raises(stores.KeychainError):
            store.save(in_flight)
        assert not manager.token and store.load()["profiles"] == {}
    fresh = stores.SecretService()
    with fresh.locked():
        data = fresh.load()
    assert data["active"] is None and data["profiles"] == {}
    assert [p.read_text() for p in tmp_path.iterdir()] == [data["host"]]
    ui.deleteLater()
    app.processEvents()
