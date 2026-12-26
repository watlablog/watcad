"""GUI-independent entry point and audit trail for reproducible experiments."""
from dataclasses import asdict, dataclass
from datetime import datetime
from importlib import metadata
import json
from pathlib import Path
import platform
import subprocess
from zoneinfo import ZoneInfo

from ..sim.result import output_path, load_result
from ..sim.solver import MAX_DOFS
from ..sim.study import write_json
from .benchmark import Benchmark, ORDERS
from .comparison import ConvergenceStudy, evaluate
from .runner import execute


def environment():
    root = Path(__file__).resolve().parents[3]
    commit = None
    if (root / ".git").exists():
        try:
            commit = subprocess.check_output(["git", "describe", "--always", "--dirty", "--abbrev=40"],
                                             cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    versions = {}
    for name in ("watcad", "numpy", "scipy", "matplotlib", "gmsh", "scikit-fem"):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "unavailable"
    return dict(created=datetime.now(ZoneInfo("Asia/Tokyo")).isoformat(), commit=commit, packages=versions,
                python=platform.python_version(), os=platform.platform(),
                cpu=platform.processor() or platform.machine(), architecture=platform.machine())


@dataclass
class VerificationReport:
    folder: Path
    summary: dict

    @property
    def rows(self):
        return self.summary["cases"]

    @property
    def passed(self):
        return self.summary["status"] == "PASS"

    def export_html(self, path):
        """Export a standalone HTML copy with embedded graphics."""
        from .report import standalone
        return standalone(self.folder, Path(path))


def _status(design, rows, cancelled):
    if cancelled:
        return "CANCELLED", "NOT RUN"
    if not design.full:
        # Quick is a calculation and equilibrium smoke test, never formal acceptance.
        ok = all(r["status"] in ("PASS","FAIL") and all(r["checks"][k] for k in
                 ("quality","equilibrium","moment")) for r in rows)
        return ("QUICK OK" if ok else "INCOMPLETE"), "NOT RUN"
    needed = {"beam", "exact", "quarter", "full"}
    if design.name != "all":
        needed = {"beam"} if design.name=="cantilever" else needed-{"beam"}
    required = [r for r in rows if r["required"]]
    if {r["model"] for r in required} != needed or any(r["status"] not in ("PASS","FAIL") for r in required):
        return "INCOMPLETE", "NOT RUN"
    status = "PASS" if all(r["status"] == "PASS" for r in required) else "FAIL"
    return status, status


def _read(case, directory, meta):
    row = dict(**asdict(case), benchmark=case.benchmark, id=case.key, required=case.required, **meta)
    if meta.get("code"):
        row.update(status="ERROR")
        if (directory/"rejected.json").exists():
            row["quality"] = json.loads((directory/"rejected.json").read_text(encoding="utf-8"))
            row["checks"] = {"quality": False}
            row["elements"] = row["quality"].get("elements")
    elif (directory / "skipped.json").is_file():
        info = json.loads((directory / "skipped.json").read_text(encoding="utf-8"))
        row.update(status="SKIPPED", dofs=info["quality"]["dofs"], **info)
    else:
        try:
            return evaluate(case, load_result(directory), row)
        except (ValueError, ArithmeticError, RuntimeError, OSError, KeyError, IndexError) as exc:
            row.update(status="ERROR", reason=f"Evaluation: {exc}")
    if (directory/"study.json").is_file():
        setup = json.loads((directory/"study.json").read_text(encoding="utf-8"))
        row.update(mesh=setup["mesh"], loads=setup["loads"], restraints=setup["restraints"])
    from .comparison import VerificationResult
    return VerificationResult(row, {})


def _run(design, folder, max_dofs, convergence, progress, cancelled, run_case=execute):
    from .report import publish
    cases = list(design.cases())
    summary = dict(environment=environment(), design=asdict(design), max_dofs=max_dofs,
                   tolerances=convergence.limits, cases=[])
    records = []
    stopped = False
    for i, case in enumerate(cases, 1):
        directory = folder / "raw" / case.key
        if progress and not stopped:
            desc = f"{case.model} {case.series} · TET{4 if case.order==1 else 10} · h={case.size_mm:g} mm"
            progress(f"Case {i}/{len(cases)} · {desc}" + (f" · N={case.divisions}" if case.divisions else "")
                     + (f" · {case.variant}" if case.variant else ""))
        try:
            meta = None if stopped or cancelled() else run_case(case, directory, max_dofs, cancelled)
        except KeyboardInterrupt:
            meta = None
        if meta is None:
            stopped = True
            row = dict(**asdict(case), id=case.key, benchmark=case.benchmark, required=case.required,
                       status="NOT RUN", reason="Cancelled")
        else:
            item = _read(case, directory, meta)
            row = item.row
            if item.paths:
                records.append(item)
            if progress:
                progress(f"{row['status']} · {case.key} " + row.get("reason", ""))
        row["reference_parameters"] = asdict(case.reference)
        row["required"] = design.full and row["required"]
        convergence.append(row)
        summary["cases"].append(row)
    summary["status"], summary["acceptance"] = _status(design, summary["cases"], stopped or cancelled())
    summary["counts"] = {k:sum(r["status"] == k for r in summary["cases"])
                         for k in ("PASS", "FAIL", "ERROR", "SKIPPED", "NOT RUN")}
    summary["max_measured_dofs"] = max((r.get("dofs",0) for r in summary["cases"]), default=0)
    summary["worker_wall_s"] = sum(r.get("wall_s",0.) for r in summary["cases"])
    write_json(folder/"summary.json", summary)
    report = VerificationReport(folder, summary)
    publish(report, records)
    if progress:
        counts = ", ".join(f"{value} {key}" for key, value in summary["counts"].items())
        progress(f"Status {summary['status']} · Acceptance {summary['acceptance']} · {counts}")
        progress(f"Report: {folder/'report.html'}")
    return report


def verify(name, *, orders=ORDERS, levels=None, divisions=None, full=False, output=None,
           max_dofs=MAX_DOFS, displacement_tolerance=.01, stress_tolerance=.02,
           progress=print, cancelled=lambda: False):
    """Run standard benchmarks. Only full=True enables formal acceptance."""
    design = Benchmark.create(name, orders=orders, levels=levels, divisions=divisions, full=full)
    if type(max_dofs) is not int or max_dofs < 1:
        raise ValueError("Set a positive DOF limit.")
    convergence = ConvergenceStudy(displacement_tolerance, stress_tolerance)
    folder = output_path(output or Path(".local/verification") / datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir(parents=True, exist_ok=True)
    return _run(design, folder, min(max_dofs, MAX_DOFS), convergence, progress, cancelled)
