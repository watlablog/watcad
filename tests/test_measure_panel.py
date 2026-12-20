"""Modeless measurement controls, result formatting and edit semantics."""

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from watcad.measurepanel import MeasurePanel, TITLES, measure_icon


@pytest.fixture
def owner():
    app = QApplication.instance() or QApplication(["watcad-measure-panel"])
    window = QWidget()
    window.show()
    yield window
    window.close()
    window.deleteLater()
    app.processEvents()


def test_tool_icons_and_invalid_state(owner):
    drawings = {16: [], 24: [], 32: []}  # Tree, bottom toolbar and manual.
    for kind, caption in TITLES.items():
        icon, error = measure_icon(kind), measure_icon(kind, error=True)
        for size, seen in drawings.items():
            drawing = icon.pixmap(size).toImage()
            assert not drawing.isNull() and drawing not in seen
            assert drawing != error.pixmap(size).toImage()
            seen.append(drawing)
        panel = MeasurePanel(owner, kind)
        assert panel.windowTitle() == caption and not panel.isModal()
        assert not panel.keep and not panel.exact
        assert not panel.ok.isEnabled() and not panel.apply.isEnabled() and not panel.copy.isEnabled()
        panel.set_result([("Radius", "3 mm")])
        assert panel.ok.isDefault() and panel.ok.isEnabled() and not panel.apply.isEnabled()
        panel.keep_box.click()
        assert panel.apply.isEnabled()
        panel.set_result([], "Pick a new target.", valid=False)
        assert not panel.ok.isEnabled() and not panel.apply.isEnabled() and not panel.copy.isEnabled()
        assert panel.message.text() == "Pick a new target."


def test_two_fields_select_independent_modes_and_apply(owner):
    panel = MeasurePanel(owner, "between")
    panel.show()
    actions, settings = [], []
    panel.fieldPicked.connect(actions.append)
    panel.settingsChanged.connect(lambda: settings.append((panel.modes, panel.exact, panel.supplement)))
    panel.applyRequested.connect(lambda close: actions.append("ok" if close else "apply"))
    panel.resetRequested.connect(lambda: actions.append("reset"))
    panel.rejected.connect(lambda: actions.append("cancel"))
    assert panel.modes == ["any", "any"] and not panel.pin and not panel.supplement
    panel.set_selection(["Edge.12 · Arc center", ""], 1)
    assert panel.fields[1].property("armed") and not panel.fields[0].property("armed")
    panel.fields[0].click()
    panel.fields[1].click()
    for box, mode in zip(panel.mode_boxes, ("axis", "infinite")):
        box.setCurrentIndex(box.findData(mode))
    panel.calculation.setCurrentIndex(1)
    panel.set_result([("Minimum distance", "0 mm"), ("Angle", "—")])
    assert not panel.supplement_box.isEnabled()
    panel.set_result([("Minimum distance", "0 mm"), ("Angle", "30°")])
    panel.supplement_box.click()
    panel.pin_box.click()
    assert panel.pin and settings == [(["axis", "any"], False, False),
                                      (["axis", "infinite"], False, False),
                                      (["axis", "infinite"], True, False),
                                      (["axis", "infinite"], True, True)]
    panel.keep_box.click()
    panel.apply.click()
    QTest.keyClick(panel, Qt.Key.Key_Return)
    panel.reset.click()
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert actions == [0, 1, "apply", "ok", "reset", "cancel"]


def test_restore_does_not_trigger_recalculation_until_armed(owner):
    panel = MeasurePanel(owner, "item")
    changes = []
    panel.settingsChanged.connect(lambda: changes.append(True))
    box, = panel.mode_boxes
    assert [box.itemData(i) for i in range(box.count())] == ["any", "point", "edge", "surface"]
    panel.restore({"modes": ["surface"], "exact": True, "supplement": False})
    assert panel.keep and not panel.keep_box.isEnabled()
    assert panel.exact and panel.modes == ["surface"] and not changes
    box.setCurrentIndex(0)
    assert changes == [True]


def test_trial_density_copy_and_expansion(owner, monkeypatch):
    copied = []
    monkeypatch.setattr(QApplication, "clipboard", lambda: SimpleNamespace(setText=copied.append))
    panel = MeasurePanel(owner, "inertia")
    panel.show()
    panel.set_selection(["PartBody", "Body.2"], 0)
    densities, settings = [], []
    panel.densityChanged.connect(densities.append)
    panel.settingsChanged.connect(lambda: settings.append(panel.only_shown))
    assert panel.density == 1000 and panel.modes == []
    panel.shown_box.click()
    panel.density_box.setValue(7800.)
    assert densities == [7800.] and settings == [True]
    rows = [("Mass", "≈ 0.458 kg"), ("Ixx, Ixy, Ixz", "1, 2, 3 kg·mm²"),
            ("Iyx, Iyy, Iyz", "2, 4, 5 kg·mm²"), ("Izx, Izy, Izz", "3, 5, 6 kg·mm²")]
    panel.set_result(rows)
    group = panel.results.topLevelItem(1)
    assert group.childCount() == 3 and not group.isExpanded()
    # The longest value is in a collapsed row. Its width must be available
    # without reentering the native tree layout during expansion.
    tree = panel.results
    longest = max(tree.fontMetrics().horizontalAdvance(value) for _, value in rows)
    assert tree.columnWidth(1) >= longest
    for _ in range(10):
        tree.expandAll()
        QApplication.processEvents()
        assert tree.columnWidth(1) >= longest
        tree.collapseAll()
    tree.expandAll()
    panel.set_result(rows, "Overlaps are counted in each body.")
    assert panel.results.topLevelItem(1).isExpanded()
    panel.copy.click()
    assert len(copied) == 1
    for value in ("PartBody, Body.2", "7800", "kg/m³", "≈ 0.458 kg", "3, 5, 6 kg·mm²", "Overlaps"):
        assert value in copied[0]
    assert MeasurePanel(owner, "inertia").density == 1000.
