"""Independent, versioned mesh design data and safe reuse across study edits."""
from copy import deepcopy
from uuid import uuid4

import pytest

from watcad import sim
from watcad.samples import ROOT
from watcad.sim import specification, storage

from legacy_beam import legacy_beam


@pytest.fixture(scope="module")
def plate():
    return sim.load_part(ROOT / "basics/Plate.watPart")


def test_mesh_sharing_fork_undo_and_assignment(plate):
    doc = sim.SimulationDocument(plate.history)
    first = doc.add_case()
    second = doc.add_case(first["id"])
    uid = first["mesh_id"]
    assert uid == second["mesh_id"]
    assert len(doc.specs) == 1 and doc.spec(uid)["name"] == "Mesh.1"
    assert first["mesh"]["size_mm"] == 2.5
    assert first["mesh"]["geometry"] == "curved"
    doc.edit_mesh(uid, dict(first["mesh"], size_mm=6.))
    assert [case["mesh"]["size_mm"] for case in doc.cases] == [6., 6.]
    fork = doc.edit_mesh(uid, dict(second["mesh"], size_mm=4.), case_id=second["id"])
    assert [case["mesh"]["size_mm"] for case in doc.cases] == [6., 4.]
    assert fork["name"] == "Mesh.2" and fork["id"] != uid
    with pytest.raises(ValueError, match="replacement"):
        doc.delete_mesh(uid)
    doc.delete_mesh(uid, fork["id"])
    assert len(doc.specs) == 1 and all(c["mesh_id"] == fork["id"] for c in doc.cases)
    doc.undo()
    assert len(doc.specs) == 2 and doc.cases[0]["mesh_id"] == uid
    doc.undo()
    assert len(doc.specs) == 1 and doc.active["mesh_id"] == uid
    doc.redo()
    assert doc.active["mesh_id"] == fork["id"]


def test_broken_local_ref_and_nonphysical_edits(plate):
    doc = sim.SimulationDocument(plate.history)
    study = sim.StaticStudy(plate)
    study.mesh.local_refinement("P1", distance_mm=4.)
    item = doc.add_mesh(settings=study.mesh.settings)
    uid = item["id"]
    key = doc.mesh_key(doc.mesh_case(uid))
    doc.meshes[key] = object()
    doc.last_mesh[uid] = key
    assert doc.mesh_status(uid) == "Up to Date"
    settings = deepcopy(item["settings"])
    rule = settings["local"][0]
    rule["name"] = "Support corner"
    doc.edit_mesh(uid, settings)
    assert doc.mesh_key(doc.mesh_case(uid)) == key
    assert doc.mesh_status(uid) == "Up to Date"
    rule["targets"][0]["key"][3][0][0] += 123456
    doc.edit_mesh(uid, settings)
    assert doc.mesh_status(uid) == "Broken Reference"
    rule["enabled"] = False
    doc.edit_mesh(uid, settings)
    assert doc.mesh_status(uid) == "Update Required"
    assert doc.mesh_key(doc.mesh_case(uid)) == doc.mesh_key({"mesh": specification.defaults(plate)})
    doc.undo()
    doc.undo()
    assert doc.mesh_status(uid) == "Up to Date"


def test_v1_straight_mesh_is_preserved_in_v2(tmp_path):
    doc, part_path = storage.read_sim(legacy_beam(tmp_path))
    part = sim.load_part(part_path)
    doc.bind(part.history)
    active = doc.active
    uid = active["mesh_id"]
    assert active["mesh"]["geometry"] == "straight"
    assert doc.mesh_status(uid) == "Up to Date"
    key = doc.mesh_key(active)
    assert doc.matches_shape(doc.results[active["id"]])
    path = tmp_path / "upgraded.watSim"
    storage.write_sim(path, doc, part_path, doc.source, str(uuid4()))
    loaded, _ = storage.read_sim(path)
    loaded.bind(part.history)
    assert loaded.to_dict()["version"] == 2
    assert loaded.mesh_key(loaded.active) == key
    assert loaded.mesh_status(uid) == "Up to Date"
    assert loaded.results[active["id"]].max_displacement_mm == doc.results[active["id"]].max_displacement_mm
    loaded.edit_mesh(uid, dict(active["mesh"], geometry="curved"))
    assert loaded.mesh_status(uid) == "Update Required"
    assert active["id"] in loaded.results


def test_invalid_definitions_do_not_modify_current_document(plate):
    doc = sim.SimulationDocument(plate.history)
    case = doc.add_case()
    prior = doc.to_dict()
    data = deepcopy(prior)
    data["cases"][0]["mesh"]["id"] = "missing"
    with pytest.raises(ValueError, match="Invalid simulation"):
        sim.SimulationDocument.from_dict(data)
    case["mesh"].update(order=1, geometry="curved")
    with pytest.raises(ValueError, match="straight"):
        doc.commit()
    assert doc.to_dict() == prior
    with pytest.raises(ValueError, match="Duplicate name"):
        doc.add_mesh(name=" mesh.1 ")
    assert doc.to_dict() == prior


def test_stable_api_targets_and_json(plate):
    study = sim.StaticStudy(plate)
    f = next(f for f in plate.faces if f.kind == "cylinder")
    mesh = study.mesh
    mesh.local_size(faces=[f.label], size_mm=1.)
    mesh.local_sag(faces=[f], sag_mm=.03)
    mesh.edge_distribution("E1", corner_nodes=12)
    mesh.local_refinement("Point.1", level=2, distance_mm=4.)
    restored = sim.StaticStudy.from_dict(plate, study.to_dict())
    assert restored.mesh.settings == mesh.settings
    for item in mesh.settings["local"]:
        assert all("index" not in ref for ref in item["targets"])
    assert specification.resolved(plate, mesh.settings)["local"][0]["targets"][0]["index"] == f.index
    with pytest.raises(ValueError, match="Generate"):
        mesh.quality()


def test_inspect_lists_mesh_supports(plate, tmp_path, capsys):
    from watcad import cli
    assert cli.main(["sim", "inspect", str(plate.path), "--topology", "--output", str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert "E1 " in text and "circle " in text and "P1 " in text
