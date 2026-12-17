"""Part Design reference editing with a real Qt dialog and no native kernel."""

from copy import deepcopy

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.document import PartDocument
from watcad.panels import FeaturePanel
from watcad.references import default_axis


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["feature-panel-test"])


def add_sketch(document, plane="XY", axes=0):
    sketch = sk.normalize(document.add_sketch({"plane": plane}, []))
    document.sketches[-1] = sketch
    sk.add_rectangle(sketch, [4, 3], [9, 7])
    for index in range(axes):
        ref = sk.add_line(sketch, [index, 0], [index, 10], construction=True, auto=False)
        sk.entity(sketch, ref)["axis"] = True
    return sketch


@pytest.fixture
def open_panel(app):
    panels = []

    def create(document, feature):
        panel = FeaturePanel(document, feature, None)
        panels.append(panel)
        panel.show()
        app.processEvents()
        return panel

    yield create
    for panel in panels:
        panel.axis.menu.hide()
        panel.hide()
        panel.deleteLater()
    app.processEvents()


def choices(panel, right_click=False):
    field = panel.axis
    if right_click:
        QTest.mouseClick(field, Qt.MouseButton.RightButton)
    else:
        QTest.mouseClick(field, Qt.MouseButton.LeftButton, pos=QPoint(field.width()-9, field.height()//2))
    QTest.qWait(10)
    assert field.menu.isVisible()
    result = {a.text(): a for a in field.menu.actions() if not a.isSeparator()}
    field.menu.hide()
    return result


@pytest.mark.parametrize("kind", ["Pad", "Pocket"])
def test_direction_menu_default_expansion_busy_and_restoration(open_panel, kind):
    document = PartDocument()
    sketch = add_sketch(document)
    feature = document.add_feature(kind, sketch["id"], through_all=kind == "Pocket")
    panel = open_panel(document, feature)
    before = deepcopy(feature)
    assert not panel.target and panel.normal.isChecked() and not panel.direction.isVisible()
    assert panel.values()["direction_ref"] == {"kind": "normal"}
    panel.more.click()
    assert panel.direction.isVisible() and not panel.direction.isEnabled()
    panel.normal.click()
    assert panel.target == "direction" and panel.direction.property("armed")
    assert not panel.ok.isEnabled() and not panel.preview.isEnabled()
    with pytest.raises(ValueError, match="direction"):
        panel.values()

    panel.set_disabled_axes({"X": "Parallel to the sketch."})
    menu = choices(panel, right_click=True)
    assert not menu["X Axis"].isEnabled()
    assert "Parallel" in menu["X Axis"].toolTip()
    menu["Z Axis"].trigger()
    assert panel.values()["direction_ref"] == {"kind": "global", "axis": "Z"}
    assert not panel.target and panel.ok.isEnabled()
    panel.reverse.click()
    panel.set_busy(True)
    assert panel.cancel.isEnabled() and not panel.direction.isEnabled()
    panel.set_busy(False)
    assert panel.length.isEnabled() == (kind == "Pad") and panel.direction.isEnabled()
    assert panel.values()["reverse"] and feature == before
    edited = open_panel(document, panel.values())
    assert edited.more.isChecked() and edited.direction.currentText() == "Z Axis"
    assert edited.reverse.isChecked()
    choices(panel)["XY Plane Normal"].trigger()
    assert panel.reference() == {"kind": "plane", "plane": "XY"}
    panel.normal.click()
    assert panel.reference() == {"kind": "normal"} and not panel.direction.isEnabled()


@pytest.mark.parametrize("kind", ["Shaft", "Groove"])
def test_profile_change_default_axis_global_axis_and_explicit_line(open_panel, kind):
    document = PartDocument()
    bare = add_sketch(document)
    single = add_sketch(document, axes=1)
    several = add_sketch(document, axes=2)
    feature = document.add_feature(kind, None, axis_ref=None)
    panel = open_panel(document, feature)
    assert panel.target == "profile" and panel.sketch.property("armed")
    panel.sketch.setCurrentIndex(panel.sketch.findData(bare["id"]))
    assert panel.target == "axis" and not panel.ok.isEnabled()
    panel.sketch.setCurrentIndex(panel.sketch.findData(single["id"]))
    assert panel.reference() == default_axis(single) and panel.ok.isEnabled()
    panel.sketch.setCurrentIndex(panel.sketch.findData(several["id"]))
    assert panel.reference() is None and panel.target == "axis"
    menu = choices(panel)
    assert not menu["Construction Axis"].isEnabled()
    menu["Y Axis"].trigger()
    assert panel.values()["axis_ref"] == {"kind": "global", "axis": "Y"}
    panel.sketch.setCurrentIndex(panel.sketch.findData(bare["id"]))
    assert panel.reference() == {"kind": "global", "axis": "Y"}
    menu = choices(panel, right_click=True)
    lines = menu["Sketch Lines"].menu()
    submenu = next(a.menu() for a in lines.actions() if a.text() == several["name"])
    submenu.actions()[-1].trigger()
    ref = {"kind": "line", "sketch_id": several["id"], "entity_id": several["entities"][-1]["id"]}
    assert panel.values()["axis_ref"] == ref
    assert panel.sketch.currentData() == bare["id"]
    panel.sketch.setCurrentIndex(panel.sketch.findData(single["id"]))
    assert panel.values()["axis_ref"] == ref
    choices(panel)["Clear Selection"].trigger()
    assert panel.target == "axis" and panel.reference() is None
    panel.axis.setCurrentIndex(panel.axis.findData("H"))
    assert panel.values()["axis_mode"] == "H"
    assert panel.reference() == {"kind": "sketch_axis", "sketch_id": single["id"], "axis": "H"}


def test_picking_esc_validation_and_transactional_references(open_panel):
    document = PartDocument()
    sketch = add_sketch(document)
    feature = document.add_feature("Shaft", sketch["id"], axis_mode="V")
    panel = open_panel(document, feature)
    assert panel.axis.currentText() == "V Direction"
    cancelled, changed, armed = [], [], []
    panel.cancel_requested.connect(lambda: cancelled.append(True))
    panel.parameters_changed.connect(lambda: changed.append(True))
    panel.target_changed.connect(armed.append)
    QTest.mouseClick(panel.axis, Qt.MouseButton.LeftButton)
    assert panel.target == "axis" and panel.axis.property("armed")
    QTest.mouseClick(panel.sketch, Qt.MouseButton.LeftButton)
    assert panel.target == "profile"
    choices(panel)["Select in 3D"].trigger()
    assert panel.target == "axis"
    edge = {"kind": "edge", "faces": [[10, 1], [10, 2]]}
    panel.set_reference(edge)
    assert not panel.target and panel.ok.isEnabled()
    assert changed == [True] and armed == ["axis", "profile", "axis", ""]
    edge["faces"].clear()
    assert panel.reference()["faces"] == [[10, 1], [10, 2]]
    panel.set_validation_error("Choose a different line.")
    assert panel.error.text() and not panel.preview.isEnabled() and not panel.ok.isEnabled()
    panel.set_validation_error("")
    assert panel.preview.isEnabled() and panel.ok.isEnabled()
    panel.set_target("axis")
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert not panel.target and not cancelled
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert cancelled == [True]


def test_sketch_choices_omit_later_supports(open_panel):
    document = PartDocument()
    first = add_sketch(document)
    feature = document.add_feature("Pad", first["id"])
    later = add_sketch(document)
    later["support"] = {"feature": feature["id"], "role": 2}
    panel = open_panel(document, feature)
    assert panel.sketch.findData(later["id"]) < 0
    panel.more.click()
    panel.normal.click()
    menu = choices(panel)
    assert [a.text() for a in menu["Sketch Lines"].menu().actions()] == [first["name"]]


def test_global_axis_picked_before_profile_and_invalid_geometry_options(open_panel):
    document = PartDocument()
    profile = add_sketch(document, axes=1)
    feature = document.add_feature("Shaft", None, axis_ref=None)
    panel = open_panel(document, feature)
    choices(panel)["X Axis"].trigger()
    assert panel.target == "profile"
    panel.sketch.setCurrentIndex(panel.sketch.findData(profile["id"]))
    assert panel.reference() == {"kind": "global", "axis": "X"}
    assert not panel.target

    def validate(ref):
        return "" if ref["kind"] == "global" else "Invalid axis."

    panel.validate = validate
    menu = choices(panel)
    assert menu["X Axis"].isEnabled()
    assert not menu["H Direction"].isEnabled()
    lines = menu["Sketch Lines"].menu().actions()[0].menu()
    lines.aboutToShow.emit()
    assert all(not action.isEnabled() and action.toolTip() == "Invalid axis." for action in lines.actions())
