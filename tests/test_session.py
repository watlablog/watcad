"""Save points, stable identities, and change records across file boundaries."""

from copy import deepcopy
from uuid import UUID

import pytest

from watcad import sketch
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partcodec import check_rebuild, decode_document
from watcad.session import mark_saved, prepare_save, restore_history, validate_record
from watcad.storage import read_part, write_part


def save(history, path, view=None):
    record = prepare_save(history, path, view or {})
    validate_record(record)
    expected = history.session.stamp if history.session.path == path else None
    stamp = write_part(path, record, expected)
    mark_saved(history, path, record, stamp)
    return record["document"]


def reopen(path):
    record, stamp = read_part(path)
    validate_record(record)
    doc = decode_document(record["document"]["name"], record["model"], record["appearance"])
    snapshot = evaluate(doc)
    check_rebuild(doc, snapshot, record["validation"])
    return restore_history(doc, snapshot, path, record, stamp)


def test_saved_name_and_identity_are_outside_undo_and_finder_rename(tmp_path):
    doc = sample_document()
    history = History(doc, evaluate(doc))
    path = tmp_path / "試験 1.watPart"
    original_id = history.session.document_id
    draft = history.draft()
    draft.features[0]["length"] = 15.
    history.commit(draft, evaluate(draft))
    current = history.document
    a = save(history, path)
    assert history.document is current and history.document.name == "試験 1"
    assert a["document_id"] == original_id and not history.dirty
    assert history.undo() and history.dirty and history.document.name == "試験 1"
    assert history.redo() and not history.dirty
    assert history.session.model_revision == a["model_revision"]
    original = path.read_bytes()
    fork = tmp_path / "B.watPart"
    b = save(history, fork)
    assert b["source_document_id"] == original_id
    assert b["source_save_revision"] == a["save_revision"]
    assert b["document_id"] != original_id and b["name"] == "B"
    assert history.undo() and history.document.name == "B" and history.session.path == fork
    assert history.session.document_id == b["document_id"]
    assert history.redo() and not history.dirty
    assert path.read_bytes() == original
    renamed = fork.rename(tmp_path / "something else.watPart")
    loaded = reopen(renamed)
    assert loaded.document.name == "B" and loaded.session.path == renamed
    assert loaded.session.document_id == b["document_id"] and not loaded.dirty
    assert not loaded.undo() and not loaded.redo()
    assert [o["action"] for o in loaded.session.operations] == ["commit", "undo", "redo"]
    assert loaded.session.operations[0]["targets"] == [{
        "kind": "feature", "id": doc.features[0]["id"], "change": "update",
        "before": {"length": 10.}, "after": {"length": 15.},
    }]
    overwritten = save(loaded, renamed)
    assert overwritten["name"] == "B" and overwritten["document_id"] == b["document_id"]
    assert overwritten["save_revision"] != b["save_revision"]
    assert overwritten["source_save_revision"] == a["save_revision"]


def test_unconfirmed_save_as_does_not_mutate_session(tmp_path):
    doc = PartDocument()
    history = History(doc, evaluate(doc))
    save(history, tmp_path / "A.watPart")
    draft = history.draft()
    draft.add_body()
    history.commit(draft, evaluate(draft))
    state = deepcopy(history.session)
    proposal = prepare_save(history, tmp_path / "B.watPart", {})
    assert proposal["document"]["document_id"] != state.document_id
    assert history.dirty and history.document.name == "A" and history.session == state
    assert history.undo() and not history.dirty


def test_reference_revision_ignores_display_and_dimension_positions(tmp_path):
    doc = sample_document()
    history = History(doc, evaluate(doc))
    path = tmp_path / "source.watPart"
    a = save(history, path)
    link = a["document_id"], a["model_revision"]
    draft = history.draft()
    draft.appearance["body", 0] = {"color": "#102030"}
    base = draft.sketches[0]
    base["appearance"] = {("e", base["entities"][0]["id"]): {"transparency": 42}}
    next(c for c in base["constraints"] if c["kind"] == "length")["label"] = [12., 34.]
    history.commit(draft, history.snapshot)
    assert history.dirty
    b = save(history, path, {"render_style": "soft"})
    assert link == (b["document_id"], b["model_revision"])
    assert b["save_revision"] != a["save_revision"]
    loaded = reopen(path)
    assert loaded.document == history.document
    assert {t["kind"] for t in loaded.session.operations[0]["targets"]} == {"appearance", "sketch"}
    draft = loaded.draft()
    draft.features[0]["length"] = 12.
    loaded.commit(draft, evaluate(draft))
    c = save(loaded, path)
    assert link[0] == c["document_id"] and link[1] != c["model_revision"]
    assert loaded.undo() and loaded.session.model_revision == link[1]
    assert loaded.redo() and loaded.session.model_revision == c["model_revision"]


def test_undo_branch_never_reuses_global_or_sketch_ids_after_reopen(tmp_path):
    doc = PartDocument()
    base = sketch.normalize(doc.add_sketch({"plane": "XY"}, []))
    doc.sketches[0] = base
    sketch.add_circle(base, [0, 0], 5.)
    history = History(doc, evaluate(doc))
    draft = history.draft()
    discarded_body = draft.add_body()["id"]
    discarded_circle = sketch.add_circle(draft.sketches[0], [10, 0], 2.)[1]
    history.commit(draft, evaluate(draft))
    assert history.undo() and not history.dirty
    stale = history.document.clone()
    stale.add_body()
    with pytest.raises(ValueError, match="reuse a document ID"):
        history.commit(stale, evaluate(stale))
    stale = history.document.clone()
    sketch.add_circle(stale.sketches[0], [20, 0], 3.)
    with pytest.raises(ValueError, match="reuse a sketch ID"):
        history.commit(stale, evaluate(stale))
    assert not history.dirty and len(history.redo_stack) == 1
    path = tmp_path / "branch.watPart"
    save(history, path)
    for branch in (history, reopen(path)):
        draft = branch.draft()
        replacement = draft.add_sketch({"plane": "YZ"}, [])
        assert replacement["id"] > discarded_body
        line = sketch.add_line(draft.sketches[0], [0, 1], [1, 2])
        assert sketch.entity(draft.sketches[0], line)["p1"] > discarded_circle
        branch.commit(draft, evaluate(draft))
        assert not branch.redo()
        ops = branch.session.operations
        assert [o["action"] for o in ops] == ["commit", "undo", "commit"]
        assert len({UUID(o["operation_id"]) for o in ops}) == 3
        assert {t["change"] for t in ops[1]["targets"]} == {"update", "delete"}


def test_damaged_session_rejects_stale_identifiers_and_disconnected_history(tmp_path):
    doc = PartDocument()
    history = History(doc, evaluate(doc))
    draft = history.draft()
    draft.add_body()
    history.commit(draft, evaluate(draft))
    history.undo()
    record = prepare_save(history, tmp_path / "bad.watPart", {})
    validate_record(record)
    for section, key, value in [
        ("metadata", "allocation", {"next_id": 1, "sketch_next": []}),
        ("metadata", "units", "in"),
        ("document", "created_at", "wrong"),
        ("document", "model_revision", record["document"]["save_revision"]),
        ("document", "source_document_id", record["document"]["document_id"]),
    ]:
        damaged = deepcopy(record)
        damaged[section][key] = value
        with pytest.raises(ValueError):
            validate_record(damaged)
    record["operations"][-1]["before"] = record["document"]["document_id"]
    with pytest.raises(ValueError):
        validate_record(record)
