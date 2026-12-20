"""WATCAD's local Sign in with ChatGPT registrations. Never read another app's credentials."""

from contextlib import contextmanager
import json
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QLockFile, QStandardPaths


class KeychainError(Exception):
    """A protected credential record could not be accessed."""


class Keychain:
    """One Keychain item for atomic updates of rotating tokens and registration metadata."""

    @contextmanager
    def locked(self):
        # A lock serializes read/refresh/replace even across concurrent WATCAD launches.
        # The lock contains process identifiers only.
        directory = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation)) / "WATCAD"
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
            raise KeychainError from None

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
            raise KeychainError from None
