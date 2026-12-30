"""Real headless Part, Product and Sim transactions with inert engineering reports."""
from contextlib import closing
from dataclasses import replace
import hashlib
from io import BytesIO
import sqlite3
from uuid import uuid4

import pytest
from PIL import Image

from watcad import bodycopy, elementcopy, partfile, productfile, session, storage
from watcad.dependencies import Deletion
from watcad.document import PartDocument, evaluate
from watcad.product import ProductHistory
from watcad.reports import persistence
from watcad.reports.library import Binding, Blob, Capture, Library, ROOT, owners
from watcad.sim import pair, storage as sim_storage
from watcad.sim.document import SimulationDocument

from test_bodyfile import VIEW
from test_sim_document import _history, _case, _solved


def _picture(cols=16):
    buf = BytesIO()
    Image.new("RGB", (cols, cols), "#16bfb5").save(buf, format="PNG", compress_level=0)
    return buf.getvalue()


def _book(parent=ROOT, *, script=None, cols=16):
    book = Library()
    data = _picture(cols)
    first, second = (book.add_asset(name, "image/png", cols, cols, data) for name in ("Screen", "Clipboard"))
    uid = str(uuid4())
    view = Capture(uid, "Setup", "{}", "hash", first, book.assets[first].created_at)
    book.captures[uid] = view
    folder = book.add_folder(parent)
    sub = book.add_folder(("folder", folder), "検証", "記録")
    book.add_document(sub, "梁", f"# 報告書\n\n![図](asset://{second})\n\n![図](asset://{second})",
                      bindings=(Binding("beam", "script", script or str(uuid4())), Binding("setup", "capture", uid)))
    return book


@pytest.mark.parametrize("kind,version", [("Part", 14), ("Product", 4), ("Sim", 6)])
def test_report_db_roundtrip_preserves_image_after_replace_and_unlink(tmp_path, kind, version):
    history = _history()
    owner = dict(Part=history, Product=ProductHistory(), Sim=SimulationDocument(history))[kind]
    book = _book(cols=640)
    path = tmp_path / ("Test.wat" + kind)
    revision = history.session.model_revision
    assert owner.commit_reports(book) and owner.dirty
    assert not owner.commit_reports(book)
    assert owner.undo() and not owner.dirty and owner.redo()
    assert owner.scripts_only_step()
    assert "報告書" not in str(history.session.operations)
    if kind == "Part":
        partfile.save_candidate(owner, path, VIEW, None)
        restored = partfile.load_history(path)[0].document.reports
        assert history.session.model_revision == revision
        worker = session.prepare_save(owner, path, VIEW, include_scripts=False)
        assert "reports" not in worker and "reports_changed" not in worker["operations"][0]
    elif kind == "Product":
        productfile.save_candidate(owner, path, {})
        restored = productfile.read_product(path)[0].document.reports
    else:
        pair.stage_sim(path, owner, tmp_path / "Missing.watPart", owner.source, str(uuid4()))
        restored = sim_storage.read_sim(path)[0].reports
    assert restored == book
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (version,)
        assert db.execute("SELECT count(*) FROM assets").fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM asset_blobs").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM asset_chunks").fetchone() == (2,)
        assert db.execute("SELECT count(DISTINCT uid) FROM asset_usages").fetchone() == (2,)
    path.unlink()
    first, second = restored.assets.values()
    assert first.blob is second.blob
    assert bytes(first.blob) == _picture(640)


def test_snapshot_survives_interprocess_transfer():
    # Same serializer as ModelingProcess' bidirectional Pipe. Assets stay out of messages.
    from multiprocessing.reduction import ForkingPickler
    book = _book(cols=640)
    payload = ForkingPickler.dumps(book)
    assert len(payload) < 10_000
    revived = ForkingPickler.loads(payload)
    assert revived == book
    assert bytes(next(iter(revived.assets.values())).blob) == _picture(640)


@pytest.mark.parametrize("sql", [
    "DELETE FROM asset_chunks",
    "UPDATE asset_chunks SET payload=x'00'",
    "UPDATE asset_blobs SET size=300000000",
    "UPDATE assets SET width=55555",
    "UPDATE markdown_documents SET usage_count=8",
    "DELETE FROM markdown_bindings",
    "UPDATE markdown_bindings SET target='not-an-ID'",
    "UPDATE asset_usages SET position=77 WHERE position=0",
    "UPDATE capture_views SET settings='[]'",
])
def test_corrupt_annotations_cannot_reach_modeler_or_replace(tmp_path, sql):
    h, path = _history(), tmp_path / "Broken.watPart"
    h.commit_reports(_book())
    partfile.save_candidate(h, path, VIEW, None)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(sql)
    with pytest.raises(storage.StorageError):
        partfile.load_history(path, evaluator=lambda _: pytest.fail("Unexpected evaluation"))
    with pytest.raises(storage.StorageError):
        storage.inspect_path(path)


def test_limits_apply_to_core_and_large_images_remain_publishable(tmp_path, monkeypatch):
    h, path = _history(), tmp_path / "Large.watPart"
    h.commit_reports(_book(cols=640))
    original = storage.MAX_BYTES
    monkeypatch.setattr(storage, "MAX_BYTES", 1100000)
    record, stamp = partfile.save_candidate(h, path, VIEW, None)
    assert original > path.stat().st_size > storage.MAX_BYTES
    reopened, _ = partfile.load_history(path)
    assert reopened.document.reports == h.document.reports
    assert storage.write_part(path, record, stamp)
    preserved = hashlib.sha256(path.read_bytes()).digest()
    a = next(iter(record["reports"].assets.values()))
    record["reports"].assets[a.uid] = replace(a, blob=Blob("1"*64, 1, lambda: iter([b"x"])))
    with pytest.raises(storage.StorageError):
        storage.write_part(path, record, stamp)
    assert hashlib.sha256(path.read_bytes()).digest() == preserved


def test_feature_owner_delete_and_part_paste():
    h = _history()
    doc = h.draft()
    uid = doc.scripts.add_script(doc.scripts.add_folder(("body", 0)), "Calc", "pass")
    target = ("feature", doc.features[-1]["id"])
    doc.reports = _book(target, script=uid)
    h.commit(doc, evaluate(doc))
    clipboard = bodycopy.capture(doc, evaluate(doc, export_bodies=(0,)), [0])
    pasted, _, _ = bodycopy.paste(PartDocument(), clipboard)
    pasted.reports.validate(owners(pasted))
    assert len(pasted.reports.items) == 3 and len(pasted.reports.assets) == 1
    report, = [e for e in pasted.reports.items.values() if e.kind == "document"]
    assert report.bindings[0].target in pasted.scripts.items and report.bindings[0].target != uid
    assert not report.bindings[1].target
    assert not bodycopy.paste(PartDocument(), clipboard, mode="result")[0].reports
    feature = elementcopy.capture(doc, h.snapshot, [target])
    clone = elementcopy.prepare(doc, feature, target=("body", 0), same_part=True).draft
    assert len(clone.reports.items) == 6
    assert all(e.bindings[0].target == uid for e in clone.reports.items.values() if e.kind == "document")
    draft = Deletion(doc, h.snapshot, [target]).draft()
    h.commit(draft, evaluate(draft))
    assert h.document.reports.children(ROOT)
    assert h.undo() and h.document.reports == doc.reports


def test_sim_undo_and_copy_preserves_saved_results_and_linked_scripts():
    doc = SimulationDocument(_history())
    case = _case(doc)
    _solved(doc, case)
    key = case["id"]
    scripts = doc.scripts.copy()
    uid = scripts.add_script(scripts.add_folder(("case", key)), "Calc", "pass")
    doc.commit_scripts(scripts)
    result = doc.results[key]
    doc.commit_reports(_book(("results", key), script=uid))
    assert doc.undo() and doc.redo() and doc.active is case and doc.results[key] is result
    assert doc.status(case) == "Up to date"
    duplicate = doc.add_case(key)
    copied = doc.reports.subset({("results", duplicate["id"])})
    item, = [e for e in copied.items.values() if e.kind == "document"]
    assert item.bindings[0].target in doc.scripts.items and item.bindings[0].target != uid
    assert item.bindings[1].target in doc.reports.captures
    doc.delete_case(key)
    assert doc.reports.children(ROOT)
    assert doc.undo() and not doc.reports.children(ROOT)
    doc.redirect_script_source(str(uuid4()))
    assert doc.undo() and len(doc.reports.items) == 3 and doc.redo()


def test_product_node_deletion_moves_folder_to_root():
    h = ProductHistory()
    draft = h.draft()
    node = draft.add_node("Internal")["id"]
    h.commit(draft)
    revision = h.session.model_revision
    h.commit_reports(_book(("node", node)))
    assert h.session.model_revision == revision
    d = h.draft()
    d.remove([node])
    h.commit(d)
    assert h.document.reports.children(ROOT)
    assert h.undo() and h.document.reports.children(("node", node))


def test_large_file_warnings_are_advisory(monkeypatch):
    monkeypatch.setattr(persistence, "_IMAGE_WARNING", len(_picture()) + 1)
    book = _book()
    assert not persistence.size_warning(book)
    assert "4 GiB" in persistence.size_warning(book, 4 * 1024**3)
    assert not persistence.size_warning(book, 4 * 1024**3, kind="Sim")
    monkeypatch.setattr(persistence, "_IMAGE_WARNING", len(_picture()))
    assert persistence.size_warning(book, kind="Sim")
