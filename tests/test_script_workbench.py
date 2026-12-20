"""Real Qt workbench and modeling worker. Only the remote service is simulated."""
import json
from time import monotonic

import pytest

pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QTabWidget, QFileDialog

from test_ai_auth import saved
from test_ai_client import Network
from test_ai_model import call, complete, model_request
from test_file_gui import ready
from watcad.ai import auth, client
from watcad.ai.panel import ChatPanel
from watcad.codeconsole import CodeEditor, element_properties
from watcad.codehistory import sources
from watcad.storage import read_part
from watcad.ui import ViewerWindow


CODE = "plate(100, 60, 10)\ncorner_holes(d=6, offset=10)"
PROMPT = "100×60×10 mmのプレートを作成して、四隅から10 mmの位置にφ6の貫通穴を4つ開けてください。"


def until(condition, message=""):
    end = monotonic() + 60
    while not condition():
        assert monotonic() < end, message() if callable(message) else message
        QTest.qWait(20)
    QApplication.processEvents()


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-code-test"])
    store = saved()
    monkeypatch.setattr(auth, "Keychain", lambda: store)
    monkeypatch.setattr(auth, "_request", lambda *a, **kw: pytest.fail("External HTTP"))
    monkeypatch.setattr(client, "QNetworkAccessManager", Network)
    monkeypatch.setattr(ChatPanel, "_show_welcome", lambda self: None)
    w = ViewerWindow()
    w.show()
    app.processEvents()
    try:
        yield w
    finally:
        if w.model_bridge.task:
            w.model_bridge.request_stop()
        ready(w)
        w.confirm_discard = lambda: True
        w.files.confirm_modified = lambda keys: []
        w.close()
        app.processEvents()


def _model(w):
    w.ai_dock.show()
    p = w.ai_dock.panel
    p.requests = p.control.client._network.requests
    until(lambda: len(p.requests))
    p.requests[0][2].end(b'{"models":[{"slug":"mock","display_name":"Test","visibility":"list"}]}')
    p.credits.setChecked(True)
    p.limit.setChecked(True)
    p.confirm.click()
    return p


def _make(w):
    p = _model(w)
    body, reply = model_request(p, PROMPT)
    assert body["tools"][0]["name"] == "watcad"
    assert w.busy and not w.new_action.isEnabled() and not w.console_action.isEnabled()
    complete(reply, call(code=CODE, requirements=["4 holes", "ø6", "100×60×10 mm", "through all"], defaults=[]))
    until(lambda: not w.busy or w.model_bridge.preview, lambda: p.transcript.toPlainText())
    assert not w.model_bridge.preview, w.model_bridge.preview.details.toPlainText()
    assert w.history and w.history.dirty, p.transcript.toPlainText()
    assert len(w.history.undo_stack) == 1
    assert p.control.target == w.model_bridge.targets()[-1][0] != "new"
    return p


def test_model_account_to_saved_native_history_and_stop(window, monkeypatch, tmp_path):
    w = window
    p = _make(w)
    h = w.history
    assert h.snapshot["metrics"]["volume"] == pytest.approx(58869.02665)
    assert sources(h)[0]["origin"] == "ai"
    assert "AI" in w.items["feature", 2].text(0)
    assert sources(h, ("sketch", 1))[0]["code"] == sources(h, ("feature", 4))[0]["code"] == CODE
    w.undo()
    assert not h.document.features and not sources(h)
    w.redo()
    assert sources(h)[0]["code"] == CODE
    body, reply = model_request(p, "板幅を120 mmに変更")
    assert "source_id" not in str(body) and CODE not in str(body)
    assert w.fit_action.isEnabled() and w.standard_palette.opener.isEnabled()
    assert not w.style_palette.opener.isEnabled() and not w.undo_action.isEnabled()
    w.fit_action.trigger()
    w.viewport.set_view("top")
    assert w.busy and not w.can_switch()
    w.model_bridge.stop_button.click()
    assert not w.busy and not p.control.streaming and len(h.document.features) == 2
    _, reply = model_request(p, "板幅を120 mmに変更")
    complete(reply, call(code="set_dimension('k1',22,120)", requirements=["width 120 mm"], defaults=[]))
    ready(w)
    assert h.snapshot["metrics"]["bounds"][1][0] == pytest.approx(120), p.transcript.toPlainText()
    path = tmp_path / "Private_Test.watPart"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    _, reply = model_request(p, "別名で保存")
    complete(reply, call("request_file_action", action="save_as", name="Test"))
    ready(w)
    assert not h.dirty and read_part(path)[0]["metadata"]["schema_version"] == 5
    assert PROMPT.encode() not in path.read_bytes()
    body, reply = model_request(p, "上書き保存")
    assert path.name not in json.dumps(body)
    old = path.read_bytes()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    complete(reply, call("request_file_action", action="save", name=""))
    assert path.read_bytes() == old and w.can_switch() and not p.control.streaming
    w.files.close_all()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    _, reply = model_request(p, "開く")
    complete(reply, call("request_file_action", action="open", name=""))
    ready(w)
    assert w.history.session.path == path and sources(w.history, ("feature", 2))[0]["code"] == CODE
    assert not w.history.undo_stack and not p.control.streaming


def test_console_source_properties_and_rebuild(window, tmp_path, monkeypatch):
    w = window
    w.console_action.trigger()
    c = w.model_bridge.console
    c.editor.setPlainText(CODE)
    c.run_button.click()
    ready(w)
    assert w.history, c.output.toPlainText()
    assert w.ai_dock.panel is None
    h = w.history
    before = h.draft()
    before.features[0]["length"] = 15.
    from watcad.document import evaluate
    h.commit(before, evaluate(before))
    w._show_document()
    key = ("feature", h.document.features[1]["id"])
    assert sources(h, key)[0]["status"] == "Manually Modified"
    element_properties(w, key)
    dialog = w.manager.active.dialogs[-1]
    assert dialog.findChild(QTabWidget).currentIndex() == 1
    source = dialog.findChild(CodeEditor)
    assert source.toPlainText() == CODE and source.extraSelections()[0].cursor.blockNumber() == 1
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "Edit && Rebuild").click()
    assert c.rebuild and c.run_button.isEnabled()
    edited = CODE.replace("d=6", "d=8")
    c.editor.setPlainText(edited)
    c.run_button.click()
    until(lambda: w.model_bridge.preview or not w.busy)
    assert w.model_bridge.preview, c.output.toPlainText()
    assert h.document.features[0]["length"] == 15
    w.model_bridge.preview.reject()
    ready(w)
    assert sources(h)[0]["version"] == 1 and not h.redo_stack
    c.run_button.click()
    until(lambda: w.model_bridge.preview or not w.busy)
    assert w.model_bridge.preview, c.output.toPlainText()
    w.model_bridge.preview.apply_button.click()
    ready(w)
    assert h.document.features[0]["length"] == 15 and sources(h)[0]["status"] == "Mixed"
    assert sources(h)[0]["previous"][0]["code"] == CODE
    assert h.document.sketches[1]["entities"][0]["radius"] == pytest.approx(4)
    w.undo()
    assert sources(h)[0]["code"] == CODE
    w.redo()
    assert sources(h)[0]["code"] == edited
    path = tmp_path / "Saved.watPart"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    w.files.save()
    ready(w)
    assert not h.dirty
    w.files.close_all()
    w.files.open_paths([path])
    ready(w)
    assert sources(w.history)[0]["status"] == "Mixed"
    assert w.ai_dock.panel is None


def test_reject_mismatch_and_aborted_preview(window):
    w = window
    p = _model(w)
    _, reply = model_request(p, PROMPT)
    complete(reply, call(code=CODE.replace("d=6", "d=9"), requirements=["4 holes"], defaults=[]))
    ready(w)
    assert not w.history and p.control.can_fix and "diameter" in p.transcript.toPlainText().lower()
    p.fix.click()
    complete(p.requests[-1][2], call(code=CODE, requirements=[], defaults=[]))
    until(lambda: w.model_bridge.preview or not w.busy)
    assert w.model_bridge.preview, p.transcript.toPlainText()
    w.model_bridge.preview.reject()
    assert not w.history and not w.busy and not p.control.can_fix
    _, reply = model_request(p, PROMPT)
    complete(reply, call(code=CODE, requirements=["4 holes"], defaults=[]))
    w.model_bridge.request_stop()
    assert not w.history and w.can_switch()
    w.new_part()
    ready(w)
    assert w.history and not w.history.document.features


def test_selected_pad_face_requires_preview_and_preserves_earlier_tab(window):
    w = window
    w.new_part()
    ready(w)
    first = w.active_key
    w.console_action.trigger()
    c = w.model_bridge.console
    c.editor.setPlainText(CODE)
    c.run_button.click()
    ready(w)
    part = w.active_key
    assert part != first
    assert w.activate_document(first) and w.tree.isEnabled()
    assert w.activate_document(part)
    index = next(i for i, f in enumerate(w.viewport.snapshot["faces"]) if f["feature"] == 2 and f["role"] == 2)
    w.part_selection.pick(("face", index))
    p = _model(w)
    p.control.select_target(w.model_bridge.targets()[-1][0])
    body, reply = model_request(p, "この面を3 mm外に出して")
    assert "pad_end" in json.dumps(body)
    assert not w.activate_document(first)
    complete(reply, call(code="set_parameter('f2',length=13)", requirements=["3 mm"], defaults=[]))
    until(lambda: w.model_bridge.preview or not w.busy)
    preview = w.model_bridge.preview
    assert preview and "10 → 13" in preview.details.toPlainText(), p.transcript.toPlainText()
    assert w.history.document.features[0]["length"] == 10
    preview.apply_button.click()
    ready(w)
    assert w.history.document.features[0]["length"] == 13 and w.tree.isEnabled()
    w.undo()
    assert w.history.document.features[0]["length"] == 10
    w.redo()
    # A later AI parameter edit is listed separately from the creating program.
    assert "Py" in w.items["feature", 2].text(0)
    element_properties(w, ("feature", 2))
    dialog = w.manager.active.dialogs[-1]
    assert dialog.findChild(CodeEditor).toPlainText() == CODE
    dialog.close()


def test_repair_diagnostic_hides_private_names():
    from watcad.document import PartDocument
    from watcad.scriptui import _model_error
    doc = PartDocument()
    doc.sketches.append({"name": "Customer design", "id": 12})
    assert _model_error(doc, "Missing dimension in Customer design.") == "Missing dimension in k12."


def test_console_standalone_sketch_and_local_error(window):
    w = window
    w.console_action.trigger()
    c = w.model_bridge.console
    c.editor.setPlainText("sketch()\nimport math")
    c.run_button.click()
    ready(w)
    assert not w.history and c.editor.extraSelections()[0].cursor.blockNumber() == 1
    c.editor.setPlainText("sketch()\nrectangle(5,10,40,20)")
    c.run_button.click()
    until(lambda: w.model_bridge.preview or not w.busy)
    assert w.model_bridge.preview and not w.history, c.output.toPlainText()
    assert "degrees of freedom" in w.model_bridge.preview.details.toPlainText()
    w.model_bridge.preview.apply_button.click()
    ready(w)
    assert len(w.history.document.sketches) == 1 and w.history.snapshot["mesh"] is None
    assert w.ai_dock.panel is None
