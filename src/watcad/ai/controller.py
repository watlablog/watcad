"""Connect an explicitly chosen ChatGPT registration to an in-memory conversation."""

from time import monotonic

from PySide6.QtCore import QObject, Signal

from .auth import AuthManager
from .client import ResponsesClient
from .session import ChatSession, Turn


class ChatController(QObject):
    changed = Signal()
    delta = Signal(str)

    def __init__(self, parent=None, *, auth=None, client=None):
        super().__init__(parent)
        self.auth = auth or AuthManager(self)
        self.client = client or ResponsesClient(self)
        self._sessions = {}
        self._key = None
        self.session = ChatSession()
        self.models = []
        self.model = None
        self.low = False
        self.confirmed = False
        self.error = ""
        self.blocked = ""
        self.loading = False
        self._started = None
        self._closed = False
        self.auth.changed.connect(self._auth_changed)
        self.auth.error.connect(self._auth_error)
        self.client.models_ready.connect(self._models_loaded)
        self.client.delta.connect(self._append)
        self.client.finished.connect(self._completed)
        self.client.failed.connect(self._failed)

    @property
    def streaming(self):
        return self._started is not None

    @property
    def eligible(self):
        return bool(not self._closed and not self.auth.busy and self.auth.active
                    and self.auth.active == self._key and self.auth.granted)

    @property
    def ready(self):
        return (self.eligible and self.confirmed and not self.blocked and not self.loading
                and self.model in self.models and not self.streaming)

    def sign_in(self, key=None):
        if self.auth.busy or self.streaming:
            return
        self._reset_access()
        self.auth.sign_in(key)

    def sign_out(self):
        if self.auth.busy:
            return
        self._reset_access()
        self._sessions.pop(self._key, None)
        self.session = ChatSession()
        self.auth.sign_out()

    def _reset_access(self):
        if self.streaming:
            self.stop()
        self.loading = False
        self.client.cancel()
        self.confirmed = False
        self.blocked = ""
        self.models = []
        self.model = None
        self.error = ""

    def _auth_changed(self):
        if self._closed:
            return
        if not self.auth.busy:
            key = self.auth.active
            if self._key != key:
                self._reset_access()
                self._key = key
                self.session = self._sessions.setdefault(key, ChatSession()) if key else ChatSession()
            if not self.auth.granted:
                self._reset_access()
            elif self.eligible and self.auth.token and not (
                    self.models or self.loading or self.blocked or self.streaming):
                self.reload()
                return
        self.changed.emit()

    def _auth_error(self, message):
        self.error = message
        self.confirmed = False
        self.changed.emit()

    def reload(self):
        if not self.eligible or self.streaming or self.loading:
            return
        if not self.auth.ensure_valid() or not self.auth.token:
            return
        self.loading = True
        self.error = ""
        self.changed.emit()
        self.client.list_models(self.auth.token)

    def _models_loaded(self, models):
        if not self.loading:
            return
        self.loading = False
        self.models = models
        self.model = models[0] if models else None
        self.low = bool(self.model and self.model.low)
        self.blocked = ""
        self.error = "" if models else "No models available for this ChatGPT account."
        self.changed.emit()

    def confirm_usage(self, credits_off, below_limit):
        # This is an attestation, not a server-side check. Never persist it.
        self.confirmed = bool(credits_off and below_limit and self.eligible
                              and self.model and not self.loading and not self.blocked)
        self.changed.emit()

    def select_model(self, index):
        if not self.streaming and 0 <= index < len(self.models):
            self.model = self.models[index]
            self.low = self.model.low
            self.changed.emit()

    def send(self):
        chat = self.session.current
        if not self.ready or not chat.draft.strip():
            return
        # A refresh can rotate or revoke the grant. Require another explicit
        # Send after an asynchronous refresh. Never replay an old request.
        if not self.auth.ensure_valid() or not self.ready or not self.auth.token:
            return
        messages = chat.context()
        messages.append({"role": "user", "content": chat.draft})
        chat.turns.append(Turn(chat.draft))
        chat.draft = ""
        self._started = monotonic()
        self.error = ""
        self.changed.emit()
        self.client.send(self.auth.token, self.model, messages, self.low)

    def _append(self, text):
        if self.streaming:
            self.session.current.turns[-1].answer += text
            self.delta.emit(text)

    def _finish(self, status, response=None):
        elapsed = monotonic() - self._started
        self._started = None
        turn = self.session.current.turns[-1]
        turn.status = status
        turn.usage = self.session.usage.record(response, elapsed)

    def _completed(self, response):
        if not self.streaming:
            return
        if self.session.current.turns[-1].answer:
            self._finish("Completed", response)
        else:
            self._finish("Empty", response)
            self.error = "ChatGPT returned no text."
        self.changed.emit()

    def _failed(self, category, message, response):
        if not (self.loading or self.streaming):
            return
        if self.streaming:
            self._finish("Failed", response)
        self.loading = False
        if category in ("limit", "unavailable", "auth", "denied"):
            self.blocked = category
            self.confirmed = False
        self.error = message
        self.changed.emit()

    def stop(self):
        if self.streaming:
            self._finish("Stopped")
            self.client.cancel()
            self.changed.emit()

    def clear(self):
        self.stop()
        self.session.clear()
        self.changed.emit()

    def new_chat(self):
        if not self.streaming:
            self.session.new_chat()
            self.changed.emit()

    def select_chat(self, index):
        if not self.streaming and 0 <= index < len(self.session.chats):
            self.session.index = index
            self.changed.emit()

    def shutdown(self):
        self._closed = True
        self._started = None
        self.loading = self.confirmed = False
        self.client.cancel()
        self.auth.shutdown()
        self._sessions.clear()
        self.session = ChatSession()
