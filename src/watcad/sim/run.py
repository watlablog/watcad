"""Launch a fresh interpreter for each mesher/solver run, including from notebooks."""
from __future__ import annotations

from pathlib import Path
from subprocess import PIPE, STDOUT, Popen
import sys
from tempfile import TemporaryDirectory

from .result import load_result, read_mesh, write_mesh
from .study import write_json


def solve(study, *, progress=print, mesh_only=False):
    if not mesh_only and study.material is None and study.part.material is None:
        raise ValueError("Select Apply Material in Part Design or specify a study material.")
    if not mesh_only and not study.restraints:
        raise ValueError("PartBody is under-constrained. Add restraints before solving.")
    if not mesh_only:
        study.conditions()
    with TemporaryDirectory(prefix="watcad-sim-") as tmp:
        folder = Path(tmp)
        if mesh_only:
            # A mesh has no dependencies on materials, groups or loads.
            from .study import StaticStudy
            request = StaticStudy(study.part).to_dict()
            request.update(mesh=study.mesh.settings, groups={})
        else:
            request = study.to_dict()
        write_json(folder / "study.json", request)
        args = []
        cached = study.mesh.cached()
        if mesh_only:
            args.append("--mesh-only")
        elif cached is not None:
            write_mesh(folder, cached)
            args.append("--reuse")
        lines = []
        with Popen([sys.executable, "-u", "-m", "watcad.sim.worker", str(study.part.path), tmp, *args],
                   stdin=None, stdout=PIPE, stderr=STDOUT, text=True, errors="replace") as process:
            try:
                for line in process.stdout:
                    lines.append(line)
                    if progress:
                        progress(line.rstrip())
                rc = process.wait()
            except BaseException:
                process.kill()
                process.wait()
                raise
        if rc:
            tail = lines[-1].strip() if lines else f"Worker exited with code {rc}."
            if rc < 0:
                tail = f"Solver stopped (signal {-rc}). Try a larger mesh size. {tail}"
            raise RuntimeError(tail)
        if mesh_only:
            return read_mesh(folder)
        result = load_result(folder)
        study.mesh._remember(result.mesh)
        result.metrics["face_changes"] = study.changes
        result.log = "".join(lines)
        return result
