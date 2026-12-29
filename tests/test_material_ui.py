"""Part-wide material controls and mixed Part/Product workspace state."""

from dataclasses import replace

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_file_gui import choose as choose_path, ready as files_ready
from test_part_tree import actions, choose, click, context, ready, window
from watcad.materials import preset
from watcad.materialui import MaterialDialog
from watcad.document import PartDocument

KEY = ("material", None)


def test_properties_validation_and_drafts():
    app = QApplication.instance() or QApplication(["materials"])
    original = replace(preset("SUS304"), name="My stainless", density=7931.000000001,
                       reference="Original citation <b>saved with Part</b>")
    doc = PartDocument(material=original)
    dialog = MaterialDialog(None, doc)
    dialog.show()
    app.processEvents()
    assert dialog.material == original
    assert dialog.metals.currentItem().text() == "SUS304"
    assert dialog.status.text() == "Modified" and original.reference in dialog.reference.text()
    assert dialog.reference.textFormat() == Qt.TextFormat.PlainText
    for field, value in ((dialog.density, "0"), (dialog.poisson, "-1"), (dialog.poisson, "0.5"),
                         (dialog.young, "NaN"), (dialog.name, " "), (dialog.density, "seven")):
        previous = field.text()
        field.setText(value)
        assert dialog.material is None and not dialog.ok.isEnabled()
        assert dialog.error.isVisible() and dialog.error.text()
        field.setText(previous)
    dialog.density.setText("7990")
    dialog.metals.setCurrentRow(2)
    assert dialog.material == preset("A5052") and not dialog.reset.isEnabled()
    dialog.metals.setCurrentRow(1)
    assert dialog.material == replace(original, density=7990)
    dialog.reset.click()
    assert dialog.material == preset("SUS304") and dialog.ok.isEnabled() and not dialog.status.text()
    assert preset("SUS304").reference in dialog.reference.text()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert doc.material == original


def test_apply_change_remove_and_undo(window, monkeypatch):
    w = window
    root = w.items["part", None]
    choose(context(w, ("part", None)), "Apply Material")
    dialog = w.material_dialog
    assert dialog.material == preset("SS400") and dialog.ok.isDefault()
    assert not w.can_switch() and w.material_action.isEnabled()
    assert not dialog.isModal() and not w.sketch_action.isEnabled()
    dialog.ok.click()
    assert w.history.document.material == preset("SS400")
    assert w.items[KEY].text(0) == "Material: SS400"
    assert w.items[KEY].parent() == root and root.child(3) == w.items["body", 0]
    assert not w.items[KEY].icon(0).isNull()

    menu = context(w, KEY)
    assert set(actions(menu)) == {"Properties", "Change Material", "Remove Material"}
    choose(menu, "Change Material")
    dialog = w.material_dialog
    dialog.metals.setCurrentRow(2)
    dialog.name.setText("Al plate")
    dialog.density.setText("2700")
    dialog.young.setText("70")
    dialog.poisson.setText("0.31")
    expected = replace(preset("A5052"), name="Al plate", density=2700, young_modulus_gpa=70, poisson_ratio=.31)
    assert dialog.material == expected
    with monkeypatch.context() as patch:
        def fail(*args):
            raise ValueError("Mass properties are out of range.")
        patch.setattr("watcad.materialui.set_material", fail)
        dialog.ok.click()
        assert dialog.isVisible() and "out of range" in dialog.error.text()
        assert w.history.document.material == preset("SS400")
    QTest.keyClick(dialog.name, Qt.Key.Key_Return)
    assert w.history.document.material == expected
    assert "Modified" in w.items[KEY].text(0)
    assert w.selection_label.text() == w.items[KEY].text(0)
    w.tree.itemDoubleClicked.emit(w.items[KEY], 0)
    assert w.material_dialog.material == expected
    w.material_dialog.reset.click()
    w.escape()
    assert w.history.document.material == expected
    choose(context(w, KEY), "Remove Material")
    assert KEY not in w.items and w.history.document.material is None and w.selected_key is None
    w.undo()
    assert w.history.document.material == expected and KEY in w.items
    w.redo()
    assert KEY not in w.items


def test_toolbar_preserves_selection_and_only_edits_the_active_part(window):
    w = window
    action = w.material_action
    assert action in w.menus["Tools"].actions()
    button = w.view_toolbar.widgetForAction(action)
    assert button.toolTip() == "Apply Material" and button.isEnabled() and not button.icon().isNull()
    part = w.active_key
    w.part_selection.pick(("face", 0))
    picks = w.part_selection.items
    generation = w.viewport.generation
    button.click()
    w.material_dialog.metals.setCurrentRow(2)
    button.click()
    assert w.material_dialog is None and w.can_switch()
    assert w.history.document.material is None and w.part_selection.items == picks
    button.click()
    w.material_dialog.ok.click()
    assert w.part_selection.items == picks and w.viewport.generation == generation
    assert w.part_tree.linked and not w.delete_action.isEnabled()
    w.new_product()
    assert not action.isVisible() and not action.isEnabled()
    w.activate_document(part)
    assert action.isVisible() and action.isEnabled()
    click(w, KEY)
    QTest.keyClick(w.tree, Qt.Key.Key_Delete)
    assert w.history.document.material is None
    w.files.close_all()
    assert w.history is None and not action.isEnabled()
    w.new_part()
    ready(w)
    assert action.isEnabled() and w.history.document.material is None


def test_saved_custom_material_updates_existing_measure_across_reopen(window, tmp_path, monkeypatch):
    w = window
    w.start_measure("inertia")
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    m, = w.history.document.measures
    w.material_action.trigger()
    w.material_dialog.metals.setCurrentRow(2)
    w.material_dialog.name.setText("試験材")
    w.material_dialog.density.setText("2700.123456789")
    w.material_dialog.ok.click()
    expected = w.history.document.material
    assert expected.density == 2700.123456789
    path = tmp_path / "Custom.watPart"
    choose_path(monkeypatch, path)
    w.save_as_action.trigger()
    files_ready(w)
    assert path.exists() and not w.history.dirty
    w.close_action.trigger()
    files_ready(w)
    w.files.open_paths([path])
    files_ready(w)
    assert w.history.document.material == expected
    assert "試験材" in w.items[KEY].text(0)
    assert not w.history.undo_stack
    w.start_measure("inertia", m["id"])
    assert w.panel.density == expected.density
    assert w.measure_command.result["density"] == expected.density
    w.panel.ok.click()
    assert not w.history.dirty
    choose(context(w, KEY), "Remove Material")
    assert w.history.document.measure(m["id"])["result"]["density"] == 1000
