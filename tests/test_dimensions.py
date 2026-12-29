"""Interactive dimensions can be exercised without a VTK window or a worker."""

from copy import deepcopy
import math
from unittest.mock import Mock

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.dimensions import DimensionController
from watcad.sketchprojection import SketchProjection


@pytest.fixture
def editor():
    sketch = sk.normalize({"entities": []})
    editor = Mock(sketch=sketch, selection=[], hover=None, input=None, label_hits=[],
                  preselection=None, problem=[], show_constraints=True, show_dimensions=True)
    projection = SketchProjection([320, 270], [8, 0], [0, -8])
    editor.screen, editor.unproject = projection.screen, projection.unproject
    editor.hit.return_value = None
    editor.relations.reason = ""
    editor.dimensions = DimensionController(editor)
    return editor


def test_point_dimension_projection_follows_cursor_and_commits_only_on_click(editor):
    d = editor.dimensions
    editor.selection[:] = [sk.point(editor.sketch, [1, 2]), sk.point(editor.sketch, [4, 6])]
    before = deepcopy(editor.sketch)
    d.begin("dimension")
    for cursor, kind, value in (([2, 3], "distance", 5), ([7, 4], "dy", 4), ([2, 9], "dx", 3)):
        assert d.pointer("hover", cursor, False)
        assert d.preview["kind"] == kind and d.preview["value"] == pytest.approx(value)
        assert d.preview["label"] == cursor
        assert editor.sketch == before
        editor.apply.assert_not_called()
    d.pointer("release", [2, 9], False)
    assert not d.active
    candidate = editor.apply.call_args.args[0]
    assert editor.apply.call_args.kwargs["reject_redundant"]
    c, = candidate["constraints"]
    assert c["kind"] == "dx" and c["label"] == [2, 9] and c["value"] == 3
    assert sk.solve(candidate).success


def test_single_point_uses_origin_and_cancel_discards_preview(editor):
    d = editor.dimensions
    editor.selection[:] = [sk.point(editor.sketch, [-6, 5])]
    before = deepcopy(editor.sketch)
    d.begin("dimension")
    d.pointer("hover", [-3, 10], False)
    assert d.preview["refs"] == [sk.ORIGIN, editor.selection[0]]
    assert d.preview["value"] == -6
    d.cancel()
    assert not d.active and not d.numeric()
    editor.apply.assert_not_called()
    assert editor.sketch == before


@pytest.mark.parametrize("end, kind, value", [([5, 7], "distance", 5), ([2, 1], "angle", -90)])
def test_second_line_changes_preview_before_placement(editor, end, kind, value):
    d = editor.dimensions
    a = sk.add_line(editor.sketch, [2, 2], [6, 2], auto=False)
    b = sk.add_line(editor.sketch, [2, 7], end, auto=False)
    editor.selection[:] = [a]
    d.begin("dimension")
    assert d.preview["kind"] == "length" and d.preview["value"] == 4
    editor.hit.return_value = b
    d.pointer("release", [2, 7], False)
    assert d.preview["kind"] == kind and d.preview["value"] == pytest.approx(value)
    assert d.preview["refs"] == [a, b]
    editor.apply.assert_not_called()
    d.pointer("release", [7, 4], False)
    assert sk.solve(editor.apply.call_args.args[0]).success


def test_round_elements_and_numeric_override(editor):
    d = editor.dimensions
    circle = sk.add_circle(editor.sketch, [0, 0], 5)
    arc = sk.add_arc(editor.sketch, [10, 15], 6, 0, math.pi)
    editor.selection[:] = [circle]
    d.begin("dimension")
    assert d.preview["kind"] == "diameter" and d.preview["value"] == 10
    d.cancel()
    editor.selection[:] = [arc]
    d.begin("dimension")
    d.pointer("hover", [12, 30], False)
    assert d.numeric()
    fields, callback, title = editor.open_input.call_args.args
    assert fields == [("Value (mm)", 6)] and title == "Radius"
    with pytest.raises(sk.SketchError):
        callback({"Value (mm)": -2})
    assert d.active
    editor.apply.assert_not_called()
    callback({"Value (mm)": 8})
    c, = editor.apply.call_args.args[0]["constraints"]
    assert c["value"] == 8 and c["label"] == [12, 30]
    assert not d.active


def test_explicit_tools_validate_types_and_preserve_kind(editor):
    d = editor.dimensions
    line = sk.add_line(editor.sketch, [1, 2], [5, 2], auto=False)
    editor.selection[:] = [line]
    d.begin("radius")
    editor.show_error.assert_called_once()
    assert not d.active
    editor.selection[:] = [line, sk.point(editor.sketch, [3, -1])]
    d.begin("distance")
    d.pointer("hover", [3, 15], False)
    assert d.preview["kind"] == "distance" and d.preview["value"] == 3
    d.cancel()
    editor.selection[:] = [sk.ORIGIN, sk.point(editor.sketch, [3, -1])]
    d.begin("dy")
    d.pointer("hover", [3, 15], False)
    assert d.preview["kind"] == "dy" and d.preview["value"] == -1


def test_origin_first_and_circle_center_distance(editor):
    d = editor.dimensions
    circle = sk.add_circle(editor.sketch, [3, 4], 2)
    editor.selection[:] = [sk.ORIGIN]
    d.begin("dimension")
    assert not d.active
    editor.selection.append(circle)
    d.begin("dimension")
    d.pointer("hover", [1, 2], False)
    assert d.preview["refs"] == [sk.ORIGIN, *sk.endpoints(editor.sketch, circle)]
    assert d.preview["kind"] == "distance" and d.preview["value"] == 5


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-test"])


def test_annotation_layers_hit_boxes_and_manual_placement(editor, app):
    image = QImage(700, 540, QImage.Format.Format_ARGB32)
    d = editor.dimensions
    sketch = editor.sketch
    a, b, *_ = sk.add_rectangle(sketch, [-10, -8], [10, 8], dimensions=True)
    angle = sk.add_constraint(sketch, "angle", [a, b], 90, label=[6, -4])
    circle = sk.add_circle(sketch, [-22, 2], 5)
    sk.add_constraint(sketch, "diameter", [circle], 10)
    editor.selection[:] = [circle]
    d.begin("radius")
    d.pointer("hover", [-16, 12], False)
    cached = QPixmap(image.size())
    cached.fill(Qt.GlobalColor.transparent)
    with QPainter(cached) as painter:
        d.paint(painter)
        hits = list(editor.label_hits)
        assert len(hits) == len(sketch["constraints"])
        for i, (rect, _) in enumerate(hits):
            assert all(not rect.intersects(other) for other, _ in hits[:i])
        manual = next(rect for rect, ident in hits if ident == angle["id"])
        assert manual.center().toTuple() == pytest.approx(editor.screen([6, -4]))
        left, top, right, bottom = editor.label_bounds[angle["id"]]
        assert manual.left() < left < right < manual.right()
        assert manual.top() <= top < bottom <= manual.bottom()
    with QPainter(image) as painter:
        d.paint_overlay(painter, cached)
        assert editor.label_hits == hits
        editor.show_dimensions = False
        d.paint(painter)
        assert {i for _, i in editor.label_hits} == {c["id"] for c in sketch["constraints"] if "value" not in c}
        assert set(editor.label_bounds) == {i for _, i in editor.label_hits}
        editor.show_constraints = False
        editor.show_dimensions = True
        d.paint(painter)
        assert {i for _, i in editor.label_hits} == {c["id"] for c in sketch["constraints"] if "value" in c}
        assert set(editor.label_bounds) == {i for _, i in editor.label_hits}
    d.cancel()
    editor.tool = "Select"
    d.pointer("hover", [6, -4], False)
    assert "Double-click" in d.tooltip
    d.pointer("hover", [100, 80], False)
    assert not d.tooltip


def test_four_hole_sketch_stacks_projected_dimensions_without_mutation(editor, app):
    from watcad.document import sample_document
    sketch = sample_document().sketches[1]
    before = deepcopy(sketch)
    image = QImage(1024, 768, QImage.Format.Format_ARGB32)
    projection = SketchProjection([90, 590], [8, 0], [0, -8])
    editor.screen, editor.unproject = projection.screen, projection.unproject
    with QPainter(image) as painter:
        editor.dimensions.paint(painter, sketch)
    assert sketch == before
    centers = {i: r.center() for r, i in editor.label_hits}
    for kind, index in (("dx", 1), ("dy", 0)):
        levels = sorted(centers[c["id"]].toTuple()[index] for c in sketch["constraints"] if c["kind"] == kind)
        assert len(levels) == 4 and min(np.diff(levels)) >= 24


def test_dimension_gap_preserves_the_scene_and_masks_crossing_leaders(editor, app):
    # A second dimension's witness line goes through the first label.
    d, sketch = editor.dimensions, editor.sketch
    line = sk.add_line(sketch, [-24, 8], [24, 8], auto=False)
    sk.add_constraint(sketch, "length", [line], 48, label=[0, 0])
    cached = QPixmap(640, 540)
    cached.fill(Qt.GlobalColor.transparent)
    with QPainter(cached) as painter:
        d.paint(painter)
    rect, _ = editor.label_hits[0]
    before = cached.toImage()
    assert before.pixelColor(260, 270).alpha() > 0
    assert before.pixelColor(int(rect.left()) + 3, 270).alpha() == 0
    assert before.pixelColor(int(rect.left()) + 3, int(rect.top()) + 3).alpha() == 0
    witness = sk.add_line(sketch, [0, 14], [22, 14], auto=False)
    sk.add_constraint(sketch, "length", [witness], 22, label=[11, -12])
    cached.fill(Qt.GlobalColor.transparent)
    with QPainter(cached) as painter:
        d.paint(painter)
    after = cached.toImage()
    assert after.pixelColor(320, 230).alpha() > 0
    assert after.copy(rect.adjusted(4, 1, -4, -1).toRect()) == before.copy(rect.adjusted(4, 1, -4, -1).toRect())
    output = QImage(640, 540, QImage.Format.Format_ARGB32)
    output.fill(Qt.GlobalColor.transparent)
    with QPainter(output) as painter:
        d.paint_overlay(painter, cached, reserved=[QRectF(250, 260, 20, 20)])
    assert output.pixelColor(260, 270).alpha() == 0
    assert output.pixelColor(235, 270).alpha() > 0
    assert cached.toImage() == after


@pytest.mark.parametrize("h,v", [([6, 2], [-6, 4]), ([-6, 2], [6, 4])])
def test_tilted_dimension_geometry_and_initial_placement(editor, app, monkeypatch, h, v):
    from watcad import dimensions

    # A rolled view can project H+V to zero in one component.
    projection = SketchProjection([320, 270], h, v)
    editor.screen, editor.unproject = projection.screen, projection.unproject
    p = sk.point(editor.sketch, [20, 12])
    editor.selection[:] = [sk.ORIGIN, p]
    editor.dimensions.begin("dx")
    assert np.isfinite(editor.hover).all() and editor.hover[0] == pytest.approx(10)
    assert editor.dimensions.preview["value"] == 20
    tips = []
    monkeypatch.setattr(dimensions, "_arrow", lambda painter, tip, direction: tips.append(editor.unproject(tip)))
    line = sk.add_line(editor.sketch, [0, 0], [0, 10], auto=False)
    circle = sk.add_circle(editor.sketch, [0, 0], 5)
    for kind, refs, hv, expected in (
        ("dx", [sk.ORIGIN, p], [12, 25], [[0, 25], [20, 25]]),
        ("dy", [sk.ORIGIN, p], [20, 7], [[20, 0], [20, 12]]),
        ("diameter", [circle], [6, 8], [[-3, -4], [3, 4]]),
        ("angle", [sk.H_AXIS, line], [6, 8], [[10, 0], [0, 10]]),
    ):
        tips.clear()
        rect = QRectF(0, 0, 20, 10)
        rect.moveCenter(QPointF(*editor.screen(hv)))
        dimensions._dimension_lines(Mock(), editor.sketch, editor, {"kind": kind, "refs": refs}, rect)
        assert np.allclose(tips, expected)


def test_short_dimension_places_text_and_arrows_outside(editor, app, monkeypatch):
    from watcad import dimensions

    line = sk.add_line(editor.sketch, [0, 0], [1, 0], auto=False)
    sk.add_constraint(editor.sketch, "length", [line], 1)
    arrows = []
    monkeypatch.setattr(dimensions, "_arrow", lambda painter, tip, direction: arrows.append((tip, direction)))
    image = QImage(640, 540, QImage.Format.Format_ARGB32)
    with QPainter(image) as painter:
        editor.dimensions.paint(painter)
    assert arrows[0][1][0] < 0 < arrows[1][1][0]
    assert editor.label_hits[0][0].left() > arrows[1][0][0] + 7


def test_rejected_second_3d_witness_does_not_place_the_first_measure(editor):
    line = sk.add_line(editor.sketch, [0, 0], [15, 12], auto=False)
    editor.selection[:] = [line]
    editor.dimensions.begin("dimension")
    editor.relations.reason = "This circular edge is tilted."
    editor.dimensions.pointer("release", [8, 8], False)
    assert editor.dimensions.prompt() == editor.relations.reason
    assert editor.dimensions.active and editor.selection == [line]
    editor.apply.assert_not_called()
    editor.relations.reason = ""
    editor.dimensions.pointer("release", [12, 20], False)
    editor.apply.assert_called_once()
