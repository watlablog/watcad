"""Exercise wire and sheet previews with the local Python Console worker."""
import pytest

pytest.importorskip("pyvistaqt")
from PySide6.QtWidgets import QPushButton

from test_file_gui import ready
from test_script_workbench import until, window
from watcad.codeconsole import CodeEditor, element_properties
from watcad.scriptgeometry import EXAMPLE


def test_geometry_example_console_rebuild_and_preview(window):
    w = window
    w.console_action.trigger()
    console = w.model_bridge.console
    console.example(console.examples.findText("3D spline and surface"))
    assert console.editor.toPlainText() == EXAMPLE
    console.run_button.click()
    ready(w)
    assert w.history, console.output.toPlainText()
    assert len(w.viewport.geometry_layer.actors) == 6
    element_properties(w, ("geometry", 7))
    dialog = w.manager.active.dialogs[-1]
    assert dialog.findChild(CodeEditor).toPlainText() == EXAMPLE
    next(b for b in dialog.findChildren(QPushButton) if b.text() == "Edit && Rebuild").click()
    console.editor.setPlainText(EXAMPLE.replace("length=30", "length=45"))
    console.run_button.click()
    until(lambda: w.model_bridge.preview or not w.busy)
    preview = w.model_bridge.preview
    assert preview, console.output.toPlainText()
    assert preview.view.geometry_layer.wire.GetDraw()
    assert preview.view.geometry_layer.values[7]["area"] > w.history.snapshot["geometries"][7]["area"]
    preview.apply_button.click()
    ready(w)
    assert w.history.document.geometry(7)["params"]["length"] == 45
    w.undo()
    assert w.history.document.geometry(7)["params"]["length"] == 30


def test_model_selected_section_loop_and_split_visibility(window):
    from test_script_workbench import _make, _proposal
    from test_shapeops_script import SECTION

    w = window
    chat = _make(w)
    # The model already contains the first two operations from SECTION.
    code = SECTION.split("\n", 2)[2]
    request = _proposal(w, chat, "高さ5 mmの断面線を取り外周を押し出して面を分割", code)
    assert "intersection(" in str(request)
    assert w.model_bridge.preview, chat.transcript.toPlainText()
    w.model_bridge.preview.accept()
    ready(w)
    h = w.history
    _, section, _, wall, limit, piece = h.document.geometry_features
    assert h.hidden_geometry == {wall["id"]}
    assert limit["id"] in w.viewport.geometry_layer.actors
    assert piece["id"] in w.viewport.geometry_layer.actors
    hole = next(c for c in h.snapshot["geometries"][section["id"]]["components"] if c["kind"] == "Circle")
    w.part_selection.pick(("geometry", section["id"]), side=("component", hole["key"]))
    request = _proposal(w, chat, "選択した穴の円を2 mm押し出して面を作る",
                        'extrude_surface("s1", direction="Z", length=2)')
    assert hole["key"] in str(request)
    assert w.model_bridge.preview, chat.transcript.toPlainText()
    w.model_bridge.preview.accept()
    ready(w)
    assert h.document.geometry_features[-1]["params"]["profile"] == [
        dict(geometry=section["id"], component=hole["key"])]
    w.undo()
    w.undo()
    assert not h.hidden_geometry and not h.document.geometry_features
    w.redo()
    assert h.hidden_geometry == {wall["id"]}
