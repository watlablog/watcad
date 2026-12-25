"""Exercise the public entry points and the subprocess/NPZ boundary."""
import json
from shutil import copyfile
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from watcad import cli, materials, sim
from watcad.samples import ROOT
from watcad.sim.verify import TIP, _check_beam
from watcad.sim.solver import beam_metrics

BEAM = ROOT / "basics/Cantilever Beam.watPart"


def test_inspect_template_pick_and_cancel(tmp_path, monkeypatch, capsys):
    path = tmp_path / "setup"
    args = ["sim", "inspect", str(BEAM), "--output", str(path)]
    assert cli.main(args) == 0
    assert "SS400" in capsys.readouterr().out
    template = json.loads((path / "study.json").read_text())
    assert template["groups"] == {"FixedEnd": [], "LoadedEnd": []}
    assert len(template["faces"]) == 6
    with pytest.raises(ValueError, match="at least one face"):
        sim.StaticStudy.from_dict(sim.load_part(BEAM), template)
    picker = SimpleNamespace(pick_groups=lambda p: None)
    monkeypatch.setitem(sys.modules, "watcad.sim.viewer", picker)
    assert cli.main(args + ["--pick"]) == 0
    assert len(list(path.iterdir())) == 1
    picker.pick_groups = lambda p: {k: [f.index for f in p.faces if f.center_mm[0] == x]
                                    for k, x in (("FixedEnd", 0), ("LoadedEnd", 200))}
    assert cli.main(args + ["--pick"]) == 0
    study = sim.StaticStudy.load(sim.load_part(BEAM), next(path.glob("*/study.json")))
    assert study.groups["FixedEnd"][0].normal == (-1., 0., 0.)
    assert study.groups["LoadedEnd"][0].normal == (1., 0., 0.)
    assert study.loads[0]["vector_N"] == [0., 0., -100.]


def test_api_rejects_missing_material_and_nonfinite_data():
    part = sim.load_part(ROOT / "basics/Plate.watPart")
    study = sim.StaticStudy(part)
    study.clamp(part.faces[0])
    with pytest.raises(ValueError, match="Apply Material"):
        study.solve()
    for size in (0, float("nan"), -1, False):
        with pytest.raises(ValueError):
            study.set_mesh(size)
    study.force(part.faces[1], [0., float("nan"), 0.])
    with pytest.raises(ValueError, match="finite"):
        study.to_dict()


def test_study_save_preserves_input_part(tmp_path):
    part = tmp_path / "Beam.watPart"
    copyfile(BEAM, part)
    study = _beam(part)
    with pytest.raises(ValueError, match="JSON path"):
        study.save(part)
    assert part.read_bytes() == BEAM.read_bytes()


def _beam(path):
    part = sim.load_part(path)
    study = sim.StaticStudy(part)
    study.set_mesh(size_mm=10)
    study.clamp([face for face in part.faces if face.normal[0] == -1])
    study.force([face for face in part.faces if face.normal[0] == 1], vector_N=[0., 0., -100.])
    return study


def test_solve_saved_view_without_source_and_failed_rerun(tmp_path, monkeypatch):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    part = tmp_path / "梁.watPart"
    copyfile(BEAM, part)
    original = part.read_bytes()
    _beam(part).save(tmp_path / "study.json")
    output = tmp_path / "results"
    args = ["sim", "solve", str(part), "--study", str(tmp_path / "study.json"), "--output", str(output)]
    assert cli.main(args) == 0
    report = (output / "report.html").read_text()
    assert "SS400" in report
    for image in ("mesh", "stress", "displacement"):
        assert (output / "images" / f"{image}.png").stat().st_size > 2000
    assert part.read_bytes() == original
    part.rename(tmp_path / "moved.watPart")
    assert cli.main(args) == 1
    assert list(output.glob("*/solver.log"))
    assert (output / "report.html").read_text() == report
    opened = []
    monkeypatch.setattr(sim.Result, "show", lambda self: opened.append(self))
    assert cli.main(["sim", "view", str(output)]) == 0
    result, = opened
    assert result.metrics["reaction_N"][2] == pytest.approx(100.)
    assert result.metrics["quality"]["volume_error"] < .01
    values = beam_metrics(result.mesh, result.arrays)
    assert values["tip_uz_mm"] == pytest.approx(TIP, rel=.02)
    assert values["top_mpa"] == pytest.approx(30., rel=.05)
    assert values["bottom_mpa"] == pytest.approx(-30., rel=.05)
    result.arrays["tetra10"][0, 4] = len(result.arrays["nodes"])
    np.savez(output / "results.npz", **result.arrays)
    with pytest.raises(ValueError, match="indices"):
        sim.load_result(output)


def test_cancel_worker_and_recover(tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    study = _beam(BEAM)

    def cancel(message):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        study.solve(progress=cancel)
    assert study.solve(progress=None).max_displacement_mm > 0.


def test_study_override_scales_deflection_without_changing_part(tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    path = tmp_path / "Beam.watPart"
    copyfile(BEAM, path)
    study = _beam(path)
    ss400 = study.solve(progress=None)
    assert ss400.metrics["warnings"] == []
    study.material = materials.Material("Half E", 7850., 102.5, .3, "SS400")
    adjusted = study.solve(progress=None)
    assert adjusted.max_displacement_mm == pytest.approx(2 * ss400.max_displacement_mm)
    assert adjusted.metrics["material"]["name"] == "Half E"
    assert adjusted.metrics["reaction_N"][2] == pytest.approx(100.)
    assert sim.load_part(path).material == materials.preset("SS400")


def test_diagnostic_for_unrestrained_translation(capsys, tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    study = _beam(BEAM)
    study.restraints.clear()
    study.displacement(study.part.faces[1], vector_mm=(0, 0, None))
    study.save(tmp_path / "partial.json")
    output = tmp_path / "failed"
    assert cli.main(["sim", "solve", str(BEAM), "--study", str(tmp_path / "partial.json"),
                     "--output", str(output)]) == 1
    assert "Tz" in capsys.readouterr().err
    assert "under-constrained" in (output / "solver.log").read_text()
    assert not (output / "results.npz").exists()


def test_verification_rejects_stress_sign_and_nonconverged_values():
    row = dict(tip_uz_mm=TIP, top_mpa=30., bottom_mpa=-30., reaction_N=[0, 0, 100.],
               fixed_moment_Nmm=[0, -20000., 0], force_error=0., moment_error=0.)
    assert all(test["passed"] for test in _check_beam([row] * 3))
    checks = _check_beam([row, dict(row, tip_uz_mm=1.04 * TIP), dict(row, top_mpa=-30.)])
    assert len([test for test in checks if not test["passed"]]) == 2


def test_verify_preserves_previous_results_and_reports_worker_failure(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise RuntimeError("Meshing failed")

    monkeypatch.setattr(sim.StaticStudy, "solve", fail)
    old = tmp_path / "report.html"
    old.write_text("Previous run")
    assert cli.main(["sim", "verify", "--output", str(tmp_path)]) == 1
    assert old.read_text() == "Previous run"
    failure, = tmp_path.glob("*/verification.json")
    assert json.loads(failure.read_text())["passed"] is False
    assert "Meshing failed" in (failure.parent / "report.html").read_text()
