"""Calculation modes, analytic supports, assembly rules and bounded approximation."""

import math

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.document import History, PartDocument, evaluate, sample_document, rectangle
from watcad.measuregeom import approximate
from watcad.measurement import direct, inertia, solid_target, MeasureBatch


def _pair(targets, modes=("any", "any"), *, exact=False, supplement=False):
    return dict(id=-1, kind="between", modes=list(modes), targets=targets, exact=exact, supplement=supplement)


def _sketch(doc, plane="XY"):
    sketch = sk.normalize(doc.add_sketch({"plane": plane}, []))
    doc.sketches[-1] = sketch
    return sketch


def _ref(sketch, ref):
    return dict(kind="sketch", id=sketch["id"], ref=list(ref))


def test_edge_center_axis_and_trimmed_surface():
    doc = sample_document()
    s = evaluate(doc)
    edges = [solid_target(s, "edge", i) for i in (16, 17)]
    faces = [solid_target(s, "face", i) for i in (6, 7)]
    for modes, distance in [(("any", "any"), 40.), (("center", "edge"), 37.), (("edge", "edge"), 34.)]:
        r = direct(doc, s, _pair(edges, modes))
        assert r["distance"] == pytest.approx(distance)
        assert r["delta"] == pytest.approx([0., distance, 0.])
        reverse = direct(doc, s, _pair(edges[::-1], modes[::-1]))
        assert reverse["delta"] == pytest.approx([0., -distance, 0.])
    assert direct(doc, s, _pair(faces))["distance"] == pytest.approx(40.)
    assert direct(doc, s, _pair(faces))["angle"] == pytest.approx(0.)
    with pytest.raises(ValueError):
        direct(doc, s, _pair(edges, ["point", "any"]))
    top = solid_target(s, "face", 5)
    cases = [(faces, ["surface", "surface"], 34.), ([edges[0], top], ["any", "surface"], 3.),
             ([edges[0], top], ["center", "infinite"], 0.)]
    for targets, modes, expected in cases:
        doc.add_measure("between", targets, {}, modes=modes, exact=True)
    h = History(doc, evaluate(doc))
    for m, (_, _, expected) in zip(h.document.measures, cases):
        assert not m["error"]
        assert m["result"]["distance"] == pytest.approx(expected, abs=1e-6)


def test_angle_supplement_extension_and_plane():
    doc = PartDocument()
    sketch = _sketch(doc)
    a = _ref(sketch, sk.add_line(sketch, [0, 0], [2, 0], auto=False))
    b = _ref(sketch, sk.add_line(sketch, [4, 0], [4+math.sqrt(3), 1], auto=False))
    s = evaluate(doc)
    result = direct(doc, s, _pair([a, b]))
    assert result["angle"] == pytest.approx(30.)
    assert result["distance"] == pytest.approx(2.)
    result = direct(doc, s, _pair([a, b], ["infinite", "edge"], supplement=True))
    assert result["angle"] == pytest.approx(150.)
    assert result["distance"] == pytest.approx(0., abs=1e-6)
    for name, angle in [("YZ", 90.), ("XY", 0.)]:
        assert direct(doc, s, _pair([a, dict(kind="plane", name=name)]))["angle"] == pytest.approx(angle)


def test_arc_end_tangent_extension_and_picking_point():
    doc = PartDocument()
    sketch = _sketch(doc)
    arc = _ref(sketch, sk.add_arc(sketch, [0, 0], 5., 0., math.pi/2))
    pt = _ref(sketch, sk.point(sketch, [5, -8]))
    s = evaluate(doc)
    item = direct(doc, s, dict(id=-1, kind="item", modes=["edge"], targets=[arc], exact=True))
    assert item["length"] == pytest.approx(2.5*math.pi)
    assert item["angle"] == pytest.approx(90.)
    assert direct(doc, s, _pair([arc, pt], ["edge", "point"]))["distance"] == pytest.approx(8.)
    assert direct(doc, s, _pair([arc, pt], ["infinite", "point"]))["distance"] == pytest.approx(0.)
    with pytest.raises(ValueError, match="Click"):
        direct(doc, s, _pair([arc, pt], ["pick", "any"]))
    arc["hit"] = [3., 3., 0.]
    r = direct(doc, s, _pair([arc, pt], ["pick", "any"]))
    assert r["points"][0] == pytest.approx([5/math.sqrt(2), 5/math.sqrt(2), 0.])


def test_fallback_measures_interiors_and_never_silently_downgrades():
    triangle = dict(kind="surface", triangles=np.array([[[0., 0, 0], [10, 0, 0], [0, 10, 0]]]))
    segment = dict(kind="line", points=[[2., 2., -5.], [2., 2., 5.]])
    a, b = approximate(triangle, segment)
    assert a == pytest.approx([2., 2., 0.]) and b == pytest.approx(a)
    point = dict(kind="point", point=[3., 3., 4.])
    a, b = approximate(point, triangle)
    assert math.dist(a, b) == pytest.approx(4.)
    doc = sample_document()
    s = evaluate(doc)
    targets = [solid_target(s, "face", i) for i in (4, 5)]
    for exact, previous, allowed in [(False, {}, True), (False, {"approx": True}, True),
                                     (True, {}, False), (False, {"approx": False}, False)]:
        batch = MeasureBatch(doc, [dict(_pair(targets, exact=exact), result=previous)])
        batch.prepare(s)
        answer = batch.finish([None])[-1]
        if allowed:
            assert answer["approx"] and answer["distance"] == pytest.approx(10.)
        else:
            assert "Exact" in answer


def test_parallel_axis_and_boolean_tool_count():
    doc = PartDocument()
    sk1 = doc.add_sketch({"plane": "XY"}, [rectangle(0., 0., 100., 60.)])
    doc.add_feature("Pad", sk1["id"], length=10.)
    part = [{"kind": "part"}]
    r = inertia(doc, evaluate(doc), part)
    assert r["mass"] == pytest.approx(.06)
    assert r["principal"] == pytest.approx([18.5, 50.5, 68.])
    owner = doc.add_body()["id"]
    sk2 = doc.add_sketch({"plane": "XY"}, [rectangle(50., 0., 100., 60.)], body_id=owner)
    doc.add_feature("Pad", sk2["id"], length=10.)
    s = evaluate(doc)
    combined = inertia(doc, s, part)
    assert combined["volume"] == pytest.approx(120000.)
    assert combined["centroid"] == pytest.approx([75., 30., 5.])
    assert combined["principal"] == pytest.approx([37., 176., 211.])
    assert "Overlapping" in combined["notes"][0]
    heavy = inertia(doc, s, part, 2000.)
    assert heavy["principal"] == pytest.approx(np.array(combined["principal"])*2)
    doc.add_boolean("Add", owner)
    s = evaluate(doc)
    assert inertia(doc, s, part)["volume"] == pytest.approx(90000.)
    assert inertia(doc, s, [dict(kind="body", id=owner)])["volume"] == pytest.approx(60000.)
    assert inertia(doc, s, [dict(kind="body", id=i) for i in [owner, 0]])["volume"] == pytest.approx(90000.)


def test_near_parallel_infinite_supports_and_true_tangency():
    from watcad.measuregeom import analytic
    p = dict(kind="plane", origin=[0., 0., 0.], direction=[0., 0., 1.])
    q = dict(kind="plane", origin=[0., 0., 100.], direction=[math.sin(1e-6), 0., math.cos(1e-6)])
    a, b = analytic(p, q)
    assert math.dist(a, b) < 1e-8
    assert abs(a[2]) < 1e-8 and abs((b-q["origin"])@q["direction"]) < 1e-8
    axis1 = dict(p, kind="axis")
    axis2 = dict(kind="axis", origin=[0., 40., 0.], direction=[0., 1e-12, 1.])
    a, b = analytic(axis1, axis2)
    assert math.dist(a, b) == pytest.approx(40.)
    assert abs(a[2]) < 1e-6
    doc = PartDocument()
    sketch = _sketch(doc)
    circle = _ref(sketch, sk.add_circle(sketch, [0, 0], 100.))
    line = _ref(sketch, sk.add_line(sketch, [-200, 100], [200, 100], auto=False))
    r = direct(doc, evaluate(doc), _pair([circle, line], ["edge", "edge"]))
    assert r["distance"] < 1e-8
    assert r["angle"] == pytest.approx(0., abs=1e-6)
    assert r["points"][0] == pytest.approx([0., 100., 0.], abs=1e-6)


def test_picking_point_on_tessellation_projects_to_real_trim():
    from watcad.measurement import measure_query
    doc = sample_document()
    s = evaluate(doc)
    # Midpoint of a display chord just inside the hole, above the trim plane.
    click = dict(solid_target(s, "face", 5), hit=[12.995, 10., 10.0001])
    center = solid_target(s, "edge", 16)
    q = _pair([click, center], ["pick", "center"], exact=True)
    assert direct(doc, s, q) is None
    answer = measure_query(doc, q)
    assert answer["distance"] == pytest.approx(3., abs=1e-6)
    assert answer["points"][0] == pytest.approx([13., 10., 10.], abs=1e-5)
    assert not answer["approx"]
