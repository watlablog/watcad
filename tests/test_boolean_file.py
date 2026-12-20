"""Version 3 persistence and clipboard behavior across Boolean subtrees."""

from copy import deepcopy

import pytest

from watcad import bodycopy
from watcad.document import History, PartDocument, evaluate, rectangle
from watcad.partcodec import decode_document, encode_document, region_key
from watcad.partfile import load_history, save_candidate
from watcad.session import prepare_save
from watcad.storage import read_part, write_part

from test_bodyfile import VIEW


def block(doc, owner, xywh, height, *, support=None, kind="Pad"):
    sketch = doc.add_sketch(support or {"plane": "XY"}, [rectangle(*xywh)], body_id=owner)
    return doc.add_feature(kind, sketch["id"], length=height)


def nested():
    doc = PartDocument()
    block(doc, 0, (0, 0, 40, 30), 10)
    tool = doc.add_body()["id"]
    block(doc, tool, (35, 6, 10, 12), 6)
    hole = doc.add_body()["id"]
    block(doc, hole, (42, 9, 2, 2), 8)
    doc.add_boolean("Add", tool)
    # A later ID must replay before the existing consumer.
    doc.add_boolean("Remove", hole, body_id=tool)
    return doc, tool, hole


def test_copy_nested_group_with_replay_order_and_active_operand(tmp_path):
    doc, tool, hole = nested()
    doc.appearance["body", tool] = {"color": "#112233"}
    initial = evaluate(doc, export_bodies=(0,))
    assert initial["bodies"][0]["metrics"]["volume"] == pytest.approx(12336)
    clip = bodycopy.capture(doc, initial, [hole, 0, tool])
    assert clip.bodies == (doc.body(0),) and clip.can_result and not clip.issues
    pasted, snapshot, (root,) = bodycopy.paste(doc, clip, after=hole)
    assert pasted.bodies[1]["id"] == root
    new_tool = pasted.features[-2]["tool_body_id"]
    new_hole = pasted.features[-1]["tool_body_id"]
    assert {new_tool, new_hole}.isdisjoint({tool, hole})
    assert pasted.consumer(new_hole)["body_id"] == new_tool
    assert pasted.consumer(new_tool)["body_id"] == root
    assert pasted.appearance["body", new_tool] == doc.appearance["body", tool]
    assert pasted.order[-2:] == [pasted.consumer(new_hole)["id"], pasted.consumer(new_tool)["id"]]
    history = History(doc, initial)
    history.commit(pasted, snapshot, activate=root)
    assert history.undo() and history.redo()
    path = tmp_path / "nested.watPart"
    record, _ = save_candidate(history, path, dict(VIEW, active_body=new_tool), None)
    assert record["metadata"]["schema_version"] == 3
    assert any(t["kind"] == "history" for t in record["operations"][0]["targets"])
    loaded, _ = load_history(path)
    assert loaded.document.features == pasted.features and loaded.document.order == pasted.order
    assert loaded.active_body_id == new_tool
    assert loaded.snapshot["bodies"][root]["metrics"]["volume"] == pytest.approx(12336)
    result, snap, (a,) = bodycopy.paste(loaded.draft(), clip, mode="result")
    assert len(result.bodies) == len(pasted.bodies) + 1
    assert result.features[-1]["kind"] == "Solid" and result.order[-1] == result.features[-1]["id"]
    assert snap["bodies"][a]["metrics"]["volume"] == pytest.approx(12336)


def test_negative_body_reopens_and_result_solid_is_positive(tmp_path):
    doc = PartDocument()
    base = block(doc, 0, (0, 0, 20, 20), 10)
    tool = doc.add_body()["id"]
    block(doc, tool, (4, 4, 5, 8), 3, kind="Pocket", support={"feature": base["id"], "role": 2})
    path = tmp_path / "negative.watPart"
    save_candidate(History(doc, evaluate(doc)), path, VIEW, None)
    assert read_part(path)[0]["metadata"]["schema_version"] == 3
    restored, _ = load_history(path)
    trial = restored.draft()
    assert trial.negative(tool)
    trial.add_boolean("Assemble", tool)
    result = evaluate(trial, export_bodies=(tool,))
    assert result["bodies"][0]["metrics"]["volume"] == pytest.approx(3880)
    clip = bodycopy.capture(trial, result, [tool])
    detached, _, (owner,) = bodycopy.paste(PartDocument(), clip, mode="result")
    assert not detached.negative(owner)
    history, _, (owner,) = bodycopy.paste(PartDocument(), clip, isolate=True)
    assert history.negative(owner)


def test_paste_disjoint_result_and_rebind_lump_key(tmp_path):
    doc = PartDocument()
    block(doc, 0, (0, 0, 10, 10), 10)
    block(doc, 0, (20, 0, 6, 6), 10)
    snapshot = evaluate(doc, export_bodies=(0,))
    assert snapshot["bodies"][0]["metrics"]["solid_count"] == 2
    clip = bodycopy.capture(doc, snapshot, [0])
    detached, result, (owner,) = bodycopy.paste(PartDocument(), clip, mode="result")
    path = tmp_path / "disjoint.watPart"
    saved, _ = save_candidate(History(detached, result), path, VIEW, None)
    assert saved["metadata"]["schema_version"] == 3
    loaded, _ = load_history(path)
    assert loaded.snapshot["bodies"][owner]["metrics"]["solid_count"] == 2

    op = doc.add_boolean("RemoveLump")
    op["analyze"] = True
    regions = evaluate(doc)["boolean_regions"][op["id"]]
    del op["analyze"]
    op["remove"].append(min(regions, key=lambda r: r["volume"])["key"])
    clip = bodycopy.capture(doc, evaluate(doc), [0])
    copy, after, (root,) = bodycopy.paste(loaded.document, clip)
    key, = copy.features[-1]["remove"]
    assert key != op["remove"][0]
    assert {fid for fid, _ in region_key(key)[1]} == {copy.features[-2]["id"]}
    assert after["bodies"][root]["metrics"]["volume"] == pytest.approx(1000)
    model, styles = encode_document(copy)
    assert decode_document(copy.name, model, styles, copy.solids) == copy


@pytest.mark.parametrize("convert", [False, True])
def test_missing_tool_support_keeps_one_pending_group_and_repairs_it(tmp_path, convert):
    source = PartDocument()
    reference = block(source, 0, (0, 0, 40, 30), 10)
    root = source.add_body()["id"]
    block(source, root, (0, 0, 20, 20), 15)
    tool = source.add_body()["id"]
    block(source, tool, (2, 2, 4, 4), 8, support={"feature": reference["id"], "role": 2})
    source.add_boolean("Remove", tool, body_id=root)
    extra = source.add_body()["id"]
    block(source, extra, (0, 0, 1, 1), 1)
    clip = bodycopy.capture(source, evaluate(source, export_bodies=(root, extra)), [extra, root])
    assert len(clip.issues) == 1 and clip.can_result
    doc, snap, (pending, healthy) = bodycopy.paste(PartDocument(), clip)
    assert len(doc.bodies) == 3 and snap["bodies"][healthy]["metrics"]["volume"] == pytest.approx(1)
    assert len(doc.body(pending)["pending"]["model"]["bodies"]) == 3
    path = tmp_path / "pending.watPart"
    saved, stamp = save_candidate(History(doc, snap), path, VIEW, None)
    assert saved["metadata"]["schema_version"] == 3
    loaded, _ = load_history(path)
    draft = loaded.draft()
    block(draft, 0, (5, 6, 20, 20), 10)
    loaded.commit(draft, evaluate(draft))
    repaired, result, _ = bodycopy.repair(loaded.draft(), pending, auto=not convert, as_result=convert)
    loaded.commit(repaired, result)
    assert loaded.undo() and loaded.redo()
    assert len(loaded.document.bodies) == (3 if convert else 4)
    assert loaded.document.features[-1]["kind"] == ("Solid" if convert else "Remove")
    assert result["bodies"][pending]["metrics"]["volume"] == pytest.approx(5920)
    save_candidate(loaded, path, VIEW, stamp)
    reopened, _ = load_history(path)
    assert reopened.document == loaded.document


def test_corrupt_group_and_downgraded_versions_fail_before_kernel(tmp_path, monkeypatch):
    doc, tool, hole = nested()
    path = tmp_path / "invalid.watPart"
    saved = prepare_save(History(doc, evaluate(doc)), path, VIEW)
    monkeypatch.setattr("watcad.partfile.evaluate", lambda _: pytest.fail("unexpected native call"))
    stamp = None
    for corrupt in (
        lambda r: r["metadata"].update(schema_version=2),
        lambda r: r["validation"]["replay"].update(negative=[hole]),
        lambda r: r["model"]["order"].pop(),
        lambda r: r["model"]["features"][-2].update(tool_body_id=hole),
        lambda r: r["model"]["features"][-1].update(tool_body_id=tool),
        lambda r: r["model"]["features"][-1].update(kind="UnionTrim", keep=["target/0:0"]),
        lambda r: r["model"]["features"][-1].update(kind="UnionTrim", keep=["tool/499:1"]),
    ):
        record = deepcopy(saved)
        corrupt(record)
        stamp = write_part(path, record, stamp)
        with pytest.raises(ValueError):
            load_history(path)


def test_partbody_with_missing_operand_support_repairs_after_other_edits(tmp_path):
    source = PartDocument()
    block(source, 0, (0, 0, 20, 20), 15)
    outside = source.add_body()["id"]
    support = block(source, outside, (0, 0, 40, 30), 10)
    tool = source.add_body()["id"]
    block(source, tool, (2, 2, 4, 4), 9, support={"feature": support["id"], "role": 2})
    source.add_boolean("Remove", tool)
    clip = bodycopy.capture(source, evaluate(source, export_bodies=(0,)), [0])
    assert len(clip.issues) == 1
    destination = PartDocument()
    block(destination, 0, (0, 0, 40, 30), 6)
    draft, snap, (pending,) = bodycopy.paste(destination, clip)
    issues = draft.body(pending)["pending"]["issues"]
    assert len(issues) == 1 and issues[0]["kind"] == "support"
    path = tmp_path / "root.watPart"
    save_candidate(History(draft, snap), path, VIEW, None)
    loaded, _ = load_history(path)
    support = {"feature": loaded.document.features[0]["id"], "role": 2}
    restored, result, _ = bodycopy.repair(loaded.draft(), pending, replacements={issues[0]["id"]: support})
    assert restored.sketches[-1]["support"] == support
    assert result["bodies"][pending]["metrics"]["volume"] == pytest.approx(5856)


def test_union_trim_role_map_keeps_following_sketch_and_styles(tmp_path):
    doc = PartDocument()
    block(doc, 0, (0, 0, 20, 20), 10)
    tool = doc.add_body()["id"]
    block(doc, tool, (10, 8, 16, 8), 6)
    op = doc.add_boolean("UnionTrim", tool)
    op["analyze"] = True
    regions = evaluate(doc)["boolean_regions"][op["id"]]
    del op["analyze"]
    op["keep"] = [r["key"] for r in regions if r["side"] == "tool"]
    result = evaluate(doc)
    face = next(key for key in result["topology_keys"]["face"] if key and key[3][0][0] == op["id"])
    doc.appearance[face] = {"color": "#124888"}
    doc.add_sketch({"feature": op["id"], "role": face[3][0][1]}, [rectangle(0, 0, 2, 2)])
    clip = bodycopy.capture(doc, evaluate(doc), [0])
    dest = PartDocument()
    block(dest, 0, (10, 8, 16, 8), 6)
    draft, snap, (owner,) = bodycopy.paste(dest, clip)
    assert "pending" not in draft.body(owner)
    pasted = draft.features[-1]
    assert pasted["role_map"] and pasted["keep"] != op["keep"]
    assert draft.sketches[-1]["support"] == {"feature": pasted["id"], "role": face[3][0][1]}
    assert next(iter(draft.appearance)) in snap["topology_keys"]["face"]
    path = tmp_path / "trim.watPart"
    save_candidate(History(draft, snap), path, VIEW, None)
    restored, _ = load_history(path)
    assert restored.document.features == draft.features
    wrong, styles = encode_document(draft)
    roles = wrong["features"][-1]["role_map"]
    roles.append(deepcopy(roles[0]))
    with pytest.raises(ValueError, match="role"):
        decode_document("bad", wrong, styles)
