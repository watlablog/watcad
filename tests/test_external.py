"""Associative sketch references use analytic topology and chronological input."""

import math

import numpy as np
import pytest

from watcad import external
from watcad import sketch as sk
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import History, PartDocument, circle, evaluate, rectangle, sample_document
from watcad.references import PLANES
from watcad.viewdata import assemble_snapshot


def sketch(doc, support=None, body=0):
    s = sk.normalize(doc.add_sketch(support or {"plane": "XY"}, [], body_id=body))
    doc.sketches[-1] = s
    return s


def vertex(snapshot, position, owner=0, plane="XY"):
    index = next(i for i, p in enumerate(snapshot["mesh"]["corner_points"])
                 if snapshot["point_body_ids"][i] == owner and np.allclose(p, position))
    return external.external_candidate(snapshot, PLANES[plane], "point", index)


def test_four_holes_identify_eight_rims_and_their_points_separately():
    snapshot = evaluate(sample_document())
    keys = snapshot["topology_keys"]
    # Eight plate corners and five distinct picks per rim. Here each
    # cylindrical seam coincides with one of the four quadrants.
    assert len(set(keys["point"])) == len(keys["point"]) == 8 + 8 * 5
    assert None not in keys["point"]
    assert sum(k[2] == "point" for k in keys["point"]) == 8
    assert len(set(keys["face"])) == 10 and None not in keys["face"]
    rims = [i for i, edge in enumerate(keys["edge"]) if edge and edge[2] == "circle"]
    assert len({keys["edge"][i] for i in rims}) == 8 and keys["edge"].count(None) == 4
    assert sum(e is not None for e in snapshot["edge_refs"]) == 12
    for i in rims:
        points = [key for key in keys["point"] if key[3] == keys["edge"][i][3]]
        assert {k[2] for k in points} == set(external.CIRCLE_POINTS) - {"circle-seam"}
        ref = external.external_candidate(snapshot, PLANES["XY"], "edge", i)
        assert ref["geometry"]["radius"] == pytest.approx(3)
        center = external.external_candidate(snapshot, PLANES["XY"], "edge", i, center=True)
        s = sk.normalize({"entities": []})
        entity, point = external.attach(s, ref), external.attach(s, center)
        assert external.attach(s, dict(ref, center=True)) == point
        assert sk.position(s, point) == pytest.approx(sk.curve(s, entity)["center"])
        with pytest.raises(ValueError, match="tilted"):
            external.external_candidate(snapshot, PLANES["YZ"], "edge", i)
        with pytest.raises(sk.SketchError, match="editable"):
            sk.add_constraint(s, "coincident", [point, entity])
    i = keys["edge"].index(None)
    with pytest.raises(ValueError, match="unique"):
        external.external_candidate(snapshot, PLANES["XY"], "edge", i)


def test_projected_quadrant_tracks_the_radius_on_a_perpendicular_plane():
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [circle(10, 12, 10)])
    pad = doc.add_feature("Pad", base["id"])
    source = vertex(evaluate(doc), [10, 17, 10], plane="YZ")
    s = sketch(doc, {"plane": "YZ"})
    ref = external.attach(s, source)
    line = sk.add_line(s, [17, 10], [30, 18], auto=False)
    start, _ = sk.endpoints(s, line)
    sk.add_constraint(s, "coincident", [start, ref])
    base["entities"][0]["radius"] = 7.
    pad["length"] = 15.
    solved = evaluate(doc)["resolved_sketches"][s["id"]]
    assert sk.position(solved, start) == pytest.approx([19., 15.])


def test_cross_body_circle_follows_parent_and_history_uses_solved_geometry():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(10, 12, 10)])
    pad = doc.add_feature("Pad", profile["id"])
    other = doc.add_body()["id"]
    s = sketch(doc, {"feature": pad["id"], "role": 2}, other)
    source = evaluate(doc.before_sketch(s["id"]))
    i = next(i for i, edge in enumerate(source["boundary_refs"])
             if edge and edge["kind"] == "circle" and edge["center"][2] > 9)
    ref = external.attach(s, external.external_candidate(source, PLANES["XY"], "edge", i))
    ring = sk.add_circle(s, [10, 12], 5)
    for kind in ("concentric", "equal"):
        sk.add_constraint(s, kind, [ring, ref])
    doc.add_feature("Pad", s["id"], length=4)
    history = History(doc, evaluate(doc))
    first = history.document.clone()
    profile["entities"][0].update(center=[22., 30.], radius=7.)
    pad["length"] = 15
    snapshot = evaluate(doc)
    assert snapshot["bodies"][other]["metrics"]["volume"] == pytest.approx(196*math.pi)
    assert snapshot["bodies"][other]["metrics"]["centroid"] == pytest.approx([22, 30, 17])
    assert sk.curve(s, ring)["center"] == [10, 12]  # The input draft was untouched.
    history.commit(doc, snapshot)
    solved = history.document.sketch(s["id"])
    assert sk.curve(solved, ring)["center"] == pytest.approx([22, 30])
    assert sk.curve(solved, ring)["radius"] == pytest.approx(7)
    assert history.undo() and history.document == first
    assert history.redo() and history.document.sketch(s["id"]) == solved


def test_edge_and_vertex_constraints_use_fixed_coordinates_and_reject_future():
    doc = PartDocument()
    early = sketch(doc)
    base = doc.add_sketch({"plane": "XY"}, [rectangle(2, 4, 30, 20)])
    doc.add_feature("Pad", base["id"])
    snapshot = evaluate(doc)
    s = sketch(doc)
    p = vertex(snapshot, [2, 4, 10])
    i = next(i for i, line in enumerate(snapshot["edge_refs"])
             if line and np.allclose(np.array(line["points"])[:, 1:], [[4, 10], [4, 10]]))
    edge = external.external_candidate(snapshot, PLANES["XY"], "edge", i)
    with pytest.raises(ValueError, match="projects to a point"):
        external.external_candidate(snapshot, PLANES["YZ"], "edge", i)
    point, boundary = external.attach(s, p), external.attach(s, edge)
    line = sk.add_line(s, [2, 3], [30, 3.5], auto=False)
    a, b = sk.endpoints(s, line)
    sk.add_constraint(s, "coincident", [a, point])
    sk.add_constraint(s, "parallel", [line, boundary])
    sk.add_constraint(s, "length", [line], 12)
    sk.add_constraint(s, "length", [boundary], 17, reference=True)
    solved = evaluate(doc)["resolved_sketches"][s["id"]]
    assert sk.position(solved, b) == pytest.approx([14, 4])
    assert sk.solve(solved).dof == 0
    assert sk.materialize(solved) == [sk.curve(solved, line)]
    solved["constraints"].clear()
    external.prune(solved)
    assert "external_refs" not in solved
    future = external.attach(early, p)
    sk.add_constraint(early, "coincident", [future, sk.point(early, [2, 4])])
    with pytest.raises(ValueError, match="earlier feature"):
        evaluate(doc)


def test_isolate_only_missing_vertex_preserves_support_and_other_body_link():
    doc = PartDocument()
    source = doc.add_body()["id"]
    for body in (0, source):
        profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 20, 15)], body_id=body)
        doc.add_feature("Pad", profile["id"])
    snapshot = evaluate(doc)
    s = sketch(doc, {"feature": doc.features[0]["id"], "role": 2})
    base = vertex(snapshot, [20, 15, 10])
    other = vertex(snapshot, [20, 15, 10], source)
    assert base["key"] != other["key"]
    assert vertex(assemble_snapshot(snapshot, hidden={0}), [20, 15, 10], source) == other
    a = external.attach(s, base)
    b = external.attach(s, other)
    line = sk.add_line(s, [18, 15], [15, 15], auto=False)
    p, q = sk.endpoints(s, line)
    sk.add_constraint(s, "dx", [p, a], 2)
    sk.add_constraint(s, "dy", [q, b], 0)
    snap = evaluate(doc)
    key = ("sketch", s["id"])
    plan = Deletion(doc, snap, [("body", source)])
    assert len(plan.issues) == 1 and "External" in plan.issues[0].reason
    plan.isolate(key)
    draft = plan.draft()
    kept = draft.sketch(s["id"])
    assert kept["support"] == s["support"]
    assert kept["external_refs"][a[1]] == base
    assert kept["external_refs"][b[1]]["isolated"] and not kept["external_refs"][b[1]]["key"]
    assert len(DependencyGraph(draft).parents(key)) == 2
    assert evaluate(draft)["frames"][s["id"]] == snap["frames"][s["id"]]
    assert s["external_refs"][b[1]] == other


def test_half_turn_arc_uses_the_trimmed_interval_and_all_corner_roles():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(10, 15, 10, 25)])
    doc.add_feature("Shaft", profile["id"], angle=180)
    snapshot = evaluate(doc)
    assert all(snapshot["topology_keys"]["point"]) and len(snapshot["corner_refs"]) == 8
    i = next(i for i, edge in enumerate(snapshot["boundary_refs"]) if edge and edge["kind"] == "arc")
    v = external.external_candidate(snapshot, PLANES["ZX"], "edge", i)["geometry"]
    assert v["end"] - v["start"] == pytest.approx(math.pi)
    assert sk.midpoint(v)[0] < -9


def test_only_a_sketch_after_the_split_loses_its_projected_edge():
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 30)])
    pad = doc.add_feature("Pad", base["id"])

    def link_front_edge():
        current = evaluate(doc)
        i = next(i for i, line in enumerate(current["edge_refs"])
                 if line and np.allclose(np.array(line["points"])[:, 1:], [[0, 10], [0, 10]]))
        s = sketch(doc)
        edge = external.attach(s, external.external_candidate(current, PLANES["XY"], "edge", i))
        line = sk.add_line(s, [4, 5], [15, 5], auto=False)
        sk.add_constraint(s, "parallel", [line, edge])
        return s

    early = link_front_edge()
    slot = doc.add_sketch({"feature": pad["id"], "role": 2}, [rectangle(18, 2, 4, 26)])
    doc.add_feature("Pocket", slot["id"], length=2)
    late = link_front_edge()
    evaluate(doc)
    slot["entities"][0].update(rectangle(18, -2, 4, 34))
    with pytest.raises(ValueError, match=rf'{late["name"]}: External .* missing or ambiguous'):
        evaluate(doc)
    prefix = evaluate(doc.before_sketch(late["id"]))
    assert early["id"] in prefix["resolved_sketches"]
    key = next(iter(early["external_refs"].values()))["key"]
    assert key not in prefix["topology_keys"]["edge"]
