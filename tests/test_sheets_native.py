"""Verify actual open BRep geometry independently of display triangulation."""
from math import pi

import numpy as np
import pytest

from watcad import _watcad_native as native
from watcad.document import evaluate, sample_document


def circle(r, z=0):
    return dict(kind="Circle", radius=r, frame=dict(o=[0, 0, z], u=[1, 0, 0], v=[0, 1, 0]))


def line(a, b):
    return dict(kind="Line", points=[a, b])


def extrude(*curves, length=30):
    return dict(kind="Extrude", curves=curves, direction=[0, 0, 1], length=length)


def test_extrusion_is_a_sheet_and_uv_tracks_the_trimmed_surface():
    spec = extrude(circle(10))
    result = native.surface3d(spec)
    assert result["area"] == pytest.approx(600*pi)
    assert len(result["faces"]) == 1 and result["faces"][0]["kind"] == "cylinder"
    assert result["faces"][0]["radius"] == pytest.approx(10.)
    assert result["edges"] == result["mesh"]["edges"]
    assert set(result["mesh"]["triangle_face_ids"]) == {0}
    assert np.isfinite(result["mesh"]["points"]).all()
    closest = native.surface_sample(spec, point=[0, 12, 22])
    assert closest["point"] == pytest.approx([0, 10, 22], abs=1e-5)
    assert abs(closest["normal"][1]) == pytest.approx(1.)
    again = native.surface_sample(spec, uv=closest["uv"])
    assert again["point"] == pytest.approx(closest["point"], abs=1e-5)


def test_nested_extract_retains_one_trimmed_face_from_a_multi_patch_surface():
    source = extrude(line([0, 0, 0], [4, 0, 0]), line([4, 0, 0], [4, 6, 0]))
    result = native.surface3d(source)
    assert len(result["faces"]) == 2
    assert result["area"] == pytest.approx(300.)
    for index, face in enumerate(result["faces"]):
        shape = native.surface3d(dict(kind="Extract", source=source, face=index))
        assert shape["area"] == pytest.approx(face["area"])
        assert "frame" in shape


@pytest.mark.parametrize("angle", [360., 90., -90.])
def test_revolution_of_a_line_does_not_create_caps(angle):
    spec = dict(kind="Revolve", curves=[line([10, 0, 0], [10, 0, 30])],
                axis=dict(o=[0, 0, 0], d=[0, 0, 1]), angle=angle)
    result = native.surface3d(spec)
    assert result["area"] == pytest.approx(600*pi*abs(angle)/360.)
    if angle != 360.:
        assert np.min(np.array(result["mesh"]["points"])[:, 1] * np.sign(angle)) >= -1e-6


@pytest.mark.parametrize("start,end", [(-10, 80), (430, 340)])
def test_signed_arcs(start, end):
    arc = dict(circle(10), kind="Arc", start=start, end=end)
    result = native.surface3d(extrude(arc))
    assert result["area"] == pytest.approx(150*pi)


def test_planar_fill_and_extract_preserve_inner_loops():
    spec = dict(kind="Fill", curves=[circle(10, 8), circle(4, 8)])
    ring = native.surface3d(spec)
    assert ring["area"] == pytest.approx(84*pi)
    assert ring["frame"]["o"][2] == pytest.approx(8)
    with pytest.raises(ValueError, match="outside"):
        native.surface_sample(spec, uv=[.5, .5])
    part = sample_document()
    snapshot = evaluate(part, export_bodies=(0,))
    top = next(face for face in snapshot["faces"]
               if (face["feature"], face["role"]) == (part.features[0]["id"], 2))
    spec = dict(kind="Extract", solid=snapshot["exports"][0]["data"], face=top["index"])
    result = native.surface3d(spec)
    assert result["area"] == pytest.approx(6000-36*pi)
    assert result["frame"]["o"][2] == pytest.approx(10.)
    assert len(result["edges"]) == 8
    pick = native.surface_sample(spec, point=[10, 10, 10.1])
    assert np.linalg.norm(np.array(pick["point"]) - [10., 10., 10.]) == pytest.approx(3.)


def test_spline_interpolation_and_sampling_by_length():
    points = [[0, 0, 0], [10, 10, 5], [20, 0, 10]]
    spec = dict(kind="Spline", points=points)
    result = native.spline3d(spec)
    assert result["points"][0] == pytest.approx(points[0])
    assert result["points"][-1] == pytest.approx(points[-1])
    assert result["length"] > 30.
    mid = native.spline_sample(spec, .5)
    assert mid["point"] == pytest.approx(points[1], abs=1e-5)
    assert np.linalg.norm(mid["tangent"]) == pytest.approx(1.)
    assert native.surface3d(extrude(spec))["area"] > 600.
    spec.update(start_tangent=[1, 0, 0], end_tangent=[0, -1, 0])
    assert native.spline_sample(spec, 0.)["tangent"] == pytest.approx([1, 0, 0], abs=1e-5)
    assert native.spline_sample(spec, 1.)["tangent"] == pytest.approx([0, -1, 0], abs=1e-5)
    assert native.spline3d(dict(spec, start_tangent=[2, 0, 0]))["length"] != pytest.approx(
        native.spline3d(spec)["length"])


def test_closed_spline_has_matching_endpoint_tangents():
    spec = dict(kind="Spline", points=[[0, 0, 1], [10, 0, 0], [10, 10, 2], [0, 10, 0]], closed=True)
    a = native.spline_sample(spec, 0.)
    b = native.spline_sample(spec, 1.)
    assert a["point"] == pytest.approx(b["point"], abs=1e-6)
    assert a["tangent"] == pytest.approx(b["tangent"], abs=1e-6)


def test_invalid_profiles_raise_instead_of_returning_empty_sheets():
    with pytest.raises(ValueError, match="parallel"):
        native.surface3d(extrude(line([0, 0, 0], [0, 0, 10])))
    with pytest.raises(ValueError, match="distinct"):
        native.spline3d(dict(points=[[1, 2, 3], [1, 2, 3], [0, 1, 2]]))
    with pytest.raises(ValueError, match="range"):
        native.surface3d(extrude(circle(1), length=float("nan")))
    with pytest.raises((ValueError, RuntimeError), match="Fill"):
        native.surface3d(dict(kind="Fill", curves=[line([0, 0, 0], [0, 1, 0])]))
    with pytest.raises(ValueError, match="circle plane"):
        native.surface3d(dict(extrude(circle(3)), direction=[1., 0., 0.]))
    with pytest.raises(ValueError, match="crosses"):
        native.surface3d(dict(kind="Revolve", curves=[line([-1, 0, 0], [1, 0, 1])],
                              axis=dict(o=[0, 0, 0], d=[0, 0, 1]), angle=360.))


def test_extract_rejects_stale_source_perimeter_or_identity():
    snap = evaluate(sample_document(), export_bodies=[0])
    solid = snap["exports"][0]["data"]
    faces = snap["bodies"][0]["measure_items"]["face"]
    spec = dict(kind="Extract", solid=solid, face=5)
    expected = native.surface3d(spec)
    stale = dict(faces[5], area=123., perimeter=1.)
    for hints in ({5: stale}, {2: dict(faces[5], area=456.)}):
        assert native.surface3d(dict(spec, source_faces=hints)) == expected


def test_join_from_one_solid_preserves_face_and_edge_order():
    snap = evaluate(sample_document(), export_bodies=[0])
    solid = snap["exports"][0]["data"]
    faces = snap["bodies"][0]["measure_items"]["face"]
    indices = [5, 0, 4]
    shared = [dict(kind="Extract", solid=solid, face=i) for i in indices]
    individual = [dict(s, solid=bytes(bytearray(solid))) for s in shared]
    expected = native.surface3d(dict(kind="Join", surfaces=individual))
    hints = {i: faces[i] for i in indices}
    result = native.surface3d(dict(kind="Join", surfaces=shared, source_faces=hints))
    assert result["mesh"] == expected["mesh"]
    assert result["edge_items"] == expected["edge_items"]
    assert result["area"] == pytest.approx(sum(face["area"] for face in hints.values()))
    for a, b in zip(result["faces"], expected["faces"], strict=True):
        assert a["centroid"] == pytest.approx(b["centroid"], abs=1e-6)
        assert a["area"] == pytest.approx(b["area"])
