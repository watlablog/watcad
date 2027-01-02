"""Retain v3 conditions and solved fields while rebuilding TET history from a saved study."""
import shutil
from uuid import uuid4

import numpy as np
import pytest

from watcad import partfile, samples
from watcad.sim import storage


@pytest.fixture
def saved_quarter(tmp_path):
    # This shipped case predates mesh history. It combines persistent point
    # and face references, a spatial traction and three local controls.
    part, sim = (next(item for item in entries if item.title == "Kirsch Plate Quarter")
                 for entries in (samples.PARTS, samples.SIMULATIONS))
    for item in (part, sim):
        shutil.copyfile(item.path, tmp_path / item.path.name)
    doc, source = storage.read_sim(tmp_path / sim.path.name)
    assert source == tmp_path / part.path.name
    history, _ = partfile.load_history(source)
    assert not doc.bind(history)
    _, exact = doc.cases
    assert doc.status(exact) == "Up to date"
    assert doc.to_dict()["version"] == 3
    recipe = doc.mesh_history(exact["mesh_id"])
    assert recipe.settings == exact["mesh"]
    assert recipe.mesh_key == doc.results[exact["id"]].metrics["mesh_key"]

    path = tmp_path / "Round trip.watSim"
    storage.write_sim(path, doc, source, doc.source, str(uuid4()))
    copy, link = storage.read_sim(path)
    assert link == source
    assert not copy.bind(history)
    assert not copy.dirty
    assert copy.groups == doc.groups and copy.cases == doc.cases
    assert copy.mesh_history(exact["mesh_id"]).definition == recipe.definition
    assert copy.status(copy.cases[1]) == "Up to date"
    return copy


def test_vertex_and_traction_edits_only_invalidate_their_case(saved_quarter):
    doc = saved_quarter
    regular, exact = doc.cases
    uid = exact["mesh_id"]
    mesh = doc.generated_mesh(uid)
    assert regular["mesh_id"] == uid and mesh is not None
    recipe = doc.mesh_history(uid)
    saved = doc.results[exact["id"]]
    current = doc.study(exact).to_dict()
    for field in ("restraints", "loads", "groups"):
        assert current[field] == saved.study[field]
    for section, field, index, value in (("restraints", "vector_mm", 2, .125),
                                         ("loads", "vector_MPa", 0, "x * nx")):
        exact = doc.cases[1]
        exact[section][-1][field][index] = value
        assert doc.commit()
        assert doc.status(exact) == "Out of date"
        assert doc.status(doc.cases[0]) == "Up to date"
        assert doc.mesh_history(uid).definition == recipe.definition
        assert doc.generated_mesh(uid) is mesh
        assert doc.results[exact["id"]] is saved
        assert saved.study[section][-1][field][index] != value
        assert doc.undo() and doc.status(doc.cases[1]) == "Up to date"


def test_resolve_and_recalculate_exact_bc_on_restored_tet10(saved_quarter):
    pytest.importorskip("skfem")
    from watcad.sim.solver import solve_mesh

    doc = saved_quarter
    _, exact = doc.cases
    saved = doc.results[exact["id"]]
    study = doc.study(exact)
    conditions = study.conditions()
    pin, = [item for item in conditions if item["type"] == "vertex_displacement"]
    traction, = [item for item in conditions if item["type"] == "traction"]
    np.testing.assert_allclose(pin["point_mm"], [100., 50., -.5])
    assert pin["vector_mm"] == [None, None, 0.]
    assert pin["vertex"] == saved.study["restraints"][-1]["vertex"]
    assert traction["vector_MPa"] == saved.study["loads"][0]["vector_MPa"]
    loaded_sides = [f.index for f in doc.part.faces if f.normal and max(f.normal[:2]) > .999]
    assert len(loaded_sides) == 2 and sorted(traction["faces"]) == sorted(loaded_sides)

    mesh = doc.generated_mesh(exact["mesh_id"])
    assert mesh is saved.mesh and mesh["quality"]["order"] == 2
    arrays, metrics = solve_mesh(mesh, study.material, conditions)
    assert metrics["vertex_points_mm"] == saved.metrics["vertex_points_mm"]
    np.testing.assert_allclose(metrics["force_N"], [497.475, -1.246875, 0.], atol=1e-8)
    assert metrics["force_error"] < 1e-8 and metrics["moment_error"] < 1e-8
    for field, atol in (("load_N", 1e-9), ("reaction_N", 1e-7),
                        ("displacement_mm", 1e-9), ("stress_MPa", 1e-7)):
        np.testing.assert_allclose(arrays[field], saved.arrays[field], atol=atol, rtol=1e-7)
