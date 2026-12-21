"""Model draft proposals stay inside the active editor until the user finishes it."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from watcad import scriptdraft
from watcad.scriptactions import validate
from watcad.scriptui import _Preview
from test_file_gui import ready, window


def test_apply_preview_one_local_undo_and_cancel(window):
    w = window
    w._open_sketch({"plane": "XY"})
    ready(w)
    panel = w.panel
    assert scriptdraft.supported(w)
    assert not scriptdraft.context(w)["entities"]
    proposal, text = scriptdraft.prepare(w, 'point(0,0)\ncircle(5,3,7)', [])
    assert not panel.sketch["entities"]
    view = _Preview(w, w.history.document, w.history.snapshot, 0, text, candidate=proposal)
    view.show()
    ready(w)
    assert len(view.view.overlays) == 1
    view.reject()
    assert not panel.sketch["entities"]
    scriptdraft.apply(w, proposal)
    assert len(panel.sketch["entities"]) == 2
    with pytest.raises(ValueError, match="changed"):
        scriptdraft.apply(w, proposal)
    panel.session.undo()
    assert not panel.sketch["entities"]
    w.cancel_command()
    assert not w.history.undo_stack


def test_definition_fields_are_checked_before_mutating_open_panel(window):
    w = window
    w.start_feature("Pad", w.history.document.features[0]["id"])
    ready(w)
    assert scriptdraft.context(w)["fields"]["length"] == 10
    commands = validate(['set_field("length",14)', 'set_field("reverse",True)'], editing=True)
    broken = validate(['set_field("length",17)', 'set_field("radius",0)'], editing=True)
    with pytest.raises(ValueError):
        scriptdraft.prepare(w, "", broken)
    proposal, text = scriptdraft.prepare(w, "", commands)
    assert w.panel.length.value() == 10
    assert "14" in text
    w.panel.length.setValue(13)
    with pytest.raises(ValueError, match="changed"):
        scriptdraft.apply(w, proposal)
    proposal, _ = scriptdraft.prepare(w, "", commands)
    scriptdraft.apply(w, proposal)
    assert w.panel.length.value() == 14 and w.panel.reverse.isChecked()
    w.cancel_command()
    assert not w.history.undo_stack


def test_bridge_draft_preview_cancel_apply_and_stop(window):
    w = window
    bridge = w.model_bridge
    notices = []
    bridge.finished.connect(lambda ok, msg: notices.append((ok, msg)))
    w._open_sketch({"plane": "XY"})
    ready(w)
    part = bridge._key()
    assert bridge.context(part)["editor"]["kind"] == "Sketcher"
    for approve in (False, True):
        bridge.begin(part)
        bridge.run("point(0,0)", [], [])
        assert bridge.preview, notices
        if approve:
            bridge.preview.accept()
        else:
            bridge.preview.reject()
        ready(w)
        assert bool(w.panel.sketch["entities"]) is approve
        assert notices[-1][0] is approve, notices
    bridge.begin(part)
    bridge.run("circle(1,2,3)", [], [])
    bridge.stop()
    assert not bridge.preview and not bridge.task and not w.busy
    assert len(w.panel.sketch["entities"]) == 1
    w.cancel_command()
    w.start_feature("Pad", w.history.document.features[0]["id"])
    ready(w)
    bridge.begin(part)
    bridge.run("", [], [], actions=['set_field("length",22)'])
    assert bridge.preview, notices
    bridge.preview.accept()
    ready(w)
    assert notices[-1][0] and w.panel.length.value() == 22
    w.cancel_command()
    assert not w.history.undo_stack


def test_saved_measure_properties_show_shared_source_without_rebuild(window):
    from PySide6.QtWidgets import QDialog, QPushButton, QTabWidget
    from watcad.codeconsole import CodeEditor, element_properties
    from test_measure_file import _keep

    w = window
    draft = w.history.draft()
    mid = _keep(draft)["id"]
    code = "measure_between(keep=True)"
    w.history.commit(draft, w.history.snapshot, source=dict(
        code=code, origin="ai", bindings=[dict(kind="measure", id=mid, line=1, role="measure")]))
    element_properties(w, ("measure", mid))
    dialog = next(d for d in w.findChildren(QDialog) if d.windowTitle().endswith(" Properties"))
    tabs = dialog.findChild(QTabWidget)
    assert tabs.tabText(tabs.currentIndex()) == "Source Code"
    assert tabs.findChild(CodeEditor).toPlainText() == code
    assert not next(b for b in tabs.findChildren(QPushButton) if "Rebuild" in b.text()).isEnabled()
    dialog.close()
