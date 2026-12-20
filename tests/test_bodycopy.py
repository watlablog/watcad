"""Independent and linked Body copies across history, error and SMB boundaries."""

import json

import numpy as np
import pytest

from watcad import external, sketch
from watcad.bodycopy import capture, paste, repair
from watcad.dependencies import DependencyGraph
from watcad.document import History, PartDocument, circle, evaluate, rectangle, sample_document
from watcad.partcodec import decode_document, encode_document
from watcad.references import PLANES


def restored(doc):
    model, appearance = json.loads(json.dumps(encode_document(doc), allow_nan=False))
    return decode_document(doc.name, model, appearance, doc.solids)


def linked():
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 30)])
    pad = doc.add_feature("Pad", base["id"])
    axis = sketch.normalize(doc.add_sketch({"plane": "ZX"}, []))
    doc.sketches[-1] = axis
    _, eid = sketch.add_line(axis, [0, 0], [4, 3], construction=True)
    owner = doc.add_body()["id"]
    support = {"feature": pad["id"], "role": 2}
    profile = doc.add_sketch(support, [rectangle(0, 0, 4, 8)], body_id=owner)
    direction = dict(kind="line", sketch_id=axis["id"], entity_id=eid)
    other = doc.add_feature("Pad", profile["id"], direction_ref=direction, reverse=True)
    child = doc.add_body()["id"]
    hole = doc.add_sketch({"feature": other["id"], "role": 2}, [circle(1, 1, 1)], body_id=child)
    doc.add_feature("Pad", hole["id"])
    return doc, owner, child


def test_tree_order_shared_profile_and_fresh_ids_after_undo():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 10, 5)])
    doc.add_feature("Pad", profile["id"])
    doc.add_feature("Pad", profile["id"], reverse=True)
    other = doc.add_body()["id"]
    doc.add_sketch({"plane": "YZ"}, [circle(0, 0, 1)], body_id=other)
    history = History(doc, evaluate(doc))
    clip = capture(doc, history.snapshot, [other, 0])
    assert not clip.issues and not clip.can_result
    with pytest.raises(ValueError):
        paste(doc, clip, mode="result")
    trial, result, (a, b) = paste(history.draft(), clip, after=0)
    assert [body["id"] for body in trial.bodies] == [0, a, b, other]
    assert len(trial.sketches) == 4
    assert trial.features[-1]["sketch_id"] == trial.features[-2]["sketch_id"] == trial.sketches[2]["id"]
    assert result["bodies"][b]["metrics"] is None
    assert restored(trial) == trial
    history.commit(trial, result)
    assert history.undo() and history.document == doc
    assert history.redo() and history.document == trial
    assert history.undo()
    another, _, (a2, b2) = paste(history.draft(), clip)
    assert b2 > a2 >= trial.next_id and restored(another) == another


def test_group_preserves_internal_refs_and_no_tracks_moved_parent():
    doc, owner, child = linked()
    original = evaluate(doc)
    clip = capture(doc, original, [child, owner])
    assert len(clip.issues) == 2
    doc.features[0]["length"] += 5
    for isolate in (True, False):
        trial, result, (a, b) = paste(doc, clip, isolate=isolate, same_part=True)
        assert not any("pending" in body for body in trial.bodies)
        assert trial.sketches[-1]["support"]["feature"] == trial.features[-2]["id"]
        assert [link.source for link in DependencyGraph(trial).parents(("body", b))] == [
            ("feature", trial.features[-2]["id"])]
        assert trial.features[-2]["reverse"]
        for before, after in ((owner, a), (child, b)):
            center = original["bodies"][before]["metrics"]["centroid"]
            assert result["bodies"][after]["metrics"]["centroid"] == pytest.approx(
                [*center[:2], center[2] + (0 if isolate else 5)])
        assert restored(trial) == trial
    whole = capture(doc, evaluate(doc), [child, 0, owner])
    assert not whole.issues
    trial, _, ids = paste(PartDocument(), whole)
    assert len(ids) == 3 and all("pending" not in b for b in trial.bodies)
    assert trial.features[1]["direction_ref"]["sketch_id"] == trial.sketches[1]["id"]
    assert restored(trial) == trial


def test_foreign_ids_never_reconnect_pending_error_and_downstream():
    doc, owner, child = linked()
    independent = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 10)], body_id=independent)
    doc.add_feature("Pad", profile["id"])
    clip = capture(doc, evaluate(doc, export_bodies=(owner, child, independent)), [owner, child, independent])
    assert clip.can_result
    # Distinct live documents can have identical UUIDs and definition IDs.
    history = History(doc, evaluate(doc))
    trial, result, (a, b, c) = paste(history.draft(), clip)
    assert result["bodies"][a]["metrics"] is None and result["bodies"][b]["metrics"] is None
    assert result["bodies"][c]["metrics"] and "pending" not in trial.body(c)
    history.commit(trial, result)
    assert history.undo() and history.redo()
    opened = restored(history.document)
    assert opened == trial
    with pytest.raises(ValueError):
        repair(opened, a)
    repaired, snap, _ = repair(opened, a, auto=True)
    history.commit(repaired, snap)
    assert repaired.features[-1]["direction_ref"]["kind"] == "isolated"
    assert "isolated" in repaired.sketches[-1]["support"]
    issue, = repaired.body(b)["pending"]["issues"]
    support = {"feature": repaired.features[-1]["id"], "role": 2}
    fixed, snap, _ = repair(history.draft(), b, replacements={issue["id"]: support})
    history.commit(fixed, snap)
    assert fixed.sketches[-1]["support"] == support and not fixed.solids
    assert history.undo() and "pending" in history.document.body(b)
    assert restored(fixed) == fixed
    solid, _, _ = repair(opened, a, as_result=True)
    assert solid.features[-1]["kind"] == "Solid" and restored(solid) == solid


def test_unavailable_fallback_can_be_reassigned_after_an_unsuccessful_auto_repair():
    doc, owner, _ = linked()
    snapshot = evaluate(doc)
    snapshot["frames"].pop(doc.sketches[2]["id"])
    clip = capture(doc, snapshot, [owner])
    trial, _, (a,) = paste(PartDocument(), clip, isolate=True)
    pending = trial.body(a)["pending"]
    assert "No isolated geometry" in pending["message"]
    support, direction = pending["issues"]
    assert support["fallback"] is None and direction["fallback"]
    with pytest.raises(ValueError, match="replacement"):
        repair(trial, a, auto=True)
    assert restored(trial) == trial
    fixed, snapshot, _ = repair(trial, a, replacements={support["id"]: {"plane": "XY"}}, auto=True)
    assert snapshot["bodies"][a]["metrics"]["valid"]
    assert "pending" not in fixed.body(a)


def test_isolated_projection_and_mixed_repair():
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [circle(4, 5, 6)])
    pad = doc.add_feature("Pad", base["id"])
    snapshot = evaluate(doc)
    i = next(i for i, e in enumerate(snapshot["boundary_refs"]) if e and e["kind"] == "circle")
    owner = doc.add_body()["id"]
    profile = sketch.normalize(doc.add_sketch({"feature": pad["id"], "role": 2}, [], body_id=owner))
    doc.sketches[-1] = profile
    edge = external.attach(profile, external.external_candidate(snapshot, PLANES["XY"], "edge", i))
    ring = sketch.add_circle(profile, [4, 5], 3)
    sketch.add_constraint(profile, "concentric", [ring, edge])
    doc.add_feature("Pad", profile["id"], length=2)
    clip = capture(doc, evaluate(doc), [owner])
    trial, _, (a,) = paste(PartDocument(), clip)
    issue, projection = trial.body(a)["pending"]["issues"]
    assert projection["frame"] and projection["kind"] == "projection"
    trial = restored(trial)
    trial, snap, _ = repair(trial, a, auto=True, replacements={issue["id"]: {"plane": "XY"}})
    assert snap["bodies"][a]["metrics"]["centroid"] == pytest.approx([4, 5, 1])
    record = trial.sketches[0]["external_refs"][edge[1]]
    assert record["isolated"] and record["key"] is None
    assert restored(trial) == trial


def test_projected_center_reassignment_preserves_center_semantics_and_rejects_self():
    doc = sample_document()
    snapshot = evaluate(doc)
    i, j = [i for i, k in enumerate(snapshot["topology_keys"]["edge"]) if k and k[2] == "circle"][:2]
    owner = doc.add_body()["id"]
    profile = sketch.normalize(doc.add_sketch({"plane": "XY"}, [], body_id=owner))
    doc.sketches[-1] = profile
    point = external.external_candidate(snapshot, PLANES["XY"], "edge", i, center=True)
    projected = external.attach(profile, point)
    sketch.add_circle(profile, point["geometry"]["points"][0], 1)
    center = ("p", profile["entities"][0]["center"])
    sketch.add_constraint(profile, "coincident", [center, projected])
    clipboard = capture(doc, evaluate(doc), [owner])
    trial, _, (a,) = paste(doc, clipboard)
    issue, = trial.body(a)["pending"]["issues"]
    assert issue["frame"] == PLANES["XY"] and issue["fallback"]["center"]
    ref = external.external_candidate(snapshot, issue["frame"], "edge", j, center=True)
    wrong = dict(ref, center=False)
    with pytest.raises(ValueError, match="compatible"):
        repair(trial, a, replacements={issue["id"]: wrong})
    own = dict(ref, key=("edge", a, *ref["key"][2:]))
    with pytest.raises(ValueError, match="earlier"):
        repair(trial, a, replacements={issue["id"]: own})
    fixed, result, _ = repair(trial, a, replacements={issue["id"]: ref})
    solved = result["resolved_sketches"][fixed.sketches[-1]["id"]]
    assert solved["points"][center[1]] == pytest.approx(ref["geometry"]["points"][0])


def test_no_revalidates_split_parent_and_retry_recovers_reversed_shaft():
    from test_multibody_native import plate
    doc, base, owner = plate()
    edge = next(e for e in evaluate(doc)["edge_refs"]
                if e and np.allclose(np.array(e["points"])[:, 1:], [[0, 10], [0, 10]]))
    support = {"feature": base["id"], "role": 2}
    profile = doc.add_sketch(support, [rectangle(0, 4, 8, 5)], body_id=owner)
    shaft = doc.add_feature("Shaft", profile["id"], angle=20, reverse=True,
                            axis_ref={"kind": "edge", "faces": edge["faces"]})
    slot = doc.add_sketch(support, [rectangle(18, -2, 4, 34)])
    doc.add_feature("Pocket", slot["id"], length=2)
    snapshot = evaluate(doc)
    clip = capture(doc, snapshot, [owner])
    trial, _, (a,) = paste(doc, clip, same_part=True)
    issues = trial.body(a)["pending"]["issues"]
    assert [i["kind"] for i in issues] == ["support", "axis"]
    fixed, rebuilt, _ = repair(restored(trial), a, auto=True)
    assert fixed.features[-1]["reverse"]
    assert rebuilt["resolved_refs"][fixed.features[-1]["id"]] == snapshot["resolved_refs"][shaft["id"]]
    assert rebuilt["bodies"][a]["metrics"]["centroid"] == pytest.approx(
        snapshot["bodies"][owner]["metrics"]["centroid"])


def test_result_preserves_geometry_and_subshape_overrides_without_history():
    doc = sample_document()
    snapshot = evaluate(doc, export_bodies=(0,))
    doc.appearance[("body", 0)] = {"color": "#112233"}
    for i, kind in enumerate(("face", "edge", "point"), 1):
        key = next(k for k in snapshot["topology_keys"][kind] if k)
        doc.appearance[key] = {"transparency": 10 * i}
    clip = capture(doc, snapshot, [0])
    doc.appearance.clear()
    trial, snap, (a,) = paste(PartDocument(), clip, mode="result")
    assert not trial.sketches and [f["kind"] for f in trial.features] == ["Solid"]
    assert len(trial.appearance) == 4 and all(k[1] == a for k in trial.appearance)
    assert all(k in snap["topology_keys"][k[0]] for k in trial.appearance if k[0] != "body")
    assert restored(trial) == trial
    another, _, _ = paste(trial, capture(trial, snap, [a]))
    assert len(another.solids) == 1 and len(another.appearance) == 8
    assert restored(another) == another


def test_result_preserves_rim_point_appearance_on_its_original_circle():
    doc = sample_document()
    snapshot = evaluate(doc, export_bodies=(0,))
    keys = snapshot["topology_keys"]["point"]
    for shape, color in (("circle-center", "#25aaff"), ("circle-u", "#ff7700")):
        doc.appearance[next(key for key in keys if key[2] == shape)] = {"color": color}
    trial, rebuilt, _ = paste(PartDocument(), capture(doc, snapshot, [0]), mode="result")
    assert len(trial.appearance) == 2
    for key, style in trial.appearance.items():
        index = rebuilt["topology_keys"]["point"].index(key)
        original = next(k for k, value in doc.appearance.items() if value == style)
        assert rebuilt["mesh"]["corner_points"][index] == pytest.approx(
            snapshot["mesh"]["corner_points"][keys.index(original)])
    assert restored(trial) == trial


def test_style_on_split_face_incidence_uses_actual_exported_neighbor():
    doc = PartDocument()
    owner = doc.add_body()["id"]
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 30)], body_id=owner)
    pad = doc.add_feature("Pad", base["id"])
    support = {"feature": pad["id"], "role": 2}
    slot = doc.add_sketch(support, [rectangle(18, -2, 4, 34)], body_id=owner)
    doc.add_feature("Pocket", slot["id"], length=2)
    source = evaluate(doc, export_bodies=(owner,))
    assert source["topology_keys"]["face"].count(None) == 2
    for kind in ("edge", "point"):
        key = next(k for k in source["topology_keys"][kind] if k and (pad["id"], 2) in k[3])
        doc.appearance[key] = {"color": "#00ffff"}
    clip = capture(doc, source, [owner])
    for mode in ("history", "result"):
        trial, snapshot, _ = paste(PartDocument(), clip, mode=mode)
        assert len(trial.appearance) == 2 and "pending" not in trial.bodies[1]
        for old, current in zip(doc.appearance, trial.appearance, strict=True):
            kind = old[0]
            old_id = source["topology_keys"][kind].index(old)
            new_id = snapshot["topology_keys"][kind].index(current)
            if kind == "point":
                assert snapshot["mesh"]["corner_points"][new_id] == pytest.approx(
                    source["mesh"]["corner_points"][old_id])
            else:
                np.testing.assert_allclose(np.mean(snapshot["mesh"]["edges"][new_id], axis=0),
                                           np.mean(source["mesh"]["edges"][old_id], axis=0), atol=1e-6)


def test_grouped_fillet_roles_survive_copy_and_recopy():
    from test_rebuild_bottom import add_bottom, before_bottom
    doc, before = before_bottom()
    add_bottom(doc, before)
    snapshot = evaluate(doc)
    face = max(key for key in snapshot["topology_keys"]["face"] if key)
    doc.appearance[face] = {"color": "#123456"}
    owner = 0
    for _ in range(2):
        clip = capture(doc, snapshot, [owner])
        doc, snapshot, (owner,) = paste(doc, clip)
        assert snapshot["bodies"][owner]["metrics"]["face_count"] == 35
        assert doc.features[-1]["id"] in snapshot["rebuild_diagnostics"]
        assert any(k[1] == owner and k[3][0][1] == face[3][0][1] for k in doc.appearance)
        assert restored(doc) == doc
