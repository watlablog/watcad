"""History projection, sizing policy and physical cache independence for legacy TET."""
from dataclasses import replace
import json

import pytest

from watcad import materials, sim
from watcad.document import evaluate
from watcad.sim import specification as spec, storage
from watcad.sim.mesh_history.diagnostics import digest
from watcad.sim.sizing import Sizing
from legacy_beam import legacy_beam
from test_boolean_file import block
from test_sim_document import _case, _history, _solved


def test_v1_history_is_stable_offline_without_touching_arrays_or_generating(tmp_path, monkeypatch):
    path = legacy_beam(tmp_path)
    original = path.read_bytes()

    def forbidden(*args, **kwargs):
        pytest.fail("Opening a TET history must not run a job or unpack mesh/result arrays.")

    monkeypatch.setattr(storage, "_unpack", forbidden)
    monkeypatch.setattr("watcad.sim.run.solve", forbidden)
    doc, part = storage.read_sim(path)
    other, _ = storage.read_sim(path)
    assert doc.specs == other.specs and not doc.dirty and not other.dirty
    assert len(doc.specs) == len(doc.cases) == 2
    histories = [doc.mesh_history(c["mesh_id"]) for c in doc.cases]
    for case, history in zip(doc.cases, histories, strict=True):
        assert history == other.mesh_history(case["mesh_id"])
        assert history.settings == spec.legacy(case["mesh"]["size_mm"])
        assert history.definition.element_type == "TET10"
        assert [op.kind for op in history.definition.operations] == ["Global Specification", "Generate Mesh"]
        assert doc.mesh_status(case["mesh_id"]) == "Broken Reference"
        assert doc.generated_mesh(case["mesh_id"]) is doc.results[case["id"]].mesh
        assert history.mesh_key == digest((doc._reference["geometry"], float(case["mesh"]["size_mm"]), 2))
        with pytest.raises(ValueError, match="Relink"):
            history.resolved(None)
    assert histories[0].definition.id != histories[1].definition.id
    assert histories[0].mesh_key == histories[1].mesh_key
    assert not doc.bind(sim.load_part(part).history)
    assert all(doc.status(c) == "Up to date" for c in doc.cases)
    assert not doc.dirty and path.read_bytes() == original


def _controls(doc, priority="ask"):
    mesh = sim.StaticStudy(doc.part).mesh
    wall = next(f for f in doc.part.faces if f.kind == "cylinder")
    mesh.set_global(size_mm=5., min_size_mm=.1, max_size_mm=8., growth=1.4, curvature=False)
    mesh.local_refinement("P1", level=2, distance_mm=1.)
    mesh.hole_distribution(wall, 16, priority=priority)
    mesh.edge_distribution("E1", divisions=10)
    mesh.local_sag(faces=[wall], sag_mm=.01)
    mesh.local_size(body=True, size_mm=4.)
    return mesh.settings


@pytest.mark.parametrize("priority,count", [("ask", 16), ("distribution", 16), ("sag", 39)])
def test_global_local_and_generation_keep_sizing_priorities_and_targets(priority, count):
    doc = sim.SimulationDocument(_history())
    settings = _controls(doc, priority)
    uid = doc.add_mesh(settings=settings)["id"]
    history = doc.mesh_history(uid)
    definition = history.definition
    assert not definition.issues() and not definition.interfaces
    assert [op.kind for op in definition.operations] == [
        "Global Specification", "Local Refinement", "Hole Distribution", "Edge Distribution",
        "Local Sag", "Local Size", "Generate Mesh"]
    first, refinement, hole, _, sag, _, generate = definition.operations
    assert definition.affected(first.id) == tuple(op.id for op in definition.operations)
    assert definition.affected(refinement.id) == (refinement.id, generate.id)
    assert definition.affected(hole.inputs[-1]) == (hole.id, sag.id, generate.id)
    assert generate.inputs == tuple(op.outputs[0] for op in definition.operations[:-1])
    assert history.settings == settings == doc.study(doc.mesh_case(uid)).mesh.settings
    assert history.mesh_key == digest(("tetra-v2", definition.shape_key, spec.physical(settings)))
    resolved = history.resolved(doc.part)
    assert resolved == spec.resolved(doc.part, settings)
    sizing = Sizing(doc.part, resolved)
    assert sizing.size == 4. and sizing.sizes["point", 0] == 1.
    assert [entry["divisions"] for entry in sizing.distributions] == [count, 10]
    assert sizing.conflicts == ([dict(name="Hole Distribution.1", requested=16, minimum=39)]
                                if priority == "ask" else [])
    resolved["local"].clear()
    assert history.settings == settings
    # Definitions alone retain complete persistent supports, including on a missing Part.
    restored = sim.SimulationDocument.from_dict(json.loads(json.dumps(doc.to_dict())))
    assert restored.mesh_history(uid) == history
    assert not restored.bind(doc.part.history)
    assert restored.mesh_history(uid).resolved(restored.part) == spec.resolved(doc.part, settings)


def test_history_changes_are_scoped_to_active_inputs_and_dependent_cases():
    doc = sim.SimulationDocument(_history())
    first = _case(doc)
    uid = first["mesh_id"]
    settings = _controls(doc, "sag")
    settings["local"][0]["enabled"] = False
    doc.edit_mesh(uid, settings)
    second = doc.add_case(first["id"])
    third = doc.add_case(first["id"])
    other = doc.add_mesh(uid)["id"]
    doc.assign_mesh(third["id"], other)
    for c in doc.cases:
        _solved(doc, c)
    previous = doc.results.copy()
    history, copy = doc.mesh_history(uid), doc.mesh_history(other)
    old_mesh = doc.generated_mesh(uid)
    assert history.mesh_key == copy.mesh_key and doc.generated_mesh(other) is old_mesh
    assert {op.id for op in history.definition.operations}.isdisjoint(op.id for op in copy.definition.operations)
    disabled = history.definition.operations[1]
    assert history.definition.affected(disabled.id) == (disabled.id,)
    # Renaming and editing a disabled, even unresolved, rule are definition changes only.
    settings["local"][0]["targets"][0]["key"][3][0][0] += 12345
    settings["local"][1]["name"] = "Wall divisions"
    doc.edit_mesh(uid, settings)
    renamed = doc.mesh_history(uid)
    assert renamed.definition.revision != history.definition.revision
    assert renamed.mesh_key == history.mesh_key
    assert len(renamed.resolved(doc.part)["local"]) == 4
    assert all(doc.status(c) == "Up to date" for c in doc.cases)
    assert doc.generated_mesh(uid) is old_mesh
    settings["local"][1]["divisions"] = 44
    doc.edit_mesh(uid, settings)
    changed = doc.mesh_history(uid)
    assert changed.mesh_key != history.mesh_key and doc.mesh_status(uid) == "Update Required"
    assert [doc.status(c) for c in (first, second, third)] == ["Out of date", "Out of date", "Up to date"]
    assert doc.results == previous and doc.generated_mesh(uid) is None
    assert doc.generated_mesh(other) is old_mesh and doc.mesh_history(other) == copy
    assert doc.undo() and doc.generated_mesh(uid) is old_mesh
    assert doc.redo() and doc.mesh_history(uid) == changed
    settings["local"][0]["enabled"] = True
    doc.edit_mesh(uid, settings)
    assert doc.mesh_status(uid) == "Broken Reference"
    assert doc.status(doc.cases[0]) == "Needs selection"
    with pytest.raises(ValueError, match="ambiguous"):
        doc.study(doc.cases[0])


def test_incomplete_generation_inputs_cannot_drop_a_local_control():
    doc = sim.SimulationDocument(_history())
    uid = doc.add_mesh(settings=_controls(doc))["id"]
    history = doc.mesh_history(uid)
    *steps, generate = history.definition.operations
    partial = replace(generate, inputs=generate.inputs[:-1])
    invalid = replace(history, definition=replace(history.definition, operations=(*steps, partial)))
    with pytest.raises(ValueError, match="all active TET controls"):
        invalid.resolved(doc.part)


def test_shape_rebind_re_resolves_keys_without_retargeting_a_split_face():
    model = _history()
    doc = sim.SimulationDocument(model)
    mesh = sim.StaticStudy(doc.part).mesh
    top = next(f for f in doc.part.faces if f.normal and f.normal[2] > .99)
    wall = next(f for f in doc.part.faces if f.kind == "cylinder")
    mesh.local_size(faces=[top], size_mm=1.)
    mesh.hole_distribution(wall, 20)
    uid = doc.add_mesh(settings=mesh.settings)["id"]
    original = doc.mesh_history(uid)
    doc.last_mesh[uid] = original.mesh_key
    doc.meshes[original.mesh_key] = object()
    materials.set_material(model, materials.preset("A5052"))
    doc.bind(model)
    assert doc.mesh_history(uid) == original
    draft = model.draft()
    block(draft, 0, (45, -1, 10, 62), 5, kind="Pocket",
          support={"feature": draft.features[0]["id"], "role": 2})
    model.commit(draft, evaluate(draft))
    assert any("ambiguous" in s for s in doc.bind(model))
    changed = doc.mesh_history(uid)
    assert changed.definition.operations == original.definition.operations
    assert changed.mesh_key != original.mesh_key and doc.mesh_status(uid) == "Broken Reference"
    with pytest.raises(ValueError, match="PartBody changed"):
        original.resolved(doc.part)
    settings = changed.settings
    settings["local"][0]["enabled"] = False
    doc.edit_mesh(uid, settings)
    assert doc.mesh_status(uid) == "Update Required"
    control, = doc.mesh_history(uid).resolved(doc.part)["local"]
    index = control["targets"][0]["index"]
    assert index != wall.index and spec.target(doc.part, "face", index) == mesh.settings["local"][1]["targets"][0]
    assert doc.undo() and model.undo()
    doc.bind(model)
    assert doc.mesh_history(uid) == original and doc.mesh_status(uid) == "Up to Date"


def test_diagnostics_stay_until_physical_inputs_change():
    doc = sim.SimulationDocument(_history())
    case = _case(doc)
    uid = case["mesh_id"]
    settings = _controls(doc)
    doc.edit_mesh(uid, settings)
    doc.errors[case["id"]] = doc.mesh_errors[uid] = "Conflicting distribution"
    settings["local"][0]["name"] = "Corner"
    doc.edit_mesh(uid, settings)
    assert doc.mesh_status(uid) == "Failed" and doc.status(case) == "Error"
    settings["local"][1]["priority"] = "distribution"
    doc.edit_mesh(uid, settings)
    assert not doc.errors and not doc.mesh_errors


def test_no_shape_identity_does_not_validate_old_mesh_or_drop_settings():
    doc = sim.SimulationDocument(_history())
    settings = _controls(doc)
    uid = doc.add_mesh(settings=settings)["id"]
    record = doc.to_dict()
    record.pop("reference")
    offline = sim.SimulationDocument.from_dict(record)
    old = offline.mesh_history(uid)
    assert old.mesh_key is None and old.settings == settings
    with pytest.raises(ValueError, match="Relink"):
        old.resolved(doc.part)
    offline.bind(doc.part.history)
    assert offline.mesh_history(uid) == doc.mesh_history(uid)
    assert offline.mesh_status(uid) == "Not Generated"
