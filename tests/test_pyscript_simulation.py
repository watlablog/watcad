"""Opt-in solution access without solving a model or starting Qt."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pytest

from watcad import materials, partfile
from watcad.pyscript.simulation import (
    NumericalResult, export_result, selected_results, simulation_records,
)
from watcad.pyscript.snapshot import Snapshot
from watcad.samples import SIMULATIONS
from watcad.sim.storage import read_sim
from test_sim_evaluations import _rows
from test_sim_probe import _tet


@pytest.fixture
def beam():
    doc, path = read_sim(SIMULATIONS[0].path)
    history, _ = partfile.load_history(path)
    doc.bind(history)
    return doc, history


def test_gallery_comparison_matches_solved_beam_without_executing_code(beam):
    doc, history = beam
    script, = [s for s in doc.scripts.items.values() if s.kind == "script"]
    assert script.keep_results and script.name == "Beam Deflection Comparison"
    source = Path(__file__).resolve().parents[1] / "tools/beam_deflection_comparison.py"
    assert script.source == source.read_text(encoding="utf-8")
    assert len(script.result.values) == 6 and len(script.result.plots) == 1
    snapshot = Snapshot.capture(doc, script.references, history=history, numerical=False)
    assert not snapshot.broken and not snapshot.results
    assert snapshot.status(script.source, script.result) in ("Up to date", "Environment Mismatch")
    for i, (case, force) in enumerate(zip(doc.cases, (100, 50), strict=True)):
        result = doc.results[case["id"]]
        assert result.arrays._data is None
        tip = result.probe([200, 10, 5])["displacement_z"]
        theory = -force * 200**3 / (3 * 205000 * (20 * 10**3 / 12))
        expected = [theory, tip, 100 * abs((tip - theory) / theory)]
        values = script.result.values[3*i:3*i+3]
        assert [v[1] for v in values] == pytest.approx(expected)
        assert [v[2] for v in values] == ["mm", "mm", "%"]


def test_metadata_is_a_detached_lazy_snapshot(beam):
    doc, history = beam
    uid = doc.active_id
    records = simulation_records(doc, history)
    json.dumps(records, allow_nan=False)
    assert len(records["sim"]["studies"]) == 2
    study = records[records["sim"]["active_study"]["$ref"]]
    assert study["material"]["young_modulus_mpa"] == 205000
    assert study["material"]["density_kg_m3"] == 7850
    assert records[study["mesh"]["$ref"]]["order"] == 2
    force = records[study["loads"][0]["$ref"]]
    assert force["vector_N"]["$array"] == [0, 0, -100]
    assert records[force["face_group"]["$ref"]]["faces"][0]["center_mm"] == [200, 10, 5]
    assert records[study["restraints"][0]["$ref"]]["type"] == "clamp"
    result = records[study["result"]["$ref"]]
    assert result["$case"] == uid
    assert result["reaction_N"]["$array"][2] == pytest.approx(100.)
    assert result["max_displacement_mm"] == doc.results[uid].max_displacement_mm
    assert result["max_von_mises_mpa"] == doc.results[uid].max_von_mises_mpa
    assert selected_results(doc, [uid]) == {uid: doc.results[uid]}
    assert all(r.arrays._data is None and r.mesh._data is None for r in doc.results.values())
    force["vector_N"]["$array"][2] = -5
    assert doc.active["loads"][0]["vector_N"][2] == -100
    doc.results[uid].metrics["created"] = "new solve"
    assert result["$revision"] != simulation_records(doc)["results:" + uid]["$revision"]


def test_new_material_checks_current_part_without_rebinding_living_sim(beam):
    doc, history = beam
    case, other = doc.cases
    other["material"] = materials.to_record(history.document.material)
    doc.commit()
    original = doc.part
    doc.errors[case["id"]] = "Previous solve failed"
    before = deepcopy(doc.errors)
    materials.set_material(history, materials.preset("A5052"))
    records = simulation_records(doc, history)
    assert records["case:" + case["id"]]["material"]["name"] == "A5052"
    assert "Out of date" in records["case:" + case["id"]]["result"]["$error"]
    assert "Out of date" in records["results:" + case["id"]]["$error"]
    with pytest.raises(ValueError, match="Out of date"):
        selected_results(doc, [case["id"]], history)
    assert list(selected_results(doc, [other["id"]], history)) == [other["id"]]
    assert doc.part is original and doc.errors == before
    assert doc.status(other) == "Up to date"
    assert doc.status(case) == "Error"


def test_absent_or_failed_solution_keeps_definitions(beam):
    doc, _ = beam
    uid = doc.active_id
    doc.errors[uid] = "Failed"
    assert "Error" in simulation_records(doc)["case:" + uid]["result"]["$error"]
    doc.bind(None)
    records = simulation_records(doc)
    assert records["case:" + uid]["loads"]
    assert "Missing Part" in records["results:" + uid]["$error"]
    with pytest.raises(ValueError, match="Relink"):
        selected_results(doc, [uid])
    with pytest.raises(ValueError, match="no longer exists"):
        selected_results(doc, ["missing"])
    assert not selected_results(doc, [])


def test_background_export_and_same_probe_path_as_results(tmp_path, beam):
    doc, _ = beam
    uid = doc.active_id
    doc.active["evaluations"].extend(_rows())
    doc.commit()
    records = simulation_records(doc)
    probe = records[records["case:" + uid]["probes"][0]["$ref"]]
    path = records[records["results:" + uid]["paths"][0]["$ref"]]
    assert probe["$case"] == path["$case"] == uid
    solved = selected_results(doc, [uid])[uid]
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(export_result, solved, tmp_path, lambda: False).result()
    assert solved.mesh._data is None and solved.arrays._data is None
    result = NumericalResult(tmp_path)
    assert set(result.arrays) == set(solved.arrays)
    for key, array in result.arrays.items():
        assert not array.flags.writeable
        np.testing.assert_array_equal(array, solved.arrays[key])
    with pytest.raises(ValueError):
        result.arrays["nodes"][0, 0] = -10.
    with pytest.raises(TypeError):
        result.arrays["nodes"] = np.empty((0, 3))
    end = solved.probe([200, 10, 5])
    assert result.probe([200, 10, 5])["displacement_z"] == pytest.approx(end["displacement_z"])
    assert result.evaluate(probe["$evaluation"])["displacement_z"][0] == pytest.approx(end["displacement_z"])
    line = result.evaluate(path["$evaluation"])
    reference = solved.path.line([0, 10, 10], [200, 10, 10], samples=41).evaluate("stress_xx")
    np.testing.assert_allclose(line["stress_xx"], reference["stress_xx"])
    np.testing.assert_allclose(result.centroids()["von_mises"], solved.centroids()["von_mises"])
    outside = result.probe([201, 10, 5])
    assert not outside["valid"] and np.isnan(outside["displacement_z"])


@pytest.mark.parametrize("order", [1, 2])
def test_export_preserves_linear_and_curved_surface_probes(tmp_path, order):
    solved = _tet(order, lambda xyz: .003 * xyz, lift=-.125 if order == 2 else 0.)
    solved.mesh["quality"] = {"order": order}
    solved.arrays.update(reaction_N=np.zeros_like(solved.arrays["nodes"]),
                         load_N=np.zeros_like(solved.arrays["nodes"]),
                         stress_xx_corners_MPa=np.zeros((1, 4)), von_mises_MPa=np.zeros(1))
    export_result(solved, tmp_path, lambda: False)
    result = NumericalResult(tmp_path)
    arc = dict(center=(.4, .125, .2), radius=.3 if order == 2 else .2, normal=(0, 1, 0),
               x_axis=(0, 0, -1), start_deg=0, end_deg=30, samples=2, surface=True)
    reference = solved.path.arc(**arc).evaluate()
    measured = result.path.arc(**arc).evaluate()
    assert measured["valid"][0]
    np.testing.assert_allclose(measured["xyz_mm"], reference["xyz_mm"])
    np.testing.assert_allclose(measured["displacement_z"], reference["displacement_z"])


def test_stopped_export_does_not_publish_partial_solution(tmp_path, beam):
    doc, _ = beam
    result = doc.results[doc.active_id]
    with pytest.raises(InterruptedError):
        export_result(result, tmp_path, lambda: any(tmp_path.glob("*.npy")))
    assert not (tmp_path / "result.json").exists()
    assert result.arrays._data is None and result.mesh._data is None


def test_share_only_identical_mesh_fields(tmp_path, beam):
    doc, _ = beam
    shared = {}
    first, second = (doc.results[c["id"]] for c in doc.cases)
    a, b, c = [tmp_path / name for name in ("a", "b", "c")]
    for directory in (a, b, c):
        directory.mkdir()
    export_result(first, a, lambda: False, shared=shared)
    export_result(second, b, lambda: False, shared=shared)
    second.metrics["mesh_key"] = "different-mesh"
    export_result(second, c, lambda: False, shared=shared)
    for name in ("nodes.npy", "tetra10.npy", "triangles.npy"):
        assert (a / name).samefile(b / name)
        assert not (a / name).samefile(c / name)
    for name in ("load_N.npy", "stress_MPa.npy", "reaction_N.npy"):
        assert not (a / name).samefile(b / name)
    np.testing.assert_allclose(NumericalResult(a).arrays["load_N"], 2 * NumericalResult(b).arrays["load_N"])
