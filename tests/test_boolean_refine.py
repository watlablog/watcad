"""Boolean cleanup removes new partitions, not boundaries owned by earlier features."""

from collections import Counter
import math

import pytest

from watcad import external, sketch
from watcad.document import PartDocument, circle, evaluate, rectangle, sample_document
from watcad.dressup import candidate
from watcad.references import PLANES


def pad(doc, owner, entity, z=0, height=10):
    support = {"isolated": dict(PLANES["XY"], o=[0, 0, z])}
    profile = doc.add_sketch(support, [entity], body_id=owner)
    return doc.add_feature("Pad", profile["id"], length=height)


def trim_regions(doc, tool):
    op = doc.add_boolean("UnionTrim", tool)
    op["analyze"] = True
    regions = evaluate(doc)["boolean_regions"][op["id"]]
    del op["analyze"]
    return op, regions


def filleted_plate():
    doc = sample_document()
    plain = evaluate(doc)
    top = next(f["index"] for f in plain["faces"]
               if (f["feature"], f["role"]) == (doc.features[0]["id"], 2))
    fillet = doc.add_dress_up("EdgeFillet", radius=1.)
    fillet["targets"] = [candidate(plain, fillet, "face", top)]
    tool = doc.add_body()["id"]
    pad(doc, tool, circle(0, 0, 100), height=1000)
    return doc, tool


def test_trim_away_entire_cylinder_restores_filleted_plate_and_all_its_references():
    # The R50 intersection cuts both the top face and three circular edges
    # around the hole at (10, 50). Merely merging the planar faces loses those edges.
    doc, tool = filleted_plate()
    before = evaluate(doc)
    op, regions = trim_regions(doc, tool)
    op["remove"] = [r["key"] for r in regions if r["side"] == "tool"]
    after = evaluate(doc)
    metrics = after["bodies"][0]["metrics"]
    assert metrics["valid"] and metrics["manifold"] and metrics["face_count"] == 18
    assert metrics["volume"] == pytest.approx(before["bodies"][0]["metrics"]["volume"])
    for kind in ("face", "edge", "point"):
        assert Counter(after["topology_keys"][kind]) == Counter(before["topology_keys"][kind])
    assert after["consumed"] == {tool: op["id"]}

    # The top is still the original Pad end face, usable as a sketch support.
    support = {"feature": doc.features[0]["id"], "role": 2}
    boss = doc.add_sketch(support, [circle(50, 30, 4)])
    doc.add_feature("Pad", boss["id"], length=5)
    result = evaluate(doc)
    assert result["frames"][boss["id"]]["o"][2] == pytest.approx(10)
    assert result["bodies"][0]["metrics"]["volume"] == pytest.approx(metrics["volume"] + 20 * math.pi)


def test_trim_to_common_preserves_the_real_r50_rim():
    doc, tool = filleted_plate()
    op, regions = trim_regions(doc, tool)
    op["remove"] = [r["key"] for r in regions if r["side"] != "common"]
    body = evaluate(doc)["bodies"][0]
    common = next(r for r in regions if r["side"] == "common")
    assert body["metrics"]["volume"] == pytest.approx(common["volume"])
    # The hole interrupts the arc. Both remaining segments border the cylinder wall.
    rim = [i for i, ref in enumerate(body["boundary_refs"])
           if ref and ref["kind"] == "arc" and math.isclose(ref["radius"], 50)
           and math.isclose(ref["center"][2], 10)]
    assert len(rim) == 2
    assert all(not body["mesh"]["edge_tangent"][i] for i in rim)


def test_discarded_cylinder_does_not_split_old_rims_when_another_tip_is_kept():
    doc, tool = filleted_plate()
    pad(doc, tool, circle(65, 30, 4), height=25)
    before = evaluate(doc)
    op, regions = trim_regions(doc, tool)
    tips = [r for r in regions if r["side"] == "tool"]
    assert len(tips) == 2
    op["remove"] = [max(tips, key=lambda r: r["volume"])["key"]]
    after = evaluate(doc)
    # The small boss changes the result. The discarded R50 cylinder must
    # still leave no imprint on the three original rims around (10, 50).
    metrics = after["bodies"][0]["metrics"]
    assert metrics["face_count"] == 20
    assert metrics["volume"] == pytest.approx(before["bodies"][0]["metrics"]["volume"] + 60 * math.pi)
    for kind in ("face", "edge", "point"):
        original = {key for key in before["topology_keys"][kind] if key and key[1] == 0}
        missing = original.difference(after["topology_keys"][kind])
        assert not missing


def test_equal_volume_trim_keeps_the_chosen_operand_and_its_own_tool_history():
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 20, 20))
    tool = doc.add_body()["id"]
    second = pad(doc, tool, rectangle(10, 0, 20, 20))
    op, regions = trim_regions(doc, tool)
    op["remove"] = [r["key"] for r in regions if r["side"] == "target"]
    bodies = evaluate(doc)["bodies"]
    # Same volume as the target, but all the retained cells belong to the tool.
    assert bodies[0]["metrics"]["centroid"] == pytest.approx([20, 10, 5])
    assert bodies[0]["metrics"]["face_count"] == 6
    assert {f["feature"] for f in bodies[0]["faces"]} == {op["id"]}
    assert {f["feature"] for f in bodies[tool]["faces"]} == {second["id"]}


def test_trim_cross_to_l_joins_coplanar_faces_across_operands():
    doc = PartDocument()
    pad(doc, 0, rectangle(0, -5, 60, 10))
    tool = doc.add_body()["id"]
    pad(doc, tool, rectangle(25, -30, 10, 60))
    op, regions = trim_regions(doc, tool)
    op["keep"] = [next(r["key"] for r in regions if r["side"] == side) for side in ("target", "tool")]
    body = evaluate(doc)["bodies"][0]
    assert body["metrics"]["volume"] == pytest.approx(6000)
    assert body["metrics"]["face_count"] == 8  # Six walls and two single L-shaped caps.
    assert len(body["mesh"]["edges"]) == 18
    assert not any(body["mesh"]["edge_tangent"])


def add_boss(doc, x, y, diameter):
    # A cylinder projects 5 mm below and 7 mm above the plate. Keep only the upper tip.
    tool = doc.add_body()["id"]
    cylinder = pad(doc, tool, circle(x, y, diameter), z=-5, height=22)
    op, regions = trim_regions(doc, tool)
    tips = [r for r in regions if r["side"] == "tool"]
    op["remove"].append(min(tips, key=lambda r: r["volume"])["key"])
    return op, cylinder


def test_trim_removes_bottom_partition_but_keeps_top_boss():
    doc = PartDocument()
    base = pad(doc, 0, rectangle(0, 0, 20, 20))
    add_boss(doc, 10, 10, 10)
    body = evaluate(doc)["bodies"][0]
    assert body["metrics"]["volume"] == pytest.approx(4000 + 175 * math.pi)
    assert body["metrics"]["face_count"] == 8
    assert any((f["feature"], f["role"]) == (base["id"], 1) for f in body["faces"])
    assert sorted(r["center"][2] for r in body["boundary_refs"]
                  if r and r["kind"] == "circle") == pytest.approx([10, 17])


def legacy_plate():
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 20, 20))
    old, cylinder = add_boss(doc, 10, 10, 10)
    del old["refine"]  # Old files retain the bottom disk and its selectable circular rim.
    original = evaluate(doc)
    index, = [i for i, smooth in enumerate(original["bodies"][0]["mesh"]["edge_tangent"]) if smooth]
    assert original["topology_keys"]["edge"][index] is not None
    return doc, cylinder, original, index


def test_new_trim_preserves_a_legacy_split_used_as_support_and_projection():
    doc, cylinder, original, index = legacy_plate()
    key = original["topology_keys"]["edge"][index]
    add_boss(doc, 2, 2, 2)
    rebuilt = evaluate(doc)
    assert key in rebuilt["topology_keys"]["edge"]
    assert sum(rebuilt["bodies"][0]["mesh"]["edge_tangent"]) == 1

    # Both halves of the old face must retain their names, even when the new
    # intersection touches the same plane. Rebuild a dependent projection too.
    feature, role = key[3][0]
    support = {"feature": feature, "role": role}
    frame = external.support_frame(original, support)
    profile = sketch.normalize(doc.add_sketch(support, []))
    doc.sketches[-1] = profile
    projected = external.attach(profile, external.external_candidate(original, frame, "edge", index))
    ring = sketch.add_circle(profile, [10, -10], 5)
    sketch.add_constraint(profile, "equal", [ring, projected])
    doc.sketch(cylinder["sketch_id"])["entities"][0]["radius"] = 4
    solved = evaluate(doc)["resolved_sketches"][profile["id"]]
    assert sketch.curve(solved, ring)["radius"] == pytest.approx(4)


@pytest.mark.parametrize("kind", ["Add", "Remove", "Assemble", "Intersect", "RemoveLump"])
def test_other_booleans_leave_preexisting_coplanar_boundaries_alone(kind):
    doc, _, original, index = legacy_plate()
    key = original["topology_keys"]["edge"][index]
    if kind == "RemoveLump":
        pad(doc, 0, rectangle(35, 35, 5, 5))
        op = doc.add_boolean(kind)
        op["analyze"] = True
        regions = evaluate(doc)["boolean_regions"][op["id"]]
        del op["analyze"]
        op["remove"].append(min(regions, key=lambda r: r["volume"])["key"])
    else:
        tool = doc.add_body()["id"]
        if kind == "Intersect":
            pad(doc, tool, rectangle(-5, -5, 24, 30), z=-5, height=27)
        else:
            pad(doc, tool, rectangle(1, 1, 2, 2), z=6, height=8)
        doc.add_boolean(kind, tool)
    assert key in evaluate(doc)["topology_keys"]["edge"]
