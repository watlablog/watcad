"""Regional convergence, using the public API and isolated solver fixtures."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from watcad.materials import preset
from watcad.samples import ROOT
from watcad.sim import MeshSpecification, StaticStudy, load_part
from watcad.sim.convergence import _values


@pytest.fixture
def plate():
    part = load_part(ROOT / "basics/Plate.watPart")
    holes = [f for f in part.faces if f.kind == "cylinder"]
    part.define_group("Supports", [f for f in holes if f.center_mm[0] < 50])
    part.define_group("LoadedHoles", [f for f in holes if f.center_mm[0] > 50])
    study = StaticStudy(part, material=preset("SS400"))
    study.clamp("Supports")
    study.force("LoadedHoles", (0, 0, -100))
    study.mesh.set_global(order=1, size_mm=6.)
    study.mesh.hole_distribution("LoadedHoles", 16)
    return study


def test_holes_solve_repeatably_without_altering_study_or_cached_mesh(plate):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    initial = plate.to_dict()
    groups = dict(plate.part.groups)
    cached = plate.mesh.generate(progress=None)
    log = []
    report = plate.convergence("Hole Distribution.1", [16, 32], "LoadedHoles",
                               tolerance=.02, progress=log.append)
    assert plate.to_dict() == initial
    assert plate.mesh.cached() is cached
    assert plate.part.groups == groups
    data = report.summary()
    json.dumps(data, allow_nan=False)
    first, second = data["rows"]
    for row in data["rows"]:
        assert row["status"] == "solved", row
        assert row["counts"] == [row["divisions"]] * 4
        assert row["dofs"] == row["nodes"] * 3 < 180_000
        assert row["quality"]["negative_jacobians"] == 0
        values = row["values"]
        assert 0 < values["mean_von_mises_mpa"] <= values["max_von_mises_mpa"]
        assert values["max_displacement_mm"] > 0
        assert values["reaction_N"] == [0, 0, 0]
        assert values["total_reaction_N"] == pytest.approx([0, 0, 100], abs=1.e-6)
    assert sum("Reusing the volume mesh" in line for line in log) == 2
    assert first["converged"] is None
    delta = abs(second["values"]["max_displacement_mm"] / first["values"]["max_displacement_mm"] - 1)
    assert second["relative_changes"]["displacement"] == pytest.approx(delta)
    assert data["converged"] == (max(second["relative_changes"].values()) <= .02)
    first["values"].clear()
    assert report.rows[0]["values"]


def _result(quadratic):
    # Two disjoint tetrahedra. Faces 8 and 9 have areas 0.5 and 1.0.
    xyz = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    points = np.vstack((xyz, [2., 0., 0.] + xyz * [2., 1., 1.]))
    cells = np.arange(8).reshape(2, 4)
    tri = cells[:, [[0, 1, 2], [0, 3, 2], [0, 1, 3], [1, 2, 3]]].reshape(-1, 3)
    mesh = dict(points=points, tets=cells, triangles=tri[::-1], face_ids=np.array([8, 1, 1, 1, 9, 2, 2, 2])[::-1])
    nodes = points
    if quadratic:
        edges = cells[:, [[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]].reshape(-1, 2)
        nodes = np.vstack((points, points[edges].mean(axis=1)))
        cells = np.column_stack((cells, np.arange(8, 20).reshape(2, 6)))
    displacement = np.zeros_like(nodes)
    displacement[8 if quadratic else 1] = [0, 3., 4.]
    displacement[3] = [0, 0, 90.]  # outside region
    arrays = dict(nodes=nodes, von_mises_MPa=np.array([1., 4.]), displacement_mm=displacement,
                  reaction_N=np.ones_like(nodes))
    arrays["tetra10" if quadratic else "tetra4"] = cells
    return SimpleNamespace(mesh=mesh, arrays=arrays)


@pytest.mark.parametrize("quadratic", [False, True])
def test_region_weights_midpoints_and_shared_nodes(quadratic):
    result = _result(quadratic)
    values = _values(result, [8, 9], ["von_mises", "displacement", "reaction"])
    assert values["max_displacement_mm"] == pytest.approx(5.)
    assert values["max_von_mises_mpa"] == pytest.approx(4.)
    assert values["mean_von_mises_mpa"] == pytest.approx(3.)
    all_faces = _values(result, [8, 1], ["reaction"])
    assert all_faces["reaction_N"] == [10 if quadratic else 4] * 3


def test_skips_budget_and_sag_duplicates_and_recovers_after_failure(plate, monkeypatch):
    name = plate.mesh.edge_distribution("E1", 5)
    solves = []

    def generate(mesh, *, progress):
        n = mesh.settings["local"][-1]["divisions"]
        if n == 7:
            raise RuntimeError("Worker failure")
        count = max(n, 5)
        return dict(quality=dict(nodes=10*n, dofs=30*n, elements=20*n,
                                 distributions=[dict(name=name, counts=[count])]))

    def solve(study, *, progress):
        solves.append(study.mesh.settings["local"][-1]["divisions"])
        result = _result(False)
        result.arrays["reaction_N"] *= len(solves)
        return result

    monkeypatch.setattr(MeshSpecification, "generate", generate)
    monkeypatch.setattr(StaticStudy, "solve", solve)
    report = plate.convergence(name, [4, 5, 7, 8, 10], "F9", ["reaction"], max_dofs=250,
                               tolerance={"reaction": .02}, progress=None)
    assert solves == [4, 8]
    first, same, error, again, big = report.rows
    assert first["actual_divisions"] == 5
    assert same["status"] == "skipped" and "sag" in same["reason"]
    assert error["status"] == "error" and "Worker failure" in error["reason"]
    assert again["compared_to"] == 4
    assert again["relative_changes"] == {"reaction": 1.}
    assert again["converged"] is False
    assert big["status"] == "skipped" and "250" in big["reason"]
    assert report.summary()["converged"] is None


@pytest.mark.parametrize("bad", [
    dict(specification="Unknown"), dict(region="F404"), dict(quantities=["stress"]),
    dict(divisions=[16, 16]), dict(divisions=[0, 16]), dict(max_dofs=0),
    dict(tolerance=float("nan")), dict(tolerance={"reaction": .01}),
])
def test_invalid_comparison_fails_before_meshing(plate, bad):
    params = dict(specification="Hole Distribution.1", divisions=[16, 32], region="LoadedHoles")
    with pytest.raises(ValueError):
        plate.convergence(**{**params, **bad})
