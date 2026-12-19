"""Depth clipping, projected dash lengths and the hidden-edge overlay."""

from types import SimpleNamespace

import numpy as np
import pytest

from watcad.hiddenlines import HiddenLines, dashed_lines, hidden_intervals


def strip(left, right):
    return [[[left, -1, 0], [right, -1, 0], [left, 1, 0]],
            [[right, -1, 0], [left, 1, 0], [right, 1, 0]]]


def test_partial_occlusion_across_bodies_and_opening():
    # Mesh triangles in two bodies overlap on the left, with an opening at 4..6.
    triangles = np.array(strip(1, 3) + strip(2, 4) + strip(6, 9), float)
    lines = np.array([[[0, 0, 1], [10, 0, 1]],     # behind both strips
                      [[0, 0, 0], [10, 0, 0]],     # coplanar
                      [[0, 0, -1], [10, 0, -1]],   # in front
                      [[0, 0, 1], [10, 0, -3]]])   # passes through face at 2.5
    i, start, end = hidden_intervals(lines, triangles)
    assert i.tolist() == [0, 0, 3]
    assert start == pytest.approx([.1, .6, .1])
    assert end == pytest.approx([.4, .9, .25], abs=1e-6)
    # Reversing triangle orientation cannot change depth.
    np.testing.assert_allclose(hidden_intervals(lines, triangles[:, ::-1]), (i, start, end))


def test_edge_on_and_no_occlusion():
    lines = np.array([[[0., 0., 1.], [10., 0., 1.]]])
    # Projected area zero, overlapping bounding box only, and behind edge.
    for triangle in ([[2, 0, -2], [3, 0, 4], [4, 0, 1]],
                     [[9, 1, 0], [12, 1, 0], [12, -1, 0]],
                     [[2, 1, 2], [3, -1, 3], [5, 1, 3]]):
        indices, *_ = hidden_intervals(lines, np.array([triangle]))
        assert not indices.size


@pytest.mark.parametrize("ratio", [1., 2.])
def test_dashes_follow_edge_not_tessellation_or_device_scale(ratio):
    lines = np.array([[[0., 0.], [3., 0.]], [[3., 0.], [20., 0.]],
                      [[0., 9.], [20., 9.]]]) * ratio
    intervals = np.arange(3), np.zeros(3), np.ones(3)
    dashes, ids = dashed_lines(lines, np.array([0, 0, 1]), intervals, (20 * ratio, 20 * ratio), ratio)
    assert ids.tolist() == [0, 0, 0, 0, 1, 1, 1]
    np.testing.assert_allclose(dashes[:, :, 0] / ratio,
                               [[0, 3], [3, 5], [9, 14], [18, 20], [0, 5], [9, 14], [18, 20]])


def test_foreground_stroke_wins_and_zoom_is_clipped_before_dashing():
    lines = np.array([[[-9.e9, 2.], [9.e9, 2.]], [[0., 2.], [12., 2.]]])
    hidden = (np.array([0]), np.array([0.]), np.array([1.]))
    dashes, ids = dashed_lines(lines, np.arange(2), hidden, (24, 20), 1.)
    assert ids.tolist() == [0, 0]
    np.testing.assert_allclose(dashes[:, :, 0], [[12, 14], [18, 23]], atol=1e-5)
    lines[1, 1, 0] = 24
    assert not dashed_lines(lines, np.arange(2), hidden, (24, 20), 1.)[1].size
    alpha = np.array([255, 0])
    assert len(dashed_lines(lines, np.arange(2), hidden, (24, 20), 1., alpha)[1]) == 3
    assert not dashed_lines(lines, np.arange(2), hidden, (24, 20), 1., alpha[::-1])[1].size


def test_overlay_reuses_depth_for_pan_zoom_and_updates_on_color_rotation_and_transparency():
    pv = pytest.importorskip("pyvista")
    from vtkmodules.vtkRenderingCore import vtkRenderer

    camera = SimpleNamespace(direction=(0., 0., 1.), up=(0., 1., 0.),
                             parallel_scale=5., focal_point=(1., 0., 0.))
    view = SimpleNamespace(camera=camera, renderer=vtkRenderer(),
                           render_window=SimpleNamespace(GetSize=lambda: (200, 100)),
                           interactor=SimpleNamespace(width=lambda: 200))
    data = SimpleNamespace(points=np.array(strip(0, 4)).reshape(-1, 3),
                           triangles=np.arange(6).reshape(2, 3),
                           edges=(np.array([[0., 0., 1.], [4., 0., 1.]]),))
    opaque = np.array([True, True])
    colors = np.array([[10, 20, 30, 150]], dtype=np.uint8)
    overlay = HiddenLines(view)
    overlay.update(data, opaque, colors)
    actor = overlay.actor
    assert not actor.GetPickable() and actor.GetVisibility()
    assert view.renderer.HasViewProp(actor)
    assert np.all(pv.wrap(actor.GetMapper().GetInput()).cell_data["colors"] == colors[0])
    intervals = overlay._hidden
    camera.parallel_scale = 3.
    camera.focal_point = (2., 0., 0.)
    view.renderer.InvokeEvent("StartEvent")
    assert overlay._hidden is intervals
    colors[0, 0] = 250
    overlay.update(data, opaque, colors)
    assert overlay.actor is actor and overlay._hidden is intervals
    assert np.all(pv.wrap(actor.GetMapper().GetInput()).cell_data["colors"] == colors[0])
    opaque[0] = False
    overlay.update(data, opaque, colors)
    assert overlay._hidden[1] == pytest.approx([.5])
    camera.direction = (0., 0., -1.)
    overlay.update(data, opaque, colors)
    assert not actor.GetVisibility()
    overlay.update(data, np.zeros(2, bool), colors)
    assert overlay.actor is None and not view.renderer.HasViewProp(actor)
    assert not view.renderer.HasObserver("StartEvent")
    overlay.clear()
