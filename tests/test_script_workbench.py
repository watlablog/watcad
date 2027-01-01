"""Real Qt workbench and modeling worker. Only the remote service is simulated."""
import json
import os
from pathlib import Path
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
    monkeypatch.setattr(auth, "default_store", lambda: store)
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
    assert w.model_bridge.preview and not w.history, p.transcript.toPlainText()
    w.model_bridge.preview.accept()
    ready(w)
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
    until(lambda: w.model_bridge.preview or not w.busy)
    assert w.model_bridge.preview and h.snapshot["metrics"]["bounds"][1][0] == pytest.approx(100)
    w.model_bridge.preview.accept()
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
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a: ([str(path)], ""))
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


def _proposal(w, p, prompt, code, *actions, target="current"):
    count = len(p.requests)
    body, reply = model_request(p, prompt)
    assert len(p.requests) == count + 1, p.transcript.toPlainText()
    complete(reply, call("propose_actions", code=code, target=target, actions=list(actions),
                         requirements=[], defaults=[]))
    until(lambda: w.model_bridge.preview or not w.busy, lambda: p.transcript.toPlainText())
    return body


def test_bolt_local_retarget_revision_appearance_and_save_cancel(window, monkeypatch):
    from watcad.viewdata import Selection
    w = window
    p = _make(w)
    h, bridge = w.history, w.model_bridge
    walls = [i for i, geo in enumerate(h.snapshot["bodies"][0]["measure_items"]["face"])
             if geo["kind"] == "cylinder"]
    w.part_selection.pick(("face", walls[0]))
    code = "new_body('bolt')\nsimple_bolt('s1')\nappearance('bolt','1357cd')"
    body = _proposal(w, p, "この穴にはまる簡易ボルトを別Bodyで作成してください。", code, "view('iso')")
    assert "hole" in json.dumps(body)
    original = bridge.preview
    assert original and not original.isModal(), p.transcript.toPlainText()
    assert "0.3 mm" in original.details.toPlainText()
    if folder := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        Path(folder).mkdir(parents=True, exist_ok=True)
        original.resize(1060, 650)
        QTest.qWait(100)
        original.view.set_view("iso")
        QTest.qWait(90)
        assert original.grab().save(str(Path(folder) / "ai-bolt.png"))
    assert len(h.document.bodies) == 1
    count = len(p.requests)
    original.references.setCurrentIndex(1)
    # A planar face is not a bore. Keep the valid proposal and let the
    # user choose again locally without sending a new model request.
    plane = next(i for i, face in enumerate(original.view.snapshot["faces"])
                 if face["body_id"] == 0 and face["planar"])
    assert original.view.select(Selection(original.view.generation, "face", plane))
    until(lambda: bridge.preview is not original and (bridge.preview or not w.busy))
    original = bridge.preview
    assert original and "Target unchanged" in original.details.toPlainText()
    assert len(p.requests) == count and len(h.document.bodies) == 1
    chosen = h.snapshot["topology_keys"]["face"][walls[1]]
    other = original.view.snapshot["topology_keys"]["face"].index(chosen)
    assert original.view.select(Selection(original.view.generation, "face", other))
    until(lambda: bridge.preview is not original and (bridge.preview or not w.busy))
    assert bridge.preview and len(p.requests) == count, p.transcript.toPlainText()
    assert bridge.task.selection[0][0] == chosen
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    edited = code.replace("'s1')", "'s1',head_height=4)")
    body = _proposal(w, p, "頭の高さを4 mmに変更して別名で保存", edited, "view('iso')", "file('save_as')")
    assert "replacements" in json.dumps(body)
    assert bridge.preview and len(h.undo_stack) == 1, p.transcript.toPlainText()
    bridge.preview.accept()
    ready(w)
    assert len(h.document.bodies) == 2 and h.dirty, p.transcript.toPlainText()
    owner = h.active_body_id
    assert h.document.appearance["body", owner]["color"] == "#1357cd"
    assert h.snapshot["bodies"][owner]["metrics"]["bounds"][1][2] == pytest.approx(14)
    assert sources(h, ("body", owner))[0]["code"] == edited
    assert "approved model was kept" in p.transcript.toPlainText()
    assert len(h.undo_stack) == 2
    w.undo()
    assert h.active_body_id == 0 and len(h.document.bodies) == 1 and not h.document.appearance
    w.redo()
    assert h.active_body_id == owner and len(h.document.bodies) == 2


def test_measure_preview_only_for_keep_and_ai_undo(window):
    w = window
    p = _make(w)
    h, bridge = w.history, w.model_bridge
    _proposal(w, p, "体積と質量を調べて", "measure_inertia()")
    assert not w.busy and not bridge.preview and len(h.undo_stack) == 1
    assert "Volume" in bridge.result_summary, p.transcript.toPlainText()
    _proposal(w, p, "計測を保存", "measure_inertia(keep=True)")
    assert bridge.preview and not h.document.measures, p.transcript.toPlainText()
    bridge.preview.accept()
    ready(w)
    assert len(h.document.measures) == 1 and len(h.undo_stack) == 2
    _proposal(w, p, "取り消して", "", "undo()")
    assert bridge.preview and len(h.document.measures) == 1, p.transcript.toPlainText()
    bridge.preview.accept()
    ready(w)
    assert not h.document.measures and len(h.undo_stack) == 1


def test_cross_tab_copy_target_only_and_stable_aliases(window):
    w = window
    p = _make(w)
    source = w.history
    w.new_part()
    ready(w)
    dest = w.history
    assert w.activate_document(next(iter(w.documents)))
    body = _proposal(w, p, "二つ目のPartに板の結果をコピー",
                     "copy_body('b0',source='d1',mode='result',alias='platecopy')",
                     "view('front')", target="d2")
    assert "d2" in json.dumps(body) and w.history is source
    assert w.model_bridge.preview, p.transcript.toPlainText()
    w.model_bridge.preview.accept()
    ready(w)
    assert w.history is dest and len(dest.document.bodies) == 2
    assert len(source.document.bodies) == len(source.undo_stack) == 1
    assert len(dest.undo_stack) == 1
    w.undo()
    assert len(dest.document.bodies) == 1
    w.confirm_discard = lambda: True
    w.files.close_document(next(iter(w.documents)))
    ready(w)
    assert [tab["id"] for tab in w.model_bridge.context("new")["tabs"]] == ["d2"]


def test_workbench_selection_camera_and_sketch_handoff(window):
    w = window
    p = _make(w)
    h = w.history
    _proposal(w, p, "ワイヤーフレームにして上から表示して", "", "style('wireframe')",
              "view('top')", "zoom(1.1)", "rotate(3,4)", "pan(8,7)", "pivot(20,20,5)",
              "selection_mode('edge')", "visibility('YZ',False)")
    ready(w)
    assert w.settings.style == "wireframe", p.transcript.toPlainText()
    assert w.viewport.mode == "edge" and "YZ" in h.hidden_planes, p.transcript.toPlainText()
    assert list(w.viewport.rotation_center) == [20, 20, 5]
    _proposal(w, p, "XYでスケッチを開いて", "", "panel('Sketch','XY')")
    ready(w)
    assert w.panel and w.model_bridge.context(p.control.target)["editor"]["kind"] == "Sketcher", p.transcript.toPlainText()
    _proposal(w, p, "直線を追加", "line(0,0,10,0)")
    assert w.model_bridge.preview, p.transcript.toPlainText()
    w.model_bridge.preview.accept()
    ready(w)
    assert len(w.panel.sketch["entities"]) == 1 and len(h.undo_stack) == 1
    for action, count in (("undo()", 0), ("redo()", 1)):
        _proposal(w, p, action, "", action)
        assert w.model_bridge.preview, p.transcript.toPlainText()
        w.model_bridge.preview.accept()
        ready(w)
        assert len(w.panel.sketch["entities"]) == count and len(h.undo_stack) == 1
    _proposal(w, p, "円を連続作図するツールを開いて", "", "sketch_tool('circle', repeat=True)")
    assert w.panel.tool == "circle" and w.panel.repeat, p.transcript.toPlainText()
    w.cancel_command()
    ready(w)
    assert len(h.document.sketches) == 2


def test_incorrect_workbench_target_does_not_commit(window):
    w = window
    p = _make(w)
    _proposal(w, p, "別のBodyを追加して選択", "new_body('bolt')", "select('b999')")
    assert not w.busy and not w.model_bridge.preview and p.control.can_fix
    assert len(w.history.document.bodies) == 1 and len(w.history.undo_stack) == 1


def test_sample_new_body_work_object_windows_and_close_confirmation(window, monkeypatch):
    w = window
    p = _model(w)
    bridge = w.model_bridge
    _proposal(w, p, "4穴のサンプルを開いて", "", "file('sample')")
    assert bridge.preview and not w.documents
    bridge.preview.accept()
    ready(w)
    h = w.history
    assert len(h.document.features) == 2 and not h.dirty
    _proposal(w, p, "新規Bodyを作って選択", "new_body('nextbody')", "select('nextbody')")
    assert bridge.preview and len(h.document.bodies) == 1
    bridge.preview.accept()
    ready(w)
    assert w.part_tree.keys() == [("body", h.active_body_id)] and h.active_body_id != 0
    _proposal(w, p, "PartBodyを作図先に戻して", "use_body('b0')")
    assert not bridge.preview and h.active_body_id == 0 and len(h.undo_stack) == 1
    _proposal(w, p, "空の部品を追加", "", "file('new')")
    assert bridge.preview and len(w.documents) == 1, p.transcript.toPlainText()
    bridge.preview.accept()
    ready(w)
    assert len(w.documents) == 2
    _proposal(w, p, "横に並べて表示", "", "layout('horizontal')")
    assert w.workspace.windowed and not w.busy
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    _proposal(w, p, "部品を閉じて", "", "file('close')")
    assert len(w.documents) == 2 and not p.control.streaming
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    _proposal(w, p, "今の部品を閉じて", "", "file('close')")
    ready(w)
    assert len(w.documents) == 1 and w.history is h
