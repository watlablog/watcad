"""Definition fields keep the same typed references as the geometry evaluator."""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QMenu

from watcad.construction import resolve
from watcad.geometryicons import geometry_icon
from watcad.geometrypanel import GeometryPanel, METHODS


@pytest.fixture
def create():
    app = QApplication.instance() or QApplication(["geometry-panel"])
    panels = []

    def start(kind, params=None, **opts):
        panel = GeometryPanel({"kind": kind, "params": params or {}}, **opts)
        panels.append(panel)
        panel.show()
        app.processEvents()
        return panel

    yield start
    for panel in panels:
        panel.hide()
        panel.deleteLater()
    app.processEvents()


def test_all_construction_modes_and_icons(create):
    for kind, n in zip(("Point", "Line", "Plane", "Circle", "Arc"), (7, 6, 12, 5, 5)):
        panel = create(kind)
        assert panel.method.count() == n
        for i, method in enumerate(METHODS[kind]):
            panel.method.setCurrentIndex(i)
            assert panel.params["method"] == method
            assert panel.minimumSizeHint().width() <= panel.width()
    for kind in (*METHODS, "ShapeSet", "Spline", "Extrude", "Revolve", "Fill", "Extract",
                 "Projection", "Intersection", "Boundary", "Join", "Split", "Trim"):
        assert not geometry_icon(kind).isNull()


def test_plane_repeat_undoable_inputs_and_actions(create):
    panel = create("Plane")
    assert not panel.ok.isEnabled() and panel.target == "plane"
    assert not panel.pick([1, 2, 3])
    assert panel.error.text()
    menu = panel.fields["plane"].menu
    next(a for a in menu.actions() if a.text() == "XY plane").trigger()
    assert not panel.error.text() and panel.ok.isEnabled()
    panel.fields["offset"].setValue(5)
    panel.repeat.setChecked(True)
    panel.quantity.setValue(3)
    assert [p["offset"] for p in panel.repeated_params()] == [5, 10, 15]
    panel.fields["reverse"].click()
    assert resolve(panel.feature, {}, {})["frame"]["o"] == [0., 0., -5.]
    actions = []
    panel.evaluate_requested.connect(actions.append)
    panel.cancel_requested.connect(lambda: actions.append("cancel"))
    panel.set_busy(True)
    assert not panel.ok.isEnabled() and not panel.preview.isEnabled() and panel.cancel.isEnabled()
    panel.set_busy(False)
    panel.preview.click()
    QTest.keyClick(panel, Qt.Key.Key_Return)
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert actions == [False, True, "cancel"]
    edited = create("Plane", panel.params, editing=True)
    assert edited.repeat is None and edited.instances == 1


def test_ordered_points_nested_request_and_spline_insert(create):
    panel = create("Plane")
    panel.method.setCurrentIndex(panel.method.findData("three_points"))
    panel.pick([0, 0, 0])
    panel.pick([1, 0, 0])
    assert not panel.ok.isEnabled()
    created = []
    panel.create_requested.connect(created.append)
    menu = panel.fields["points"].findChild(QMenu)
    next(a for a in menu.actions() if a.text() == "Create Point").trigger()
    assert created == ["Point"]
    panel.pick({"geometry": 17}, "Point", "Point.3")
    assert panel.ok.isEnabled() and not panel.target
    assert resolve(panel.feature, {17: {"kind": "Point", "point": [0, 2, 0]}}, {})["frame"]["v"] == [0., 1., 0.]
    panel.method.setCurrentIndex(panel.method.findData("between"))
    assert "points" not in panel.params and not panel.ok.isEnabled()
    panel = create("Spline")
    panel.pick([0, 0, 0])
    panel.pick([20, 40, 10])
    panel._arm_row("points", False)
    panel.pick({"plane": "XY"}, "Plane", xyz=[10, 20, 0])
    assert panel.params["points"][1] == {"plane": {"plane": "XY"}, "picked_xyz": [10, 20, 0]}
    assert panel.ok.isEnabled()
    panel._move("points", 1)
    panel._arm_row("points", True)
    panel.pick([10, 25, 10])
    assert panel.params["points"][-1] == [10, 25, 10]
    panel._move("points", 0)
    assert not panel.ok.isEnabled()


def test_circle_diameter_direction_and_profile(create):
    panel = create("Circle")
    panel.pick([2, 0, 0])
    panel.pick({"plane": "XY"})
    unit = panel.form.labelForField(panel.fields["radius"])
    assert isinstance(unit, QComboBox)
    unit.setCurrentIndex(1)
    assert panel.fields["radius"].value() == 20
    panel.fields["radius"].setValue(32)
    assert resolve(panel.feature, {}, {})["radius"] == 16
    panel = create("Extrude")
    panel.preselect([({"geometry": 10}, "Circle", "Circle.1"), ({"geometry": 11}, "Line", "Line.1")])
    assert panel.params["profile"] == [{"geometry": 10}]
    assert panel.params["direction"] == {"geometry": 11}
    assert panel.ok.isEnabled()


def test_plane_preselection_and_line_length(create):
    panel = create("Plane")
    panel.preselect([([0, 0, 5], "Point", ""), ({"plane": "XY"}, "Plane", "")])
    assert panel.params["method"] == "parallel" and panel.ok.isEnabled()
    assert resolve(panel.feature, {}, {})["frame"]["o"] == [0., 0., 5.]
    panel = create("Line")
    panel.pick([0, 0, 0])
    panel.pick([0, 0, 65])
    assert resolve(panel.feature, {}, {})["length"] == 65.
    panel.end_limit.setChecked(True)
    panel.fields["end"].setValue(40)
    panel.fields["symmetric"].setChecked(True)
    assert resolve(panel.feature, {}, {})["length"] == 80.


def test_surface_click_and_numeric_modes(create):
    panel = create("Point", {"method": "on_surface"})
    panel.pick({"plane": "XY"}, xyz=[15, 20, 0])
    assert not panel.fields["u"].isEnabled()
    assert resolve(panel.feature, {}, {})["point"] == [15., 20., 0.]
    panel.use_pick.setChecked(False)
    panel.fields["u"].setValue(.25)
    assert panel.fields["u"].isEnabled()
    assert resolve(panel.feature, {}, {})["point"] == [.25, .5, 0.]
    panel.method.setCurrentIndex(panel.method.findData("on_curve"))
    unit = panel.form.labelForField(panel.fields["ratio"])
    unit.setCurrentIndex(1)
    panel.fields["ratio"].setValue(12)
    assert "ratio" not in panel.params and panel.params["distance"] == 12


def test_multi_face_sheet_selection_preserves_patch(create):
    panel = create("Extract")
    assert panel.pick({"geometry": 7, "face": 2}, "Extrude", "Extrude.1")
    assert panel.face_number.isVisible() and panel.face_number.value() == 3
    panel.face_number.setValue(2)
    assert panel.params["face"] == 1
    assert panel.pick({"kind": "face", "body": 0, "key": ["face", [[1, 2]]]}, "face")
    assert "face" not in panel.params and panel.face_number.isHidden()


@pytest.mark.parametrize("kind", ["Extrude", "Revolve", "Fill"])
def test_edit_single_profile_references(create, kind):
    panel = create(kind, {"profile": {"geometry": 6}}, editing=True)
    assert panel.fields["profile"].count() == 1
    assert panel.params["profile"] == [{"geometry": 6}]
    assert panel.pick({"geometry": 12}, "Arc", "Arc.2")
    assert panel.params["profile"] == [{"geometry": 6}, {"geometry": 12}]



def test_reselecting_a_saved_edge_toggles_it_off(create):
    panel = create("Extract", {"elements": [{"geometry": 3, "edge": 0, "signature": "1/4/line/"}]},
                   editing=True)
    assert panel.pick({"geometry": 3, "edge": 0}, "edge")
    assert not panel.params["elements"]
    assert not panel.ok.isEnabled()
