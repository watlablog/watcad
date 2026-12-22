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
