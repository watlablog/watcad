"""Analytic checks for associative geometry, independent of Qt and pick order."""
import math

import numpy as np
import pytest

from watcad.construction import resolve
from watcad.document import PartDocument, evaluate, rectangle, sample_document
from watcad.measurement import direct, solid_target

X, Y, Z = ({"global": a} for a in "XYZ")
XY, YZ, ZX = ({"plane": a} for a in ("XY", "YZ", "ZX"))
O, A, B = [0, 0, 0], [5, 0, 0], [0, 8, 0]


def build(kind, method=None, *, snapshot=None, geometries=None, **params):
    if method:
        params["method"] = method
    return resolve(dict(kind=kind, params=params), geometries or {}, snapshot or {})


def add(doc, kind, **params):
    return {"geometry": doc.add_geometry(kind, **params)["id"]}


def check_plane(plane, point, normal):
    f = plane["frame"]
    n = np.cross(f["u"], f["v"])
    basis = np.array([f["u"], f["v"], n])
    np.testing.assert_allclose(basis @ basis.T, np.eye(3), atol=1.e-9)
    assert abs(n @ np.subtract(point, f["o"])) < 1.e-6
    assert abs(n @ normal) == pytest.approx(1.)


def test_planes_retain_orthonormal_frames():
    z = [0, 0, 1]
    up = build("Plane", "offset", plane=XY, offset=10)
    check_plane(up, [0, 0, 10], z)
    check_plane(build("Plane", "parallel", plane=YZ, point=A), A, [1, 0, 0])
    check_plane(build("Plane", "angle", plane=XY, axis=X, angle=90), A, [0, 1, 0])
    check_plane(build("Plane", "three_points", points=[O, A, B]), A, z)
    check_plane(build("Plane", "two_lines", lines=[Y, X]), B, z)
    check_plane(build("Plane", "point_line", point=B, line=X), B, z)
    check_plane(build("Plane", "equation", a=0, b=0, c=4, d=20), [5, 2, 5], z)
    check_plane(build("Plane", "mean", points=[A, O, B, [40, 10, 0]]), O, z)
    check_plane(build("Plane", "between", planes=[XY, {"geometry": 1}], geometries={1: up}),
                [0, 0, 5], z)
    check_plane(build("Plane", "between", planes=[XY, YZ]),
                O, np.array([1, 0, 1])/math.sqrt(2))
    circle = build("Circle", "center_radius", plane=XY, center=O, radius=5)
    check_plane(build("Plane", "planar_curve", curve={"geometry": 1}, geometries={1: circle}), A, z)
    check_plane(build("Plane", "normal", curve={"geometry": 1}, ratio=.5, geometries={1: circle}),
                [-5, 0, 0], [0, 1, 0])


def test_points_lines_and_spline_normal_on_extrusion():
    doc = PartDocument()
    c = add(doc, "Circle", plane=XY, center=O, radius=5)
    surf = add(doc, "Extrude", profile=c, direction=Z, length=20)
    p = add(doc, "Point", method="on_surface", surface=surf, picked_xyz=[6, 0, 12])
    q = add(doc, "Point", method="on_curve", curve=c, distance=2.5*math.pi)
    line = add(doc, "Line", method="normal", surface=surf, point=p, end=1)
    tangent = add(doc, "Plane", method="tangent", surface=surf, point=p)
    spline = add(doc, "Spline", points=[p, q, [10, 10, 15]], end_tangent=Z, end_strength=2)
    mid = add(doc, "Point", method="on_curve", curve=spline, ratio=.5)
    normal = add(doc, "Plane", method="normal", curve=spline, point=mid)
    vals = evaluate(doc)["geometries"]
    assert vals[p["geometry"]]["point"] == pytest.approx([5, 0, 12], abs=1.e-6)
    assert vals[q["geometry"]]["point"] == pytest.approx([0, 5, 0], abs=1.e-6)
    a, b = np.array(vals[line["geometry"]]["points"])
    assert abs((b-a)[0]) == pytest.approx(1.)
    check_plane(vals[tangent["geometry"]], [5, 0, 12], [1, 0, 0])
    assert vals[normal["geometry"]]["frame"]["o"] == pytest.approx(vals[mid["geometry"]]["point"])
    assert vals[surf["geometry"]]["area"] == pytest.approx(200*math.pi)


def test_point_definitions_and_line_lengths():
    circle = build("Circle", "center_point", center=O, point=A, plane=XY)
    ref = {"geometry": 1}
    g = {1: circle}
    assert build("Point", "coordinates", x=10, y=20, z=30, origin=A)["point"] == [15, 20, 30]
    assert build("Point", "on_plane", plane=YZ, h=3, v=-2)["point"] == [0, 3, -2]
    assert build("Point", "between", points=[A, B])["point"] == [2.5, 4, 0]
    assert build("Point", "center", curve=ref, geometries=g)["point"] == O
    assert build("Point", "tangent", curve=ref, direction=Y, solution=2,
                 geometries=g)["point"] == pytest.approx([-5, 0, 0], abs=1e-5)
    assert build("Line", "two_points", points=[A, O])["length"] == 5
    assert build("Line", "point_direction", direction=Y, point=A,
                 end=8, symmetric=True)["length"] == 16
    assert build("Line", "point_direction", direction=X, point=A, upto=YZ)["length"] == 5
    assert build("Line", "tangent", point=A, curve=ref, end=4,
                 geometries=g)["points"][1] == pytest.approx([5, 4, 0])
    assert build("Line", "angle", point=A, curve=ref, plane=XY, angle=90, end=5,
                 geometries=g)["points"][1] == pytest.approx(O, abs=1.e-6)
    assert build("Line", "bisector", lines=[X, Y], end=math.sqrt(2))["points"][1] == pytest.approx([1, 1, 0])


def test_arc_solutions_follow_three_points_even_for_major_arcs():
    arc = build("Arc", "three_points", points=[A, [-5, 0, 0], [0, -5, 0]])
    assert arc["end"] == pytest.approx(270.)
    assert arc["points"][0] == pytest.approx(A)
    assert arc["points"][-1] == pytest.approx([0, -5, 0], abs=1.e-7)
    assert arc["length"] == pytest.approx(7.5*math.pi)
    for branch, side in ((1, 4), (2, -4)):
        c = build("Circle", "two_points_radius", points=[[-3, 0, 0], [3, 0, 0]], radius=5,
                  solution=branch, plane=XY)
        assert c["center"] == pytest.approx([0, side, 0])
    c = build("Circle", "center_axis", center=A, axis=X, radius=7)
    assert c["normal"] == [1, 0, 0]


def test_solid_supports_and_associative_extract():
    doc = sample_document()
    s = evaluate(doc)
    rim = next(i for i, edge in enumerate(s["bodies"][0]["measure_items"]["edge"])
               if edge["kind"] == "circle" and abs(edge["center"][2]-10) < 1.e-5)
    top = next(f["index"] for f in s["faces"] if f["role"] == 2 and f["planar"])
    ref = solid_target(s, "face", top)
    center = add(doc, "Point", method="center", curve=solid_target(s, "edge", rim))
    plane = add(doc, "Plane", method="offset", plane=ref, offset=5)
    face = add(doc, "Extract", surface=ref)
    sheet = add(doc, "Fill", profile=[{"sketch": doc.sketches[0]["id"]}])
    for height in (10., 15.):
        doc.features[0]["length"] = height
        vals = evaluate(doc)["geometries"]
        assert vals[center["geometry"]]["point"][2] == pytest.approx(height)
        assert vals[plane["geometry"]]["frame"]["o"][2] == pytest.approx(height+5)
        assert vals[face["geometry"]]["area"] == pytest.approx(6000 - 36*math.pi)
        assert vals[sheet["geometry"]]["area"] == pytest.approx(6000.)


def test_measure_sheet_curve_and_plane_without_any_solids():
    doc = PartDocument()
    circle = add(doc, "Circle", center=O, plane=XY, radius=10)
    cylinder = add(doc, "Extrude", profile=[circle], direction=Z, length=30)
    first = add(doc, "Point", x=10, y=4, z=1)
    second = add(doc, "Plane", method="offset", plane=XY, offset=6)
    axis = add(doc, "Line", points=[[10, 0, 0], [10, 0, 30]])
    revolved = add(doc, "Revolve", profile=axis, axis=Z, angle=180)
    s = evaluate(doc)

    def measure(*refs):
        targets = [dict(kind="geometry", id=r["geometry"]) for r in refs]
        record = dict(id=-1, kind="item" if len(refs) == 1 else "between",
                      modes=["any"] * len(refs), targets=targets, exact=True, supplement=False)
        return direct(doc, s, record)

    assert measure(circle)["length"] == pytest.approx(20*math.pi)
    assert measure(cylinder)["area"] == pytest.approx(600*math.pi)
    assert measure(revolved)["area"] == pytest.approx(300*math.pi)
    assert measure(first, second)["distance"] == pytest.approx(5.)
    assert s["metrics"] is None


@pytest.mark.parametrize(("kind", "method", "params"), [
    ("Point", "coordinates", {"z": math.inf}),
    ("Plane", "three_points", {"points": [O, A, [1, 0, 0]]}),
    ("Plane", "equation", dict(a=0, b=0, c=0, d=1)),
    ("Line", "two_points", {"points": [O, O]}),
    ("Arc", "three_points", {"points": [A, A, B]}),
    ("Circle", "center_radius", dict(center=O, plane=XY, radius=-1)),
    ("Point", "center", {"curve": {"geometry": 404}}),
    ("Spline", None, {"points": [A, B, B]}),
])
def test_invalid_inputs_fail_before_commit(kind, method, params):
    with pytest.raises(ValueError):
        build(kind, method, **params)


def test_kept_measurements_follow_sheet_and_its_axis_after_reopen(tmp_path):
    from watcad.document import History
    from watcad.partfile import save_candidate, load_history
    from test_bodyfile import VIEW

    doc = PartDocument()
    circle = add(doc, "Circle", center=O, plane=XY, radius=10)
    cylinder = add(doc, "Extrude", profile=circle, direction=Z, length=30)
    point = add(doc, "Point", x=12, y=0, z=20)
    target = dict(kind="geometry", id=cylinder["geometry"])
    point_ref = dict(kind="geometry", id=point["geometry"])
    doc.add_measure("item", [target], {}, exact=True)
    doc.add_measure("between", [target, point_ref], {}, modes=["axis", "point"], exact=True)
    doc.add_measure("between", [target, point_ref], {}, modes=["surface", "point"])
    history = History(doc, evaluate(doc))
    path = tmp_path / "cylinder.watPart"
    save_candidate(history, path, VIEW, None)
    restored, _ = load_history(path)
    item, axis, wall = restored.document.measures
    assert item["result"]["radius"] == pytest.approx(10.)
    assert axis["result"]["distance"] == pytest.approx(12.)
    assert wall["result"]["distance"] == pytest.approx(2., abs=.01)
    assert wall["result"]["approx"]
    draft = restored.draft()
    draft.geometry(circle["geometry"])["params"]["radius"] = 9.
    restored.commit(draft, evaluate(draft))
    item, axis, wall = restored.document.measures
    assert item["result"]["area"] == pytest.approx(540*math.pi)
    assert axis["result"]["distance"] == pytest.approx(12.)
    assert wall["result"]["distance"] == pytest.approx(3., abs=.01)


def test_sweep_multiple_patches_and_reference_a_specific_patch():
    doc = PartDocument()
    first = add(doc, "Line", points=[O, A])
    second = add(doc, "Line", points=[A, [5, 9, 0]])
    sheet = add(doc, "Extrude", profile=[first, second], direction=Z, length=10)
    results = evaluate(doc)["geometries"][sheet["geometry"]]
    patch = next(i for i, face in enumerate(results["faces"]) if abs(face["area"]-90) < 1.e-5)
    selection = dict(sheet, face=patch)
    extracted = add(doc, "Extract", surface=selection)
    p = add(doc, "Point", method="on_surface", surface=selection, u=.5, v=.5)
    plane = add(doc, "Plane", method="tangent", surface=selection, point=p)
    line = add(doc, "Line", method="normal", surface=selection, point=p)
    vals = evaluate(doc)["geometries"]
    assert vals[extracted["geometry"]]["area"] == pytest.approx(90.)
    assert vals[p["geometry"]]["point"] == pytest.approx([5, 4.5, 5])
    check_plane(vals[plane["geometry"]], A, [1, 0, 0])
    a, b = np.asarray(vals[line["geometry"]]["points"])
    assert abs(a[0]-b[0]) == pytest.approx(20.)


def test_isolate_preserves_analytic_geometry_including_reference_plane_origin_and_spline():
    from watcad.construction import isolate

    doc = PartDocument()
    ref = add(doc, "Point", x=12, y=4, z=9)
    plane = add(doc, "Plane", method="three_points", points=[ref, [0, 2, 5], [2, 0, 6]])
    line = add(doc, "Line", method="point_direction", point=ref, direction=Z)
    add(doc, "Circle", center=ref, plane=plane, radius=4)
    add(doc, "Arc", center=ref, plane=plane, radius=6, start=90, end=20)
    add(doc, "Spline", points=[A, ref, B], start_tangent=line, start_strength=2)
    original = evaluate(doc)["geometries"]
    independent = PartDocument()
    for value in original.values():
        independent.add_geometry(value["kind"], **isolate(value))
    restored = evaluate(independent)["geometries"]
    for old, new in zip(original.values(), restored.values(), strict=True):
        if "frame" in old:
            for axis in ("o", "u", "v"):
                np.testing.assert_allclose(new["frame"][axis], old["frame"][axis], atol=1e-8)
        for key in ("point", "points", "length", "radius"):
            if key in old:
                np.testing.assert_allclose(new[key], old[key], atol=1e-8)
    assert isolate({"kind": "Extrude"}) is None


def test_edit_preserves_hv_near_global_axis_and_preserves_plane_equation():
    before = build("Plane", "equation", a=1., b=-.01, c=0., d=4.)["frame"]
    after = build("Plane", "equation", a=1., b=.01, c=0., d=5., basis_hint=before)["frame"]
    assert np.dot(after["u"], before["u"]) > .999
    assert np.dot(after["v"], before["v"]) > .999
    assert np.dot(after["o"], [1., .01, 0.]) == pytest.approx(5.)


def test_deleting_a_reference_freezes_the_dependent_curve_without_freezing_its_child():
    from watcad.dependencies import Deletion

    doc = PartDocument()
    center = add(doc, "Point", x=20, y=15)
    circle = add(doc, "Circle", center=center, plane=XY, radius=4.)
    surface = add(doc, "Extrude", profile=circle, direction=Z, length=10)
    plan = Deletion(doc, evaluate(doc), [("geometry", center["geometry"])])
    key = ("geometry", circle["geometry"])
    assert len(plan.issues) == 1 and plan.issues[0].key == key and plan.issues[0].can_isolate
    plan.isolate(key)
    draft = plan.draft()
    assert draft.geometry(key[1])["params"]["center"] == [20, 15, 0]
    draft.geometry(key[1])["params"]["radius"] = 6.
    sheet = evaluate(draft)["geometries"][surface["geometry"]]
    assert sheet["area"] == pytest.approx(120*math.pi)
