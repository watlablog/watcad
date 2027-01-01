"""WATCAD's local Sign in with ChatGPT registrations. Never read another app's credentials."""

from contextlib import closing, contextmanager
from copy import deepcopy
import json
from pathlib import Path
import sys
from threading import Lock
from uuid import UUID, uuid4

from PySide6.QtCore import QIODevice, QLockFile, QSaveFile, QStandardPaths


class KeychainError(Exception):
    """A protected credential record could not be accessed."""

    message = "WATCAD could not access local sign-in data. Check access and try again."


class MacKeychainError(KeychainError):
    message = "WATCAD could not access macOS Keychain. Check access and try again."


class ServiceUnavailable(KeychainError):
    message = ("Linux Secret Service or its default keyring is unavailable. "
               "Retry or sign in with credentials held in memory until WATCAD exits.")


class ServiceLocked(KeychainError):
    message = "Linux Secret Service is locked. Unlock your keyring and retry."


class ServiceError(KeychainError):
    message = "WATCAD could not read or update the Linux keyring. Check access and retry."


class UnsupportedStore(KeychainError):
    message = "ChatGPT sign-in is available on macOS and Linux."


def _directory():
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    if not location or not Path(location).is_absolute():
        raise KeychainError
    return Path(location) / "WATCAD"


class _LockedStore:

    @contextmanager
    def locked(self):
        # A lock serializes read/refresh/replace even across concurrent WATCAD launches.
        # The lock contains process identifiers only.
        directory = _directory()
        try:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            raise KeychainError from None
        lock = QLockFile(str(directory / "chatgpt.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(10_000):
            raise KeychainError
        try:
            yield
        finally:
            lock.unlock()


class Keychain(_LockedStore):
    """One Keychain item for atomic updates of rotating tokens and registration metadata."""

    @staticmethod
    def _item(security):
        return {
            security.kSecClass: security.kSecClassGenericPassword,
            security.kSecAttrService: "WATCAD.SignInWithChatGPT",
            security.kSecAttrAccount: "registrations.v1",
        }

    def load(self):
        try:
            import Security as sec

            query = self._item(sec)
            query[sec.kSecReturnData] = True
            status, data = sec.SecItemCopyMatching(query, None)
            if status == sec.errSecItemNotFound:
                return {"host": uuid4().urn, "profiles": {}, "active": None}
            if status != sec.errSecSuccess:
                raise KeychainError
            record = json.loads(bytes(data))
            if not record["host"] or not isinstance(record["profiles"], dict):
                raise KeychainError
            return record
        except Exception:
            raise MacKeychainError from None

    def save(self, record):
        try:
            import Security as sec

            query = self._item(sec)
            data = {sec.kSecValueData: json.dumps(record).encode()}
            status = sec.SecItemUpdate(query, data)
            if status == sec.errSecItemNotFound:
                status, _ = sec.SecItemAdd(query | data, None)
            if status != sec.errSecSuccess:
                raise KeychainError
        except Exception:
            raise MacKeychainError from None


def _linux_host(expected=None):
    """Keep only the opaque installation UUID outside Secret Service, under chatgpt.lock."""
    path = _directory() / "chatgpt-host-id"
    try:
        missing = not path.exists()
        if missing:
            host = expected if expected is not None else uuid4().urn
        else:
            host = path.read_text(encoding="ascii")
            if expected is not None and expected != host:
                raise KeychainError
        if not isinstance(host, str):
            raise KeychainError
        ident = UUID(host)
        if ident.version != 4 or ident.urn != host:
            raise KeychainError
        if missing:
            output = QSaveFile(str(path))
            if (not output.open(QIODevice.OpenModeFlag.WriteOnly)
                    or output.write(host.encode("ascii")) != len(host) or not output.commit()):
                raise KeychainError
        return host
    except (OSError, ValueError):
        raise KeychainError from None


class SecretService(_LockedStore):
    """Access one item in the existing default keyring without creating or unlocking it."""

    _attributes = {"service": "WATCAD.SignInWithChatGPT", "account": "registrations.v1"}

    @contextmanager
    def _item(self):
        try:
            import secretstorage
        except ImportError:
            raise ServiceUnavailable from None
        try:
            try:
                connection = secretstorage.dbus_init()
            except FileNotFoundError:
                raise ServiceUnavailable from None
            with closing(connection):
                try:
                    collection = secretstorage.get_collection_by_alias(connection, "default")
                except secretstorage.ItemNotFoundException:
                    # Only a missing default collection permits opting in to memory.
                    # An item disappearing mid-operation is a storage error.
                    raise ServiceUnavailable from None
                if collection.is_locked():
                    raise ServiceLocked
                items = list(collection.search_items(self._attributes))
                if len(items) > 1:
                    raise ServiceError
                item = items[0] if items else None
                if item is not None and item.is_locked():
                    raise ServiceLocked
                yield collection, item
        except KeychainError:
            raise
        except secretstorage.LockedException:
            raise ServiceLocked from None
        except secretstorage.SecretServiceNotAvailableException:
            raise ServiceUnavailable from None
        except Exception:
            # Never forward D-Bus, JSON or credential contents to the panel.
            raise ServiceError from None

    def load(self):
        with self._item() as (_, item):
            if item is None:
                return {"host": _linux_host(), "profiles": {}, "active": None}
            record = json.loads(item.get_secret())
            if (not isinstance(record["profiles"], dict) or not record["host"]
                    or not all(isinstance(profile, dict) for profile in record["profiles"].values())
                    or (record["active"] is not None and record["active"] not in record["profiles"])):
                raise ServiceError
            _linux_host(record["host"])
            return record

    def save(self, record):
        _linux_host(record["host"])
        with self._item() as (collection, item):
            data = json.dumps(record).encode()
            if item is None:
                collection.create_item("WATCAD Sign in with ChatGPT", self._attributes, data)
            else:
                item.set_secret(data)


class SessionStore(_LockedStore):
    """Explicit Linux opt-in. Never transfer profiles between memory and a keyring."""

    def __init__(self):
        self._record = None
        self._closed = False
        self._lock = Lock()

    def load(self):
        with self._lock:
            if self._record is None:
                return {"host": _linux_host(), "profiles": {}, "active": None}
            return deepcopy(self._record)

    def save(self, record):
        _linux_host(record["host"])
        with self._lock:
            if self._closed:
                raise KeychainError
            self._record = deepcopy(record)

    def clear(self):
        # A worker finishing a refresh during shutdown must not restore the credentials.
        with self._lock:
            self._closed = True
            self._record = None


class _UnavailableStore:
    def locked(self):
        raise UnsupportedStore


def default_store():
    if sys.platform == "darwin":
        return Keychain()
    if sys.platform == "linux":
        return SecretService()
    return _UnavailableStore()
