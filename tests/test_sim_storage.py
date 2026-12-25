"""Versioned .watSim files, independent of the reference Part at read time."""
from contextlib import closing
from copy import deepcopy
import os
import sqlite3
from uuid import uuid4

import numpy as np
import pytest

from watcad import partfile
from watcad.samples import ROOT
from watcad.sim import storage
from watcad.sim.document import SimulationDocument
from watcad.sim.result import Result
from watcad.storage import StorageError


@pytest.fixture(scope="module")
def beam():
    history, _ = partfile.load_history(ROOT / "basics/Cantilever Beam.watPart")
    return history


@pytest.fixture(scope="module")
def solved(beam):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    doc = SimulationDocument(beam)
    first = doc.add_case()
    first["mesh"]["size_mm"] = 10.
    first["restraints"] = [dict(id="clamp", name="Clamp", visible=True, type="clamp",
                                faces=[doc.part.faces[3].record()])]
    first["loads"] = [dict(id="force", name="Force", visible=True, type="force",
                           faces=[doc.part.faces[1].record()], vector_N=[0, 0, -100])]
    doc.commit()
    result = doc.study(first).solve(progress=None)
    key = doc.mesh_key(first)
    doc.meshes[key] = result.mesh
    result.metrics.update(mesh_key=key, result_key=doc.result_key(first))
    doc.results[first["id"]] = result
    other = doc.add_case(first["id"])
    doc.results[other["id"]] = Result(doc.study(other).to_dict(), result.metrics, result.mesh,
                                      result.arrays, result.log)
    other["loads"][0]["vector_N"][2] = -50.
    doc.commit()
    return doc


def _write(path, doc):
    storage.write_sim(path, doc, path.parent.parent / "部品" / "Beam.watPart",
                      doc.source, str(uuid4()))


def test_empty_simulation_round_trip_and_fork_identity(tmp_path, beam):
    doc = SimulationDocument(beam)
    source = dict(doc.source, document_id=str(uuid4()), save_revision=str(uuid4()))
    uid = str(uuid4())
    path = tmp_path / "試験.watSim"
    storage.write_sim(path, doc, tmp_path / "Beam.watPart", source, uid)
    restored, reference = storage.read_sim(path)
    assert restored.source == source and restored.document_id == uid
    assert not restored.dirty and not restored.cases and not restored.meshes
    assert reference == tmp_path / "Beam.watPart"
    assert source != doc.source
    with pytest.raises(StorageError, match="fresh"):
        _write(path, doc)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA user_version=999")
    with pytest.raises(StorageError, match="version"):
        storage.read_sim(path)


def test_one_shared_chunked_mesh_lazy_results_and_missing_reference(tmp_path, solved, monkeypatch):
    path = tmp_path / "共有.watSim"
    monkeypatch.setattr(storage, "_CHUNK", 4096)
    _write(path, solved)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM meshes").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM results").fetchone() == (2,)
        assert db.execute("SELECT max(position) FROM chunks").fetchone()[0] > 1
    with monkeypatch.context() as m:
        m.setattr(storage, "_unpack", lambda *_: pytest.fail("Numeric arrays loaded during open."))
        doc, link = storage.read_sim(path)
        assert not link.exists() and link == tmp_path.parent / "部品" / "Beam.watPart"
        assert doc.part is None and not doc.dirty
        assert doc.to_dict() == solved.to_dict()
        assert doc.results[doc.active_id].max_displacement_mm > 0.
    a, b = [doc.results[c["id"]] for c in doc.cases]
    assert a.mesh is b.mesh is doc.meshes[a.metrics["mesh_key"]]
    assert b.study["loads"][0]["vector_N"][2] == -100.
    assert doc.active["loads"][0]["vector_N"][2] == -50.
    for k, v in solved.results[doc.active_id].arrays.items():
        np.testing.assert_array_equal(v, b.arrays[k])
    assert b.log == solved.results[doc.active_id].log
    doc.bind(solved.part.history)
    assert [doc.status(c) for c in doc.cases] == ["Up to date", "Out of date"]


def test_open_lazy_arrays_survive_atomic_replacement(tmp_path, solved, beam):
    path, replacement = tmp_path / "Old.watSim", tmp_path / "New.watSim"
    _write(path, solved)
    doc, _ = storage.read_sim(path)
    _write(replacement, SimulationDocument(beam))
    os.replace(replacement, path)
    assert not storage.read_sim(path)[0].results
    previous = doc.results[doc.active_id]
    np.testing.assert_allclose(previous.arrays["reaction_N"].sum(axis=0), [0., 0., 100.], atol=1.e-5)
    # Saving the untouched second study also needs its lazy data from the prior inode.
    _write(replacement, doc)
    copy, _ = storage.read_sim(replacement)
    assert len(copy.results) == 2


def test_corrupt_array_rejected_before_display_and_other_study_survives(tmp_path, solved):
    path = tmp_path / "Corrupt.watSim"
    _write(path, solved)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE chunks SET payload = X'00' WHERE owner=? AND field='tetra10'",
                   ("result/" + solved.active_id,))
    doc, _ = storage.read_sim(path)
    with pytest.raises(StorageError):
        _ = doc.results[doc.active_id].arrays["nodes"]
    other = doc.results[doc.cases[0]["id"]]
    assert len(other.arrays["nodes"]) > 0


def test_discard_deleted_studies_preserve_previous_mesh_and_error(tmp_path, solved):
    doc = deepcopy(solved)
    doc.delete_case(doc.cases[0]["id"])
    doc.active["mesh"]["size_mm"] = 5.
    doc.commit()
    doc.errors[doc.active_id] = "Solid 1 is under-constrained"
    doc.errors["deleted"] = "Should not persist"
    path = tmp_path / "Stale.watSim"
    _write(path, doc)
    restored, _ = storage.read_sim(path)
    assert list(restored.results) == [doc.active_id]
    assert list(restored.errors) == [doc.active_id]
    result = restored.results[doc.active_id]
    assert result.mesh["quality"]["size_mm"] == 10.
    assert restored.active["mesh"]["size_mm"] == 5.
