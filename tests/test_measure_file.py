"""Kept annotations are Part data with an independent lifetime from solid history."""

from copy import deepcopy

import pytest

from watcad import bodycopy
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.measurement import direct, solid_target
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.session import mark_saved
from watcad.storage import write_part

from test_bodyfile import VIEW


def _keep(draft):
    points = [[12., 0., 10.], [12., 60., 10.]]
    targets = [dict(kind="edge", body=0, hit=p) for p in points]
    result = dict(anchor=[12., 30., 10.], points=points, distance=60., delta=[0., 60., 0.])
    return draft.add_measure("between", targets, result, modes=["pick", "pick"], fixed=True)


def test_kept_sheet_face_area_and_trimmed_distances(tmp_path):
    doc = PartDocument()
    profiles = [{"geometry": doc.add_geometry("Line", method="two_points", points=[a, b])["id"]}
                for a, b in (([-6, 0, 0], [6, 0, 0]), ([6, 0, 0], [6, 5, 0]))]
    sheet = doc.add_geometry("Extrude", profile=profiles, direction="Z", length=20)
    probe = doc.add_geometry("Point", x=-3, y=0, z=10)
    snap = evaluate(doc)
    faces = snap["geometries"][sheet["id"]]["faces"]
    target = dict(kind="geometry", id=sheet["id"],
                  face=next(i for i, f in enumerate(faces) if f["area"] == pytest.approx(100)))
    item = doc.add_measure("item", [target], {}, exact=True)
    item["result"] = direct(doc, snap, item)
    assert item["result"]["area"] == pytest.approx(100.)
    assert item["result"]["centroid"] == pytest.approx([6., 2.5, 10.])
    assert item["result"]["perimeter"] == pytest.approx(50.)
    # The probe lies on the other face. Measuring the whole mesh would return zero.
    distance = doc.add_measure("between", [target, dict(kind="geometry", id=probe["id"])], {})
    history = History(doc, evaluate(doc))
    assert history.document.measure(distance["id"])["result"]["distance"] == pytest.approx(9.)
    path = tmp_path / "sheet-face.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 7
    loaded, _ = load_history(path)
    saved, = loaded.document.measures[0]["targets"]
    assert saved["signature"]
    assert saved == dict(target, signature=saved["signature"])
    assert loaded.document.measures[0]["result"]["area"] == pytest.approx(100.)
    assert loaded.document.measures[1]["result"]["distance"] == pytest.approx(9.)


def test_measure_save_as_reopen_undo_and_revision(tmp_path):
    doc = sample_document()
    order = doc.step_ids()
    history = History(doc, evaluate(doc))
    revision = history.session.model_revision
    draft = history.draft()
    item = _keep(draft)
    history.commit(draft, history.snapshot)
    assert history.dirty and history.document.step_ids() == order
    assert not history.document.before_feature(order[-1]).measures
    draft = history.draft()
    draft.measure(item["id"]).update(offset=[-15, 32], hidden=True)
    history.commit(draft, history.snapshot)
    assert history.undo() and history.document.measures == [item]
    assert history.redo() and history.document.measures[0]["hidden"]
    path = tmp_path / "measured.watPart"
    record, stamp = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 4
    assert record["document"]["model_revision"] == revision
    mark_saved(history, path, record, stamp)
    loaded, _ = load_history(path)
    assert loaded.document == history.document and not loaded.dirty and not loaded.undo_stack
    assert loaded.session.operations == history.session.operations
    assert loaded.session.operations[1]["targets"] == [
        {"id": item["id"], "kind": "measure", "change": "update",
         "before": {"offset": [0, 0], "hidden": False},
         "after": {"offset": [-15, 32], "hidden": True}}]
    copy, _ = save_candidate(loaded, tmp_path / "copy.watPart", VIEW, None)
    assert copy["model"]["measures"] == record["model"]["measures"]
    assert copy["document"]["document_id"] != record["document"]["document_id"]
    draft = loaded.draft()
    draft.measures.clear()
    loaded.commit(draft, loaded.snapshot)
    assert loaded.dirty and loaded.session.model_revision == revision
    assert loaded.undo() and not loaded.dirty
    draft = loaded.draft()
    draft.features[0]["length"] += 1
    loaded.commit(draft, evaluate(draft))
    assert loaded.session.model_revision != revision
    assert loaded.document.measures == history.document.measures
    assert loaded.snapshot["metrics"]["volume"] > history.snapshot["metrics"]["volume"]


def test_discarded_measure_id_and_history_survive_reopen(tmp_path):
    doc = sample_document()
    history = History(doc, evaluate(doc))
    draft = history.draft()
    discarded = _keep(draft)
    history.commit(draft, history.snapshot)
    assert history.undo() and not history.dirty
    path = tmp_path / "undo.watPart"
    saved, _ = save_candidate(history, path, VIEW, None)
    assert saved["metadata"]["schema_version"] == 4 and "measures" not in saved["model"]
    loaded, _ = load_history(path)
    assert not loaded.document.measures
    assert loaded.draft().add_body()["id"] > discarded["id"]
    assert _keep(loaded.draft())["id"] > discarded["id"]


def test_body_copy_excludes_part_level_annotations():
    doc = sample_document()
    _keep(doc)
    clip = bodycopy.capture(doc, evaluate(doc), [0])
    duplicate, _, _ = bodycopy.paste(PartDocument(), clip)
    assert not duplicate.measures


def test_linked_measure_definitions_keep_stable_keys_and_error_state():
    doc = sample_document()
    snapshot = evaluate(doc)
    sketch = doc.sketches[1]
    source = dict(kind="sketch", id=sketch["id"], ref=["e", sketch["entities"][0]["id"]])
    doc.add_measure("item", [source], {}, exact=True)
    doc.add_measure("inertia", [dict(kind="body", id=0)], {})
    for item in doc.measures:
        item["result"] = direct(doc, snapshot, item)
    face = dict(kind="face", body=0, key=["face", [[doc.features[1]["id"], (1 << 60) + 1]]])
    doc.add_measure("between", [dict(kind="plane", name="XY"), face],
                    dict(anchor=[10., 10., 5.], distance=10., delta=[0., 0., 10.],
                         points=[[10., 10., 0.], [10., 10., 10.]]), error="Face no longer available.")
    model, styles = encode_document(doc)
    assert decode_document(doc.name, model, styles) == doc
    model["measures"][1]["result"]["density"] = 7800.
    with pytest.raises(ValueError, match="density"):
        decode_document(doc.name, model, styles)


def test_three_kept_commands_follow_pad_edit_after_reopening(tmp_path):
    doc = sample_document()
    snapshot = evaluate(doc)
    pad = doc.features[0]["id"]
    caps = {f["role"]: solid_target(snapshot, "face", f["index"]) for f in snapshot["faces"]
            if f["feature"] == pad and f["role"] in (1, 2)}
    side = next(i for i, ref in enumerate(snapshot["boundary_refs"]) if ref and ref["kind"] == "line"
                and abs(ref["points"][0][2] - ref["points"][-1][2]) > 9.)
    doc.add_measure("between", [caps[2], caps[1]], {}, modes=["surface", "surface"])
    doc.add_measure("item", [solid_target(snapshot, "edge", side)], {})
    doc.add_measure("inertia", [{"kind": "part"}], {})
    history = History(doc, evaluate(doc))
    path = tmp_path / "linked.watPart"
    save_candidate(history, path, VIEW, None)
    loaded, _ = load_history(path)
    draft = loaded.draft()
    draft.features[0]["length"] = 15.
    loaded.commit(draft, evaluate(draft))
    assert all(not item["error"] for item in loaded.document.measures)
    between, edge, inertia = [item["result"] for item in loaded.document.measures]
    assert between["distance"] == pytest.approx(15.)
    assert edge["length"] == pytest.approx(15.)
    assert inertia["mass"] == pytest.approx(1.5 * history.document.measures[2]["result"]["mass"])
    assert loaded.undo() and not loaded.dirty


def test_circle_points_remain_linked_after_save_and_rebuild(tmp_path):
    from watcad.document import circle
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [circle(20, 20, 20)])
    pad = doc.add_feature("Pad", sketch["id"], length=15.)
    snapshot = evaluate(doc)
    plain, _ = save_candidate(History(doc, snapshot), tmp_path / "Plain.watPart", VIEW, None)
    assert "point_set" not in plain["validation"]
    assert "point" not in plain["validation"]["bodies"][0]["topology"]
    points = snapshot["topology_keys"]["point"]
    targets = [solid_target(snapshot, "point", i) for i, k in enumerate(points)
               if k[2] == "circle-center"]
    doc.add_measure("between", targets, {}, modes=["point", "point"], exact=True)
    quadrant = next(i for i, k in enumerate(points) if k[2] == "circle-u" and (pad["id"], 2) in k[3])
    doc.add_measure("item", [solid_target(snapshot, "point", quadrant)], {}, modes=["point"])
    doc.appearance[points[quadrant]] = {"color": "#007755"}
    history = History(doc, evaluate(doc))
    path = tmp_path / "Cylinder.watPart"
    saved, _ = save_candidate(history, path, VIEW, None)
    assert saved["validation"]["point_set"] == 2
    opened, _ = load_history(path)
    assert opened.document.appearance == doc.appearance
    assert opened.document.measures[0]["result"]["distance"] == pytest.approx(15.)
    edited = opened.draft()
    edited.features[0]["length"] = 25.
    edited.sketches[0]["entities"][0]["radius"] = 12.
    opened.commit(edited, evaluate(edited))
    distance, point = opened.document.measures
    assert not any(m["fixed"] or m["error"] for m in (distance, point))
    assert distance["result"]["distance"] == pytest.approx(25.)
    assert point["result"]["point"] == pytest.approx([32, 20, 25])


def test_invalid_annotations_rejected_before_kernel(tmp_path, monkeypatch):
    doc = sample_document()
    _keep(doc)
    history = History(doc, evaluate(doc))
    path = tmp_path / "invalid.watPart"
    original, stamp = save_candidate(history, path, VIEW, None)
    monkeypatch.setattr("watcad.partfile.evaluate", lambda _: pytest.fail("unexpected native call"))
    for corrupt in (
        lambda r, m: r["metadata"].update(schema_version=3),
        lambda r, m: m.update(id=doc.features[0]["id"]),
        lambda r, m: m.update(offset=[True, 0]),
        lambda r, m: m.update(modes=["unknown", "any"]),
        lambda r, m: m.update(fixed=False),
        lambda r, m: m["targets"][0].update(index=2),
        lambda r, m: m["result"].update(anchor=[0, 0]),
        lambda r, m: m["result"].update(distance="60 mm"),
        lambda r, m: m["result"]["points"].pop(),
        lambda r, m: m["result"].update(first=[1., 0., 0.]),
    ):
        record = deepcopy(original)
        corrupt(record, record["model"]["measures"][0])
        stamp = write_part(path, record, stamp)
        with pytest.raises(ValueError):
            load_history(path)
