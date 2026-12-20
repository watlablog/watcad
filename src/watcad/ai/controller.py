"""Connect an explicitly chosen ChatGPT registration to an in-memory conversation."""

from copy import deepcopy
from time import monotonic

from PySide6.QtCore import QObject, Signal

from .auth import AuthManager
from .client import ResponsesClient
from . import modeling
from .session import ChatSession, Turn


class ChatController(QObject):
    changed = Signal()
    delta = Signal(str)

    def __init__(self, parent=None, *, auth=None, client=None, bridge=None):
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
        self._running = False
        self.bridge = bridge
        self.targets = []
        self._closed = False
        self.auth.changed.connect(self._auth_changed)
        self.auth.error.connect(self._auth_error)
        self.client.models_ready.connect(self._models_loaded)
        self.client.delta.connect(self._append)
        self.client.finished.connect(self._completed)
        self.client.failed.connect(self._failed)
        if bridge:
            bridge.changed.connect(self._targets_changed)
            bridge.finished.connect(self._job_finished)
            bridge.stop_requested.connect(self.stop)

    @property
    def streaming(self):
        return self._started is not None or self._running

    @property
    def target(self):
        return self.session.scope

    @property
    def can_fix(self):
        turns = self.session.current.turns
        return bool(self.target and turns and turns[-1].diagnostic and turns[-1].code)

    @property
    def file_pending(self):
        return self._running and self.session.current.turns[-1].file_action

    def _targets_changed(self):
        if self._closed or self.streaming or not self.target:
            return
        targets = self.bridge.targets()
        if targets != self.targets or self.target not in dict(targets):
            self.targets = targets
            if self.target not in dict(targets):
                self.session.switch(targets[-1][0])
            self.changed.emit()

    def select_target(self, key):
        if self.streaming or not self.bridge:
            return
        if key is not None:
            self.targets = self.bridge.targets()
            if key not in dict(self.targets):
                key = self.targets[-1][0]
        self.session.switch(key)
        self.changed.emit()

    def _model_request(self, chat, fix):
        # Selection aliases (s1, s2, …) may mean something else after a click.
        # Compare exact local identities as well as the visible, rounded summary.
        # The revision and document key must never enter a request or Review.
        context = self.bridge.context(self.target)
        revision = getattr(self.bridge, "revision", None)
        stamp = (self.target, revision() if revision and self.target != "new" else None,
                 deepcopy(context))
        if fix and stamp != chat.repair_target:
            raise ValueError("The Part or selection has changed. Review the target and send a new instruction.")
        return modeling.prepare(chat, context, fix=fix), stamp

    def review(self, *, fix=False):
        if not self.target or self.streaming or (fix and not self.can_fix):
            return ""
        request, _ = self._model_request(self.session.current, fix)
        return request.review()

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
                self._targets_changed()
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

    def send(self, *, fix=False):
        chat = self.session.current
        if not self.ready or (fix and not self.can_fix) or (not fix and not chat.draft.strip()):
            return
        # A refresh can rotate or revoke the grant. Require another explicit
        # Send after an asynchronous refresh. Never replay an old request.
        if not self.auth.ensure_valid() or not self.ready or not self.auth.token:
            return
        options = {}
        if self.target:
            try:
                request, stamp = self._model_request(chat, fix)
                self.bridge.begin(self.target)
            except ValueError as exc:
                self.error = str(exc)
                self.changed.emit()
                return
            chat.repair_target = stamp
            previous = chat.turns[-1] if chat.turns else None
            task = previous.task if previous else 0
            if not fix and not (previous and previous.clarification):
                task += 1
            turn = Turn("Fix with AI" if fix else chat.draft, task=task, prompt=request.prompt)
            messages = request.messages
            options["model_instructions"] = request.instructions
        else:
            turn = Turn(chat.draft)
            messages = chat.context()
            messages.append({"role": "user", "content": chat.draft})
        chat.turns.append(turn)
        if not fix:
            chat.draft = ""
        self._started = monotonic()
        self.error = ""
        self.changed.emit()
        if self._started is None:
            return  # A synchronous Stop or sign-out vetoed this request.
        try:
            self.client.send(self.auth.token, self.model, messages, self.low, **options)
        except (RuntimeError, ValueError):
            self._failed("other", "Could not start the ChatGPT request.", None)

    def _append(self, text):
        if self._started is not None and not self.target:
            self.session.current.turns[-1].answer += text
            self.delta.emit(text)

    def _finish(self, status, response=None):
        elapsed = monotonic() - self._started
        self._started = None
        turn = self.session.current.turns[-1]
        turn.status = status
        turn.usage = self.session.usage.record(response, elapsed)

    def _completed(self, response):
        if self._started is None:
            return
        if self.target:
            self._dispatch(response)
            return
        if self.session.current.turns[-1].answer:
            self._finish("Completed", response)
        else:
            self._finish("Empty", response)
            self.error = "ChatGPT returned no text."
        self.changed.emit()

    def _dispatch(self, response):
        turn = self.session.current.turns[-1]
        try:
            operation = modeling.operation(response)
        except ValueError as exc:
            self._failed("other", str(exc), response)
            return
        args = operation.arguments
        if operation.name == "request_clarification":
            turn.answer = args["question"]
            turn.clarification = True
            self._finish("Completed", response)
            self.bridge.release()
            self.changed.emit()
            return
        # The inference attempt has ended; the local job is cancellable and
        # can finish synchronously (e.g. a cancelled native file dialog).
        self._finish("Checking", response)
        self._running = True
        turn.file_action = operation.name == "request_file_action"
        turn.code = args.get("code", "")
        self.changed.emit()
        if not self._running:
            return
        try:
            if turn.file_action:
                self.bridge.release()
                self.bridge.file_action(args["action"], name=args["name"])
            else:
                self.bridge.run(turn.code, args["requirements"], args["defaults"], prompt=turn.prompt)
        except ValueError as exc:
            self.bridge.release()
            self._job_finished(False, str(exc))

    def _job_finished(self, success, summary):
        if not self._running or self._closed:
            return
        self._running = False
        turn = self.session.current.turns[-1]
        turn.answer = summary
        # Local reports may mention user-defined tree labels. A fresh, sanitized
        # context describes the resulting geometry in the next request.
        turn.summary = "Model updated."
        turn.status = "Completed" if success else "Failed"
        if not success and summary.startswith("Preview canceled"):
            turn.status = "Stopped"
        elif not success and turn.code:
            turn.diagnostic = modeling.diagnostic(summary)
        if success and (self.target == "new" or turn.file_action):
            self.targets = self.bridge.targets()
            key = self.targets[-1][0]
            if self.target == "new" and turn.code and key != "new":
                self.session.created(key)
            else:
                self.session.switch(key)
        self._targets_changed()
        self.changed.emit()

    def _failed(self, category, message, response):
        if not self.loading and self._started is None:
            return
        if self.streaming:
            self._finish("Failed", response)
            if self.target:
                self.bridge.release()
        self.loading = False
        if category in ("limit", "unavailable", "auth", "denied"):
            self.blocked = category
            self.confirmed = False
        self.error = message
        self.changed.emit()

    def stop(self):
        if self.streaming:
            if self._running:
                self._running = False
                self.session.current.turns[-1].status = "Stopped"
            else:
                self._finish("Stopped")
            self.client.cancel()
            if self.target:
                self.bridge.stop()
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
        self.stop()
        self._started = None
        self.loading = self.confirmed = False
        self.client.cancel()
        self.auth.shutdown()
        self._sessions.clear()
        self.session = ChatSession()
