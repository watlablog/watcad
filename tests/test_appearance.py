"""Graphic Properties in the actual desktop workbench."""

import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from watcad import sketch as sk
from watcad.document import PartDocument
from watcad.external import topology_key
from watcad.sketchcanvas import HOVER
from watcad.ui import ViewerWindow
from watcad.viewdata import Selection
from watcad.viewport import BODY_COLOR, SELECTED_COLOR


def ready(window):
    end = time.monotonic() + 60
    while window.busy or not window.history or getattr(window.panel, "solving", False):
        assert time.monotonic() < end, window.statusBar().currentMessage()
        QTest.qWait(15)
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-appearance"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


def capture(window, name):
    if directory := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        assert window.grab().save(str(path / f"graphics-{name}.png"))


def reset_menu():
    QApplication.processEvents()
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, QMenu)
    action = next(a for a in menu.actions() if a.text() == "Reset Property")
    assert action.isEnabled()
    menu.hide()
    action.trigger()
    QApplication.processEvents()


def test_body_slider_one_undo_and_tree_reset(window):
    w, view, bar = window, window.viewport, window.appearance
    assert bar.toolbar.isVisible() and not bar.color.isEnabled()
    bar.target.setCurrentIndex(bar.target.findData(0))
    assert bar.color.isEnabled()
    snapshot = w.history.snapshot
    bar.slider.setSliderDown(True)
    for value in (10, 20, 40):
        bar.slider.setValue(value)
        assert not w.history.undo_stack
        assert np.all(view.base_colors[:, 3] == round(255 * (100-value)/100))
    bar.slider.setSliderDown(False)
    assert len(w.history.undo_stack) == 1 and w.history.snapshot is snapshot
    assert w.history.document.appearance[("body", 0)] == {"transparency": 40}
    next(a for a in bar.color.menu().actions() if a.text() == "Blue").trigger()
    assert np.all(view.base_colors == [61, 130, 224, 153])
    capture(w, "body")
    item = w.items["body", 0]
    w.tree.setCurrentItem(item)
    w.part_tree.menu(w.tree.visualItemRect(item).center())
    reset_menu()
    assert not w.history.document.appearance
    assert np.all(view.base_colors == BODY_COLOR)
    w.undo()
    assert np.all(view.base_colors == [61, 130, 224, 153])
    w.redo()
    assert np.all(view.base_colors == BODY_COLOR)


def test_faces_hover_clear_and_transparent_pick_context(window):
    w, view, bar = window, window.viewport, window.appearance
    view.set_view("top")
    pos = QPoint(*map(round, view.qt_position([50, 30, 10])))
    hit = view.pick(pos.x(), pos.y(), "face")
    view.select(hit)
    mask = view.data.face_ids == hit.index
    key = topology_key(view.snapshot, hit.kind, hit.index)
    assert bar.targets() == (key,)
    bar.apply({"color": "#ff4400", "transparency": 100})
    assert np.all(view.surface.cell_data["colors"][mask] == [*SELECTED_COLOR, 0])
    assert len(view.layers.outlines) == 1
    view.select(None)
    assert np.all(view.surface.cell_data["colors"][mask] == [255, 68, 0, 0])
    assert view.pick(pos.x(), pos.y(), "face") == hit
    w.preselection._hover(("face", hit.index))
    assert np.all(view.surface.cell_data["colors"][mask] == [*QColor(HOVER).getRgb()[:3], 0])
    assert len(view.layers.outlines) == 1
    w.preselection.clear()
    assert not view.layers.outlines
    assert np.all(view.surface.cell_data["colors"][mask] == [255, 68, 0, 0])
    QTest.mousePress(view, Qt.MouseButton.MiddleButton, pos=pos)
    QTest.mouseClick(view, Qt.MouseButton.RightButton, pos=pos)
    QTest.mouseRelease(view, Qt.MouseButton.MiddleButton, pos=pos)
    assert not QApplication.activePopupWidget()
    QTest.mouseClick(view, Qt.MouseButton.RightButton, pos=pos)
    reset_menu()
    assert not w.history.document.appearance


def test_edge_and_corner_properties(window):
    view, bar = window.viewport, window.appearance
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("point"))
    for kind in ("edge", "point"):
        index = next(i for i, k in enumerate(view.snapshot["topology_keys"][kind]) if k)
        view.select(Selection(view.generation, kind, index))
        bar.apply({"color": "#e055ee", "transparency": 20})
        view.select(None)
        actor = view.edge_actor if kind == "edge" else view.point_markers
        colors = actor.mapper.dataset.cell_data["colors"]
        assert np.all(colors[index] == [224, 85, 238, 204])
        assert np.count_nonzero(colors[:, 3] == 204) == 1
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("all"))
    marker = view.point_markers.mapper.dataset
    assert marker.n_points == 1
    assert marker.points[0] == pytest.approx(view.data.corner_points[index])
    assert marker.cell_data["colors"].tolist() == [[224, 85, 238, 204]]
    view.select(Selection(view.generation, "point", index))
    bar.apply(None)
    assert view.point_markers is None


def test_mixed_3d_graphics_and_context_reset_are_each_one_edit(window):
    w, view, bar = window, window.viewport, window.appearance
    view.set_view("top")
    sid = w.history.document.sketches[1]["id"]
    w.sketch_display.toggle(sid)

    def click(xyz, modifier=Qt.KeyboardModifier.ControlModifier):
        pos = QPoint(*map(round, view.qt_position(xyz)))
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, modifier, pos)
        QApplication.processEvents()
        return pos

    bar.target.setCurrentIndex(bar.target.findData(0))
    click([-7, 7, 0], Qt.KeyboardModifier.NoModifier)
    assert w.selected_key == ("plane", "XY")
    assert not bar.targets() and not bar.color.isEnabled()

    face = click([50, 30, 10])
    bar.apply({"color": "#12468a", "transparency": 25})
    click([50, 0, 10])
    click([100, 60, 10])
    click([13, 10, 10])
    keys = bar.targets()
    assert [key[0] for key in keys] == ["face", "edge", "point", "sketch"]
    assert keys[-1] == ("sketch", sid)
    assert bar.color.text() == bar.percent.text() == "Mixed"

    next(a for a in bar.color.menu().actions() if a.text() == "Blue").trigger()
    colored = w.history.document
    assert len(w.history.undo_stack) == 2
    assert set(colored.appearance) == set(keys)
    assert all(value["color"] == "#3d82e0" for value in colored.appearance.values())
    assert bar.color.text() == "Color" and bar.percent.text() == "Mixed"
    bar.slider.setSliderDown(True)
    for transparency in (30, 40):
        bar.slider.setValue(transparency)
        assert w.history.document is colored
    bar.slider.setSliderDown(False)
    styled = w.history.document
    assert len(w.history.undo_stack) == 3
    assert styled.appearance == {key: {"color": "#3d82e0", "transparency": 40} for key in keys}
    assert bar.targets() == keys

    QTest.mouseClick(view, Qt.MouseButton.RightButton, pos=face)
    reset_menu()
    assert not w.history.document.appearance and len(w.history.undo_stack) == 4
    w.undo()
    assert w.history.document == styled
    w.undo()
    assert w.history.document == colored
    w.undo()
    assert w.history.document.appearance == {keys[0]: {"color": "#12468a", "transparency": 25}}


def test_body_in_sketch_local_history_cancel_and_empty_exit(window):
    w, view, bar = window, window.viewport, window.appearance
    w._open_sketch({"plane": "XY"})
    ready(w)
    assert view.body_actor.prop.opacity == view.edge_actor.prop.opacity == 1
    assert np.all(view.base_colors == BODY_COLOR)
    bar.target.setCurrentIndex(bar.target.findData(0))
    bar.percent.setValue(60)
    assert np.all(view.base_colors[:, 3] == 102)
    assert not w.history.document.appearance
    capture(w, "sketcher")
    w.undo()
    assert np.all(view.base_colors == BODY_COLOR)
    w.redo()
    assert np.all(view.base_colors[:, 3] == 102)
    w.cancel_command()
    assert np.all(view.base_colors == BODY_COLOR)
    w._open_sketch({"plane": "XY"})
    bar.target.setCurrentIndex(bar.target.findData(0))
    bar.percent.setValue(30)
    w.finish_sketch()
    assert w.panel is None and len(w.history.document.sketches) == 2
    assert w.history.document.appearance[("body", 0)] == {"transparency": 30}


def test_sketch_line_and_point_mixed_selection_and_3d_colors(window):
    w, view, bar = window, window.viewport, window.appearance
    doc = PartDocument()
    profile = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    line = sk.add_line(profile, [20, 10], [40, 16], auto=False)
    point = sk.endpoints(profile, line)[0]
    doc.sketches[0] = profile
    w._reset(doc)
    ready(w)
    w._open_sketch(None, profile["id"])
    ready(w)
    editor = w.panel
    editor.selection[:] = [line]
    editor.draw()
    bar.apply({"color": "#22ee44", "transparency": 50})
    editor.selection.append(point)
    editor.draw()
    assert bar.color.text() == "Mixed" and bar.percent.text() == "Mixed"
    bar.apply({"color": "#ff00cc"})
    assert editor.selection == [line, point]
    assert editor.sketch["appearance"][point] == {"color": "#ff00cc"}
    assert len(editor.session.undo_stack) == 2
    w.finish_sketch()
    assert w.panel is None and len(w.history.undo_stack) == 1
    sid = profile["id"]
    view.select(None)
    actor = w.sketch_display.actors[sid]
    assert actor.mapper.GetScalarVisibility()
    assert actor.mapper.dataset.cell_data["colors"].tolist() == [[255, 0, 204, 255], [255, 0, 204, 128]]
    w._open_sketch(None, sid)
    ready(w)
    xy = QPoint(*map(round, w.panel.screen([30, 13])))
    QTest.mouseClick(view, Qt.MouseButton.RightButton, pos=xy)
    reset_menu()
    assert "appearance" not in w.panel.sketch
    w.undo()
    assert set(w.panel.sketch["appearance"]) == {line, point}
    w.redo()
    w.finish_sketch()
    ready(w)
    assert "appearance" not in w.history.document.sketch(sid)


def colored_line_document():
    doc = PartDocument()
    profile = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    line = sk.add_line(profile, [2, 3], [12, 7], auto=False)
    endpoint = sk.endpoints(profile, line)[1]
    profile["appearance"] = {line: {"transparency": 35}, endpoint: {"color": "#11ee22"}}
    doc.sketches[0] = profile
    return doc, profile["id"]


@pytest.mark.parametrize("kind", ["body", "sketch"])
def test_tree_reset_enabled_by_descendant_only_removes_styled_marker(window, kind):
    doc, sid = colored_line_document()
    window._reset(doc)
    ready(window)
    display = window.sketch_display
    assert display.actors[sid].mapper.dataset.n_verts == 1
    item = window.items[kind, 0 if kind == "body" else sid]
    window.tree.setCurrentItem(item)
    window.part_tree.menu(window.tree.visualItemRect(item).center())
    reset_menu()
    assert "appearance" not in window.history.document.sketch(sid)
    assert display.actors[sid].mapper.dataset.n_verts == 0
    assert len(window.history.undo_stack) == 1
    window.undo()
    assert window.history.document == doc
    assert display.actors[sid].mapper.dataset.n_verts == 1
    window.redo()
    assert display.actors[sid].mapper.dataset.n_verts == 0


def test_reset_from_empty_sketch_keeps_sibling_color_changes_local_until_exit(window):
    doc, sid = colored_line_document()
    window._reset(doc)
    ready(window)
    for cancel in (True, False):
        window._open_sketch({"plane": "XY"})
        ready(window)
        item = window.items["body", 0]
        window.part_tree.menu(window.tree.visualItemRect(item).center())
        reset_menu()
        assert not window.appearance._reset_targets([("body", 0)])
        assert window.history.document == doc
        window.undo()
        assert len(window.appearance._reset_targets([("body", 0)])) == 2
        window.redo()
        if cancel:
            window.cancel_command()
            assert window.history.document == doc and not window.history.undo_stack
        else:
            window.finish_sketch()
            assert window.panel is None and len(window.history.document.sketches) == 1
            assert "appearance" not in window.history.document.sketch(sid)
            window.undo()
            assert window.history.document == doc


def test_body_reset_clears_all_modified_3d_elements_with_one_undo(window):
    snapshot = window.history.snapshot
    keys = [next(k for k in snapshot["topology_keys"][kind] if k)
            for kind in ("face", "edge", "point")]
    keys += [("sketch", s["id"]) for s in window.history.document.sketches]
    window.appearance.apply({"color": "#22bb88", "transparency": 50}, keys)
    before = window.history.document
    assert set(before.appearance) == set(keys)
    capture(window, "children")
    item = window.items["body", 0]
    window.tree.setCurrentItem(item)
    window.part_tree.menu(window.tree.visualItemRect(item).center())
    reset_menu()
    assert not window.history.document.appearance
    assert window.history.snapshot is snapshot
    assert window.viewport.point_markers is None
    # Drop the orange selection highlight so the restored material is visible.
    QTest.mouseClick(window.viewport, Qt.MouseButton.LeftButton, pos=QPoint(350, 50))
    QApplication.processEvents()
    assert np.all(window.viewport.base_colors == BODY_COLOR)
    capture(window, "after-reset")
    window.undo()
    assert window.history.document == before
