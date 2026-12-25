"""Headless workbench definitions, invalidation and reference Part generations."""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4
import json

import pytest

from watcad import materials, partfile
from watcad.dependencies import Deletion
from watcad.document import History, evaluate, sample_document
from watcad.sim import SimulationDocument, StaticStudy, load_part, pair
from watcad.sim import part as sim_part
from test_boolean_file import block
from test_bodyfile import VIEW


def _history():
    doc = sample_document()
    doc.material = materials.preset("SS400")
    return History(doc, evaluate(doc))


def _condition(kind, **fields):
    return dict(type=kind, id=str(uuid4()), name=kind.title(), visible=True, **fields)


def _case(doc):
    case = doc.add_case()
    holes = [face.record() for face in doc.part.faces if face.kind == "cylinder"]
    group = dict(id=str(uuid4()), name="Holes", faces=holes)
    doc.groups.append(group)
    top = next(f for f in doc.part.faces if f.normal and f.normal[2] > .99)
    case["restraints"].append(_condition("clamp", faces=group["id"]))
    case["loads"].append(_condition("force", faces=[top.record()], vector_N=[0., 0., -100.]))
    assert doc.commit()
    return case


def _solved(doc, case):
    mesh, result = doc.mesh_key(case), doc.result_key(case)
    doc.meshes[mesh] = object()
    doc.results[case["id"]] = SimpleNamespace(metrics=dict(mesh_key=mesh, result_key=result))
    doc.computed()


def test_unsaved_part_no_disk_no_rebuild_and_transaction_history(monkeypatch):
    history = _history()

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected disk load or rebuild.")
    monkeypatch.setattr(partfile, "load_history", forbidden)
    monkeypatch.setattr(sim_part, "evaluate", forbidden)
    doc = SimulationDocument(history)
    assert doc.active is None and not doc.cases and not doc.dirty
    assert doc.part.path is None and doc.part.context is None
    assert doc.source["document_id"] == history.session.document_id and doc.source["save_revision"] is None
    case = _case(doc)
    assert doc.dirty and doc.can_undo and not doc.can_redo
    assert case["name"] == "Static Analysis.1" and doc.active is case
    assert doc.status(case) == "Ready"
    doc.mark_saved()
    assert not doc.dirty
    _solved(doc, case)
    assert doc.dirty and doc.status(case) == "Up to date"
    doc.mark_saved()
    doc.delete_case(case["id"])
    assert not doc.cases and doc.active is None and doc.dirty
    assert doc.undo() and not doc.dirty and doc.status(doc.active) == "Up to date"
    assert doc.redo() and doc.active is None
    assert doc.undo()
    doc.active["name"] = "A"
    doc.commit()
    assert not doc.can_redo and doc.status(doc.active) == "Up to date"
    with pytest.raises(ValueError, match="Save the Part"):
        doc.study(doc.active).solve()


def test_duplicate_and_shared_selections_invalidate_only_affected_results():
    doc = SimulationDocument(_history())
    case = _case(doc)
    _solved(doc, case)
    fork = doc.add_case(case["id"])
    assert fork["name"] == "Static Analysis.2"
    assert fork["restraints"][0]["id"] != case["restraints"][0]["id"]
    assert fork["restraints"][0]["faces"] == doc.groups[0]["id"]
    assert doc.status(fork) == "Meshed" and doc.result_key(case) == doc.result_key(fork)
    _solved(doc, fork)
    fork["loads"][0]["vector_N"][2] = -200.
    doc.commit()
    assert case["loads"][0]["vector_N"][2] == -100.
    assert doc.status(case) == "Up to date" and doc.status(fork) == "Out of date"
    _solved(doc, fork)
    doc.groups[0]["name"] = "孔内面"
    case["loads"][0].update(visible=False, name="New load name")
    doc.commit()
    assert all(doc.status(c) == "Up to date" for c in doc.cases)
    doc.groups[0]["faces"].pop()
    doc.commit()
    assert all(doc.status(c) == "Out of date" for c in doc.cases)
    assert len(doc.study(fork).conditions()[0]["faces"]) == 3
    assert doc.undo() and all(doc.status(c) == "Up to date" for c in doc.cases)
    case, fork = doc.cases
    doc.errors[case["id"]] = doc.errors[fork["id"]] = "Previous solve failed"
    assert doc.status(fork) == "Error"
    fork["mesh"]["size_mm"] *= 2
    doc.commit()
    assert doc.status(case) == "Error" and doc.status(fork) == "Out of date"
    assert doc.mesh_key(fork) != doc.mesh_key(case)


def test_bind_material_override_other_body_and_undo():
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    other = doc.add_case(case["id"])
    other["material"] = materials.to_record(materials.preset("SUS304"))
    doc.commit()
    for item in doc.cases:
        _solved(doc, item)
    mesh = doc.mesh_key(case)
    revision = history.session.model_revision
    materials.set_material(history, materials.preset("A5052"))
    assert history.session.model_revision == revision
    assert doc.part.material == materials.preset("SS400")
    doc.bind(history)
    assert doc.mesh_key(case) == mesh
    assert doc.status(case) == "Out of date" and doc.status(other) == "Up to date"
    materials.set_material(history, None)
    doc.bind(history)
    assert doc.status(case) == "Needs material" and doc.status(other) == "Up to date"
    draft = history.draft()
    block(draft, draft.add_body()["id"], (230, 0, 20, 20), 2)
    history.commit(draft, evaluate(draft))
    doc.bind(history)
    assert doc.mesh_key(case) == mesh
    assert doc.status(other) == "Up to date"
    draft = history.draft()
    draft.features[0]["length"] *= 1.5
    history.commit(draft, evaluate(draft))
    assert doc.bind(history)
    assert doc.mesh_key(case) != mesh and doc.status(other) == "Out of date"
    assert history.undo()
    doc.bind(history)
    assert doc.status(other) == "Up to date"


def test_rebind_split_face_does_not_block_unaffected_case():
    history = _history()
    doc = SimulationDocument(history)
    first = _case(doc)
    second = doc.add_case(first["id"])
    second["loads"] = [_condition("gravity", vector_m_s2=[0., 0., -9.80665])]
    doc.commit()
    old = doc.indices(doc.groups[0]["id"])
    draft = history.draft()
    block(draft, 0, (45, -1, 10, 62), 5, kind="Pocket",
          support={"feature": draft.features[0]["id"], "role": 2})
    history.commit(draft, evaluate(draft))
    notices = doc.bind(history)
    assert any("ambiguous" in text for text in notices)
    assert doc.status(first) == "Needs selection"
    assert doc.status(second) == "Ready"
    with pytest.raises(ValueError, match="ambiguous"):
        doc.study(first)
    holes = doc.study(second).conditions()[0]["faces"]
    assert holes != old and holes == [f.index for f in doc.part.faces if f.kind == "cylinder"]
    restored = SimulationDocument.from_dict(json.loads(json.dumps(doc.to_dict())))
    restored.bind(history)
    assert restored.status(restored.cases[0]) == "Needs selection"
    assert restored.status(restored.cases[1]) == "Ready"


def test_save_refreshes_resolved_face_baselines_without_changing_undo(tmp_path):
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    original = deepcopy((doc.groups, doc.cases))
    for old, new in ((10, 15), (15, 20)):
        draft = history.draft()
        draft.features[0]["length"] = new
        history.commit(draft, evaluate(draft))
        notices = doc.bind(history)
        assert any(f"center (50, 30, {old}) → (50, 30, {new})" in n for n in notices)
        assert any("Holes" in n for n in notices)
    part, sim = tmp_path / "Plate.watPart", tmp_path / "Setup.watSim"
    pair.save_pair(history, doc, part, sim, VIEW, None, None)
    assert (doc.groups, doc.cases) == original
    assert doc.undo() and doc.redo() and (doc.groups, doc.cases) == original
    restored, path = pair.open_sim(sim)
    saved, _ = partfile.load_history(path)
    assert restored.bind(saved) == []
    assert restored.active["loads"][0]["faces"][0]["center_mm"][2] == 20
    assert all(f["center_mm"][2] == pytest.approx(10) for f in restored.groups[0]["faces"])
    assert restored.result_key(restored.active) == doc.result_key(case)
    assert not restored.dirty


def test_recreated_identical_holes_do_not_steal_saved_supports():
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    _solved(doc, case)
    old_result = doc.results[case["id"]]
    old_holes = deepcopy(doc.groups[0]["faces"])
    draft = Deletion(history.document, history.snapshot, [
        ("feature", history.document.features[-1]["id"])]).draft()
    history.commit(draft, evaluate(draft))
    rebuilt = history.draft()
    rebuilt.add_feature("Pocket", rebuilt.sketches[-1]["id"], through_all=True)
    history.commit(rebuilt, evaluate(rebuilt))
    assert any("missing" in n for n in doc.bind(history))
    new_holes = [f.record() for f in doc.part.faces if f.kind == "cylinder"]
    assert [f["center_mm"] for f in new_holes] == [f["center_mm"] for f in old_holes]
    assert doc.status(case) == "Needs selection"
    assert doc.results[case["id"]] is old_result
    restored = SimulationDocument.from_dict(doc.to_dict())
    assert restored.groups[0]["faces"] == old_holes
    assert any("missing" in n for n in restored.bind(history))
    assert restored.status(restored.active) == "Needs selection"
    assert history.undo() and history.undo()
    doc.bind(history)
    assert doc.status(case) == "Up to date"


def test_changed_reference_material_with_unchanged_ids_and_revisions():
    history = _history()
    doc = SimulationDocument(history)
    first = _case(doc)
    override = doc.add_case(first["id"])
    override["material"] = materials.to_record(materials.preset("SS400"))
    doc.commit()
    restored = SimulationDocument.from_dict(doc.to_dict())
    restored.errors = {c["id"]: "Previous error" for c in restored.cases}
    materials.set_material(history, materials.preset("SUS304"))
    assert restored.source == sim_part.Part.from_history(history).source
    msg = " ".join(restored.bind(history))
    assert "material" in msg and first["name"] in msg and override["name"] not in msg
    assert restored.status(restored.cases[0]) == "Ready"
    assert restored.status(restored.cases[1]) == "Error"
    assert restored.bind(history) == []


def test_reopen_distinguishes_other_body_from_unselected_partbody_changes():
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    case["loads"] = [_condition("gravity", vector_m_s2=[0., 0., -9.8])]
    doc.commit()
    _solved(doc, case)
    before = doc.to_dict()
    draft = history.draft()
    block(draft, draft.add_body()["id"], (130, 0, 20, 20), 10)
    history.commit(draft, evaluate(draft))
    assert before["source"]["model_revision"] != history.session.model_revision
    reopened = SimulationDocument.from_dict(before)
    reopened.results.update(doc.results)
    assert reopened.bind(history) == []
    assert reopened.status(reopened.active) == "Up to date"
    # A slot away from the four clamped holes changes the structure even
    # though every selected face is unchanged and the load has no support.
    draft = history.draft()
    block(draft, 0, (45, -1, 10, 62), 5, kind="Pocket",
          support={"feature": draft.features[0]["id"], "role": 2})
    history.commit(draft, evaluate(draft))
    reopened = SimulationDocument.from_dict(before)
    reopened.results.update(doc.results)
    assert any("PartBody geometry" in n for n in reopened.bind(history))
    assert reopened.status(reopened.active) == "Out of date"
    assert reopened.saved_mesh_key(reopened.active) is None


def test_offline_mesh_requires_matching_partbody_and_settings():
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    key = doc.mesh_key(case)
    data = doc.to_dict()
    offline = SimulationDocument.from_dict(data)
    assert offline.saved_mesh_key(offline.active) is None
    offline.meshes[key] = object()
    offline.bind(None)
    assert offline.saved_mesh_key(offline.active) == key
    with pytest.raises(ValueError, match="Relink"):
        offline.mesh_key(offline.active)
    offline.active["mesh"]["size_mm"] += 1
    assert offline.saved_mesh_key(offline.active) is None
    # Old files can be opened but do not prove which mesh matches without a Part.
    data.pop("reference")
    legacy = SimulationDocument.from_dict(data)
    legacy.meshes[key] = object()
    assert legacy.saved_mesh_key(legacy.active) is None
    assert legacy.bind(history) == []
    assert legacy.saved_mesh_key(legacy.active) == key


def test_saved_result_survives_external_material_edit(tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    part, sim = tmp_path / "Plate.watPart", tmp_path / "Setup.watSim"
    partfile.save_candidate(_history(), part, VIEW, None)
    history, _ = partfile.load_history(part)
    doc = SimulationDocument(history)
    case = _case(doc)
    case["mesh"]["size_mm"] = 6.
    doc.commit()
    result = doc.study(case).solve(progress=None)
    key = doc.mesh_key(case)
    result.metrics.update(mesh_key=key, result_key=doc.result_key(case))
    doc.results[case["id"]] = result
    doc.meshes[key] = result.mesh
    pair.save_pair(history, doc, part, sim, VIEW, history.session.stamp, None)
    history, _ = partfile.load_history(part)
    materials.set_material(history, materials.preset("A5052"))
    partfile.save_candidate(history, part, VIEW, history.session.stamp)
    restored, source = pair.open_sim(sim)
    assert restored.saved_mesh_key(restored.active) == key
    edited, _ = partfile.load_history(source)
    assert restored.source["model_revision"] == edited.session.model_revision
    assert restored.source["save_revision"] != edited.session.save_revision
    assert any("material" in n for n in restored.bind(edited))
    assert restored.status(restored.active) == "Out of date"
    assert restored.mesh_key(restored.active) == key
    old = restored.results[case["id"]]
    assert old.metrics["material"]["name"] == "SS400"
    assert old.max_displacement_mm == result.max_displacement_mm > 0
    assert old.arrays["reaction_N"].sum(axis=0) == pytest.approx([0., 0., 100.], abs=1.e-5)
    materials.set_material(edited, materials.preset("SS400"))
    restored.bind(edited)
    assert restored.status(restored.active) == "Up to date"


def test_definition_round_trip_missing_link_relink_and_save_as(tmp_path):
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    _solved(doc, case)
    document_key = doc.result_key(case)
    doc.view = {"mode": "result"}
    encoded = json.loads(json.dumps(doc.to_dict(), allow_nan=False))
    reopened = SimulationDocument.from_dict(encoded)
    assert not reopened.dirty and not reopened.can_undo and reopened.view == doc.view
    assert reopened.status(reopened.active) == "Missing Part"
    reopened.errors[case["id"]] = "Earlier failure"
    reopened.bind(history)
    assert reopened.status(reopened.active) == "Error"
    reopened.errors.clear()
    assert reopened.result_key(reopened.active) == document_key
    assert not reopened.meshes and not reopened.results
    path = tmp_path / "Saved.watPart"
    partfile.save_candidate(history, path, VIEW, None)
    saved = load_part(path)
    reopened.bind(saved.history)
    assert reopened.result_key(reopened.active) == document_key
    fork = tmp_path / "Copy.watPart"
    partfile.save_candidate(saved.history, fork, VIEW, None)
    duplicate = load_part(fork)
    with pytest.raises(ValueError, match="different Part"):
        reopened.bind(duplicate.history)
    assert reopened.part.path == path
    reopened.bind(duplicate.history, relink=True)
    assert reopened.part.path == fork and reopened.dirty
    assert reopened.result_key(reopened.active) == document_key


def test_step1_exchange_and_atomic_validation(tmp_path):
    history = _history()
    doc = SimulationDocument(history)
    case = _case(doc)
    doc.mark_saved()
    clean = doc.to_dict()
    case["restraints"][0]["faces"] = "missing"
    with pytest.raises(ValueError, match="Unknown reference"):
        doc.commit()
    assert doc.to_dict() == clean and not doc.dirty
    doc.active["loads"][0]["vector_N"][0] = float("nan")
    with pytest.raises(ValueError, match="finite"):
        doc.commit()
    assert doc.to_dict() == clean
    path = tmp_path / "case.json"
    study = doc.study(doc.active)
    study.save(path)
    with pytest.raises(ValueError, match="JSON path"):
        study.save(tmp_path / "would-overwrite.watSim")
    data = json.loads(path.read_text())
    imported = doc.import_study(data)
    assert doc.study(imported).conditions() == study.conditions()
    assert len(doc.cases) == 2 and imported["id"] != case["id"]
    assert imported["restraints"][0]["faces"] == doc.groups[0]["id"]
    assert doc.undo() and doc.to_dict() == clean
    # A reused name with a different set of faces must not edit the old group.
    data["groups"]["Holes"].pop()
    imported = doc.import_study(data)
    assert imported["restraints"][0]["faces"] != doc.groups[0]["id"]
    assert len(doc.groups[0]["faces"]) == 4
    before = doc.to_dict()
    data["groups"]["Holes"] = ["F999"]
    with pytest.raises(ValueError):
        doc.import_study(data)
    assert doc.to_dict() == before
    assert StaticStudy.from_dict(doc.part, study.to_dict()).conditions() == study.conditions()


def test_reject_corrupt_definitions():
    doc = SimulationDocument(_history())
    _case(doc)
    for change in (
        lambda d: d.update(version=True),
        lambda d: d.update(active_id="missing"),
        lambda d: d["groups"][0]["faces"][0].update(key=[1, True]),
        lambda d: d["cases"].append(deepcopy(d["cases"][0])),
        lambda d: d["cases"][0]["mesh"].update(size_mm=-1),
        lambda d: d["cases"][0]["loads"][0].update(visible="true"),
        lambda d: d["source"].update(document_id="bad ID"),
        lambda d: d["reference"].update(geometry="not a digest"),
    ):
        data = doc.to_dict()
        change(data)
        with pytest.raises(ValueError):
            SimulationDocument.from_dict(data)
