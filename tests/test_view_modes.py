"""Viewport regression tests with the actual CAD mesh, pickers and frame buffer."""

import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.chrome import VIEW_MODES
from watcad.document import PartDocument, circle, sample_document
from watcad.external import topology_key
from gui_helpers import sample_window


def ready(window):
    deadline = time.monotonic() + 60
    while window.busy or window.history is None or getattr(window.panel, "solving", False):
        assert time.monotonic() < deadline, window.statusBar().currentMessage()
        QTest.qWait(10)
    QApplication.processEvents()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["watcad-view-modes"])
    win = sample_window()
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


def frame(view, name=None):
    filename = None
    if name and (directory := os.environ.get("WATCAD_GUI_ARTIFACTS")):
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        filename = path / f"view-{name}.png"
    view.redraw()
    return view.screenshot(filename, return_img=True)


def pixel(image, view, point):
    x, y, _ = view.display_position(point).round().astype(int)
    y = image.shape[0] - 1 - y
    return np.median(image[y-3:y+4, x-3:x+4, :3], axis=(0, 1))


def test_face_alpha_changes_only_its_pixels_and_respects_depth(window):
    w, v, bar = window, window.viewport, window.appearance
    top = (50, 30, 10)
    sides = [(100, 30, 5), (50, 60, 5)]
    face = v.pick(*v.qt_position(top), "face")
    key = topology_key(v.snapshot, "face", face.index)
    bottom = next(i for i in range(len(v.snapshot["faces"]))
                  if np.allclose(v.data.points[v.data.triangles[v.data.face_ids == i], 2], 0))
    bottom_key = topology_key(v.snapshot, "face", bottom)
    bar.apply({"color": "#fa2f2f"}, (bottom_key,))
    original = frame(v, "opacity-0")
    for transparency in (50, 100):
        v.select(face)
        assert bar.targets() == (key,)
        bar.slider.setSliderDown(True)
        bar.slider.setValue(transparency)
        preview = frame(v)
        bar.slider.setSliderDown(False)
        mask = v.data.face_ids == face.index
        assert np.all(v.surface.cell_data["colors"][mask, 3] == round(255 * (100 - transparency) / 100))
        assert np.array_equal(v.layers.opaque_mask, ~mask)
        assert v.layers.translucent.visibility == (transparency == 50)
        assert v.layers.opaque.HasOpaqueGeometry()
        v.select(None)
        result = frame(v, f"opacity-{transparency}")
        for image in (preview, result):
            for side in sides:
                np.testing.assert_allclose(pixel(image, v, side), pixel(original, v, side), atol=1)
            assert pixel(image, v, top)[0] > pixel(original, v, top)[0] + 20
        assert v.pick(*v.qt_position(top)) == face
        assert w.history.document.appearance == {key: {"transparency": transparency},
                                                  bottom_key: {"color": "#fa2f2f"}}
    assert len(w.history.undo_stack) == 3
    w.undo()
    assert v.layers.translucent.visibility
    w.redo()
    assert not v.layers.translucent.visibility
    bar.apply(None, (key,))
    assert w.history.document.appearance == {bottom_key: {"color": "#fa2f2f"}}
    np.testing.assert_allclose(pixel(frame(v), v, top), pixel(original, v, top), atol=1)


def test_fully_transparent_shape_stays_in_pick_range(window):
    v = window.viewport
    v.set_view("right")
    v.set_render_style("shading")
    pos = v.qt_position((100, 30, 5))
    right = v.pick(*pos)
    assert right.kind == "face"
    window.appearance.apply({"transparency": 100}, (("body", 0),))
    v.fit()
    assert not v.layers.opaque.visibility and not v.layers.translucent.visibility
    assert v.pick(*pos) == right and v.pick_surface(*pos)[1][0] == pytest.approx(100)


def test_rotating_long_pad_keeps_front_cap_visible_and_pickable(window):
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 100)])
    doc.add_feature("Pad", profile["id"], length=1000)
    window._reset(doc)
    ready(window)
    v = window.viewport
    window.appearance.apply({"color": "#0433ff"}, (("body", 0),))
    # Zooming out after a long extrusion changes scale, not camera distance.
    pivot = (0, 0, 450)
    v.camera_position = [(200, 0, 450), pivot, (0, -1, 0)]
    v.rotation_center = np.array(pivot, dtype=float)
    v.camera.parallel_scale = 600
    v.redraw()
    assert v.camera.distance == pytest.approx(200)
    v.rotate(-60, 0)

    np.testing.assert_allclose(v.camera.direction, (-np.sqrt(.75), 0, -.5), atol=1e-10)
    np.testing.assert_allclose(v.camera.focal_point, pivot)
    np.testing.assert_allclose(v.rotation_center, pivot)
    assert v.camera.parallel_scale == 600
    depths = (v.data.points - v.camera.position) @ v.camera.direction
    near, far = v.camera.clipping_range
    assert near < depths.min() < depths.max() < far
    tip = (0, 0, 1000)
    pose = tuple(v.camera_position)
    frame(v, "long-pad")
    assert tuple(v.camera_position) == pose
    np.testing.assert_allclose(v.pick_surface(*v.qt_position(tip))[1], tip, atol=1e-6)


def test_zoomed_out_part_behind_camera_recovers_on_first_redraw(window):
    v = window.viewport
    # A distant pivot can put the entire part behind the camera. Use the
    # stricter near-plane tolerance VTK chooses for lower depth precision.
    v.renderer.SetNearClippingPlaneTolerance(.01)
    v.camera_position = [(-2000, 30, 5), (-2200, 30, 5), (0, 0, 1)]
    v.camera.parallel_scale = 10000
    v.redraw()
    center = (100, 30, 5)
    np.testing.assert_allclose(v.pick_surface(*v.qt_position(center))[1], center, atol=1e-6)
    assert v.camera.parallel_scale == 10000
    assert v.camera.focal_point == (-2200, 30, 5)


def test_modes_do_not_change_properties_or_camera(window):
    doc = sample_document()
    other = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [], body_id=other)
    profile.update(sk.normalize(profile))
    sk.add_arc(profile, [73, -18], 10, -np.pi / 2, np.pi / 2)
    sk.add_line(profile, [73, -8], [27, -8], auto=False)
    sk.add_arc(profile, [27, -18], 10, np.pi / 2, 3 * np.pi / 2)
    sk.add_line(profile, [27, -28], [73, -28], auto=False)
    doc.add_feature("Pad", profile["id"], length=21)
    window._reset(doc)
    ready(window)
    v = window.viewport
    pose = tuple(v.camera_position)
    generation = v.generation
    smooth = v.data.edge_seam | v.data.edge_tangent
    assert smooth.sum() == 8
    for name in VIEW_MODES:
        v.set_render_style(name)
        assert tuple(v.camera_position) == pose and v.generation == generation
        assert v.body_actor.visibility == (name != "wireframe")
        assert v.edge_actor.visibility == (name != "shading")
        assert v.edge_actor.prop.line_width == (1 if name == "soft" else 2)
        colors = v.edge_actor.mapper.dataset.cell_data["colors"]
        if name == "soft":
            assert np.all(colors > v.base_edges)
        elif name == "half":
            assert np.all(colors[smooth] > v.base_edges[smooth])
            np.testing.assert_array_equal(colors[~smooth], v.base_edges[~smooth])
        elif name == "sharp":
            assert np.all(colors[smooth, 3] == 0)
            assert np.all(colors[~smooth, 3] == 255)
        elif name == "wireframe":
            assert np.all(colors == [213, 233, 244])
        else:
            np.testing.assert_array_equal(colors, v.base_edges)
        assert (v.hidden_lines.actor is not None) == (name == "hidden")
        frame(v, name)
    assert not window.history.dirty and not window.history.undo_stack
    hit = v.pick(*v.qt_position((50, 30, 10)), "face")
    v.select(hit)
    window.appearance.apply({"transparency": 50, "color": "#33aabb"})
    properties = window.history.document.appearance.copy()
    for mode in ("edges", "hidden", "wireframe", "half"):
        v.set_render_style(mode)
        assert v.selection == hit
        assert np.all(v.base_colors[v.data.face_ids == hit.index] == [51, 170, 187, 128])
        assert np.all(v.base_colors[v.data.face_ids != hit.index, 3] == 255)
        assert window.history.document.appearance == properties
        assert len(window.history.undo_stack) == 1
    window.undo()
    assert v.render_style == "half" and not window.history.document.appearance
    window.redo()
    assert v.render_style == "half" and window.history.document.appearance == properties


def test_wireframe_uses_contrasting_defaults_and_preserves_overrides(window):
    v, bar = window.viewport, window.appearance
    v.set_render_style("half")
    seams = v.edge_colors[v.data.edge_seam].copy()
    bar.apply({"color": "#ee0022"}, (topology_key(v.snapshot, "face", 0),))
    np.testing.assert_array_equal(v.edge_colors[v.data.edge_seam], seams)
    idx, key = next((i, k) for i, k in enumerate(v.snapshot["topology_keys"]["edge"]) if k)
    bar.apply({"color": "#14212a", "transparency": 20}, (key,))
    v.set_render_style("wireframe")
    assert np.all(v.edge_colors[idx] == [20, 33, 42, 204])
    assert np.all(np.delete(v.edge_colors, idx, axis=0) == [213, 233, 244, 255])
    bar.apply({"color": "#ff9988"}, (("body", 0),))
    assert np.all(v.edge_colors[idx] == [20, 33, 42, 204])
    assert np.all(np.delete(v.edge_colors, idx, axis=0) == [255, 153, 136, 255])
    v.set_render_style("edges")
    assert np.array_equal(v.edge_colors, v.base_edges)


def test_pick_through_in_wireframe_and_hidden_filters(window):
    v = window.viewport
    # Isometric projects a hole center onto the rear corner. Confirm that
    # the front center wins, then separate them to test real occlusion.
    front = v.pick(*v.qt_position((0, 0, 0)), "point")
    assert np.allclose(v.data.corner_points[front.index], (10, 10, 10))
    v.rotate(35, 0)
    interior = v.qt_position((50, 30, 10))
    far_edge = v.qt_position((50, 0, 0))
    far_point = v.qt_position((0, 0, 0))
    face = v.pick(*interior)
    assert face.kind == "face"
    assert v.pick(*far_edge, "edge") is None and v.pick(*far_point, "point") is None
    v.set_render_style("shading")
    assert v.pick(*v.qt_position((99.9, 30, 10))).kind == "face"
    assert v.pick(*v.qt_position((100, 30, 10)), "edge").kind == "edge"
    for mode in ("hidden", "wireframe"):
        v.set_render_style(mode)
        assert v.pick(*interior, "face") == face
        assert v.pick(*interior) == (None if mode == "wireframe" else face)
        edge, point = v.pick(*far_edge, "edge"), v.pick(*far_point, "point")
        assert np.allclose(v.data.edges[edge.index].mean(axis=0), (50, 0, 0))
        assert np.allclose(v.data.corner_points[point.index], (0, 0, 0))
        if mode == "wireframe":
            assert v.pick(*far_edge) == edge and v.pick(*far_point) == point
        else:
            assert v.pick(*far_edge).kind == v.pick(*far_point).kind == "face"
            assert v.hidden_lines.actor.GetVisibility()
            assert not v.hidden_lines.actor.GetPickable()
        for hit in (edge, point, face):
            v.select(hit)
            assert v.selection == hit
        v.select(None)
    window.start_sketch()
    assert window.state == "AwaitSupport"
    assert window.preselection._pick(*interior) == ("face", face.index)
    window.preselection.click(*interior)
    ready(window)
    assert window.state == "Sketcher" and v.render_style == "wireframe"
    for style in VIEW_MODES:
        v.set_render_style(style)
        v.rotate(5, 4)
        v.pan(3, 5)
        v.zoom(.04)
        assert v.sketch_editor is window.panel
    window.escape()
    assert v.render_style == "wireframe"


def test_hidden_preview_and_new_part_keep_mode(window):
    v = window.viewport
    v.set_render_style("hidden")
    pocket = window.history.document.features[-1]
    window.start_feature("Pocket", pocket["id"])
    window.panel.preview.click()
    ready(window)
    assert window.preview_active and v.render_style == "hidden"
    assert v.hidden_lines.actor and v.selected_cells.any()
    v.set_render_style("wireframe")
    assert window.preview_active and v.layers.outlines
    window.escape()
    ready(window)
    assert v.render_style == "wireframe" and not window.preview_active
    v.set_render_style("hidden")
    window.new_part()
    ready(window)
    plate = v
    v = window.viewport
    assert plate is not v and plate.data is not None
    assert v.data is None and v.hidden_lines.actor is None and v.render_style == "hidden"
    for name in VIEW_MODES:
        v.set_render_style(name)
        assert v.render_style == plate.render_style == name
