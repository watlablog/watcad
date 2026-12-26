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


def test_sweep_solves_both_orders_with_custom_probe_and_preserves_source():
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    study = StaticStudy(load_part(ROOT / "basics/Cantilever Beam.watPart"))
    study.set_mesh(10., 2)
    study.clamp(next(f for f in study.part.faces if f.center_mm[0] == 0.))
    study.force(next(f for f in study.part.faces if f.center_mm[0] == 200.), [0., 0., -100.])
    initial = study.to_dict()
    previous = study.mesh.generate(progress=None)

    def evaluate(result):
        return {"tip": result.probe((200., 10., 5.))["displacement_z"],
                "support": result.metrics["reaction_N"]}

    report = study.sweep("element_order", [1, 2], evaluate=evaluate,
                         tolerance={"tip": .01, "support": .001}, progress=None)
    assert study.to_dict() == initial and study.mesh.cached() is previous
    assert [row["status"] for row in report.rows] == ["solved", "solved"]
    assert [row["mesh"]["geometry"] for row in report.rows] == ["straight", "curved"]
    p1, p2 = report.rows
    assert p1["dofs"] < p2["dofs"]
    assert p2["values"]["tip"] == pytest.approx(-.7804878, rel=.02)
    assert p2["values"]["support"] == pytest.approx([0., 0., 100.], abs=1.e-6)
    assert p2["relative_changes"]["support"] < .001
    assert not report.summary()["converged"]
    json.dumps(report.summary(), allow_nan=False)


@pytest.mark.parametrize("parameter,levels,rule,key", [
    ("global_size", [7., 6., 5.], None, "size_mm"),
    ("absolute_sag", [.2, .1, .05], None, "sag_mm"),
    ("growth_rate", [1.6, 1.5, 1.3], None, "growth"),
    ("edge_distribution", [16, 32, 48], "Edge Distribution.1", "divisions"),
    ("hole_distribution", [16, 32, 48], "Hole Distribution.1", "divisions"),
    ("local_size", [4., 3., 2.], "Local Size.1", "size_mm"),
    ("local_sag", [.15, .1, .05], "Local Sag.1", "sag_mm"),
])
def test_sweep_parameters_require_two_consecutive_refinements(plate, monkeypatch, parameter, levels, rule, key):
    plate.mesh.edge_distribution("E1", 5)
    plate.mesh.local_size(faces="LoadedHoles", size_mm=5.)
    plate.mesh.local_sag(faces="LoadedHoles", sag_mm=.2)
    initial = plate.to_dict()
    requests = []

    def generate(mesh, *, progress):
        item = (next(r for r in mesh.settings["local"] if r["name"] == rule) if rule else mesh.settings)
        requests.append(item[key])
        n = 10*len(requests)
        counts = [item[key]] * (4 if parameter == "hole_distribution" else 1)
        return dict(quality=dict(nodes=n, dofs=3*n, elements=2*n, distributions=[dict(name=rule, counts=counts)]))

    def solve(study, *, progress):
        return SimpleNamespace(metrics={}, max_displacement_mm=1., max_von_mises_mpa=100. + len(requests))

    monkeypatch.setattr(MeshSpecification, "generate", generate)
    monkeypatch.setattr(StaticStudy, "solve", solve)
    report = plate.sweep(parameter, levels, specification=rule, progress=None)
    assert requests == levels
    assert plate.to_dict() == initial
    assert [row["converged"] for row in report.rows] == [None, False, True]
    assert report.tolerance == {"displacement": .01, "von_mises": .02}
    assert report.summary()["parameter"] == parameter
    assert report.rows[-1]["successive_refinements"] == 2


def test_sweep_failure_or_skip_invalidates_streak(plate, monkeypatch):
    def generate(mesh, *, progress):
        h = mesh.settings["size_mm"]
        if h == 7:
            raise RuntimeError("Bad mesh")
        n = 11 - h if h != 4 else 99_000
        return dict(quality=dict(nodes=n, dofs=3*n, elements=n*3))

    monkeypatch.setattr(MeshSpecification, "generate", generate)
    monkeypatch.setattr(StaticStudy, "solve", lambda self, progress: SimpleNamespace(metrics={}))
    report = plate.sweep("global_size", [10, 9, 9, 8, 7, 6, 5, 4, 3, 2, 1], progress=None,
                         max_dofs=999_999, tolerance=.1, evaluate=lambda r: 12.)
    assert report.max_dofs == 180_000
    assert [r["status"] for r in report.rows] == [
        "solved", "solved", "skipped", "solved", "error", "solved", "solved", "skipped",
        "solved", "solved", "solved",
    ]
    assert [r["successive_refinements"] for r in report.rows] == [0, 1, 0, 0, 0, 0, 1, 0, 0, 1, 2]
    assert report.summary()["converged"]
    for p in ("unknown", "local_size", "element_order", "absolute_sag"):
        with pytest.raises(ValueError):
            plate.sweep(p, [1, -1], progress=None)
