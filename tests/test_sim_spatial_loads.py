"""General vertex supports, spatial loads and persistence, independent of the benchmark formulas."""

from copy import deepcopy
from uuid import uuid4

import numpy as np
import pytest

pytest.importorskip("skfem")
from test_sim_solver import _block, STEEL, CLAMP
from watcad.samples import ROOT
from watcad.sim import load_part, StaticStudy, SimulationDocument, storage
from watcad.sim.solver import solve_mesh
from watcad.sim.traction import traction_values, validate


def _pin(point, xyz):
    return dict(type="vertex_displacement", point_mm=point, vector_mm=xyz)


@pytest.mark.parametrize("order", [1, 2])
def test_exact_uniaxial_patch_and_energy_with_minimal_supports(order):
    mesh = _block()
    mesh["quality"] = {"order": order}
    conditions = [_pin([0, 0, 0], [0., 0., 0.]), _pin([20, 0, 0], [None, 0., 0.]),
                  _pin([0, 10, 0], [None, None, 0.]),
                  dict(type="traction", faces=[0, 1], vector_MPa=["10*nx", 0, 0])]
    arrays, m = solve_mesh(mesh, STEEL, conditions)
    np.testing.assert_allclose(arrays["stress_MPa"][:, 0], 10., atol=1e-9)
    np.testing.assert_allclose(arrays["stress_MPa"][:, 1:], 0., atol=1e-9)
    np.testing.assert_allclose(arrays["reaction_N"], 0., atol=1e-8)
    assert m["strain_energy_Nmm"] == pytest.approx(.5 * 100. * 20 * 10 * 5 / 205000)
    assert m["force_error"] < 1e-9 and m["moment_error"] < 1e-9


@pytest.mark.parametrize("order", [1, 2])
def test_linear_traction_resultant_and_moment(order):
    mesh = _block()
    mesh["quality"] = {"order": order}
    _, m = solve_mesh(mesh, STEEL, [CLAMP, dict(
        type="traction", faces=[1], vector_MPa=["nx * y", "z + sin(pi * nz)", "0"])])
    # yz rectangle with x=20, y=0..10, z=0..5. T=(y,z,0) MPa.
    np.testing.assert_allclose(m["force_N"], [250, 125, 0], atol=1.e-8)
    np.testing.assert_allclose(m["force_moment_Nmm"], [-1250/3, 625, 2500-5000/3], atol=1.e-8)
    assert m["traction_resultants"][0]["force_N"] == m["force_N"]
    assert m["force_error"] < 1e-9 and m["moment_error"] < 1e-9


def test_vertex_fails_closed_on_missing_ambiguous_or_conflicting_constraint():
    with pytest.raises(ValueError, match="one matching mesh vertex"):
        solve_mesh(_block(), STEEL, [_pin([.01, 0, 0], [1., 2., 3.])])
    with pytest.raises(ValueError, match="Conflicting displacements"):
        solve_mesh(_block(), STEEL, [CLAMP, _pin([0, 0, 0], [1., None, None])])
    with pytest.raises(ValueError, match="Undefined traction"):
        solve_mesh(_block(), STEEL, [CLAMP, dict(type="traction", faces=[1], vector_MPa=["1/ny", 0., 0.])])


@pytest.mark.parametrize("text", ["open('example')", "1e400", "(1).__class__", "lambda: 12", "cos(x,y)",
                                  "sum([1,2])", "1; print(3)", "np.sin(x)", "x" * 4097, "x+" * 80 + "0"])
def test_traction_rejects_invalid_input_before_solving(text):
    with pytest.raises(ValueError):
        validate([text, 0, 0])


def test_evaluate_spatial_traction():
    field = ["sqrt(x**2+y**2)*nz", "atan2(y,x)*180/pi", "abs(z)-cos(0)"]
    np.testing.assert_allclose(traction_values(field, [3., 3., -1.], [0., 0., 1.]), [np.sqrt(18.), 45., 0.])


def test_save_load_worker_and_invalid_retarget(tmp_path):
    pytest.importorskip("gmsh")
    p = load_part(ROOT / "basics/Cantilever Beam.watPart")
    s = StaticStudy(p)
    s.set_mesh(10.)
    for point, fix in [((0, 0, 0), [0., 0., 0.]), ((200, 0, 0), [None, 0., 0.]), ((0, 20, 0), [None, None, 0.])]:
        s.vertex_displacement(point, fix)
    with pytest.raises(ValueError, match="unique PartBody vertex"):
        s.vertex_displacement((200, 10, 10), [0., 0., 0.])
    s.traction([f for f in p.faces if f.center_mm[0] in (0., 200.)], ["10*nx", 0, 0])
    s.save(tmp_path/"case.json")
    saved = StaticStudy.load(p, tmp_path/"case.json").to_dict()
    assert saved["version"] == 3 and saved == s.to_dict()
    doc = SimulationDocument(p.history)
    case = doc.import_study(saved)
    result = doc.study(case).solve()
    result.metrics.update(mesh_key=doc.mesh_key(case), result_key=doc.result_key(case))
    doc.results[case["id"]] = result
    path = tmp_path/"case.watSim"
    storage.write_sim(path, doc, p.path, doc.source, str(uuid4()))
    doc, _ = storage.read_sim(path)
    doc.bind(p.history)
    assert doc.to_dict()["version"] == 3
    assert doc.status(doc.active) == "Up to date"
    np.testing.assert_allclose(doc.results[doc.active_id].arrays["stress_MPa"][:, 0], 10., atol=1.e-7)
    doc.active["loads"][0]["vector_MPa"][0] = "20*nx"
    doc.commit()
    assert doc.status(doc.active) == "Out of date"
    assert doc.undo() and doc.status(doc.active) == "Up to date"
    broken = deepcopy(doc.active["restraints"][0]["vertex"])
    broken["key"][3][0][0] += 100
    doc.active["restraints"][0]["vertex"] = broken
    doc.commit()
    assert doc.status(doc.active) == "Needs selection"
    assert doc.undo() and doc.status(doc.active) == "Up to date"
