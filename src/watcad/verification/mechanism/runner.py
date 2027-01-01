"""Verification of the public Kinematics API without CAD files or a display."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import isclose
from pathlib import Path
from time import perf_counter

import numpy as np

from ...sim.mechanism.diagnostics import MechanismError
from ...sim.result import output_path
from ...sim.study import write_json
from ..api import VerificationReport, environment
from .checks import LIMITS, compare, convergence


@dataclass
class Series:
    time: np.ndarray
    reference: dict
    actual: dict


@dataclass
class Archive:
    histories: dict = field(default_factory=dict)
    diagnostics: dict = field(default_factory=dict)
    inputs: dict = field(default_factory=dict)


def _run(case, study, run, archive, cancelled):
    step, output = run["max_step_s"], run["output_step_s"]
    key = (case.id, run["variant"])
    diagnostics = archive.diagnostics[key] = {}
    inputs = archive.inputs.setdefault(case.id, {})[run["variant"]] = {}

    def solve(end, label):
        study.time(start_s=0., end_s=end, output_step_s=output, max_step_s=step)
        inputs[label] = study.to_spec()
        return study.solve(cancelled=cancelled)

    # Inverse slider drive has no finite velocity at dead centre. Verify a
    # regular prefix independently, then require a diagnostic at the endpoint.
    end = case.duration * (.75 if case.error else 1.)
    result = solve(end, "trajectory")
    run["provenance"] = dict(result.provenance)
    diagnostics["trajectory"] = result.diagnostics
    run.update(convergence(result.diagnostics, end, step))
    times = np.asarray(result.time)
    grid = np.linspace(0., end, round(end / output) + 1)
    if times.shape != grid.shape or not np.allclose(times, grid, atol=1e-12, rtol=0.):
        raise ValueError("The solver missed or shifted an output sample.")
    series = Series(times, case.reference(times), case.actual(result))
    run["samples"] = len(times)
    run["metrics"] = compare(series.reference, series.actual, times)
    archive.histories[key] = series
    if case.error:
        try:
            solve(case.duration, "terminal")
        except MechanismError as exc:
            d = exc.diagnostics
            diagnostics["terminal"] = (*exc.history, d)
            run["terminal"] = dict(status=d.status, time_s=float(d.time), message=d.message)
            if d.status != case.error or not isclose(d.time, case.duration, abs_tol=1e-10, rel_tol=0):
                raise
            # The expected stop is not a substitute for solving the path.
            # Apply the same gates to the accepted steps leading up to it.
            if (not exc.history or not 0 < d.time - exc.history[-1].time <= step + 1e-12
                    or d.rank >= exc.history[-1].rank or d.mechanism_rank != exc.history[-1].mechanism_rank
                    or not 0 <= d.position_residual_m <= LIMITS["position"][1]
                    or not 0 <= d.angle_residual_rad <= LIMITS["angle"][1]):
                raise ValueError("The drive singularity requires a regular prefix and confirmed rank loss.")
            terminal = convergence(exc.history, exc.history[-1].time, step)
            run["terminal"].update(terminal)
            run["converged"] &= terminal["converged"]
        else:
            raise ValueError(f"Expected {case.error} at {case.duration:g} s.")
    return series


def _experiment(case, full, cancelled, archive):
    row = dict(id=case.id, name=case.name, conditions=case.conditions, formula=case.formula,
               duration_s=case.duration, expected_diagnostic=case.error, runs=[])
    # Halve just one interval at a time. Always compare at common output samples.
    designs = [("base", 32, 32), ("internal", 64, 32), ("output", 64, 64)] if full else [("quick", 8, 8)]
    previous = study = None
    for name, internal, output in designs:
        if cancelled():
            break
        start = perf_counter()
        run = dict(variant=name, max_step_s=case.duration / internal, output_step_s=case.duration / output)
        row["runs"].append(run)
        try:
            # Reuse the very same joint IDs, initial state and spanning tree.
            # Only the prescribed time settings vary between runs.
            if study is None:
                study = case.build()
            series = _run(case, study, run, archive, cancelled)
            if previous is not None:
                stride = 2 if name == "output" else 1
                refined = {k: v[::stride] for k, v in series.actual.items()}
                run["change"] = compare(previous.actual, refined, previous.time, theory=previous.reference)
            checks = [*run["metrics"].values(), *run.get("change", {}).values()]
            run["status"] = "PASS" if run["converged"] and all(m["passed"] for m in checks) else "FAIL"
            previous = series
        except InterruptedError:
            run.update(status="CANCELLED")
            break
        except (ValueError, ArithmeticError, RuntimeError, KeyError, IndexError, np.linalg.LinAlgError) as exc:
            traces = archive.diagnostics.setdefault((case.id, name), {})
            if isinstance(exc, MechanismError) and "terminal" not in traces:
                traces["trajectory"] = (*exc.history, exc.diagnostics)
            run.update(status="ERROR", reason=f"{type(exc).__name__}: {exc}")
            previous = None
        finally:
            run["wall_s"] = perf_counter() - start
    statuses = {r["status"] for r in row["runs"]}
    if "CANCELLED" in statuses or len(row["runs"]) != len(designs):
        row["status"] = "CANCELLED"
    elif "ERROR" in statuses:
        row["status"] = "ERROR"
    else:
        row["status"] = "PASS" if statuses == {"PASS"} else "FAIL"
    return row


def verify(output=None, *, full=False, progress=print, cancelled=lambda: False):
    """Run KIN-001 through KIN-016 serially. Only Full can yield formal acceptance."""
    from .models import CASES
    from .report import publish

    if [case.id for case in CASES] != [f"KIN-{i:03d}" for i in range(1, 17)]:
        raise ValueError("Incomplete or duplicate kinematics verification models.")
    folder = output_path(output or Path(".local/verification/kinematics") /
                         datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir(parents=True, exist_ok=True)
    summary = dict(environment=environment(), benchmark="kinematics", mode="Full" if full else "Quick",
                   limits={k: dict(unit=u, absolute=a, relative=r) for k, (u, a, r) in LIMITS.items()}, cases=[])
    archive = Archive()
    stopped = False
    for case in CASES:
        if stopped or cancelled():
            stopped = True
            row = dict(id=case.id, name=case.name, status="NOT RUN", runs=[])
        else:
            row = _experiment(case, full, cancelled, archive)
            stopped = row["status"] == "CANCELLED"
        summary["cases"].append(row)
        if progress:
            progress(f"{case.id} · {row['status']} · {case.name}")
            for run in row["runs"]:
                if "reason" in run:
                    progress(f"  {run['variant']} · {run['reason']}")
    summary["counts"] = {k: sum(row["status"] == k for row in summary["cases"])
                         for k in ("PASS", "FAIL", "ERROR", "CANCELLED", "NOT RUN")}
    ok = summary["counts"]["PASS"] == len(CASES)
    summary["status"] = "PASS" if full else "QUICK OK"
    if not ok:
        summary["status"] = "CANCELLED" if stopped else "FAIL"
    summary["acceptance"] = summary["status"] if full and not stopped else "NOT RUN"
    summary["wall_s"] = sum(run["wall_s"] for row in summary["cases"] for run in row["runs"])
    write_json(folder / "inputs.json", archive.inputs)
    write_json(folder / "summary.json", summary)
    publish(folder, summary, archive.histories, archive.diagnostics, {c.id: c.diagram for c in CASES})
    if progress:
        progress(f"Status {summary['status']} · Acceptance {summary['acceptance']} · {summary['wall_s']:.3f} s")
        progress(f"Report: {folder / 'report.html'}")
    return VerificationReport(folder, summary)
