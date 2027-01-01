"""Offline conversation, permissions and dock integration with simulated events."""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, QEvent, QMimeData, QUrl, Qt, Signal
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QMainWindow, QMessageBox, QWidget

from watcad.ai.client import Model
from watcad.ai.controller import ChatController
from watcad.ai.dock import AIChatDock
from watcad.ai.panel import ChatPanel


class Accounts(QObject):
    changed = Signal()
    error = Signal(str)
    active = token = None
    busy = signing_in = granted = False
    session_only = can_use_session = False
    storage_error = None
    accounts = []
    restores = 0

    def restore(self):
        self.restores += 1
        self.changed.emit()

    def sign_in(self, key=None):
        self.active = key or "me"
        self.accounts = [("me", "Personal"), ("other", "Another registration")]
        self.granted = self.active != "identity"
        self.token = "oauth" if self.granted else None
        self.changed.emit()

    def sign_out(self):
        self.active = self.token = None
        self.granted = False
        self.changed.emit()

    def sign_in_for_session(self):
        pytest.fail("Unexpected session-only login")

    def ensure_valid(self):
        return self.granted

    def cancel_sign_in(self):
        pass

    def shutdown(self):
        pass


class Client(QObject):
    models_ready = Signal(object)
    delta = Signal(str)
    finished = Signal(object)
    failed = Signal(str, str, object)

    def __init__(self):
        super().__init__()
        self.catalogs = self.cancels = 0
        self.calls = []

    def list_models(self, token):
        self.catalogs += 1
        self.models_ready.emit([Model("example", "Example", True), Model("second", "Second")])

    def send(self, token, model, messages, low):
        self.calls.append((model.slug, messages, low))

    def cancel(self):
        self.cancels += 1

    def complete(self):
        self.finished.emit({"model": "served", "usage": {"total_tokens": 25}})


@pytest.fixture
def dock(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-offline"])
    from watcad.ai import controller
    monkeypatch.setattr(controller, "AuthManager", lambda parent: Accounts(parent))
    monkeypatch.setattr(controller, "ResponsesClient", lambda parent: Client())
    monkeypatch.setattr(ChatPanel, "_show_welcome", lambda self: None)
    window = QMainWindow()
    window.setAttribute(Qt.WA_DeleteOnClose)
    window.setCentralWidget(QWidget())
    window.resize(1024, 760)
    dock = AIChatDock(window)
    window.show()
    dock.toggleViewAction().trigger()
    app.processEvents()
    yield dock
    dock.shutdown()
    window.close()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def enable(p):
    p.sign_in.click()
    p.credits.setChecked(True)
    p.limit.setChecked(True)
    p.confirm.click()
    assert p.control.ready


def test_sign_in_is_never_enough_to_send(dock):
    p = dock.panel
    c = p.control
    assert c.auth.restores == 1 and not c.ready
    c.sign_in("identity")
    p.editor.setPlainText("hello")
    c.send()
    assert not c.ready and not c.client.catalogs and not c.client.calls
    c.sign_in("me")
    assert c.client.catalogs == 1 and p.check.isVisible()
    p.editor.setPlainText("こんにちは")
    p.credits.click()
    QTest.keyClick(p.editor, Qt.Key_Return)
    c.send()
    assert not p.confirm.isEnabled() and not c.client.calls
    p.limit.click()
    assert not p.send.isEnabled()
    p.confirm.click()
    assert not c.client.calls and p.send.isEnabled()
    QTest.keyClick(p.editor, Qt.Key_Return)
    assert c.client.calls == [("example", [{"role": "user", "content": "こんにちは"}], True)]
    assert c.streaming
    c.send()
    assert len(c.client.calls) == 1


def test_ime_multiturn_model_copy_clear_and_inert_text(dock, monkeypatch):
    p = dock.panel
    c = p.control
    enable(p)
    p.editor.setPlainText("質問")
    QApplication.sendEvent(p.editor, QInputMethodEvent("あ", []))
    QTest.keyClick(p.editor, Qt.Key_Return)
    assert not c.client.calls
    QApplication.sendEvent(p.editor, QInputMethodEvent("", []))
    QTest.keyClick(p.editor, Qt.Key_Return, Qt.ShiftModifier)
    assert "\n" in p.editor.toPlainText()
    p.editor.setPlainText("質問1")
    p.send.click()
    c.client.delta.emit('<img src="file:///private">')
    c.client.delta.emit("回答")
    QTest.qWait(70)
    assert '<img src="file:///private">回答' in p.transcript.toPlainText()
    c.client.complete()
    c.client.complete()
    assert c.session.usage.total == 25
    assert "served" in p.transcript.toPlainText()
    copied = []
    class Clipboard:
        def setText(self, text):
            copied.append(text)
    monkeypatch.setattr(QApplication, "clipboard", Clipboard)
    p.copy.click()
    p._copy_menu()
    p.copy.menu().actions()[0].trigger()
    assert copied == ['<img src="file:///private">回答'] * 2
    p.model.activated.emit(1)
    p.editor.setPlainText("質問2")
    p.send.click()
    slug, messages, low = c.client.calls[-1]
    assert slug == "second" and not low
    assert [m["content"] for m in messages] == ["質問1", copied[0], "質問2"]
    p.stop.click()
    assert c.session.usage.missing == 1
    assert p.omitted.isVisible()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    p.clear.click()
    assert not c.session.current.turns and c.session.usage.total == 25


def test_stream_across_pop_out_hide_and_end(dock):
    p = dock.panel
    c = p.control
    enable(p)
    p.editor.setPlainText("質問")
    p.send.click()
    c.client.delta.emit("前半")
    p.editor.setPlainText("下書き")
    dock.pop.click()
    assert dock.isFloating() and c.streaming
    dock.dismiss.click()
    assert not dock.isVisible() and c.streaming
    c.client.delta.emit("後半")
    dock.toggleViewAction().trigger()
    assert not dock.isFloating() and p.editor.toPlainText() == "下書き"
    assert c.auth.restores == 1 and c.streaming
    p.end.click()
    assert not dock.isVisible() and not c.streaming
    c.client.delta.emit("too late")
    c.client.complete()
    dock.toggleViewAction().trigger()
    assert not p.editor.toPlainText() and not p.transcript.toPlainText()
    assert c.session.usage.missing == 1 and c.session.usage.total == 0
    p.history.activated.emit(0)
    assert p.editor.toPlainText() == "下書き"
    assert "前半後半" in p.transcript.toPlainText()
    assert not c.session.current.context()
    assert c.ready and len(c.client.calls) == 1


@pytest.mark.parametrize("reason", ["limit", "unavailable", "denied", "auth"])
def test_stream_errors_pause_and_never_retry(dock, reason):
    p = dock.panel
    c = p.control
    enable(p)
    p.editor.setPlainText("prompt")
    p.send.click()
    c.client.delta.emit("partial")
    c.client.failed.emit(reason, "Check plan", {"usage": {"total_tokens": 17}})
    assert not c.ready and not c.confirmed and c.session.usage.total == 17
    p.editor.setPlainText("follow up")
    c.send()
    assert len(c.client.calls) == 1 and not c.session.current.context()
    if reason in ("limit", "unavailable"):
        p.retry.click()
        assert p.check.isVisible() and not p.confirm.isEnabled()
        assert len(c.client.calls) == 1


def account_actions(p):
    menu = p.account.menu()
    menu.popup(p.account.mapToGlobal(p.account.rect().bottomLeft()))
    QApplication.processEvents()
    try:
        return {a.text(): a for a in menu.actions() if not a.isSeparator()}
    finally:
        menu.hide()


def test_account_labels_only_visible_on_request(dock):
    p = dock.panel
    assert p.status.text() == "Signed out" and not p.account.isVisible()
    enable(p)
    auth = p.control.auth
    auth.accounts = [("me", "private@example.invalid"), ("other", "Another registration")]
    auth.changed.emit()

    def check_panel(status):
        assert p.status.text() == status and p.account.isVisible()
        assert not p.account.menu().isVisible()
        labels = [label.text() for label in p.findChildren(QLabel)]
        labels += [combo.currentText() for combo in p.findChildren(QComboBox)]
        labels += [p.account.text(), p.account.toolTip(), p.account.accessibleName()]
        assert not any(name in text for _, name in auth.accounts for text in labels)

    check_panel("Signed in")
    assert not p.account.menu().actions()
    actions = account_actions(p)
    assert actions["private@example.invalid"].isChecked()
    assert not actions["private@example.invalid"].isEnabled()
    assert actions["Add ChatGPT account…"].isEnabled()
    dock.pop.click()
    check_panel("Signed in")
    account_actions(p)["Sign out"].trigger()
    check_panel("Signed out")
    assert "Sign out" not in account_actions(p)
    account_actions(p)["Another registration"].trigger()
    assert auth.active == "other" and not p.control.confirmed


def test_accounts_isolate_history_and_drafts(dock):
    p = dock.panel
    c = p.control
    enable(p)
    p.editor.setPlainText("personal draft")
    account_actions(p)["Another registration"].trigger()
    assert not c.confirmed and not p.editor.toPlainText()
    assert not p.credits.isChecked() and not p.limit.isChecked()
    account_actions(p)["Personal"].trigger()
    assert p.editor.toPlainText() == "personal draft" and not c.ready
    account_actions(p)["Sign out"].trigger()
    assert not p.editor.toPlainText() and not c.confirmed
    c.sign_in("me")
    assert not p.editor.toPlainText()
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile("/private/model.watPart")])
    p.editor.insertFromMimeData(data)
    assert not p.editor.toPlainText()


def test_clear_draft_and_account_change_during_confirmation(dock, monkeypatch):
    p = dock.panel
    enable(p)
    p.editor.setPlainText("draft")
    assert p.clear.isEnabled()

    def switch(*args):
        p.control.sign_in("other")
        p.editor.setPlainText("other draft")
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", switch)
    p.clear.click()
    assert p.control.session.current.draft == "other draft"


def test_refresh_preserves_input_without_replaying_it(dock, monkeypatch):
    p = dock.panel
    c = p.control
    enable(p)
    p.editor.setPlainText("unsent")
    with monkeypatch.context() as m:
        m.setattr(c.auth, "ensure_valid", lambda: False)
        p.send.click()
    c.auth.changed.emit()
    assert p.editor.toPlainText() == "unsent" and not c.client.calls
    c.auth.granted = False
    c.auth.changed.emit()
    c.send()
    assert not c.confirmed and not c.client.calls


def test_workbench_streaming_with_restored_account(monkeypatch, tmp_path):
    """Exercise the real controller, token store boundary, Qt transport and CAD window."""
    import os
    from pathlib import Path
    from time import monotonic
    pytest.importorskip("pyvistaqt")
    from watcad.ai import auth, client
    from test_ai_auth import saved
    from test_ai_client import Network, _event
    from test_file_gui import ready, save
    from gui_helpers import sample_window

    store = saved()
    monkeypatch.setattr(auth, "default_store", lambda: store)
    monkeypatch.setattr(auth, "_request", lambda *a, **kw: pytest.fail("External HTTP"))
    monkeypatch.setattr(client, "QNetworkAccessManager", Network)
    monkeypatch.setattr(ChatPanel, "_show_welcome", lambda self: None)
    app = QApplication.instance() or QApplication(["watcad-ai-workbench"])
    w = sample_window()
    try:
        w.show()
        ready(w)
        dock = w.ai_dock
        assert dock.panel is None
        dock.toggleViewAction().trigger()
        p = dock.panel
        requests = p.control.client._network.requests
        deadline = monotonic() + 5
        while not requests and monotonic() < deadline:
            QTest.qWait(15)
        assert len(requests) == 1 and requests[0][1] is None
        requests[0][2].end(b'{"models":[{"slug":"mock","display_name":"Test model","visibility":"list"}]}')
        assert p.check.isVisible() and not p.control.confirmed
        p.credits.setChecked(True)
        p.limit.setChecked(True)
        p.confirm.click()
        assert p.mode.currentText() == "Model" and "All tabs (1)" in p.model_notice.text()
        p.mode.activated.emit(0)
        question = "直径6 mmの貫通穴を作るには？"
        p.editor.setPlainText(question)
        assert len(requests) == 1
        QTest.keyClick(p.editor, Qt.Key_Return)
        _, body, reply = requests[1]
        assert body == {"model": "mock", "input": [{"role": "user", "content": question}],
                        "store": False, "stream": True}
        reply.receive(_event("response.output_text.delta", delta="スケッチに直径 6 mm の円を描き、"))
        dock.pop.click()
        w.viewport.set_view("top")
        assert w.can_switch() and w.viewport.camera.direction == pytest.approx((0., 0., -1.))
        key = w.active_key
        w.new_action.trigger()
        ready(w)
        assert w.active_key != key and w.activate_document(key)
        ready(w)
        assert p.control.streaming and not w.history.dirty
        reply.receive(_event("response.output_text.delta", delta="Pocket で板を貫通させます。"))
        reply.end(_event("response.completed", response={"model": "mock", "usage": {
            "input_tokens": 30, "output_tokens": 85, "total_tokens": 115,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 12}}}))
        assert "Pocket" in p.transcript.toPlainText() and p.control.session.usage.total == 115
        dock.pop.click()
        w.viewport.set_view("iso")
        w.viewport.fit()
        QTest.qWait(90)
        if folder := os.environ.get("WATCAD_GUI_ARTIFACTS"):
            Path(folder).mkdir(exist_ok=True, parents=True)
            assert w.grab().save(str(Path(folder) / "ai-workbench.png"))
        path = tmp_path / "no-chat.watPart"
        save(w, monkeypatch, path)
        assert question.encode() not in path.read_bytes()
        assert len(requests) == 2
    finally:
        w.close()
        app.processEvents()


def test_empty_catalog_or_stale_check_cannot_enable_send(dock, monkeypatch):
    p = dock.panel
    c = p.control
    with monkeypatch.context() as m:
        m.setattr(c.client, "list_models", lambda key: c.client.models_ready.emit([]))
        p.sign_in.click()
    p.editor.setPlainText("draft")
    c.confirm_usage(True, True)
    c.send()
    assert not c.ready and not c.confirmed and not c.client.calls
    p.retry.click()
    assert p.check.isVisible() and not c.confirmed
    p.credits.click()
    p.limit.click()
    c.sign_in("other")
    assert not p.limit.isChecked() and not p.credits.isChecked()
    assert not p.confirm.isEnabled()


def test_sign_out_while_streaming_drops_all_local_answers_for_registration(dock):
    p = dock.panel
    c = p.control
    enable(p)
    p.editor.setPlainText("question")
    p.send.click()
    c.client.delta.emit("sensitive")
    c.client.complete()
    p._copy_menu()
    assert p.copy.menu().actions()
    p.editor.setPlainText("second")
    p.send.click()
    c.client.delta.emit("unfinished")
    actions = account_actions(p)
    assert not actions["Another registration"].isEnabled()
    assert not actions["Add ChatGPT account…"].isEnabled()
    actions["Sign out"].trigger()
    c.client.complete()
    assert not c.streaming and not c.confirmed
    assert not p.copy.menu().actions()
    assert not p.editor.toPlainText() and not p.transcript.toPlainText()
    c.sign_in("me")
    assert not c.session.current.turns and not c.ready
    assert not p.copy.isEnabled()


def test_first_plan_notice_only_once_and_never_confirms_usage(monkeypatch):
    from watcad.ai import panel
    app = QApplication.instance() or QApplication(["watcad-notice"])
    prefs = {}

    class Settings:
        def value(self, name, default, **options):
            return prefs.get(name, default)

        def setValue(self, name, value):
            prefs[name] = value

    monkeypatch.setattr(panel, "QSettings", lambda *args: Settings())
    for first in (True, False):
        c = ChatController(auth=Accounts(), client=Client())
        p = ChatPanel(controller=c)
        p.show()
        try:
            p.start()
            c.sign_in("identity")
            assert not p._notice
            c.sign_in("me")
            app.processEvents()
            if first:
                assert p._notice and p._notice.isVisible()
                p._notice.accept()
            else:
                assert p._notice is None
            assert p.check.isVisible() and not c.confirmed and not c.ready
        finally:
            p.shutdown()
            p.close()
            app.processEvents()
    assert prefs == {"AI/planWelcomeShown": True}
