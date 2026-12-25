"""Solver, CAD mapping, quality and storage for the three tetrahedron variants."""
from uuid import uuid4

import numpy as np
import pytest

from watcad import sim
from watcad.materials import preset
from watcad.samples import ROOT
from watcad.sim import storage
from watcad.sim.elements import _quality
from watcad.sim.facets import Facets
from watcad.sim.solver import beam_metrics
from watcad.sim.verify import TIP

pytest.importorskip("gmsh")
pytest.importorskip("skfem")


def test_linear_beam_refinement_converges_toward_theory():
    part = sim.load_part(ROOT / "basics/Cantilever Beam.watPart")
    study = sim.StaticStudy(part)
    study.clamp([f for f in part.faces if f.center_mm[0] == 0])
    study.force([f for f in part.faces if f.center_mm[0] == 200], (0, 0, -100))
    error = []
    for size in (10., 5., 2.5):
        study.mesh.set_global(size_mm=size, order=1)
        solution = study.solve(progress=None)
        tip = beam_metrics(solution.mesh, solution.arrays)["tip_uz_mm"]
        error.append(abs(tip / TIP - 1))
        assert solution.metrics["reaction_N"][2] == pytest.approx(100.)
        assert study.mesh.quality().summary()["dofs"] == solution.metrics["dofs"]
    assert error[2] < error[1] < error[0] < 1


@pytest.mark.parametrize("order,geometry", [(1, "straight"), (2, "straight"), (2, "curved")])
def test_four_hole_plate_supports_projection_and_roundtrip(tmp_path, order, geometry):
    part = sim.load_part(ROOT / "basics/Plate.watPart")
    holes = [f for f in part.faces if f.kind == "cylinder"]
    study = sim.StaticStudy(part, material=preset("SS400"))
    study.clamp([f for f in holes if f.center_mm[0] < 50])
    study.force([f for f in holes if f.center_mm[0] > 50], (0, 0, -100))
    study.mesh.set_global(size_mm=5., order=order, geometry=geometry)
    study.mesh.hole_distribution(holes, 16)
    mesh = study.mesh.generate(progress=None)
    quality = study.mesh.quality().summary()
    lowest = quality["lowest_scaled_jacobians"]
    assert len(lowest) == 5 and lowest[0]["value"] == quality["min_scaled_jacobian"]
    assert [item["counts"] for item in quality["distributions"]] == [[16, 16]] * 4
    assert quality["negative_jacobians"] == 0 < quality["min_scaled_jacobian"]
    if geometry == "curved":
        assert quality["max_deviation_mm"] < .0002
        assert quality["max_face_area_error"] < .0001
    else:
        assert .05 < quality["max_deviation_mm"] < .06
    result = study.solve(progress=None)
    assert result.metrics["mesh_reused"]
    assert result.metrics["dofs"] == quality["dofs"]
    assert result.metrics["force_N"] == pytest.approx([0., 0., -100.])
    assert result.metrics["reaction_N"] == pytest.approx([0., 0., 100.], abs=1e-5)
    assert result.metrics["moment_error"] < 1.e-6
    for face in holes:
        tri = mesh["triangles"][mesh["face_ids"] == face.index]
        if order == 2:
            tri = Facets(mesh["tetra10"], len(mesh["points"])).six(tri)
        ids = np.unique(tri)
        if face.center_mm[0] < 50:
            assert np.all(result.arrays["displacement_mm"][ids] == 0)
        if geometry == "curved":
            radial = np.linalg.norm(mesh["nodes"][ids, :2] - face.center_mm[:2], axis=1)
            np.testing.assert_allclose(radial, 3., atol=1.e-7)
    doc = sim.SimulationDocument(part.history)
    case = doc.import_study(study.to_dict())
    key = doc.mesh_key(case)
    assert key == quality["identity"]
    result.metrics.update(mesh_key=key, result_key=doc.result_key(case))
    doc.meshes[key] = result.mesh
    doc.results[case["id"]] = result
    path = tmp_path / "Plate.watSim"
    storage.write_sim(path, doc, part.path, doc.source, str(uuid4()))
    loaded, _ = storage.read_sim(path)
    loaded.bind(part.history)
    assert loaded.specs == doc.specs
    assert loaded.mesh_status(case["mesh_id"]) == "Up to Date"
    restored = loaded.results[case["id"]]
    np.testing.assert_array_equal(restored.arrays["nodes"], result.arrays["nodes"])
    np.testing.assert_array_equal(restored.mesh["cell_quality"], mesh["cell_quality"])


def test_quadratic_pressure_on_perforated_face_and_cylindrical_wall():
    part = sim.load_part(ROOT / "basics/Plate.watPart")
    holes = [f for f in part.faces if f.kind == "cylinder"]
    top = max((f for f in part.faces if f.kind == "plane"), key=lambda f: f.center_mm[2])
    study = sim.StaticStudy(part, material=preset("SS400"))
    study.clamp([f for f in holes if f.center_mm[0] < 50])
    study.mesh.set_global(size_mm=6.)
    study.mesh.hole_distribution(holes, 16)
    study.pressure([f for f in holes if f.center_mm[0] > 50], 1.)
    study.pressure(top, .1)
    result = study.solve(progress=None)
    applied = result.metrics["force_N"]
    assert applied[:2] == pytest.approx([0., 0.], abs=1.e-5)
    assert applied[2] == pytest.approx(-top.area_mm2 * .1, rel=1.e-5)
    assert result.metrics["force_error"] < 1.e-6


def test_inverted_quadratic_tet_is_blocked():
    corners = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]])
    shift = np.zeros((1, 6, 3))
    shift[0, 0, 0] = -1.
    with pytest.raises(ValueError, match="inverted"):
        _quality(corners, shift)


def test_cached_body_override_serves_multiple_loads():
    part = sim.load_part(ROOT / "basics/Cantilever Beam.watPart")
    study = sim.StaticStudy(part)
    study.mesh.set_global(size_mm=10., order=1)
    study.mesh.local_size(body=True, size_mm=8.)
    mesh = study.mesh.generate(progress=None)
    assert mesh["quality"]["size_mm"] == 8.
    study.clamp([f for f in part.faces if f.center_mm[0] == 0])
    study.force([f for f in part.faces if f.center_mm[0] == 200], (0, 0, -100))
    initial = study.solve(progress=None)
    study.loads[0]["vector_N"][2] /= 2
    second = study.solve(progress=None)
    assert initial.metrics["mesh_reused"] and second.metrics["mesh_reused"]
    assert second.max_displacement_mm == pytest.approx(.5 * initial.max_displacement_mm)
