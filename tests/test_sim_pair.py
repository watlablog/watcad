"""Paired Part + Simulation publication never mutates the caller's live sessions."""
from copy import deepcopy
import os
from uuid import uuid4

import pytest

from watcad import partfile, storage
from watcad.document import History, evaluate, sample_document
from watcad.materials import preset, set_material
from watcad.sim import pair
from watcad.sim.document import SimulationDocument

from test_bodyfile import VIEW


def _new():
    model = sample_document()
    model.material = preset("SS400")
    history = History(model, evaluate(model))
    simulation = SimulationDocument(history)
    simulation.add_case()
    return history, simulation


def _paths(folder):
    folder.mkdir(exist_ok=True)
    models, studies = folder / "部品", folder / "解析"
    models.mkdir()
    studies.mkdir()
    return models / "Plate.watPart", studies / "Plate.watSim"


def _open(part, sim):
    simulation, reference = pair.open_sim(sim)
    assert reference == part
    history, _ = partfile.load_history(part)
    source = simulation.source.copy()
    assert simulation.bind(history) == []
    assert simulation.source == source and source["save_revision"] is not None
    assert simulation.stamp == pair.inspect_sim(sim)
    assert history.session.stamp == storage.inspect_path(part)
    return history, simulation


def _saved(part, sim):
    pair.save_pair(*_new(), part, sim, VIEW, None, None)
    return _open(part, sim)


def test_first_save_and_relative_link_survive_move(tmp_path):
    directory = tmp_path / "first"
    part, sim = _paths(directory)
    h, doc = _new()
    assert pair.inspect_sim(sim) is None
    before = deepcopy(h.session), doc.to_dict()
    record, part_stamp, source, sim_stamp = pair.save_pair(h, doc, part, sim, VIEW, None, None)
    assert (h.session, doc.to_dict()) == before
    assert doc.document_id is None and doc.path is None and doc.dirty
    assert record["document"]["document_id"] == h.session.document_id == source["document_id"]
    assert source["save_revision"] == part_stamp.save_revision
    assert sim_stamp.document_id != part_stamp.document_id
    moved = directory.rename(tmp_path / "moved")
    h2, d2 = _open(moved / part.relative_to(directory), moved / sim.relative_to(directory))
    assert d2.source == source and d2.cases == doc.cases
    assert not d2.dirty and d2.stamp == sim_stamp and h2.session.stamp == part_stamp


def test_overwrite_and_save_as_fork_both_identities(tmp_path):
    a, b = _paths(tmp_path / "original")
    c, d = _paths(tmp_path / "fork")
    h, doc = _saved(a, b)
    set_material(h, preset("SUS304"))
    doc.bind(h)
    doc.add_case()
    pair.save_pair(h, doc, a, b, VIEW, h.session.stamp, doc.stamp)
    saved_h, saved_doc = _open(a, b)
    assert saved_h.session.document_id == h.session.document_id
    assert saved_h.session.save_revision != h.session.save_revision
    assert saved_doc.document_id == doc.document_id and len(saved_doc.cases) == 2
    before = a.read_bytes(), b.read_bytes()
    pair.save_pair(saved_h, saved_doc, c, d, VIEW, None, None)
    copy_h, copy_doc = _open(c, d)
    assert copy_h.session.document_id != saved_h.session.document_id
    assert copy_h.session.source["source_document_id"] == saved_h.session.document_id
    assert copy_doc.document_id != saved_doc.document_id
    assert copy_doc.source["document_id"] == copy_h.session.document_id
    assert copy_doc.part.material == preset("SUS304") and copy_doc.cases == saved_doc.cases
    assert before == (a.read_bytes(), b.read_bytes())


@pytest.mark.parametrize("changed", ["part", "sim"])
def test_external_modification_preserved_and_part_rolled_back(tmp_path, changed):
    part, sim = _paths(tmp_path)
    h, doc = _saved(part, sim)
    if changed == "part":
        other, _ = partfile.load_history(part)
        set_material(other, preset("A5052"))
        partfile.save_candidate(other, part, VIEW, other.session.stamp)
    else:
        candidate = sim.with_name("external.watSim")
        pair.write_sim(candidate, doc, part, doc.source, str(uuid4()))
        os.replace(candidate, sim)
    set_material(h, preset("SUS304"))
    doc.bind(h)
    before = part.read_bytes(), sim.read_bytes(), deepcopy(h.session), doc.to_dict()
    with pytest.raises(ValueError, match="changed outside"):
        pair.save_pair(h, doc, part, sim, VIEW, h.session.stamp, doc.stamp)
    assert (part.read_bytes(), sim.read_bytes(), h.session, doc.to_dict()) == before
    assert not list(tmp_path.rglob(".watcad-*"))


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("stage", ["write", "publish"])
def test_canceled_pair_after_second_write_failure(tmp_path, monkeypatch, existing, stage):
    part, sim = _paths(tmp_path)
    h, doc = _saved(part, sim) if existing else _new()
    originals = (part.read_bytes(), sim.read_bytes()) if existing else None
    set_material(h, preset("A5052"))
    doc.bind(h)
    doc.add_case()
    before = deepcopy(h.session), doc.to_dict(), doc.stamp
    published = []
    publish = storage._publish

    def fail_write(*args):
        raise OSError("Test write failure")

    def fail_publish(temp, path, expected, kind):
        if path == sim:
            raise OSError("Test publish failure")
        if path == part:
            published.append(path)
        return publish(temp, path, expected, kind)

    monkeypatch.setattr(storage, "_publish", fail_publish)
    if stage == "write":
        monkeypatch.setattr(pair, "write_sim", fail_write)
    with pytest.raises(OSError, match=f"Test {stage} failure"):
        pair.save_pair(h, doc, part, sim, VIEW, h.session.stamp, doc.stamp)
    assert published == ([part] if stage == "publish" else [])
    assert (h.session, doc.to_dict(), doc.stamp) == before
    if existing:
        assert (part.read_bytes(), sim.read_bytes()) == originals
    else:
        assert not part.exists() and not sim.exists()
    assert not list(tmp_path.rglob(".watcad-*"))
