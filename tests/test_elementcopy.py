"""Tree clipboard remapping across different Part namespaces and replay order."""
from copy import deepcopy
import math

import pytest

from watcad import bodycopy
from watcad.document import History, PartDocument, circle, evaluate, rectangle, sample_document
from watcad.dressup import candidate
from watcad.elementcopy import capture, prepare
from watcad.measurement import direct, solid_target
from watcad.partfile import load_history, save_candidate

from test_bodycopy import restored
from test_bodyfile import VIEW
from test_boolean_file import nested, block
from test_circular_pattern import Z, disk


def feature(obj):
    return "feature", obj["id"]


def test_paste_pattern_on_body_or_feature_or_with_seed():
    src = disk()
    seed = src.features[-1]
    p = src.add_pattern(seed["id"], Z, 4)
    p.update(variable_pitch=True, pitches={"0": 60.})
    snap = evaluate(src)
    clip = capture(src, snap, [feature(p)])
    copied = deepcopy(clip)
    dst = PartDocument()
    b = dst.add_body()["id"]
    block(dst, b, (19, 0, 1, 1), 4)
    proposal = prepare(dst, clip, target=("body", b))
    assert not proposal.issues
    assert proposal.draft.features[-1]["seed_id"] is None
    assert proposal.draft.features[-1]["pitches"] == {"0": 60.}
    assert evaluate(proposal.draft)["bodies"][b]["metrics"]["volume"] == pytest.approx(16.)
    assert len(dst.features) == 1 and clip == copied
    dst = disk()
    plan = prepare(dst, clip, target=feature(dst.features[-1]))
    assert plan.draft.features[-1]["seed_id"] == dst.features[-1]["id"]
    assert evaluate(plan.draft)["metrics"]["volume"] == pytest.approx(snap["metrics"]["volume"])
    dst = PartDocument()
    dst.add_sketch({"plane": "XY"}, [circle(20, 0, 3)])
    dst.add_feature("Pad", dst.sketches[0]["id"], length=2.)
    src = PartDocument()
    profile = src.add_sketch({"plane": "XY"}, [rectangle(5, 0, 1, 2)])
    seed = src.add_feature("Pad", profile["id"], length=4.)
    p = src.add_pattern(seed["id"], Z)
    clip = capture(src, evaluate(src), [feature(p), feature(seed), ("sketch", profile["id"])])
    plan = prepare(dst, clip, target=("body", 0))
    assert len(plan.draft.sketches) == 2
    assert plan.draft.features[-1]["seed_id"] == plan.draft.features[-2]["id"]
    assert evaluate(plan.draft)["metrics"]["volume"] == pytest.approx(32 + 4.5*math.pi)
    assert restored(plan.draft) == plan.draft


def test_edited_sketch_reuse_and_cross_part_id_collision():
    src = sample_document()
    clip = capture(src, evaluate(src), [feature(src.features[-1])])
    dst = sample_document()
    b = dst.add_body()["id"]
    pad = block(dst, b, (0, 0, 100, 60), 10)
    plan = prepare(dst, clip, target=("body", b))
    issue, = plan.issues
    assert issue["kind"] == "support" and issue["resolved"]
    assert "isolated" in plan.draft.sketches[-1]["support"]
    plan.replace(issue, {"feature": pad["id"], "role": 2})
    assert evaluate(plan.draft)["bodies"][b]["metrics"]["volume"] == pytest.approx(60000 - 360*math.pi)
    assert dst != plan.draft
    same = prepare(dst, clip, target=("body", b), same_part=True)
    assert not same.issues
    assert same.draft.sketches[-1]["support"] == src.sketches[-1]["support"]
    selected = dst.add_sketch({"feature": pad["id"], "role": 2}, [circle(15, 15, 8)], body_id=b)
    reuse = prepare(dst, clip, target=("sketch", selected["id"]))
    assert not reuse.issues and reuse.draft.sketches == dst.sketches
    assert reuse.draft.features[-1]["sketch_id"] == selected["id"]
    assert evaluate(reuse.draft)["bodies"][b]["metrics"]["volume"] == pytest.approx(60000 - 160*math.pi)
    orphan = prepare(PartDocument(), clip, same_part=True)
    assert orphan.issues and "isolated" in orphan.draft.sketches[-1]["support"]


def test_plane_geometry_and_external_input_replacement():
    src = PartDocument()
    plane = src.add_geometry("Plane", plane={"plane": "XY"}, offset=7)
    plane_ref = {"geometry": plane["id"]}
    line = src.add_geometry("Circle", center=[0, 0, 7], plane=plane_ref, radius=2)
    snap = evaluate(src)
    clip = capture(src, snap, [("geometry", line["id"])])
    dst = PartDocument()
    group = dst.add_group()["id"]
    dst.add_geometry("Point", method="coordinates", x=10, y=0, z=0)
    p = prepare(dst, clip, target=("group", group))
    item = p.draft.geometry_features[-1]
    assert item["group_id"] == group
    assert "isolated" in item["params"]["plane"]
    assert p.issues[0]["path"] == ("plane",)
    assert evaluate(p.draft)["geometries"][item["id"]]["radius"] == 2
    p.replace(p.issues[0], {"plane": "ZX"})
    assert item["params"]["plane"] == {"plane": "ZX"}
    p = prepare(dst, capture(src, snap, [("plane", "ZX")]), target=("body", 0))
    assert p.keys[0][0] == "geometry" and p.draft.geometry_groups[-1]["body_id"] == 0
    assert evaluate(p.draft)["geometries"][p.keys[0][1]]["frame"]["o"] == [0., 0., 0.]


def test_nested_sets_with_display_order_and_associative_support(tmp_path):
    src = PartDocument()
    first = src.add_group(name="Inputs", body_id=0)["id"]
    plane = src.add_geometry("Plane", plane={"plane": "XY"}, offset=9)["id"]
    nested_set = src.add_group(name="Construction", parent_id=first)["id"]
    src.set_group_order(first, [plane, nested_set])
    point = src.add_geometry("Point", method="coordinates", x=1, y=2, z=3)["id"]
    line = src.add_geometry("Line", method="two_points", points=[{"geometry": point}, [1, 2, 10]])["id"]
    shape = block(src, 0, (0, 0, 15, 20), 4, support={"geometry": plane})
    src.appearance["geometry", line] = {"color": "#222222"}
    snap = evaluate(src)
    dst = PartDocument()
    target = dst.add_body()["id"]
    clip = capture(src, snap, [("group", first), ("group", nested_set), ("geometry", line), feature(shape)])
    p = prepare(dst, clip, target=("body", target))
    assert not p.issues and len(p.keys) == 2
    assert p.draft.geometry_groups[0]["body_id"] == target
    assert p.draft.geometry_groups[0]["child_order"] == [p.draft.geometry_features[0]["id"], p.draft.geometry_groups[1]["id"]]
    assert p.draft.geometry_features[2]["params"]["points"][0] == {"geometry": p.draft.geometry_features[1]["id"]}
    assert p.draft.sketches[-1]["support"] == {"geometry": p.draft.geometry_features[0]["id"]}
    h = History(dst, evaluate(dst))
    h.commit(p.draft, evaluate(p.draft))
    assert h.undo() and h.document == dst and h.redo()
    file = tmp_path / "Part1.watPart"
    save_candidate(h, file, VIEW, None)
    opened, _ = load_history(file)
    assert opened.document == p.draft
    copied = bodycopy.capture(src, snap, [0])
    full, result, (owner,) = bodycopy.paste(dst, copied)
    assert len(full.geometry_groups) == 2
    assert full.geometry_groups[0]["body_id"] == owner
    assert result["bodies"][owner]["metrics"]["volume"] == pytest.approx(1200)
    assert restored(full) == full


def test_shape_with_unavailable_exact_fallback():
    src = sample_document()
    face = solid_target(evaluate(src), "face", 0)
    item = src.add_geometry("Extract", surface=face)
    snap = evaluate(src)
    p = prepare(sample_document(), capture(src, snap, [("geometry", item["id"])]))
    issue, = p.issues
    assert not issue["resolved"] and issue["fallback"] is None
    assert p.draft.geometry_features[0]["params"]["surface"] is None
    p.replace(issue, face)
    assert evaluate(p.draft)["geometries"]


def test_measure_fixed_and_live():
    src = sample_document()
    snap = evaluate(src)
    index = next(i for i, r in enumerate(snap["boundary_refs"]) if r and r["kind"] == "circle")
    m = src.add_measure("item", [solid_target(snap, "edge", index)], {})
    m["result"] = direct(src, snap, m)
    key = ("measure", m["id"])
    dst = sample_document()
    p = prepare(dst, capture(src, snap, [key]))
    issue, = p.issues
    assert issue["kind"] == "measure" and not issue["resolved"]
    assert p.draft.measures[-1]["targets"] == [None]
    p.replace(issue, solid_target(evaluate(dst), "edge", index))
    assert restored(p.draft) == p.draft
    live = prepare(src, capture(src, snap, [key]), same_part=True)
    assert not live.issues
    assert live.draft.measures[-1]["targets"] == m["targets"]
    m["fixed"] = True
    fixed = prepare(PartDocument(), capture(src, snap, [key]))
    assert not fixed.issues and restored(fixed.draft) == fixed.draft
    assert fixed.draft.measures[-1]["result"] == m["result"]
    m["fixed"] = False
    combined = prepare(PartDocument(), capture(src, snap, [key, ("body", 0)]))
    assert not combined.issues
    assert combined.draft.measures[-1]["targets"][0]["body"] == combined.draft.bodies[1]["id"]
    assert restored(combined.draft) == combined.draft


def test_boolean_tool_replacement():
    src, tool, child = nested()
    add = next(f for f in src.features if f["kind"] == "Add")
    dst = PartDocument()
    block(dst, 0, (0, 0, 40, 30), 10)
    spare = dst.add_body()["id"]
    block(dst, spare, (39, 10, 6, 4), 5)
    clip = capture(src, evaluate(src), [feature(add), ("body", tool), ("body", child)])
    assert clip.keys == (feature(add),)
    p = prepare(dst, clip)
    assert len(p.draft.bodies) == 4
    assert evaluate(p.draft)["bodies"][0]["metrics"]["volume"] == pytest.approx(12336)
    op = p.items[p.keys[0][1]]
    op["tool_body_id"] = spare
    p.prune_inputs(p.draft)
    assert p.draft.bodies == dst.bodies
    assert evaluate(p.draft)["bodies"][0]["metrics"]["volume"] == pytest.approx(12100)
    assert restored(p.draft) == p.draft


def test_copy_dressup_and_consumed_tool_work_prefix():
    src = PartDocument()
    pad = block(src, 0, (0, 0, 10, 10), 3)
    snap = evaluate(src)
    op = src.add_dress_up("Chamfer", mode="lengths", length1=.2, length2=.3)
    op["targets"] = [candidate(snap, op, "face", 0)]
    final = evaluate(src)
    clip = capture(src, final, [feature(op)])
    dst, tool, _ = nested()
    draft = prepare(dst, clip, target=("body", tool))
    assert draft.issues[0]["kind"] == "targets" and not draft.issues[0]["resolved"]
    assert draft.draft.features[-1]["targets"] == []
    assert draft.draft.ranks()[draft.keys[0][1]] < draft.draft.ranks()[dst.consumer(tool)["id"]]
    combined = prepare(PartDocument(), capture(src, final, [feature(pad), feature(op)]))
    assert not combined.issues
    assert evaluate(combined.draft)["metrics"]["volume"] == pytest.approx(final["metrics"]["volume"])


def test_current_solid_pattern_with_its_generated_faces_and_empty_destination():
    src = PartDocument()
    pad = block(src, 0, (8, 0, 3, 4), 5)
    pattern = src.add_pattern(None, Z, 3)
    snap = evaluate(src)
    edge = next(i for i, k in enumerate(snap["topology_keys"]["edge"])
                if k and all(fid == pattern["id"] for fid, _ in k[3]))
    m = src.add_measure("item", [solid_target(snap, "edge", edge)], {})
    m["result"] = direct(src, snap, m)
    dst = PartDocument()
    with pytest.raises(ValueError, match="solid"):
        prepare(dst, capture(src, snap, [feature(pattern)]), target=("body", 0))
    dst.add_body()
    plan = prepare(dst, capture(src, snap, [feature(pad), feature(pattern), ("measure", m["id"])]))
    assert not plan.issues
    m_copy = plan.draft.measures[0]
    assert evaluate(plan.draft)["measure_results"][m_copy["id"]]["length"] == m["result"]["length"]
    assert restored(plan.draft) == plan.draft


def test_result_solid_to_empty_body_only():
    src = disk()
    clip = bodycopy.capture(src, evaluate(src, export_bodies=(0,)), [0])
    result, snap, (b,) = bodycopy.paste(PartDocument(), clip, mode="result")
    solid = result.features[-1]
    transfer = capture(result, snap, [feature(solid)])
    with pytest.raises(ValueError, match="empty"):
        prepare(src, transfer)
    p = prepare(PartDocument(), transfer)
    assert len(p.draft.solids) == 1
    assert evaluate(p.draft)["metrics"]["volume"] == snap["bodies"][b]["metrics"]["volume"]
    assert restored(p.draft) == p.draft


def test_pending_body_with_construction_history_retains_ownership_and_color(tmp_path):
    src = PartDocument()
    base = block(src, 0, (0, 0, 20, 20), 4)
    owner = src.add_body()["id"]
    group = src.add_group(body_id=owner)["id"]
    origin = src.add_geometry("Point", method="coordinates", x=0, y=0, z=0)["id"]
    src.appearance["geometry", origin] = {"color": "#334455"}
    src.appearance["group", group] = {"transparency": 30}
    block(src, owner, (2, 2, 5, 3), 6, support={"feature": base["id"], "role": 2})
    clip = bodycopy.capture(src, evaluate(src), [owner])
    draft, snap, (pending,) = bodycopy.paste(PartDocument(), clip)
    assert not draft.geometry_groups and not draft.geometry_features
    assert "pending" in draft.body(pending)
    file = tmp_path / "Pending.watPart"
    save_candidate(History(draft, snap), file, VIEW, None)
    opened, _ = load_history(file)
    repaired, result, _ = bodycopy.repair(opened.draft(), pending, auto=True)
    assert repaired.geometry_groups[0]["body_id"] == pending
    assert repaired.appearance["geometry", repaired.geometry_features[0]["id"]] == {"color": "#334455"}
    assert result["bodies"][pending]["metrics"]["volume"] == pytest.approx(90)


def test_profile_reassignment_does_not_transfer_source_to_existing_sketch():
    from test_codehistory import generated
    from watcad.codehistory import sources
    h = generated()
    first = feature(h.document.features[0])
    clip = capture(h.document, h.snapshot, [first])
    dst = PartDocument()
    sketch = dst.add_sketch({"plane": "XY"}, [rectangle(0, 0, 5, 6)])
    plan = prepare(dst, clip, target=("sketch", sketch["id"]))
    copied = History(plan.draft, evaluate(plan.draft))
    assert not sources(copied, ("sketch", sketch["id"]))
    code, = sources(copied, plan.keys[0])
    assert code["code"] == sources(h, first)[0]["code"] and code["status"] == "Out of Sync"
    assert restored(copied.document) == copied.document


def test_mixed_body_and_plane_refs_preserve_external_order():
    src = PartDocument()
    body = src.add_body()["id"]
    second = src.add_body()["id"]
    group = src.add_group(body_id=body)["id"]
    inside = src.add_geometry("Plane", plane={"plane": "XY"}, offset=3)
    external = src.add_group()["id"]
    top = src.add_geometry("Plane", plane={"geometry": inside["id"]}, offset=5)
    first = block(src, body, (0, 0, 2, 3), 4, support={"geometry": top["id"]})
    pad = block(src, second, (7, 0, 2, 3), 4, support={"geometry": inside["id"]})
    snap = evaluate(src)
    clip = capture(src, snap, [feature(first), ("body", body), ("group", external), feature(pad)])
    assert len(clip.keys) == 3
    dst = PartDocument()
    owner = dst.add_group()["id"]
    plan = prepare(dst, clip, target=("group", owner))
    assert not plan.issues
    child = plan.draft.geometry_groups[1]
    assert child["body_id"] == plan.draft.bodies[-1]["id"] and child["parent_id"] is None
    assert plan.draft.geometry_groups[2]["parent_id"] == owner
    assert restored(plan.draft) == plan.draft
    after = evaluate(plan.draft)
    assert after["bodies"][0]["metrics"]["centroid"][2] == pytest.approx(5.)
    assert after["bodies"][child["body_id"]]["metrics"]["centroid"][2] == pytest.approx(10.)
    plane = dst.add_geometry("Plane", plane={"plane": "XY"}, offset=15)
    profile = prepare(dst, capture(src, snap, [feature(pad)]), target=("geometry", plane["id"]))
    assert profile.draft.sketches[-1]["support"] == {"geometry": plane["id"]}
    assert evaluate(profile.draft)["metrics"]["centroid"][2] == pytest.approx(17.)


def test_surface_history_and_shared_code_does_not_execute_on_paste():
    from watcad.cadscript import execute
    from watcad.codehistory import sources
    from watcad.scriptgeometry import EXAMPLE
    empty = PartDocument()
    src = History(empty, evaluate(empty))
    doc, snap, bindings, _ = execute(empty, EXAMPLE)
    src.commit(doc, snap, source=dict(origin="ai", bindings=bindings, code=EXAMPLE))
    dst = PartDocument()
    first = dst.add_group()["id"]
    proposal = prepare(dst, capture(src.document, snap, [("group", 1)]), target=("group", first))
    assert not proposal.issues
    assert restored(proposal.draft) == proposal.draft
    result = evaluate(proposal.draft)
    h = History(proposal.draft, result)
    linked, = sources(h, proposal.keys[0])
    assert linked["code"] == EXAMPLE
    area = next(g["area"] for g in result["geometries"].values() if "area" in g)
    assert area == pytest.approx(snap["geometries"][7]["area"])


def test_frozen_measure_survives_missing_legacy_curve_and_stale_target_is_rejected():
    src = disk()
    sketch = src.sketches[-1]
    old = sketch["entities"][0]["id"]
    m = src.add_measure("item", [dict(kind="sketch", id=sketch["id"], ref=["e", old])],
                        dict(kind="point", point=[1., 2., 3.], anchor=[1., 2., 3.]), fixed=True)
    # The historical target was later removed, but its fixed reading is valid.
    sketch["entities"][0]["id"] = src.allocate()
    clip = capture(src, evaluate(src), [("sketch", sketch["id"]), ("measure", m["id"])])
    dst = PartDocument()
    with pytest.raises(ValueError, match="existing paste destination"):
        prepare(dst, clip, target=("sketch", sketch["id"]))
    p = prepare(dst, clip)
    target = p.draft.measures[0]["targets"][0]
    assert target["ref"][1] != p.draft.sketches[0]["entities"][0]["id"]
    assert p.draft.measures[0]["result"] == m["result"]
    assert restored(p.draft) == p.draft
