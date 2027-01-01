"""Modeless chat UI. All conversation content is rendered as literal text."""

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMenu,
    QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from .controller import ChatController
from .usage import task_total


class _Composer(QPlainTextEdit):
    submitted = Signal()

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Message")
        self.setPlaceholderText("Message…")
        self.setTabChangesFocus(True)
        self.setAcceptDrops(False)
        self.setFixedHeight(78)
        self._composing = False

    def canInsertFromMimeData(self, source):
        return source.hasText() and not source.hasUrls()

    def insertFromMimeData(self, source):
        if self.canInsertFromMimeData(source):
            self.insertPlainText(source.text())

    def inputMethodEvent(self, event):
        self._composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self._composing:
                # Let the input method finish conversion without submitting.
                event.accept()
                return
            if event.modifiers() & Qt.ShiftModifier:
                self.insertPlainText("\n")
            elif not event.isAutoRepeat():
                self.submitted.emit()
            return
        super().keyPressEvent(event)


def _label(text="", name=""):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setObjectName(name)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return label


def _button(text, slot, name=""):
    button = QPushButton(text)
    button.setObjectName(name)
    button.setAutoDefault(False)
    button.clicked.connect(lambda: slot())
    return button


def _combo(title, slot):
    box = QComboBox()
    box.setAccessibleName(title)
    box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    box.activated.connect(slot)
    return box


def _row(layout, *widgets):
    row = QHBoxLayout()
    row.setSpacing(6)
    for widget in widgets:
        row.addWidget(widget, int(isinstance(widget, (QComboBox, QLabel))))
    layout.addLayout(row)


def _count(value):
    return f"{value:,}" if value is not None else "—"


def _metrics(usage):
    return (f"{usage.model or '—'}  ·  {usage.seconds:.1f} s  ·  {_count(usage.total)} tokens\n"
            f"Input {_count(usage.input)}  (cached {_count(usage.cached)})\n"
            f"Output {_count(usage.output)}  (reasoning {_count(usage.reasoning)})")


class _Transcript(QPlainTextEdit):
    """Append deltas in small batches. Do not re-layout the history per token."""

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Conversation")
        self.setReadOnly(True)
        self.setAcceptDrops(False)
        self.setPlaceholderText("Ask a question. Only your text and recent chat history are sent.")
        self.setMinimumHeight(68)
        self.setTabChangesFocus(True)
        self._pending = []
        self._flush_timer = QTimer(self, singleShot=True, interval=35)
        self._flush_timer.timeout.connect(self._flush)

    def append_delta(self, text):
        self._pending.append(text)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def _flush(self):
        bar = self.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 1
        self._write("".join(self._pending))
        self._pending.clear()
        if follow:
            bar.setValue(bar.maximum())

    def _write(self, text, color="#243448", *, bold=False, small=False):
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Bold)
        if small:
            fmt.setFontPointSize(10)
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text, fmt)

    def display(self, chat):
        self._flush_timer.stop()
        self._pending.clear()
        bar = self.verticalScrollBar()
        previous = bar.value()
        follow = previous >= bar.maximum() - 1 or getattr(self, "_chat", None) is not chat
        self._chat = chat
        self.clear()
        task = []
        for i, turn in enumerate(chat.turns):
            self._write(("\n\n" if i else "") + "You\n", "#265f95", bold=True)
            self._write(turn.question)
            self._write("\n\nWATCAD AI\n", "#08776d", bold=True)
            self._write(turn.answer)
            if turn.status not in ("Completed", "Generating"):
                self._write("\n" + turn.status, "#943b16", bold=True)
            if turn.usage:
                self._write("\n" + _metrics(turn.usage), "#52667a", small=True)
            if turn.task:
                if not i or turn.task != chat.turns[i-1].task:
                    task = []
                if turn.usage:
                    task.append(turn.usage)
                if task and (i + 1 == len(chat.turns) or chat.turns[i+1].task != turn.task):
                    total, partial = task_total(task)
                    calls = "request" if len(task) == 1 else "requests"
                    self._write(f"\nTask · {len(task)} {calls} · {_count(total)} tokens"
                                + (" (partial)" if partial else ""), "#14605c", small=True)
        bar.setValue(bar.maximum() if follow else previous)


class ChatPanel(QWidget):
    hide_requested = Signal()

    def __init__(self, parent=None, *, controller=None):
        super().__init__(parent)
        self.control = controller or ChatController(self, bridge=getattr(parent, "model_bridge", None))
        self.setObjectName("ChatPanel")
        self.setMinimumWidth(310)
        self.setStyleSheet("""
            #ChatPanel { background: #eef2f5; }
            #ChatPanel QLabel, #ChatPanel QCheckBox { color: #243448; }
            #ChatPanel QLabel#status { color: #135f59; font-weight: bold; }
            #ChatPanel QLabel#muted { color: #4f6579; font-size: 11px; }
            #ChatPanel QLabel#error { color: #9c321d; }
            #ChatPanel QFrame#usageCheck { background: #fff5df; border: 1px solid #dbb577; }
            #ChatPanel QPlainTextEdit { background: white; color: #243448;
                border: 1px solid #bdcad3; border-radius: 5px; padding: 6px; }
            #ChatPanel QPlainTextEdit:focus { border: 1px solid #087a73; }
            #ChatPanel QPushButton, #ChatPanel QToolButton { padding: 5px 8px; color: #243448;
                background: #fff; border-radius: 4px; border: 1px solid #b3c0ce; }
            #ChatPanel QPushButton:hover, #ChatPanel QToolButton:hover { background: #deebf4; }
            #ChatPanel QToolButton#accounts { font-size: 18px; padding: 1px 6px; }
            #ChatPanel QToolButton#accounts::menu-indicator { image: none; width: 0; height: 0; }
            #ChatPanel QPushButton#primary { color: white; background: #116e68; border-color: #116e68; }
            #ChatPanel QPushButton#primary:hover { background: #075b56; }
            #ChatPanel QPushButton#link { color: #12598b; background: transparent; border: none; }
            #ChatPanel QPushButton:disabled, #ChatPanel QPushButton#primary:disabled,
            #ChatPanel QToolButton:disabled { color: #697886; background: #e1e6ea; border-color: #ccd5de; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(7)
        c = self.control
        self.status = _label(name="status")
        self.cancel_login = _button("Cancel", c.auth.cancel_sign_in)
        self.account = QToolButton()
        self.account.setObjectName("accounts")
        self.account.setText("⋯")
        self.account.setAccessibleName("Manage ChatGPT accounts")
        self.account.setToolTip("Manage ChatGPT accounts")
        self.account.setPopupMode(QToolButton.InstantPopup)
        self.account.setMenu(QMenu(self.account))
        self.account.menu().aboutToShow.connect(self._account_menu)
        _row(layout, self.status, self.cancel_login, self.account)
        self.error = _label(name="error")
        layout.addWidget(self.error)
        self.sign_in = _button("Continue with ChatGPT", self._connect, "primary")
        layout.addWidget(self.sign_in)
        self.session_sign_in = _button("Sign in for this session only", c.auth.sign_in_for_session)
        layout.addWidget(self.session_sign_in)
        self.about = _label("Use your personal ChatGPT plan. Chat is for text-only consultation.", "muted")
        layout.addWidget(self.about)
        self.model = _combo("Model", c.select_model)
        self.low = QCheckBox("Low reasoning")
        self.low.toggled.connect(self._set_low)
        self.retry = _button("Reload models", c.reload)
        _row(layout, self.model, self.low, self.retry)

        self.check = QFrame()
        self.check.setObjectName("usageCheck")
        checks = QVBoxLayout(self.check)
        checks.setContentsMargins(9, 8, 9, 8)
        checks.addWidget(_label("Check both settings in ChatGPT for this account. "
                                "WATCAD cannot verify them automatically."))
        self.credits = QCheckBox("App credit usage is off")
        self.limit = QCheckBox("WATCAD weekly limit is below 100%")
        self.confirm = _button("Confirm", self._confirm)
        for item in (self.credits, self.limit):
            checks.addWidget(item)
            item.toggled.connect(self._checks_changed)
        checks.addWidget(self.confirm)
        layout.addWidget(self.check)

        self.mode = _combo("Mode", self._mode_changed)
        self.mode.addItems(["Chat", "Model"])
        self.target = _combo("Target Part", self._target_changed)
        self.review = _button("Review", self._review)
        self.review.setToolTip("Review model context")
        _row(layout, self.mode, self.target, self.review)
        self.model_notice = _label(name="muted")
        layout.addWidget(self.model_notice)
        self.history = _combo("Chat history", c.select_chat)
        self.new = _button("New Chat", c.new_chat)
        _row(layout, self.history, self.new)
        self.transcript = _Transcript()
        layout.addWidget(self.transcript, 1)
        self.copy = QToolButton()
        self.copy.setText("Copy answer")
        self.copy.setPopupMode(QToolButton.MenuButtonPopup)
        self.copy.setMenu(QMenu(self.copy))
        self.copy.menu().aboutToShow.connect(self._copy_menu)
        self.copy.clicked.connect(self._copy_latest)
        self.clear = _button("Clear History", self._clear)
        self.code = _button("Code", self._code)
        self.fix = _button("Fix with AI", lambda: c.send(fix=True))
        _row(layout, self.copy, self.code, self.clear)
        self.fix.setToolTip("Send the failed script and a short diagnostic to ChatGPT")
        layout.addWidget(self.fix)
        self.with_result = _button("Send with local result…", self._send_result)
        self.with_result.setToolTip("Review your follow-up and the local result before sending them together")
        layout.addWidget(self.with_result)
        self.omitted = _label(name="muted")
        layout.addWidget(self.omitted)
        self.editor = _Composer()
        self.editor.textChanged.connect(self._draft_changed)
        self.editor.submitted.connect(c.send)
        layout.addWidget(self.editor)
        self.send = _button("Send", c.send, "primary")
        self.stop = _button("Stop", c.stop)
        _row(layout, _label("Enter to send · Shift+Enter for a new line", "muted"), self.send, self.stop)
        self.usage = _label(name="muted")
        self.manage = _button("Manage usage", self._manage, "link")
        _row(layout, self.usage, self.manage)
        self.end = _button("End Chat", self._end)
        layout.addWidget(self.end)
        self._active_check = None
        self._displayed = None
        self._notice = None
        c.changed.connect(self._refresh)
        c.delta.connect(self.transcript.append_delta)
        self._refresh()

    def start(self):
        self.control.auth.restore()

    def shutdown(self):
        self.control.shutdown()

    def _account_menu(self):
        # Keep account labels out of the panel, including after sign-out.
        c = self.control
        menu = self.account.menu()
        menu.clear()
        for key, name in c.auth.accounts:
            action = menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(key == c.auth.active)
            action.setEnabled(not c.streaming and key != c.auth.active)
            action.triggered.connect(lambda checked=False, key=key: c.sign_in(key))
        menu.addSeparator()
        add = menu.addAction("Add ChatGPT account…", lambda: c.sign_in())
        add.setEnabled(not c.streaming)
        if c.auth.active:
            menu.addAction("Sign out", c.sign_out)

    def _connect(self):
        c = self.control
        if c.auth.storage_error:
            c.auth.restore()
            return
        key = c.auth.active
        if not key and c.auth.accounts:
            if len(c.auth.accounts) > 1:
                self.account.showMenu()
                return
            key = c.auth.accounts[0][0]
        c.sign_in(key)

    def _set_low(self, checked):
        self.control.low = checked

    def _mode_changed(self, index):
        c = self.control
        c.select_target(c.targets[-1][0] if index and c.targets else None)

    def _target_changed(self, index):
        self.control.select_target(self.target.itemData(index))

    def _show_text(self, title, text):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        layout = QVBoxLayout(dialog)
        content = QPlainTextEdit()
        content.setReadOnly(True)
        content.setPlainText(text)
        layout.addWidget(content)
        _row(layout, _button("Copy", lambda: QApplication.clipboard().setText(content.toPlainText())),
             _button("Close", dialog.close))
        dialog.resize(580, 400)
        dialog.open()

    def _review(self):
        try:
            text = self.control.review()
        except ValueError as exc:
            text = str(exc)
        else:
            if self.control.can_fix:
                try:
                    repair = self.control.review(fix=True)
                except ValueError as exc:
                    repair = str(exc)
                text += "\n\nFix with AI\n" + repair
        self._show_text("Review model context", text)

    def _code(self):
        for turn in reversed(self.control.session.current.turns):
            if turn.code:
                self._show_text("Generated WATCAD Python", turn.code)
                break

    def _send_result(self):
        c = self.control
        try:
            text = c.review(with_result=True)
        except ValueError as exc:
            self._show_text("Cannot include result", str(exc))
            return
        if not text:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Review follow-up")
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        layout = QVBoxLayout(dialog)
        layout.addWidget(_label("Sending this message and the local result uses your ChatGPT plan."))
        content = QPlainTextEdit()
        content.setReadOnly(True)
        content.setPlainText(text)
        layout.addWidget(content)
        _row(layout, _button("Send", dialog.accept, "primary"), _button("Cancel", dialog.reject))
        dialog.accepted.connect(lambda: c.send(result_review=text))
        dialog.resize(580, 400)
        dialog.open()

    def _checks_changed(self):
        self.confirm.setEnabled(self.credits.isChecked() and self.limit.isChecked())

    def _confirm(self):
        self.control.confirm_usage(self.credits.isChecked(), self.limit.isChecked())

    def _draft_changed(self):
        c = self.control
        c.session.current.draft = self.editor.toPlainText()
        self.send.setEnabled(c.ready and bool(c.session.current.draft.strip()))
        self.with_result.setEnabled(self.send.isEnabled())
        self.clear.setEnabled(not c.file_pending and bool(c.session.current.turns or c.session.current.draft))

    def _clear(self):
        chat = self.control.session.current
        answer = QMessageBox.question(self, "Clear History", "Clear this chat and its draft?",
                                      QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if answer == QMessageBox.Yes and self.control.session.current is chat:
            self.control.clear()

    def _end(self):
        self.control.stop()
        self.control.new_chat()
        self.hide_requested.emit()

    def _copy_menu(self):
        menu = self.copy.menu()
        menu.clear()
        for i, turn in reversed(list(enumerate(self.control.session.current.turns, 1))):
            if turn.answer:
                menu.addAction(f"Answer {i}", lambda index=i-1: self._copy_answer(index))

    def _copy_answer(self, index):
        turns = self.control.session.current.turns
        if 0 <= index < len(turns):
            QApplication.clipboard().setText(turns[index].answer)

    def _copy_latest(self):
        for turn in reversed(self.control.session.current.turns):
            if turn.answer:
                QApplication.clipboard().setText(turn.answer)
                break

    def _manage(self):
        if not QDesktopServices.openUrl(QUrl("https://chatgpt.com/settings/usage")):
            self.error.setText("Open ChatGPT Settings → Usage in your browser.")
            self.error.show()

    def _show_welcome(self):
        if self._notice:
            return
        settings = QSettings("WATCAD", "WATCAD")
        if settings.value("AI/planWelcomeShown", False, type=bool):
            return
        self._notice = QMessageBox(QMessageBox.Information, "ChatGPT plan",
                                   "You’re using your ChatGPT plan. Eligible messages use your plan "
                                   "allowance or permitted credits. Review Manage usage before sending.",
                                   QMessageBox.NoButton, self)
        self._notice.addButton("Got it", QMessageBox.AcceptRole)
        self._notice.open()
        settings.setValue("AI/planWelcomeShown", True)

    def _refresh(self):
        c, auth = self.control, self.control.auth
        session, chat = c.session, c.session.current
        logged_in = bool(auth.active)
        if auth.busy:
            status = "Continue in your browser…" if auth.signing_in else "Checking sign-in…"
        elif not logged_in:
            status = "Signed out"
        elif c.blocked == "auth":
            status = "Sign-in required"
        elif not auth.granted:
            status = "Signed in · Plan access required"
        elif c.loading:
            status = "Signed in · Loading models…"
        elif c.blocked:
            status = "Signed in · Sending paused"
        else:
            status = "Signed in" + (" · Review proposal" if c.reviewing else
                                    " · Generating…" if c.streaming else "")
        self.status.setText(status + (" · Session only" if auth.session_only else ""))
        self.error.setText(c.error)
        self.error.setVisible(bool(c.error))
        self.cancel_login.setVisible(auth.signing_in)
        self.account.setVisible(not auth.busy and (logged_in or bool(auth.accounts)))
        self.account.setEnabled(not c.file_pending)
        self.sign_in.setVisible(not auth.busy and (not auth.granted or c.blocked in ("denied", "auth")))
        self.session_sign_in.setVisible(auth.can_use_session)
        self.sign_in.setText("Retry" if auth.storage_error else "Continue with ChatGPT" if not logged_in else
                             "Enable plan usage" if not auth.granted else "Sign in again")
        self.about.setVisible(not auth.granted)
        self.model.clear()
        for model in c.models:
            self.model.addItem(model.name)
        self.model.setCurrentIndex(c.models.index(c.model) if c.model else -1)
        self.model.setVisible(bool(c.models))
        self.model.setEnabled(not (c.streaming or c.loading or auth.busy))
        self.low.setVisible(bool(c.model and c.model.low))
        self.low.setChecked(c.low)
        self.low.setEnabled(not c.streaming)
        self.retry.setVisible(c.eligible and not c.loading and c.blocked not in ("auth", "denied")
                              and (not c.models or bool(c.blocked)))
        emphasis = "primary" if c.blocked == "limit" else "link"
        if self.manage.objectName() != emphasis:
            self.manage.setObjectName(emphasis)
            self.manage.style().unpolish(self.manage)
            self.manage.style().polish(self.manage)
        check_key = auth.active if c.eligible and c.model and not (
            c.loading or c.blocked or c.confirmed) else None
        if self._active_check != check_key:
            self._active_check = check_key
            self.credits.setChecked(False)
            self.limit.setChecked(False)
        self._checks_changed()
        self.check.setVisible(bool(check_key))
        self.mode.setVisible(c.bridge is not None)
        self.mode.setEnabled(bool(c.targets) and not c.streaming and not auth.busy)
        self.mode.setCurrentIndex(int(bool(c.target)))
        self.target.clear()
        for key, name in c.targets:
            self.target.addItem(name, key)
        self.target.setCurrentIndex(self.target.findData(c.target))
        for widget in (self.target, self.review):
            widget.setVisible(bool(c.target))
            widget.setEnabled(not c.streaming and not auth.busy)
        self.review.setEnabled((not c.streaming or c.reviewing) and not auth.busy)
        self.model_notice.setVisible(bool(c.target))
        if c.target:
            count = c.bridge.tab_count
            self.model_notice.setText(
                f"All tabs ({count}) · Sends Part names, summaries and selections. "
                + ("Revisions include the pending plan." if c.reviewing else "Review changes before Apply."))
        self.editor.setPlaceholderText("Ask for changes to this preview…" if c.reviewing else
                                       "Ask about a Part or request an operation…" if c.target else "Message…")
        self.send.setText("Revise" if c.reviewing else "Send")
        self.transcript.setPlaceholderText("Describe a part, measurement or operation." if c.target else
                                           "Ask a question. Only your text and recent chat history are sent.")
        self.code.setVisible(any(turn.code for turn in chat.turns))
        self.fix.setVisible(c.can_fix)
        self.fix.setEnabled(c.ready)
        self.history.clear()
        for i, item in enumerate(session.chats, 1):
            self.history.addItem(f"{i}   {item.title}")
        self.history.setCurrentIndex(session.index)
        self.history.setEnabled(not c.streaming and len(session.chats) > 1)
        self.new.setEnabled(logged_in and not c.streaming)
        if self._displayed is not chat:
            self.copy.menu().clear()
            self._displayed = chat
            self.editor.setPlainText(chat.draft)
        elif self.editor.toPlainText() != chat.draft:
            self.editor.setPlainText(chat.draft)
        self.editor.setEnabled(logged_in)
        self.transcript.display(chat)
        self.send.setEnabled(c.ready and bool(chat.draft.strip()))
        self.with_result.setVisible(c.has_result)
        self.with_result.setEnabled(self.send.isEnabled())
        self.stop.setEnabled(c.streaming and not c.file_pending)
        self.copy.setEnabled(any(turn.answer for turn in chat.turns))
        self.clear.setEnabled(not c.file_pending and bool(chat.turns or chat.draft))
        self.end.setEnabled(not c.file_pending)
        count = len(chat.context()) // 2
        omitted = len(chat.turns) - int(c.streaming) - count
        self.omitted.setText(f"Next message · {count} recent exchanges included, {omitted} omitted.")
        self.omitted.setVisible(omitted > 0)
        usage = session.usage
        total = _count(usage.total if usage.measured or not usage.missing else None)
        self.usage.setText(f"Session · {total} tokens" +
                           (" (partial)" if usage.missing else ""))
        if c.eligible and self.isVisible():
            self._show_welcome()

    def showEvent(self, event):
        super().showEvent(event)
        if self.control.eligible:
            self._show_welcome()
