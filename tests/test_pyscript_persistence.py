"""Headless compatibility and corruption checks for retained script data."""
from contextlib import closing
from dataclasses import replace
import sqlite3
from uuid import uuid4

import pytest

from watcad import partfile, productfile
from watcad.document import History, PartDocument, evaluate
from watcad.product import ProductHistory
from watcad.pyscript import library, persistence
from watcad.pyscript.records import Reference, SavedResult
from watcad.session import prepare_save
from watcad.sim import SimulationDocument, storage

from test_bodyfile import VIEW
from test_sim_document import _history


def _library():
    scripts = library.ScriptLibrary()
    refs = (Reference("base", "body:0"), Reference("other", "case:1", "unresolved", True))
    result = SavedResult("{}", "先端\n", (("Z", -0.8, "mm"), ("Count", 3, "")),
                         ((2, 1, bytes(range(8))), (1, 2, bytes(8))))
    folder = scripts.add_folder()
    uid = scripts.add_script(folder, "Script", "raise RuntimeError", references=refs,
                             keep_results=True, result=result)
    return scripts, uid


def test_bindings_and_successful_runs_survive_all_three_formats(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "_CHUNK", 3)  # both plots must span multiple rows
    scripts, uid = _library()
    history = _history()
    history.commit_scripts(scripts)
    part, product, sim = (tmp_path / ("file.wat" + suffix) for suffix in ("Part", "Product", "Sim"))
    partfile.save_candidate(history, part, VIEW, None)
    assert partfile.load_history(part)[0].document.scripts == scripts
    assert "scripts" not in prepare_save(history, part, VIEW, include_scripts=False)
    assembly = ProductHistory()
    assembly.commit_scripts(scripts)
    productfile.save_candidate(assembly, product, {})
    assert productfile.read_product(product)[0].document.scripts == scripts
    analysis = SimulationDocument(history)
    analysis.commit_scripts(scripts)
    storage.write_sim(sim, analysis, part, analysis.source, str(uuid4()))
    assert storage.read_sim(sim)[0].scripts == scripts
    for path, version in ((part, 13), (product, 3), (sim, 5)):
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == version
            assert db.execute("SELECT count(*) FROM python_plot_chunks").fetchone()[0] == 6
            assert db.execute("SELECT uid FROM python_results").fetchone()[0] == uid


def test_copy_keeps_settings_remaps_local_ids_and_drops_results():
    scripts, uid = _library()
    entry = scripts.items[uid]
    other = library.ScriptLibrary()
    scripts.move([entry.parent[1]], ("body", 0))
    other.import_from(scripts, {("body", 0): ("body", 7)})
    copied, = [e for e in other.items.values() if e.kind == "script"]
    assert copied.keep_results and copied.result is None and copied.uid != uid
    assert copied.references == (Reference("base", "body:7"), entry.references[1])
    added, = scripts.paste([entry], entry.parent, remap=lambda r: replace(r, document="unresolved"))
    assert scripts.items[added].references[0].document == "unresolved"
    assert scripts.items[added].result is None
    assert entry.result is not None


def test_keep_results_is_independent_of_source_and_reference_revision():
    scripts, uid = _library()
    first = scripts.items[uid]
    scripts.edit(uid, source="pass", references=(Reference("new", "body:7"),))
    assert scripts.items[uid].revision == 2 and scripts.items[uid].result == first.result
    scripts.edit(uid, references=())
    assert scripts.items[uid].revision == 3 and scripts.extended
    scripts.edit(uid, result=None)
    assert scripts.items[uid].result is None and scripts.items[uid].revision == 3
    scripts.edit(uid, result=first.result)
    scripts.edit(uid, keep_results=False)
    assert not scripts.extended and scripts.items[uid].result is None
    with pytest.raises(ValueError):
        scripts.edit(uid, result=first.result)


@pytest.mark.parametrize("budget", [persistence.Budget(text=32),
                                    persistence.Budget(images=8),
                                    persistence.Budget(rows=4)])
def test_document_limits_apply_on_save_and_load(monkeypatch, budget):
    scripts, uid = _library()
    with closing(sqlite3.connect(":memory:")) as db:
        for sql in library.SCHEMA:
            db.execute(sql)
        library.write(db, scripts)
        monkeypatch.setattr(persistence, "Budget", lambda: replace(budget))
        with pytest.raises(ValueError):
            library.read(db)
        with pytest.raises(ValueError):
            scripts.validate()
        scripts.edit(uid, keep_results=False)
        scripts.validate()


def test_invalid_reference_and_oversized_results_cannot_replace_saved_values():
    scripts, uid = _library()
    current = scripts.items[uid]
    for refs in ((Reference("a", "case:1"), Reference("a", "body:1")),
                 (Reference("a", "body:1", numerical=1),)):
        with pytest.raises(ValueError):
            scripts.edit(uid, references=refs)
    for result in (replace(current.result, output="x" * (1024**2 + 1)),
                   replace(current.result, plots=current.result.plots * 6),
                   replace(current.result, metadata="[]"),
                   replace(current.result, values=(("X", float("nan"), "mm"),))):
        with pytest.raises(ValueError):
            scripts.edit(uid, result=result)
    assert scripts.items[uid] is current


def test_retained_result_is_undoable_without_touching_model(tmp_path):
    doc = PartDocument()
    history = History(doc, evaluate(doc))
    revision = history.session.model_revision
    scripts, uid = _library()
    history.commit_scripts(scripts)
    changed = scripts.copy()
    changed.edit(uid, keep_results=False)
    history.commit_scripts(changed)
    assert history.undo() and history.document.scripts == scripts
    assert history.redo() and history.document.scripts == changed
    assert history.session.model_revision == revision
    path = tmp_path / "Reduced.watPart"
    partfile.save_candidate(history, path, VIEW, None)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM python_results").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM python_plot_chunks").fetchone()[0] == 0
    changed.edit(uid, references=())
    history.commit_scripts(changed)
    partfile.save_candidate(history, tmp_path / "Code.watPart", VIEW, None)
    with closing(sqlite3.connect(tmp_path / "Code.watPart")) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (12,)


@pytest.mark.parametrize("corrupt", [
    "UPDATE python_references SET alias='base'",
    "DELETE FROM python_references WHERE position=1",
    "UPDATE python_plots SET height=4097",
    "UPDATE python_plots SET width=1",
    "UPDATE python_plots SET digest='wrong'",
    "UPDATE python_plot_chunks SET payload=x'00'",
    "DELETE FROM python_plot_chunks",
    "UPDATE python_plot_chunks SET plot=2 WHERE plot=0",
    "DELETE FROM python_values",
    "UPDATE python_values SET value=1e999",
    "UPDATE python_results SET metadata='no JSON'",
    "UPDATE python_scripts SET keep_results=0",
    "UPDATE python_scripts SET ref_count=2147483647",
])
def test_damaged_retained_result_is_rejected(corrupt):
    scripts, _ = _library()
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        for sql in library.SCHEMA:
            db.execute(sql)
        library.write(db, scripts)
        db.execute(corrupt)
        with pytest.raises(ValueError):
            library.read(db)
