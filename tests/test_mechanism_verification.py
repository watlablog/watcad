"""Headless gates for the KIN suite. No Qt, display, meshing or CAD documents."""
import csv
from dataclasses import replace
import json
from types import SimpleNamespace

import numpy as np
import pytest

from watcad.cli import main
from watcad.sim.mechanism.diagnostics import Diagnostic, MechanismError
from watcad.verification.mechanism import verify
from watcad.verification.mechanism.checks import compare, convergence
from watcad.verification.mechanism.runner import Archive, _experiment


def test_absolute_and_relative_limits_preserve_direction_and_handle_zero():
    t = np.array([0., 1.])
    expected = {"velocity": np.array([[3., 4., 0.], [0., 0., 0.]]),
                "acceleration": np.zeros((2, 1)), "position": np.zeros((2, 1))}
    actual = {k: v.copy() for k, v in expected.items()}
    actual["velocity"][1] = [0., 0., .00049]
    actual["acceleration"][1] = 1.1e-7
    actual["position"][0] = 1.e-8
    metrics = compare(expected, actual, t)
    assert metrics["velocity"]["passed"] and metrics["velocity"]["error"] == pytest.approx(.00049 / 5)
    assert not metrics["acceleration"]["normalized"] and not metrics["acceleration"]["passed"]
    assert metrics["position"]["passed"]
    actual["velocity"][0] *= -1
    assert compare(expected, actual, t)["velocity"]["error"] == 2.
    # Compare adjacent sweep results using theory, not roundoff, to define zero.
    baseline = {"acceleration": np.full((2, 1), 1e-12)}
    assert compare(baseline, {"acceleration": np.zeros((2, 1))}, t,
                   theory=expected)["acceleration"]["passed"]


def test_invalid_reference_or_result_cannot_pass():
    t = np.array([0., 1.])
    expected = {"angle": t[:, None]}
    for bad in ({}, {"angle": t}, {"angle": np.full((2, 1), np.nan)}, {"position": t[:, None]}):
        with pytest.raises(ValueError):
            compare(expected, bad, t)
    with pytest.raises(ValueError):
        compare({}, {}, t)


def test_every_internal_residual_is_gated():
    start = Diagnostic("Ready", 0.)
    mid = Diagnostic("Ready", .5, step_s=.5)
    end = Diagnostic("Ready", 1., step_s=.5)

    def check(d):
        return convergence([start, d, end], 1., .5)

    assert check(mid)["converged"]
    for delta in ({"angle_residual_rad": 1.1e-6}, {"position_residual_m": 1.1e-8},
                  {"remaining_dof": 1}, {"status": "Convergence Failure"}):
        assert not check(replace(mid, **delta))["converged"]
    for delta in ({"history": (float("nan"),)}, {"time": .6}, {"time": 0.}):
        with pytest.raises(ValueError):
            check(replace(mid, **delta))


def _fake_case(terminal=None):
    class Study:
        def time(self, *, start_s, end_s, output_step_s, max_step_s):
            self.end, self.step = end_s, max_step_s
            self.t = np.linspace(start_s, end_s, round(end_s / output_step_s) + 1)

        def to_spec(self):
            return dict(end_s=self.end, max_step_s=self.step)

        def solve(self, *, cancelled):
            steps = np.linspace(0., self.end, round(self.end / self.step) + 1)
            path = tuple(Diagnostic("Ready", t, rank=1) for t in steps)
            if self.end == 1. and terminal:
                raise MechanismError(terminal, path[:-1])
            return SimpleNamespace(time=self.t, provenance={}, diagnostics=path)

    return SimpleNamespace(id="KIN-016", name="test", conditions="", formula="", duration=1.,
                           error="Drive Singularity", build=Study,
                           reference=lambda t: {"position": t[:, None]},
                           actual=lambda result: {"position": result.time[:, None]})


def test_full_separates_time_step_and_sampling_and_checks_expected_failure():
    archive = Archive()
    rows = _experiment(_fake_case(Diagnostic("Drive Singularity", 1.)), True, lambda: False, archive)
    assert rows["status"] == "PASS"
    base, internal, output = rows["runs"]
    assert base["steps"] * 2 == internal["steps"] == output["steps"]
    assert base["samples"] == internal["samples"] < output["samples"]
    assert output["change"]["position"]["max_abs"] == 0.
    for failure in (None, Diagnostic("Drive Singularity", .25), Diagnostic("Convergence Failure", 1.),
                    Diagnostic("Drive Singularity", 1., rank=1),
                    Diagnostic("Drive Singularity", 1., position_residual_m=2.e-7)):
        row = _experiment(_fake_case(failure), False, lambda: False, Archive())
        assert row["status"] == "ERROR"


def test_verify_quick_all_mechanisms_cli(tmp_path):
    from watcad.sim.mechanism import validate_spec

    assert main(["verify", "kinematics", "--quick", "--output", str(tmp_path)]) == 0
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "QUICK OK" and summary["acceptance"] == "NOT RUN"
    ids = [f"KIN-{i:03d}" for i in range(1, 17)]
    assert [row["id"] for row in summary["cases"]] == ids
    assert summary["counts"]["PASS"] == 16
    assert summary["cases"][-1]["runs"][0]["terminal"]["status"] == "Drive Singularity"
    inputs = json.loads((tmp_path / "inputs.json").read_text(encoding="utf-8"))
    for row in summary["cases"]:
        study = validate_spec(inputs[row["id"]]["quick"]["trajectory"])
        assert study.fingerprint() == row["runs"][0]["provenance"]["input_key"]
    assert study.end_s == .75
    assert validate_spec(inputs["KIN-016"]["quick"]["terminal"]).end_s == 1.
    for name in ("metrics", "history", "convergence"):
        with (tmp_path / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
            assert {r["id"] for r in csv.DictReader(stream)} == set(ids)
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert all(f'id="{key}"' in html for key in ids)
    assert html.count("<svg") >= 32 and "<polyline" in html and "<script" not in html
    assert 'src="http' not in html and 'href="http' not in html


def test_verify_cancelled_never_claims_acceptance_or_overwrites_files(tmp_path):
    old = tmp_path / "summary.json"
    old.write_text("preserve", encoding="utf-8")
    report = verify(tmp_path, full=True, progress=None, cancelled=lambda: True)
    assert report.folder.parent == tmp_path and old.read_text(encoding="utf-8") == "preserve"
    assert report.summary["status"] == "CANCELLED" and report.summary["acceptance"] == "NOT RUN"
    assert report.summary["counts"]["NOT RUN"] == 16 and not report.passed
    assert main(["verify", "kinematics", "--cancel-file", str(old), "--output", str(tmp_path)]) == 130


def test_verify_dispatch_preserves_existing_commands(monkeypatch, tmp_path):
    import watcad.cli
    import watcad.verification
    import watcad.verification.mechanism

    calls = []
    monkeypatch.setattr(watcad.cli, "verify", lambda out: (calls.append(("plate", out)), True))

    def structural(name, **kwargs):
        calls.append((name, kwargs["orders"]))
        return SimpleNamespace(summary={"status": "QUICK OK"})

    def kinematics(**kwargs):
        calls.append(("kinematics", kwargs["full"]))
        return SimpleNamespace(summary={"status": "FAIL"})

    monkeypatch.setattr(watcad.verification, "verify", structural)
    monkeypatch.setattr(watcad.verification.mechanism, "verify", kinematics)
    assert main(["verify", "--output", str(tmp_path)]) == 0
    assert main(["verify", "all", "--orders", "2"]) == 0
    assert main(["verify", "kinematics", "--full"]) == 1
    with pytest.raises(SystemExit) as exc:
        main(["verify", "kinematics", "--levels", "3"])
    assert exc.value.code == 2
    assert calls == [("plate", tmp_path), ("all", [2]), ("kinematics", True)]


def test_cut_preserves_driven_and_coupled_joint_angle_and_assembly_branch():
    from watcad.sim.mechanism.kinematics import solve
    from watcad.verification.mechanism.models import CASES

    case = CASES[3]
    study = case.build().time(end_s=1., output_step_s=1/16, max_step_s=1/32)
    model = study.model
    joints = {j.name: j for j in model.joints.values()}
    shaft = model.add_body("Follower")
    out = model.revolute("Output", model.ground, shaft, origin_m=(.1, 0., 0.))
    model.gear("Reduction", joints["Spin"], out, 20, 40)
    for cut in ("Spin", "Pin C", "Slide"):
        result = solve(study, cut=(joints[cut].id,))
        actual = case.actual(result)
        metrics = compare(case.reference(result.time), actual, result.time)
        assert all(m["passed"] for m in metrics.values())
        np.testing.assert_allclose(result.joint("Spin").angle, 2*np.pi*result.time, atol=1e-6, rtol=0)
        np.testing.assert_allclose(result.joint("Output").angle, -np.pi*result.time, atol=1e-6, rtol=0)


def test_accumulated_rotation_is_independent_of_quaternion_sign():
    from watcad.verification.mechanism.models import CASES

    study = CASES[5].build().time(end_s=12., output_step_s=1/8, max_step_s=1/8)
    result = study.solve()
    np.testing.assert_allclose(result.joint("Input").angle, 4*np.pi*result.time, atol=1e-6, rtol=0)
    np.testing.assert_allclose(result.joint("Output").angle, -2*np.pi*result.time, atol=1e-6, rtol=0)
    q = result.body("Follower").quaternion
    assert np.all(np.sum(q[:-1] * q[1:], axis=1) > 0.)
    np.testing.assert_allclose(np.linalg.norm(q, axis=1), 1., atol=1e-12, rtol=0)


@pytest.mark.parametrize("radius,rotation,translation", [
    (1.e-5, "deg/s", "m/s"), (1.e3, "rpm", "mm/s")])
def test_dimension_and_rate_unit_scaling(radius, rotation, translation):
    from watcad.sim.mechanism import KinematicsStudy, MechanismModel

    model = MechanismModel()
    body = model.add_body("Carrier")
    model.add_marker("Tip", body, position_m=(radius, 0., 0.))
    joint = model.cylindrical("Axle", model.ground, body)
    study = KinematicsStudy(model).time(end_s=.25, output_step_s=.125, max_step_s=.125)
    study.drive(joint, rz=360 if rotation == "deg/s" else 60, rotation_unit=rotation,
                z=2 if translation == "m/s" else 2000, translation_unit=translation)
    tip = study.solve().marker("Tip")
    np.testing.assert_allclose(tip.position[-1], (0., radius, .5), atol=1e-8, rtol=0.)
    np.testing.assert_allclose(tip.velocity[-1], (-2*np.pi*radius, 0., 2.), atol=1e-8, rtol=1e-10)
    np.testing.assert_allclose(tip.acceleration[-1], (0., -4*np.pi**2*radius, 0.), atol=1e-7, rtol=1e-10)
