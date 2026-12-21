"""Python source is shared, inert Part data independent of the AI connection."""

from copy import deepcopy
from contextlib import closing
import json
import sqlite3

import pytest

from watcad import bodycopy
from watcad.codehistory import sources
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partfile import load_history, save_candidate
from watcad.session import mark_saved, validate_record
from watcad.storage import StorageError, read_part, write_part

from test_bodyfile import VIEW


def plate():
    return dict(code="plate(100, 60, 10)\ncorner_holes(6, 10)", origin="ai",
                bindings=[dict(kind=kind, id=i, line=line, role=role) for kind, i, line, role in (
                    ("sketch", 1, 1, "profile"), ("feature", 3, 1, "pad"),
                    ("sketch", 4, 2, "holes"), ("feature", 9, 2, "pocket"))])


def generated():
    empty = PartDocument()
    history = History(empty, evaluate(empty))
    doc = sample_document()
    history.commit(doc, evaluate(doc), source=plate())
    return history


def save(history, path):
    record, stamp = save_candidate(history, path, VIEW, None)
    mark_saved(history, path, record, stamp)
    return record


def test_shared_history_rebuild_manual_fields_and_undo():
    h = generated()
    original, = sources(h, ("feature", 3))
    for key in [("body", 0), ("part", None), ("sketch", 1), ("sketch", 4), ("feature", 9)]:
        assert sources(h, key) == [original]
    assert original["status"] == "Original" and original["version"] == 1
    assert not sources(h, ("sketch", 100))
    assert h.undo() and not sources(h)
    assert h.redo() and sources(h) == [original]
    draft = h.draft()
    draft.features[0]["length"] = 15.
    h.commit(draft, evaluate(draft))
    manual, = sources(h)
    assert manual["status"] == "Manually Modified"
    assert manual["changes"] == ["Pad.1 — length 10 → 15"]
    assert manual["code"] == original["code"]
    edited = dict(manual, code=manual["code"] + "  # review", origin="python")
    h.commit(h.draft(), h.snapshot, source=edited)
    mixed, = sources(h)
    assert mixed["version"] == 2 and mixed["origin"] == "python"
    assert mixed["status"] == "Mixed" and mixed["changes"] == manual["changes"]
    assert mixed["previous"][0]["code"] == original["code"]
    with pytest.raises(ValueError, match="reopen|Reopen"):
        h.commit(h.draft(), h.snapshot, source=edited)
    assert h.undo() and sources(h) == [manual]
    assert h.undo() and sources(h) == [original]
    assert h.redo() and h.redo() and sources(h) == [mixed]
    h.commit(h.draft(), h.snapshot, source=dict(mixed, changed=["f3.length"],
                                               code=mixed["code"].replace("60, 10", "60, 15")))
    assert sources(h)[0]["status"] == "Original"


def test_code_only_save_as_branch_and_reopen(tmp_path):
    h = generated()
    path = tmp_path / "Part.watPart"
    original, = sources(h)
    record = save(h, path)
    assert record["metadata"]["schema_version"] == 5
    assert json.dumps(record).count("corner_holes") == 1
    assert record["operations"][-1]["source_versions"] == [[original["source_id"], 1]]
    assert not h.dirty
    initial_id = h.session.document_id
    design = h.session.model_revision
    h.commit(h.draft(), h.snapshot, source=dict(original, code=original["code"] + " # unused"))
    assert h.dirty and h.session.model_revision == design
    assert h.undo() and not h.dirty
    h.commit(h.draft(), h.snapshot, source=dict(original, code=original["code"] + " # edited"))
    assert h.dirty and not h.redo()
    current, = sources(h)
    assert current["version"] == 3 and [v["version"] for v in current["previous"]] == [1]
    fork = tmp_path / "Copy.watPart"
    save(h, fork)
    assert h.session.document_id != initial_id and not h.dirty
    reopened, _ = load_history(fork)
    assert sources(reopened) == [current] and not reopened.undo_stack
    assert sources(load_history(path)[0]) == [original]
    assert b"unused" not in fork.read_bytes()


def test_other_sources_retain_creation_and_never_rebind_missing_outputs(tmp_path):
    h = generated()
    created, = sources(h)
    draft = h.draft()
    draft.features[0]["length"] = 13.
    h.commit(draft, evaluate(draft), source=dict(code="set_parameter('Pad.1', length=13)",
                origin="python", bindings=[dict(kind="feature", id=3, line=1, role="parameter")]))
    edit, original = sources(h, ("feature", 3))
    assert original["source_id"] == created["source_id"] != edit["source_id"]
    assert original["status"] == edit["status"] == "Mixed"
    draft = h.draft()
    draft.features.pop()
    h.commit(draft, evaluate(draft))
    assert sources(h, ("sketch", 4))[0]["status"] == "Out of Sync"
    path = tmp_path / "Deleted.watPart"
    save(h, path)
    assert sources(load_history(path)[0]) == sources(h)


def test_history_copy_remaps_outputs_once_and_result_strips_code(tmp_path):
    h = generated()
    source, = sources(h)
    doc = h.document
    clip = bodycopy.capture(doc, evaluate(doc, export_bodies=(0,)), [0])
    for after in [None, 0]:
        draft, snapshot, (new,) = bodycopy.paste(h.draft(), clip, after=after)
        h.commit(draft, snapshot)
        copied, = sources(h, ("body", new))
        assert copied["status"] == "Original"
        assert copied["source_id"] != source["source_id"]
        assert copied["code"] == source["code"]
        assert {b["id"] for b in copied["bindings"]} == {
            o["id"] for o in (*draft.features, *draft.sketches) if o["body_id"] == new}
    assert len({s["source_id"] for s in sources(h)}) == 3
    fork = tmp_path / "Repeated.watPart"
    save(h, fork)
    assert sources(load_history(fork)[0]) == sources(h)
    draft, snapshot, _ = bodycopy.paste(PartDocument(), clip, mode="result")
    independent = History(draft, snapshot)
    result = tmp_path / "Result.watPart"
    assert save(independent, result)["metadata"]["schema_version"] == 2
    assert not sources(independent) and b"corner_holes" not in result.read_bytes()


def test_inert_load_and_invalid_metadata_fail_before_kernel(tmp_path, monkeypatch):
    h = generated()
    path = tmp_path / "Sources.watPart"
    record = save(h, path)
    # Even a tampered script never executes during load.
    tampered = deepcopy(record)
    tampered["model"]["source_versions"][0]["code"] = "raise RuntimeError()\n# inert"
    bad = tmp_path / "Inert.watPart"
    write_part(bad, tampered, None)
    assert sources(load_history(bad)[0])[0]["code"].startswith("raise")
    monkeypatch.setattr("watcad.partfile.evaluate", lambda _: pytest.fail("unexpected kernel call"))
    for i, damage in enumerate([{"line": 0}, {"line": 3}, {"role": "a/b"},
                                {"id": True}, {"id": 3}, {"kind": "measure"}]):
        damaged = deepcopy(record)
        damaged["model"]["source_versions"][0]["bindings"][0].update(damage)
        path = tmp_path / f"Invalid{i}.watPart"
        with pytest.raises(ValueError):
            write_part(path, damaged, None)
            load_history(path)
    record["metadata"]["schema_version"] = 4
    with pytest.raises(ValueError, match="version 5"):
        validate_record(record)


def test_validation_is_atomic_and_views_do_not_mutate_source():
    h = generated()
    original, = sources(h)
    edited = sources(h)[0]
    edited["bindings"].clear()
    revision = h.revision
    with pytest.raises(ValueError):
        h.commit(h.draft(), h.snapshot, source=edited)
    tampered = h.draft()
    tampered.source_versions[0]["code"] = "overwrite()"
    with pytest.raises(ValueError, match="overwritten"):
        h.commit(tampered, h.snapshot)
    assert h.revision == revision and sources(h) == [original]
    assert len(h.undo_stack) == len(h.session.operations) == 1


def test_real_script_rebuild_after_copy_save_and_manual_edit(tmp_path):
    from watcad.cadscript import execute

    code = "plate(100,60,10)\ncorner_holes(6,10)"
    doc = PartDocument()
    h = History(doc, evaluate(doc))
    draft, snap, bindings, _ = execute(doc, code)
    h.commit(draft, snap, source=dict(code=code, origin="ai", bindings=bindings))
    draft = h.draft()
    draft.features[0]["length"] = 15.
    h.commit(draft, evaluate(draft))
    clip = bodycopy.capture(h.document, h.snapshot, [0])
    draft, snapshot, (owner,) = bodycopy.paste(h.draft(), clip)
    h.commit(draft, snapshot)
    old, = sources(h, ("body", owner))
    code = code.replace("100", "110")
    draft, snap, bindings, report = execute(h.draft(), code, body_id=owner, rebuild=old)
    h.commit(draft, snap, source=dict(old, code=code, origin="python", bindings=bindings,
                                      changed=report["changed"]))
    path = tmp_path / "Script.watPart"
    save(h, path)
    reopened, _ = load_history(path)
    source, = sources(reopened, ("body", owner))
    assert source["status"] == "Mixed" and source["changes"] == ["Pad.2 — length 10 → 15"]
    assert source["previous"] and source["version"] == 2
    bodies = reopened.snapshot["bodies"]
    assert bodies[0]["metrics"]["bounds"][1] == pytest.approx([100, 60, 15])
    assert bodies[owner]["metrics"]["bounds"][1] == pytest.approx([110, 60, 15])


def test_deleted_sketch_dimension_is_not_retargeted():
    h = generated()
    draft = h.draft()
    dimension = draft.sketches[0]["constraints"][-1]["id"]
    binding = dict(kind="sketch", id=1, line=1, role=f"dimension:{dimension}")
    h.commit(draft, h.snapshot, source=dict(origin="python", bindings=[binding],
                                           code=f"set_dimension('k1',{dimension},60)"))
    draft = h.draft()
    draft.sketches[0]["constraints"].pop()
    h.commit(draft, evaluate(draft))
    source = sources(h, ("sketch", 1))[0]
    assert source["status"] == "Out of Sync"
    assert any("is missing" in reason for reason in source["changes"])
    assert h.undo() and sources(h, ("sketch", 1))[0]["status"] == "Mixed"


def test_versioned_body_and_measure_sources_are_scoped_and_inert(tmp_path):
    from test_measure_file import _keep

    h = generated()
    # A legacy code row can coexist with v2 records without changing its API.
    h.document.source_versions[0]["api_version"] = 1
    draft = h.draft()
    owner = draft.add_body()["id"]
    h.commit(draft, evaluate(draft), source=dict(
        origin="ai", code="new_body('bolt')",
        bindings=[dict(kind="body", id=owner, line=1, role="new_body")]))
    draft = h.draft()
    measured = _keep(draft)["id"]
    h.commit(draft, h.snapshot, source=dict(
        origin="ai", code="measure_between(keep=True)",
        bindings=[dict(kind="measure", id=measured, line=1, role="measure")]))
    assert [s["api_version"] for s in sources(h)] == [2, 2, 1]
    body_source, = sources(h, ("body", owner))
    assert body_source["code"] == "new_body('bolt')"
    assert len(sources(h, ("body", 0))) == 1
    draft = h.draft()
    draft.measure(measured).update(hidden=True, offset=(10, 14))
    h.commit(draft, h.snapshot)
    saved_measure, = sources(h, ("measure", measured))
    assert saved_measure["status"] == "Original"
    assert h.undo() and h.redo()
    path = tmp_path / "Both.watPart"
    save(h, path)
    reopened, _ = load_history(path)
    assert sources(reopened) == sources(h)
    clip = bodycopy.capture(h.document, h.snapshot, [owner])
    draft, snapshot, (pasted,) = bodycopy.paste(h.draft(), clip)
    h.commit(draft, snapshot)
    duplicate, = sources(h, ("body", pasted))
    assert duplicate["bindings"][0]["id"] == pasted
    assert duplicate["source_id"] != body_source["source_id"]
    assert sources(h, ("measure", measured)) == [saved_measure]
    assert len(h.document.measures) == 1
    h.document.source_versions[-1]["api_version"] = 1
    from watcad.codehistory import validate
    with pytest.raises(ValueError, match="source"):
        validate(h.document)


def test_multibody_source_copy_and_rebuild_preserve_owners(tmp_path):
    from watcad.cadscript import execute

    doc = PartDocument()
    h = History(doc, evaluate(doc))
    code = "plate(100,60,10)\nnew_body('boss')\nuse_body('boss')\nplate(20,30,4)"
    draft, snapshot, bindings, _ = execute(h.draft(), code)
    owner = draft.bodies[-1]["id"]
    h.commit(draft, snapshot, source=dict(code=code, origin="ai", bindings=bindings))
    source, = sources(h, ("body", owner))
    clip = bodycopy.capture(h.document, h.snapshot, [owner])
    draft, snapshot, (pasted,) = bodycopy.paste(h.draft(), clip)
    h.commit(draft, snapshot)
    duplicate, = sources(h, ("body", pasted))
    assert duplicate["status"] == "Out of Sync"
    edited = code.replace("60,10", "60,15").replace("30,4", "30,5")
    draft, snapshot, bindings, report = execute(h.draft(), edited, rebuild=source)
    h.commit(draft, snapshot, source=dict(source, code=edited, bindings=bindings, changed=report["changed"]))
    assert {f["body_id"]: f["length"] for f in h.document.features} == {0: 15, owner: 5, pasted: 4}
    path = tmp_path / "Rebuilt.watPart"
    save(h, path)
    reopened, _ = load_history(path)
    assert sources(reopened) == sources(h)
    assert h.undo() and h.document.features[0]["length"] == 10
    assert h.redo() and h.document.features[0]["length"] == 15


def test_pending_paste_repair_retains_bindings_but_as_result_drops_them(tmp_path):
    from test_bodycopy import linked

    doc, owner, _ = linked()
    src = History(doc, evaluate(doc))
    fid = next(f["id"] for f in doc.features if f["body_id"] == owner)
    binding = dict(kind="feature", id=fid, line=1, role="parameter")
    src.commit(src.draft(), src.snapshot, source=dict(origin="ai", bindings=[binding],
               code=f"set_parameter('f{fid}',length=10)"))
    clipboard = bodycopy.capture(src.document, evaluate(src.document, export_bodies=(owner,)), [owner])
    empty = PartDocument()
    h = History(empty, evaluate(empty))
    draft, snapshot, (error,) = bodycopy.paste(h.draft(), clipboard)
    h.commit(draft, snapshot)
    assert "pending" in h.document.body(error)
    path = tmp_path / "Repair.watPart"
    save(h, path)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT scope FROM code_sources").fetchall() == [(error,)]
    h, _ = load_history(path)
    draft, snapshot, _ = bodycopy.repair(h.draft(), error, auto=True)
    h.commit(draft, snapshot)
    source, = sources(h, ("body", error))
    assert source["bindings"][0]["id"] == draft.features[-1]["id"]
    assert h.undo()
    draft, snapshot, _ = bodycopy.repair(h.draft(), error, as_result=True)
    h.commit(draft, snapshot)
    assert not sources(h)
    detached = tmp_path / "Detached.watPart"
    save(h, detached)
    assert b"set_parameter" not in detached.read_bytes()


def test_v5_sql_tables_share_versions_and_reject_orphans_gaps_and_missing_tails(tmp_path):
    h = generated()
    old, = sources(h)
    h.commit(h.draft(), h.snapshot, source=dict(old, origin="python", code=old["code"] + " # v2"))
    path = tmp_path / "Versioned.watPart"
    record = save(h, path)
    assert read_part(path)[0] == record
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (5,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT source_id,current_version,version_count FROM code_sources").fetchall() == [
            (old["source_id"], 2, 2)]
        assert db.execute("SELECT origin,code,binding_count FROM code_versions ORDER BY position").fetchall() == [
            ("ai", old["code"], 4), ("python", old["code"] + " # v2", 4)]
        assert db.execute("SELECT count(*) FROM code_bindings").fetchone() == (8,)
        for table in ("model", "operations", "operation_targets"):
            assert not db.execute(f"SELECT 1 FROM {table} WHERE payload LIKE '%corner_holes%'").fetchall()
    original = path.read_bytes()
    for sql in (
        "UPDATE code_bindings SET position=10 WHERE position=0",
        "UPDATE code_bindings SET version=999 WHERE version=1",
        "UPDATE code_bindings SET element_id=999 WHERE position=1",
        "DELETE FROM code_bindings WHERE position=3",
        "DELETE FROM code_sources",
        "UPDATE code_sources SET current_version=1",
        "UPDATE code_sources SET version_count=3",
        "UPDATE code_versions SET position=5 WHERE position=1",
        "UPDATE code_versions SET binding_count=1",
        "DELETE FROM code_versions WHERE version=1",
        "DELETE FROM code_bindings; DELETE FROM code_versions; DELETE FROM code_sources",
        "UPDATE model SET payload='{\"source_versions\":[]}'",
    ):
        damaged = tmp_path / "Damaged.watPart"
        damaged.write_bytes(original)
        with closing(sqlite3.connect(damaged)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.executescript(sql)
        with pytest.raises(StorageError):
            read_part(damaged)


def test_bolt_rebuild_uses_saved_bindings_without_picking_again():
    from watcad.cadscript import execute

    source = sample_document()
    h = History(source, evaluate(source))
    code = "find_element('bore','face',shape='hole')\nnew_body('bolt')\nsimple_bolt('bore')"
    draft, snapshot, bindings, _ = execute(h.draft(), code)
    h.commit(draft, snapshot, source=dict(code=code, origin="ai", bindings=bindings))
    bolt = draft.bodies[-1]["id"]
    record, = sources(h, ("body", bolt))
    revised = code.replace("'bore')", "'bore',diameter=5.5,length=14,head_diameter=10,head_height=4)")
    draft, snap, rebuilt, report = execute(h.draft(), revised, rebuild=record)
    assert rebuilt == bindings
    assert [f["length"] for f in draft.features[-2:]] == [14, 4]
    assert snap["bodies"][0]["metrics"]["volume"] == pytest.approx(h.snapshot["bodies"][0]["metrics"]["volume"])
    assert any("0.5 mm" in text for text in report["checks"])
    with pytest.raises(ValueError):
        execute(h.draft(), revised.replace("diameter=5.5", "diameter=6.5"), rebuild=record)
    with pytest.raises(ValueError, match="references"):
        execute(h.draft(), revised.replace("'bore',diameter=", "'another',diameter="), rebuild=record)
    assert h.document.features[-1]["length"] == 3
