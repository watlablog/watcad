"""Reproducible verification entry point: watcad verify --output DIRECTORY."""

from __future__ import annotations

import argparse
from datetime import datetime
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import sys
from zoneinfo import ZoneInfo


def verify(output_root: Path) -> tuple[Path, bool]:
    import numpy as np

    from .geometry import evaluate_case, native
    from .report import render_case, write_html

    now = datetime.now(ZoneInfo("Asia/Tokyo"))
    output = output_root.resolve() / now.strftime("%Y%m%d-%H%M%S-%f")
    output.mkdir(parents=True, exist_ok=False)
    cache = output_root.resolve() / ".cache"
    cache.mkdir(exist_ok=True)
    os.environ.setdefault("XDG_CACHE_HOME", str(cache))
    os.environ.setdefault("MPLCONFIGDIR", str(cache / "matplotlib"))
    metadata = {"created_at": now.isoformat(), "python": platform.python_version(),
                "platform": platform.platform(), "architecture": platform.machine(),
                "kernel_commit": native.kernel_commit, "units": {"length": "mm", "volume": "mm3"},
                "packages": {name: version(name) for name in ("watcad", "numpy", "matplotlib")},
                "plate_dimensions": [100, 60, 10], "hole_diameter": 6,
                "tessellation": {"chord_height_mm": .01, "curve_angle_degrees": 15, "surface_angle_degrees": 15}}
    results = []
    for holes in (0, 1, 4):
        print(f"Generating and verifying plate with {holes} hole(s)...", flush=True)
        try:
            result = evaluate_case(holes, output / f"plate-{holes}.smb")
            # Invalid native numbers must produce a failed case, not a partial
            # JSON document or non-standard NaN/Infinity values in the report.
            json.dumps(result, allow_nan=False)
            mesh = result["snapshot"]["mesh"]
            edges = [np.asarray(edge) for edge in mesh["edges"]]
            np.savez_compressed(output / f"plate-{holes}-mesh.npz",
                                points=mesh["points"], triangles=mesh["triangles"],
                                triangle_face_ids=mesh["triangle_face_ids"], face_normals=mesh["face_normals"],
                                edge_points=np.concatenate(edges), edge_counts=[len(e) for e in edges])
            result["images"] = [p.name for p in render_case(result["snapshot"], holes, output)]
        except (RuntimeError, ValueError, OSError, KeyError, IndexError) as error:
            result = {"hole_count": holes, "passed": False, "error": f"{type(error).__name__}: {error}"}
        results.append(result)
        print(f"  {'PASS' if result['passed'] else 'FAIL'}", flush=True)
    report = write_html(results, metadata, output)
    (output / "measurements.json").write_text(
        json.dumps({"metadata": metadata, "passed": all(c["passed"] for c in results), "cases": results},
                   indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    passed = all(case["passed"] for case in results)
    print(f"Report: {report}", flush=True)
    return report, passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WATCAD design, simulation and verification")
    commands = parser.add_subparsers(dest="command", required=True)
    verification = commands.add_parser("verify", help="Check CAD geometry or run structural benchmarks")
    verification.add_argument("benchmark", nargs="?", choices=("cantilever", "kirsch", "kirsch_plate", "all"),
                              help="Structural benchmark to solve. Omit to run the three CAD plate checks.")
    verification.add_argument("--output", type=Path)
    modes = verification.add_mutually_exclusive_group()
    modes.add_argument("--quick", action="store_true", help="Small structural smoke test (default)")
    modes.add_argument("--full", action="store_true", help="Full structural convergence suite")
    verification.add_argument("--orders", type=int, nargs="+", choices=(1, 2), default=(1, 2),
                              help="1 = TET4, 2 = TET10. Defaults to both.")
    verification.add_argument("--levels", type=int, help="Number of beam mesh levels")
    verification.add_argument("--divisions", type=int, nargs="+", help="Full rim division counts")
    verification.add_argument("--max-dofs", type=int, default=180000, help="DOF limit per solve (up to 180000)")
    verification.add_argument("--displacement-tolerance", type=float, default=.01,
                              help="Relative change for displacement convergence (default 0.01)")
    verification.add_argument("--stress-tolerance", type=float, default=.02,
                              help="Relative change for stress and Kt convergence (default 0.02)")
    verification.add_argument("--cancel-file", type=Path, help=argparse.SUPPRESS)
    viewer = commands.add_parser("view", help="Open the CAD workbench (requires the gui extra)")
    viewer.add_argument("--holes", type=int, choices=(4,), help="Start with the editable four-hole sample")
    from .sim import cli as simulation
    simulation.add_commands(commands)
    args = parser.parse_args(argv)
    try:
        if args.command == "sim":
            return simulation.main(args)
        if args.command == "view":
            # Keep Qt/VTK entirely optional for verification and --help.
            cache = Path(".local/m3/.cache").resolve()
            cache.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault("XDG_CACHE_HOME", str(cache))
            os.environ.setdefault("MPLCONFIGDIR", str(cache / "matplotlib"))
            from .ui import run

            return run(args.holes)
        if args.benchmark:
            cache = Path(".local/m3/.cache").resolve()
            os.environ.setdefault("XDG_CACHE_HOME", str(cache))
            os.environ.setdefault("MPLCONFIGDIR", str(cache / "matplotlib"))
            from .verification import verify as structural
            report = structural(args.benchmark, output=args.output, orders=args.orders, levels=args.levels,
                                divisions=args.divisions, full=args.full, max_dofs=args.max_dofs,
                                displacement_tolerance=args.displacement_tolerance,
                                stress_tolerance=args.stress_tolerance,
                                cancelled=lambda: args.cancel_file is not None and args.cancel_file.exists())
            if report.summary["status"] == "CANCELLED":
                return 130
            return 0 if report.summary["status"] in ("QUICK OK", "PASS") else 1
        _, passed = verify(args.output or Path(".local/m1"))
        return 0 if passed else 1
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"{args.command} failed: {error}", file=sys.stderr)
        if args.command == "view" and isinstance(error, ImportError):
            print("GUI dependencies: uv sync --locked --extra gui\n"
                  "Launch: uv run --locked --extra gui watcad view", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
