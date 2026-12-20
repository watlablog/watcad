"""Round trips and format boundaries for copied, isolated and unresolved bodies."""

from contextlib import closing
from copy import deepcopy
import hashlib
import json
import sqlite3

import pytest

from watcad import bodycopy, external, sketch as sk
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.references import PLANES
from watcad.session import prepare_save
from watcad.storage import StorageError, read_part, write_part

from test_dressup_native import on_edge


VIEW = {"active_body": 0, "hidden_bodies": [], "visible_sketches": [], "style": "edges",
        "position": [0, 0, 200], "focal_point": [0, 0, 0], "up": [0, 1, 0],
        "parallel_scale": 100, "rotation_center": [0, 0, 0]}


def _capture(source, owner=0):
    return bodycopy.capture(source, evaluate(source, export_bodies=(owner,)), [owner])


def _paste(history, clipboard, mode):
    draft, snapshot, ids = bodycopy.paste(history.draft(), clipboard=clipboard, after=0,
                                         mode=mode, isolate=False, same_part=False)
    history.commit(draft, snapshot)
    return ids[0]


def _history():
    doc = PartDocument()
    return History(doc, evaluate(doc))


def test_duplicate_results_share_bytes_but_have_separate_history(tmp_path):
    history = _history()
    path = tmp_path / "solid.watPart"
    record, stamp = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 1 and "solids" not in record
    clipboard = _capture(sample_document())
    a = _paste(history, clipboard, "result")
    b = _paste(history, clipboard, "result")
    record, stamp = save_candidate(history, path, VIEW, stamp)
    assert record["metadata"]["schema_version"] == 2
    (digest,) = record["solids"]
    assert hashlib.sha256(record["solids"][digest]).hexdigest() == digest
    assert [f["solid_id"] for f in record["model"]["features"]] == [digest, digest]
    assert digest in json.dumps(record["operations"])
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT solid_id, typeof(payload) FROM solids").fetchall() == [(digest, "blob")]

    loaded, _ = load_history(path)
    assert loaded.document.solids == history.document.solids
    assert loaded.snapshot["bodies"][a]["metrics"] == loaded.snapshot["bodies"][b]["metrics"]
    assert history.undo() and history.document.solids
    assert history.undo() and not history.document.solids
    # Historical references in the log don't duplicate deleted geometry.
    record, _ = save_candidate(history, path, VIEW, stamp)
    assert record["solids"] == {} and record["metadata"]["schema_version"] == 2
    reopened, _ = load_history(path)
    assert not reopened.document.features and not reopened.document.solids
    assert history.redo() and history.document.solids


def test_damaged_or_detached_solid_data_rejected_before_rebuild(tmp_path, monkeypatch):
    history = _history()
    _paste(history, _capture(sample_document()), "result")
    path = tmp_path / "broken.watPart"
    record, stamp = save_candidate(history, path, VIEW, None)
    monkeypatch.setattr("watcad.partfile.evaluate", lambda _: pytest.fail("unexpected native call"))
    record["model"]["features"][0]["solid_id"] = "0" * 64
    write_part(path, record, stamp)
    with pytest.raises(ValueError, match="Missing or unused"):
        load_history(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE solids SET payload = zeroblob(length(payload))")
    with pytest.raises(StorageError, match="solid"):
        read_part(path)


def test_copied_dress_up_roles_are_checked_and_restored(tmp_path):
    source = sample_document()
    on_edge(source, "Chamfer", [10, 10, 10])
    history = _history()
    _paste(history, _capture(source), "history")
    path = tmp_path / "copied.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 2 and record["solids"] == {}
    reopened, _ = load_history(path)
    assert reopened.document.features == history.document.features
    assert reopened.snapshot["topology_keys"] == history.snapshot["topology_keys"]
    model, appearance = encode_document(reopened.document)
    roles = model["features"][-1]["role_map"]
    roles.append(deepcopy(roles[0]))
    with pytest.raises(ValueError, match="role"):
        decode_document("bad", model, appearance)


@pytest.fixture
def unresolved():
    source = sample_document()
    snapshot = evaluate(source)
    owner = source.add_body()["id"]
    support = {"feature": source.features[0]["id"], "role": 2}
    profile = sk.normalize(source.add_sketch(support, [], body_id=owner))
    source.sketches[-1] = profile
    index = next(i for i, e in enumerate(snapshot["boundary_refs"]) if e and e["kind"] == "circle")
    ref = external.attach(profile, external.external_candidate(snapshot, PLANES["XY"], "edge", index))
    local = sk.add_circle(profile, [20, 30], 3)
    sk.add_constraint(profile, "equal", [local, ref])
    source.add_feature("Pad", profile["id"], length=7, direction_ref={"kind": "face", **support})
    source.appearance["body", owner] = {"color": "#00ffee"}
    target = sample_document()
    history = History(target, evaluate(target))
    new_id = _paste(history, _capture(source, owner), "history")
    return history, new_id


@pytest.mark.parametrize("as_result", [False, True])
def test_unresolved_body_round_trip_keeps_repair_data_and_healthy_geometry(tmp_path, unresolved, as_result):
    history, owner = unresolved
    path = tmp_path / "repair.watPart"
    saved, _ = save_candidate(history, path, VIEW, None)
    loaded, _ = load_history(path)
    assert saved["solids"] == loaded.document.solids and len(saved["solids"]) == 1
    assert loaded.document.body(owner)["pending"] == history.document.body(owner)["pending"]
    assert loaded.snapshot["bodies"][owner]["metrics"] is None
    draft = loaded.draft()
    draft.features[0]["length"] = 12
    loaded.commit(draft, evaluate(draft))
    assert loaded.snapshot["bodies"][0]["metrics"]["volume"] > history.snapshot["bodies"][0]["metrics"]["volume"]
    assert loaded.undo() and not loaded.dirty
    draft, snapshot, _ = bodycopy.repair(loaded.draft(), owner, auto=not as_result, as_result=as_result)
    loaded.commit(draft, snapshot, activate=owner)
    assert loaded.document.features[-1]["kind"] == ("Solid" if as_result else "Pad")
    if not as_result:
        assert loaded.document.features[-1]["direction_ref"]["kind"] == "isolated"
        assert "isolated" in loaded.document.sketches[-1]["support"]
        assert all(ref["isolated"] for ref in loaded.document.sketches[-1]["external_refs"].values())
    assert loaded.document.appearance["body", owner] == {"color": "#00ffee"}
    assert bool(loaded.document.solids) == as_result
    assert loaded.undo() and "pending" in loaded.document.body(owner) and loaded.document.solids
    assert loaded.redo() and "pending" not in loaded.document.body(owner)
    save_candidate(loaded, path, dict(VIEW, active_body=owner), loaded.session.stamp)
    restored, _ = load_history(path)
    assert restored.document == loaded.document
    assert restored.snapshot["bodies"][owner]["metrics"]["valid"]


def test_malformed_repair_candidates_never_reach_kernel(tmp_path, unresolved, monkeypatch):
    history, owner = unresolved
    monkeypatch.setattr("watcad.partfile.evaluate", lambda _: pytest.fail("unexpected native call"))
    for i, corrupt in enumerate((
        lambda pending: pending["issues"][0].update(target=987654),
        lambda pending: pending["issues"][0]["fallback"]["isolated"].update(u=[0, 0, 0]),
        lambda pending: pending["model"]["bodies"][-1].update(pending={}),
        lambda pending: pending["result"].update(solid_id="0" * 64),
    )):
        path = tmp_path / f"invalid-{i}.watPart"
        record = prepare_save(history, path, VIEW)
        corrupt(next(b["pending"] for b in record["model"]["bodies"] if b["id"] == owner))
        write_part(path, record, None)
        with pytest.raises(ValueError):
            load_history(path)
    with pytest.raises(ValueError, match="body"):
        save_candidate(history, tmp_path / "active.watPart", dict(VIEW, active_body=owner), None)
