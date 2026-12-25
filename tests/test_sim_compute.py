"""Qt sequencing and real, disposable FEM worker processes."""
from copy import deepcopy

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("gmsh")
pytest.importorskip("skfem")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from watcad import materials, partfile
from watcad.document import evaluate
from watcad.samples import ROOT
from watcad.sim.compute import ComputeQueue
from watcad.sim.document import SimulationDocument
from test_boolean_file import block


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-analysis-queue-test"])


def _beam():
    history, _ = partfile.load_history(ROOT / "basics/Cantilever Beam.watPart")
    history.session.path = history.session.stamp = history.session.save_revision = None
    doc = SimulationDocument(history)
    case = doc.add_case()
    case["mesh"]["size_mm"] = 10
    case["restraints"].append(dict(id="clamp", name="Fix", visible=True, type="clamp",
                                   faces=[doc.part.faces[3].record()]))
    case["loads"].append(dict(id="force", name="Force", visible=True, type="force",
                              faces=[doc.part.faces[1].record()], vector_N=[0, 0, -100]))
    doc.commit()
    return doc, history


def _run(doc, history, *, mesh_only=False, callback=None, stopped=False):
    loop = QEventLoop()
    timer = QTimer(singleShot=True)
    timer.timeout.connect(loop.quit)
    timer.start(30000)
    queue = ComputeQueue()
    events, done = [], []
    queue.progress.connect(lambda *args: events.append(args))
    if callback:
        queue.progress.connect(lambda *args: callback(queue, *args))
    queue.finished.connect(done.append)
    queue.finished.connect(loop.quit)
    queue.start(doc, history, [c["id"] for c in doc.cases], mesh_only)
    assert queue.running
    loop.exec()
    if queue.running:
        queue.stop()
        loop.exec()
        pytest.fail("ComputeQueue timed out.")
    assert done == [stopped]
    return events


def test_unsaved_snapshot_preview_and_reuse_across_studies(app):
    doc, history = _beam()
    source = deepcopy(history.session)
    _run(doc, history, mesh_only=True)
    assert not doc.errors and not doc.results and len(doc.meshes) == 1
    assert doc.status(doc.active) == "Meshed"
    mesh, = doc.meshes.values()
    first = doc.active_id
    second = doc.add_case(first)
    second["loads"][0]["vector_N"][2] = -50
    doc.commit()
    events = _run(doc, history)
    assert not doc.errors
    assert {i for i, n, line in events if n == 2 and "Reusing" in line} == {1, 2}
    a, b = doc.results[first], doc.results[second["id"]]
    assert a.mesh is b.mesh is mesh
    assert a.metrics["source"] == doc.source and doc.source["save_revision"] is None
    assert a.max_displacement_mm == pytest.approx(2 * b.max_displacement_mm)
    assert doc.status(doc.active) == "Up to date"
    assert history.session == source


def test_failure_keeps_mesh_and_old_result_and_continues_queue(app):
    doc, history = _beam()
    first = doc.active
    _run(doc, history)
    old = doc.results[first["id"]]
    second = doc.add_case(first["id"])
    first["mesh"]["size_mm"] = second["mesh"]["size_mm"] = 9.
    first["restraints"] = []
    doc.commit()
    _run(doc, history)
    assert "under-constrained" in doc.errors[first["id"]]
    assert doc.results[first["id"]] is old
    assert doc.results[second["id"]].metrics["mesh_reused"]
    assert doc.meshes[doc.mesh_key(first)] is doc.results[second["id"]].mesh
    assert doc.status(second) == "Up to date"


def test_cancel_during_worker_and_changed_input_discard(app):
    doc, history = _beam()
    _run(doc, history, callback=lambda q, *_: q.stop(), stopped=True)
    assert not doc.meshes and not doc.errors and not doc.results

    def edit(_, index, count, message):
        if message.startswith("Starting"):
            doc.active["loads"][0]["vector_N"][2] = -10.
            doc.commit()

    events = _run(doc, history, callback=edit)
    assert not doc.results and not doc.errors
    assert any("Discarding" in line for _, _, line in events)
    materials.set_material(history, materials.preset("A5052"))
    with pytest.raises(ValueError, match="Update"):
        ComputeQueue().start(doc, history, [doc.active_id], False)


def test_rebuild_checks_final_partbody_geometry_and_mesh_face_tags(app):
    doc, history = _beam()
    _run(doc, history, mesh_only=True)
    first = doc.mesh_key(doc.active)
    original = doc.meshes[first]
    revision = doc.source["model_revision"]
    # An independent lump changes the document revision but not PartBody faces.
    draft = history.draft()
    owner = draft.add_body()["id"]
    block(draft, owner, (300, 0, 20, 20), 10.)
    history.commit(draft, evaluate(draft))
    doc.bind(history)
    assert doc.source["model_revision"] != revision and doc.mesh_key(doc.active) == first
    _run(doc, history)
    result = doc.results[doc.active_id]
    assert result.metrics["mesh_reused"] and result.mesh is original
    assert result.metrics["reaction_N"][2] == pytest.approx(100.)
    # Increasing the beam depth retains all six face keys and changes the mesh.
    draft = history.draft()
    draft.features[0]["length"] = 15.
    history.commit(draft, evaluate(draft))
    doc.bind(history)
    assert doc.mesh_key(doc.active) != first
    _run(doc, history)
    updated = doc.results[doc.active_id]
    assert not updated.metrics["mesh_reused"] and updated.mesh is not original
    assert updated.mesh["quality"]["volume_mm3"] == pytest.approx(60000.)
    assert updated.max_displacement_mm < .4 * result.max_displacement_mm
