"""Dress-up target expansion on real snapshots, independent of the GUI."""

import math

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.document import PartDocument, circle, evaluate, rectangle, sample_document
from watcad.dressup import candidate, distances, resolve_targets
from watcad.viewdata import assemble_snapshot


def cap(snapshot, pad):
    return next(f["index"] for f in snapshot["faces"] if (f["feature"], f["role"]) == (pad["id"], 2))


def test_face_includes_inner_loops_and_hole_setbacks_follow_the_selected_side():
    doc = sample_document()
    snap = evaluate(doc)
    pad = doc.features[0]
    feature = doc.add_dress_up("Chamfer", mode="lengths", length1=1.2, length2=.5)
    top = candidate(snap, feature, "face", cap(snap, pad))
    feature["targets"] = [top]
    perimeter = resolve_targets(snap, feature)
    assert len(perimeter) == len({e["role"] for e in perimeter}) == 8
    assert all(0 < e["role"] < 2**62 and e["first"] == [pad["id"], 2] for e in perimeter)
    rims = [e for e in perimeter if e["kind"] == "circle"]
    assert len(rims) == 4
    for edge in rims:
        center = snap["boundary_refs"][edge["index"]]["center"]
        # On a hole the top face points away from the circle's center.
        assert np.asarray(edge["origin"]) - center == pytest.approx(3 * np.asarray(edge["u"]))
        assert edge["v"] == pytest.approx([0, 0, -1])
        assert edge["beta"] == pytest.approx(90)
        assert (edge["d1"], edge["d2"]) == (1.2, .5)
    rim = rims[0]
    wall = rim["faces"][1]
    single = candidate(snap, feature, "edge", rim["index"], wall)
    feature["targets"] = [single]
    only, = resolve_targets(snap, feature)
    assert only["first"] == wall and only["u"] == rim["v"] and only["v"] == rim["u"]
    # Overlapping selections count once, and the first chosen side wins.
    feature["targets"] = [single, top]
    assert len(resolve_targets(snap, feature)) == 8
    assert resolve_targets(snap, feature)[0]["first"] == wall
    feature.update(reverse=True, flipped=[single["key"]])
    reversed_edges = resolve_targets(snap, feature)
    assert reversed_edges[0] == only
    assert all(edge["first"] != rim["first"] for edge in reversed_edges[1:])


def test_dynamic_face_and_explicit_edge_survive_an_upstream_hole():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 100, 60)])
    pad = doc.add_feature("Pad", profile["id"])
    holes = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(20, 20, 8)])
    doc.add_feature("Pocket", holes["id"], through_all=True)
    snap = evaluate(doc)
    feature = doc.add_dress_up("EdgeFillet")
    feature["targets"] = [candidate(snap, feature, "face", cap(snap, pad))]
    original = resolve_targets(snap, feature)
    assert len(original) == 5
    assert {f["role"] for f in evaluate(doc)["faces"] if f["feature"] == feature["id"]} == {
        e["role"] for e in original}
    selected = candidate(snap, feature, "edge", original[0]["index"])
    holes["entities"].append(circle(70, 20, 8))
    doc.assign_entity_ids(holes)
    updated = evaluate(doc.before_feature(feature["id"]))
    expanded = resolve_targets(updated, feature)
    assert len(expanded) == 6
    assert {f["role"] for f in evaluate(doc)["faces"] if f["feature"] == feature["id"]} == {
        e["role"] for e in expanded}
    assert {(e["key"], e["role"]) for e in original} < {(e["key"], e["role"]) for e in expanded}
    individual, = resolve_targets(updated, {**feature, "targets": [selected]})
    assert individual["role"] == original[0]["role"]


def test_tangent_chain_in_second_body_survives_hide_show_and_keeps_wall_side():
    doc = sample_document()
    owner = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [], body_id=owner)
    profile.update(sk.normalize(profile))
    sk.add_arc(profile, [10, 0], 5, -math.pi / 2, math.pi / 2)
    sk.add_line(profile, [10, 5], [-10, 5], auto=False)
    sk.add_arc(profile, [-10, 0], 5, math.pi / 2, 3 * math.pi / 2)
    sk.add_line(profile, [-10, -5], [10, -5], auto=False)
    pad = doc.add_feature("Pad", profile["id"])
    snap = evaluate(doc)
    feature = doc.add_dress_up("Chamfer", body_id=owner)
    seed = next(i for i, ref in enumerate(snap["boundary_refs"])
                if ref and ref["kind"] == "line" and [pad["id"], 2] in ref["faces"])
    wall = snap["boundary_refs"][seed]["faces"][1]
    feature["targets"] = [candidate(snap, feature, "edge", seed, wall)]
    edges = resolve_targets(snap, feature)
    assert len(edges) == 4 and {e["kind"] for e in edges} == {"line", "arc"}
    assert all(e["u"] == pytest.approx([0, 0, -1]) for e in edges)
    visible = resolve_targets(assemble_snapshot(snap, [0]), feature)
    assert [e["role"] for e in visible] == [e["role"] for e in edges]
    assert [e["index"] for e in visible] != [e["index"] for e in edges]
    feature["tangent"] = False
    assert resolve_targets(snap, feature) == [edges[0]]
    with pytest.raises(ValueError, match="target body"):
        candidate(snap, feature, "face", cap(snap, doc.features[0]))
    with pytest.raises(ValueError, match="smooth"):
        candidate(snap, feature, "edge", snap["mesh"]["edge_tangent"].index(True))


def test_shaft_rim_prefers_flat_face_even_when_tag_is_second():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(4, 0, 12, 7)])
    doc.add_feature("Shaft", profile["id"], axis_ref={"kind": "global", "axis": "Y"})
    snap = evaluate(doc)
    feature = doc.add_dress_up("Chamfer")
    index = next(i for i, ref in enumerate(snap["dressup_refs"])
                 if ref and ref["surfaces"] == ["ruled", "plane"])
    feature["targets"] = [candidate(snap, feature, "edge", index)]
    rim, = resolve_targets(snap, feature)
    assert rim["first"] == rim["faces"][1]
    assert abs(rim["v"][1]) == pytest.approx(1)
    with pytest.raises(ValueError, match="seam"):
        candidate(snap, feature, "edge", snap["mesh"]["edge_seam"].index(True))


@pytest.mark.parametrize("beta, angle, ratio", [(90, 30, 1/math.sqrt(3)), (60, 60, 1), (120, 30, 1)])
def test_chamfer_normal_section_modes_round_trip(beta, angle, ratio):
    a, b, _ = distances(dict(mode="angle", angle=angle, length1=3.), beta)
    assert b == pytest.approx(a * ratio)
    assert distances(dict(mode="lengths", length1=a, length2=b), beta)[2] == pytest.approx(angle)


@pytest.mark.parametrize("angle", [0, -1, 60, 90, math.nan, math.inf])
def test_invalid_chamfer_angle_in_obtuse_section(angle):
    with pytest.raises(ValueError, match="Angle"):
        distances(dict(mode="angle", length1=1., angle=angle), 120)


def test_missing_edge_and_invalid_parameters():
    doc = sample_document()
    snap = evaluate(doc)
    feature = doc.add_dress_up("EdgeFillet")
    feature["targets"] = [candidate(snap, feature, "edge", 0)]
    with pytest.raises(ValueError, match="Radius"):
        resolve_targets(snap, {**feature, "radius": math.nan})
    with pytest.raises(ValueError, match="first side"):
        candidate(snap, feature, "edge", 0, (123, 456))
    with pytest.raises(ValueError, match="missing"):
        resolve_targets(assemble_snapshot(snap, [0]), feature)


def test_face_expansion_rejects_both_halves_of_a_split_edge():
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 100, 60)])
    pad = doc.add_feature("Pad", base["id"])
    notch = doc.add_sketch({"feature": pad["id"], "role": 2}, [rectangle(45, 5, 10, 15)])
    doc.add_feature("Pocket", notch["id"], length=4.)
    snap = evaluate(doc)
    feature = doc.add_dress_up("Chamfer")
    feature["targets"] = [candidate(snap, feature, "face", cap(snap, pad))]
    # Shift the shallow pocket across one side. Two separate straight
    # segments now have the same top/side role pair, but the cap is unique.
    notch["entities"][0].update(rectangle(45, -5, 10, 15))
    split = evaluate(doc.before_feature(feature["id"]))
    assert split["topology_keys"]["edge"].count(None) == 2
    with pytest.raises(ValueError, match="ambiguous"):
        candidate(split, feature, "face", cap(split, pad))
    with pytest.raises(ValueError, match="ambiguous"):
        resolve_targets(split, feature)
