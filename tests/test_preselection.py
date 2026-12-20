"""Part Design preselection using the actual Qt tree and VTK pickers."""

import os
from pathlib import Path
import sys
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.document import PartDocument, rectangle, sample_document
from watcad.preselection import HOVER, UNAVAILABLE, support_error
from gui_helpers import sample_window
from watcad.viewport import BODY_COLOR, SELECTED_COLOR


def ready(window):
    deadline = time.monotonic() + 60
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history and not window.busy, window.statusBar().currentMessage()
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-preselection"])
    window = sample_window()
    window.show()
    ready(window)
    yield window
    window.close()
    app.processEvents()


def move(widget, position):
    pt = QPointF(*position)
    none = Qt.MouseButton.NoButton
    QApplication.sendEvent(widget, QMouseEvent(QEvent.Type.MouseMove, pt, pt, none, none,
                                               Qt.KeyboardModifier.NoModifier))


def row(window, key):
    rect = window.tree.visualItemRect(window.items[key])
    move(window.tree.viewport(), (rect.left()+8, rect.center().y()))


def click(view, position, modifiers=Qt.KeyboardModifier.NoModifier):
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, modifiers, QPoint(*map(round, position)))


def capture(window, name, extension="png"):
    if directory := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(path / f"preselect-{name}.{extension}"))


def test_ordered_picks_survive_navigation_filters_and_style(window):
    w, view = window, window.viewport
    view.set_view("top")
    extend = Qt.KeyboardModifier.ControlModifier
    other = Qt.KeyboardModifier.MetaModifier
    face, edge, rim, corner = [view.qt_position(p) for p in
                               ([50, 30, 10], [50, 0, 10], [13, 10, 10], [100, 60, 10])]
    click(view, face)
    first = view.selection
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("edge"))
    # The press decides whether a completed click extends the selection.
    pos = QPoint(*map(round, edge))
    QTest.mousePress(view, Qt.MouseButton.LeftButton, extend, pos)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=pos)
    click(view, rim, other)
    assert w.selection_label.text() == "3 selected · 1 Face · 2 Edges"
    before = w.part_selection.items
    move(view, edge)
    assert not w.preselection.actor and view.highlight_actor.mapper.dataset.n_lines == 2
    click(view, edge, extend)
    assert w.part_selection.items == (before[0], before[2])
    click(view, edge, other)
    assert w.part_selection.items == (before[0], before[2], before[1])
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("point"))
    click(view, corner, extend)
    before = w.part_selection.items
    assert [p.kind for p in before] == ["face", "edge", "edge", "point"]
    click(view, (20, 20), other)
    QTest.mousePress(view, Qt.MouseButton.LeftButton, extend, pos)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, extend, pos + QPoint(16, 8))
    view.rotate(15, 10)
    view.pan(20, 30)
    view.zoom(.1)
    w.mode_combo.setCurrentIndex(w.mode_combo.findData("all"))
    for style in ("wireframe", "hidden", "edges"):
        view.set_render_style(style)
        assert w.part_selection.items == before
        assert np.array_equal(view.selected_cells, view.data.face_ids == first.index)
        assert len(view.highlight_actors) == 2 and all(a.GetVisibility() for a in view.highlight_actors)
    view.set_view("iso")
    QApplication.processEvents()
    assert w.selection_label.width() >= w.selection_label.sizeHint().width()
    capture(w, "mixed", "jpg")
    assert not w.history.undo_stack and not w.history.dirty
    w.escape()
    assert not w.part_selection.items and not view.selections and not view.highlight_actors
    assert not view.selected_cells.any() and not w.tree.selectedItems()
    view.set_view("top")
    click(view, view.qt_position([50, 30, 10]))
    click(view, view.qt_position([50, 0, 10]), extend)
    click(view, view.qt_position([100, 60, 10]))
    assert len(w.part_selection.items) == 1 and view.selection.kind == "point"
    click(view, (20, 20))
    assert not w.part_selection.items


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Control-click mapping")
def test_control_click_as_context_button_toggles_only_on_click(window):
    view = window.viewport
    view.set_view("top")
    click(view, view.qt_position([50, 30, 10]))
    pos = QPoint(*map(round, view.qt_position([50, 0, 10])))
    control = (Qt.KeyboardModifier.ControlModifier if QApplication.testAttribute(
        Qt.ApplicationAttribute.AA_MacDontSwapCtrlAndMeta) else Qt.KeyboardModifier.MetaModifier)
    QTest.mouseClick(view, Qt.MouseButton.RightButton, control, pos)
    assert [p.kind for p in window.part_selection.items] == ["face", "edge"]
    assert not QApplication.activePopupWidget()
    QTest.mousePress(view, Qt.MouseButton.MiddleButton, control, pos)
    QTest.mouseClick(view, Qt.MouseButton.RightButton, control, pos)
    QTest.mouseRelease(view, Qt.MouseButton.MiddleButton, control, pos)
    assert len(window.part_selection.items) == 2
    QTest.mouseClick(view, Qt.MouseButton.RightButton, pos=pos)
    menu = QApplication.activePopupWidget()
    assert menu and any(action.text() == "Reset Property" for action in menu.actions())
    menu.close()


def test_mixed_selection_routes_only_a_unique_profile_or_support(window):
    w, view = window, window.viewport
    extend = Qt.KeyboardModifier.ControlModifier
    view.set_view("top")
    base, holes = [s["id"] for s in w.history.document.sketches]
    w.sketch_display.toggle(holes)
    click(view, view.qt_position([13, 10, 10]))
    click(view, view.qt_position([50, 0, 10]), extend)
    click(view, view.qt_position([50, 30, 10]), extend)
    before = w.part_selection.items
    assert [p.kind for p in before] == ["sketch", "edge", "face"]
    for action in w.feature_actions:
        action.trigger()
        assert w.panel.sketch.currentData() == holes
        assert w.panel.reference() == ({"kind": "normal"} if w.panel.linear else None)
        assert not view.selections
        w.cancel_command()
        assert w.part_selection.items == before
    w.sketch_action.trigger()
    assert w.state == "Sketcher" and w.panel.sketch["support"]["role"] == 2
    w.cancel_command()
    assert w.part_selection.items == before
    w.sketch_display.toggle(base)
    click(view, view.qt_position([0, 30, 0]), extend)
    click(view, view.qt_position([-7, 7, 0]), extend)
    assert len(w.part_selection.items) == 5
    assert w.sketch_display.multiple == {holes, base} and len(view.overlays) == 1
    QApplication.processEvents()
    assert w.selection_label.width() >= w.selection_label.sizeHint().width()
    w.start_feature("Pad")
    assert w.panel.target == "profile" and w.panel.sketch.currentData() is None
    assert not w.panel.ok.isEnabled() and "Select a sketch" in w.statusBar().currentMessage()
    w.cancel_command()
    assert len(w.part_selection.items) == 5
    w.sketch_action.trigger()
    assert w.state == "AwaitSupport" and "Select a plane" in w.statusBar().currentMessage()
    assert not w.part_selection.items and not view.overlays
    w.escape()
    assert len(w.part_selection.items) == 5 and not w.history.undo_stack


def test_cancel_restores_hidden_sketch_without_changing_visibility(window):
    w, view = window, window.viewport
    view.set_view("top")
    sid = w.history.document.sketches[1]["id"]
    w.sketch_display.toggle(sid)
    click(view, view.qt_position([13, 10, 10]))
    QTest.keyClick(view, Qt.Key.Key_Space)
    assert sid not in w.sketch_display.actors
    click(view, view.qt_position([50, 0, 10]), Qt.KeyboardModifier.ControlModifier)
    before = w.part_selection.items
    assert [p.kind for p in before] == ["sketch", "edge"]
    w.start_feature("Chamfer")
    assert "1 sketch" in w.panel.skipped.text()
    w.cancel_command()
    assert w.part_selection.items == before and sid not in w.sketch_display.actors


def test_face_and_tree_rollover_preserve_selection_and_history(window):
    view, tree = window.viewport, window.tree
    top = view.qt_position([50, 30, 10])
    pad, pocket = [("feature", f["id"]) for f in window.history.document.features]
    camera = tuple(view.camera_position)
    original = window.statusBar().currentMessage()
    move(view, top)
    hit = view.pick(*top)
    assert window.preselection.hovered == ("face", hit.index)
    assert tree.preselected == pad and not tree.currentItem() and not window.items[pad].isExpanded()
    assert "Pad.1" in window.statusBar().currentMessage()
    selected = view.data.face_ids == hit.index
    cyan = QColor(HOVER).getRgb()[:3]
    assert np.all(view.surface.cell_data["colors"][selected] == cyan)
    assert np.all(view.surface.cell_data["colors"][~selected] == BODY_COLOR)
    capture(window, "face")
    move(view, (5, 5))
    assert window.statusBar().currentMessage() == original
    assert np.all(view.surface.cell_data["colors"] == BODY_COLOR)
    click(view, top)
    assert view.selection == hit
    move(view, top)
    assert np.all(view.surface.cell_data["colors"][selected] == SELECTED_COLOR)
    row(window, pocket)
    holes = np.isin(view.data.face_ids, [f["index"] for f in view.snapshot["faces"] if f["feature"] == pocket[1]])
    assert holes.any() and np.all(view.surface.cell_data["colors"][holes] == cyan)
    assert np.all(view.surface.cell_data["colors"][selected] == SELECTED_COLOR)
    assert tree.currentItem() is window.items[pad] and tree.preselected == pocket
    assert view.selection == hit and not window.history.dirty and not window.history.undo_stack
    assert tuple(view.camera_position) == camera
    QApplication.sendEvent(tree.viewport(), QEvent(QEvent.Type.Leave))
    assert tree.preselected is None and np.all(view.surface.cell_data["colors"][holes] == BODY_COLOR)
    assert np.all(view.surface.cell_data["colors"][selected] == SELECTED_COLOR)


def test_plane_preview_uses_faint_fill_without_stealing_clicks(window):
    window.new_part()
    ready(window)
    view = window.viewport
    plane = ("plane", "XY")
    prop = view.datums["XY"].prop
    initial = prop.color, prop.opacity, prop.line_width
    row(window, plane)
    fill = window.preselection.actor
    assert not fill.pickable and 0 < fill.prop.opacity < .3
    assert prop.color.hex_rgb == HOVER and prop.line_width > initial[2]
    assert window.selected_support is None and not view.overlays
    capture(window, "plane")
    QApplication.sendEvent(window.tree.viewport(), QEvent(QEvent.Type.Leave))
    assert (prop.color, prop.opacity, prop.line_width) == initial
    assert "preselected_plane" not in view.renderer.actors
    view.set_view("top")
    pos = view.qt_position([11.8, 7, 0])
    move(view, pos)
    assert window.tree.preselected == plane
    click(view, pos)
    assert window.selected_support == {"plane": "XY"} and view.overlays
    assert window.preselection.hovered is None
    click(view, (10, 10))
    assert window.selected_support is None and not view.overlays
    for mode in ("face", "edge", "point"):
        window.mode_combo.setCurrentIndex(window.mode_combo.findData(mode))
        move(view, pos)
        assert window.preselection.hovered is None
        click(view, pos)
        assert window.selected_support is None
    window.start_sketch()
    assert view.mode == "face"
    click(view, pos)
    assert window.state == "Sketcher" and window.panel.sketch["support"] == {"plane": "XY"}
    window.cancel_command()
    assert view.mode == "point"


def test_edge_preselection_navigation_and_feature_exclusion(window):
    view = window.viewport
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("edge"))
    pos = view.qt_position([100, 30, 10])
    move(view, pos)
    edge = view.pick(*pos)
    assert edge and window.preselection.hovered == ("edge", edge.index)
    assert not window.preselection.actor.pickable
    assert window.tree.preselected == ("feature", window.history.document.features[0]["id"])
    assert view.selection is None
    QTest.mousePress(view, Qt.MouseButton.MiddleButton, pos=QPoint(400, 300))
    assert window.preselection.hovered is None and window.preselection.actor is None
    move(view, pos)
    assert window.preselection.hovered is None
    QTest.mouseRelease(view, Qt.MouseButton.MiddleButton, pos=QPoint(400, 300))
    pos = view.qt_position([100, 30, 10])
    click(view, pos)
    assert view.selection == edge
    move(view, pos)
    assert window.preselection.actor is None and view.highlight_actor is not None
    window.start_feature("Pad")
    move(view, pos)
    assert window.preselection.hovered is None


def test_invalid_support_has_reason_and_does_not_select(window):
    view = window.viewport
    # Keep the curved wall and a nearby valid top face both visible.
    view.set_rotation_center(*view.qt_position([85, 45, 10]))
    view.camera.parallel_scale = 14
    view.redraw()
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("edge"))
    window.start_sketch()
    assert view.mode == "face"
    offset = 3 / np.sqrt(2)
    hole = view.qt_position([90 - offset, 50 - offset, 9.5])
    move(view, hole)
    face = view.pick(*hole)
    assert not view.snapshot["faces"][face.index]["planar"]
    assert window.tree.preselected == ("feature", window.history.document.features[1]["id"])
    assert view.cursor().shape() == Qt.CursorShape.ForbiddenCursor
    assert "planar" in window.statusBar().currentMessage()
    assert np.all(view.surface.cell_data["colors"][view.data.face_ids == face.index] == QColor(UNAVAILABLE).getRgb()[:3])
    capture(window, "support")
    click(view, hole)
    assert view.selection is None and window.panel is None and window.state == "AwaitSupport"
    pos = view.qt_position([85, 45, 10])
    move(view, pos)
    assert view.cursor().shape() != Qt.CursorShape.ForbiddenCursor
    click(view, pos)
    assert window.state == "Sketcher" and window.preselection.hovered is None
    window.cancel_command()
    assert view.mode == window.mode_combo.currentData() == "edge"


def test_support_requires_a_unique_planar_tag():
    face = {"feature": 3, "role": 2, "planar": True}
    assert not support_error({"faces": [face]}, face)
    assert "ambiguous" in support_error({"faces": [face, dict(face)]}, face)
    face["role"] = 0
    assert "ambiguous" in support_error({"faces": [face]}, face)


def test_all_prioritizes_real_corners_then_edges_then_faces(window):
    view = window.viewport
    assert view.mode == "all" and view.point_markers is None
    corner = view.qt_position([100, 60, 10])
    move(view, corner)
    point = view.pick(*corner)
    assert point.kind == "point" and window.preselection.hovered == ("point", point.index)
    assert window.tree.preselected == ("body", 0) and not window.tree.currentItem()
    actor = window.preselection.actor
    assert not actor.pickable and actor.prop.color.hex_rgb == HOVER
    assert "X 100.000    Y 60.000    Z 10.000 mm" in window.statusBar().currentMessage()
    capture(window, "corner")
    click(view, corner)
    assert view.selection == point and not view.highlight_actor.pickable
    assert np.array_equal(view.highlight_actor.prop.color.int_rgb, SELECTED_COLOR)
    assert window.tree.currentItem() is window.items["body", 0]
    assert not window.delete_action.isEnabled() and window.selected_support is None
    assert f"Point {point.index + 1} / PartBody" in window.selection_label.text()
    QApplication.processEvents()  # Let the status bar allocate space for all three coordinates.
    assert window.selection_label.width() >= window.selection_label.sizeHint().width()
    capture(window, "corner-selected")
    for xyz, expected in [([100, 30, 10], "edge"), ([50, 30, 10], "face")]:
        pos = view.qt_position(xyz)
        move(view, pos)
        assert window.preselection.hovered[0] == expected
        click(view, pos)
        assert view.selection.kind == expected
        capture(window, "all-" + expected)
    assert window.selected_support["role"] == 2
    assert not window.history.undo_stack and not window.history.dirty


def test_corners_take_precedence_over_datums_and_follow_the_camera(window):
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 20)])
    doc.add_feature("Pad", profile["id"], length=5, reverse=True)
    window._reset(doc)
    ready(window)
    view = window.viewport
    view.set_view("top")
    pos = view.qt_position([0, 0, 0])
    assert view.pick_datum(*pos)
    for xyz, kind in [([0, 0, 0], "point"), ([8, 0, 0], "edge"), ([8, 7, 0], "plane")]:
        cursor = view.qt_position(xyz)
        move(view, cursor)
        assert window.preselection.hovered[0] == kind
        click(view, cursor)
        if kind == "plane":
            assert window.selected_support == {"plane": "XY"}
        else:
            assert view.selection.kind == kind
    view.rotate(15, 20)
    view.pan(30, 40)
    cursor = view.qt_position([40, 20, 0])
    click(view, cursor)
    assert view.selection.kind == "point"
    assert np.allclose(view.data.corner_points[view.selection.index], [40, 20, 0])


def test_point_filter_visibility_hit_radius_and_mode_restore(window):
    view = window.viewport
    modes = window.mode_combo
    modes.setCurrentIndex(modes.findData("point"))
    assert view.point_markers is not None and not view.point_markers.pickable
    capture(window, "point-mode")
    click(view, view.qt_position([100, 60, 10]))
    QApplication.processEvents()
    assert view.selection.kind == "point" and view.point_markers is not None
    capture(window, "point-chosen")
    view.set_view("top")
    # Explicit Point exposes both the rim endpoint and the center. The
    # upper end must win even though the lower end projects to the same pixel.
    for xyz in ([13, 10, 10], [10, 10, 10]):
        pos = view.qt_position(xyz)
        move(view, pos)
        assert window.preselection.hovered[0] == "point"
        click(view, pos)
        assert view.selection.kind == "point"
        assert np.allclose(view.data.corner_points[view.selection.index], xyz)
    modes.setCurrentIndex(modes.findData("all"))
    click(view, view.qt_position([13, 10, 10]))
    assert view.selection.kind == "edge"
    modes.setCurrentIndex(modes.findData("point"))
    for xyz in ([100, 30, 10], [50, 30, 10]):
        pos = view.qt_position(xyz)
        move(view, pos)
        assert window.preselection.hovered is None
        click(view, pos)
        assert view.selection is None
    for zoom in (0., -.35):
        view.zoom(zoom)
        x, y = view.qt_position([100, 60, 10])
        assert view.pick(x + 7.5, y) is None
        # An off-model cursor may still hit the nearest visible corner.
        hit = view.pick(x + 6.5, y)
        assert hit.kind == "point" and np.allclose(view.data.corner_points[hit.index], [100, 60, 10])
    click(view, (x, y))
    assert view.selection == hit
    window.start_sketch()
    assert window.state == "AwaitSupport" and view.mode == "face"
    assert view.point_markers is view.highlight_actor is None
    click(view, view.qt_position([50, 30, 10]))
    assert window.state == "Sketcher"
    window.cancel_command()
    assert view.mode == "point" and view.point_markers is not None
    assert not view.select(hit)
    modes.setCurrentIndex(modes.findData("edge"))
    assert view.point_markers is None
    assert view.pick(*view.qt_position([100, 60, 10])).kind == "edge"
    view.set_view("iso")
    click(view, view.qt_position([100, 30, 10]))
    assert view.selection.kind == "edge"
    capture(window, "edge-mode")
    modes.setCurrentIndex(modes.findData("face"))
    click(view, view.qt_position([99.9, 59.9, 10]))
    assert view.selection.kind == "face"
    capture(window, "face-mode")


def test_point_occlusion_across_bodies_and_after_undo(window):
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(20, 20, 60, 40)])
    doc.add_feature("Pad", base["id"], length=10)
    owner = doc.add_body()["id"]
    inner = doc.add_sketch({"plane": "XY"}, [rectangle(30, 30, 30, 20)], body_id=owner)
    doc.add_feature("Pad", inner["id"], length=5)
    window._reset(doc)
    ready(window)
    view = window.viewport
    view.set_view("top")
    pos = view.qt_position([60, 50, 5])
    assert view.pick(*pos).kind == "face"
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("point"))
    assert view.pick(*pos) is None
    window.toggle_body(0)
    click(view, pos)
    old = view.selection
    assert old.kind == "point" and view.data.point_body_ids[old.index] == owner
    assert "Body.2" in window.selection_label.text() and window.active_body_id == 0
    assert window.tree.currentItem() is window.items["body", owner]
    QTest.keyClick(window.tree, Qt.Key.Key_Delete)
    assert window.delete_dialog is None
    window.toggle_body(owner)
    assert view.data is None and view.point_markers is None and view.pick(*pos) is None
    window.toggle_body(owner)
    assert not view.select(old)
    click(view, view.qt_position([60, 50, 5]))
    old = view.selection
    window.insert_body()
    window.undo()
    assert view.selection is None and not view.select(old) and view.point_markers is not None
    window.redo()
    assert not view.select(old)


def test_visible_sketch_beats_coincident_corner_in_all_only(window):
    doc = sample_document()
    sid = doc.add_sketch({"feature": doc.features[0]["id"], "role": 2},
                         [rectangle(75, 30, 25, 30)])["id"]
    window._reset(doc)
    ready(window)
    view = window.viewport
    view.set_view("top")
    corner = view.qt_position([100, 60, 10])
    move(view, corner)
    assert window.preselection.hovered == ("sketch", sid)
    click(view, corner)
    assert window.selected_key == ("sketch", sid)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("point"))
    click(view, corner)
    assert view.selection.kind == "point" and window.selected_key is None
    QTest.mouseDClick(view, Qt.MouseButton.LeftButton, pos=QPoint(*map(round, corner)))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=QPoint(*map(round, corner)))
    assert window.state == "Idle" and view.selection.kind == "point"
