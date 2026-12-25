"""Portable, self-contained numerical result. No CAD rebuild or GUI needed to read it."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

import numpy as np

from .study import write_json


def output_path(path):
    path = Path(path).resolve()
    if path.exists():
        if not path.is_dir():
            raise ValueError(f"Expected an output directory: {path}")
        if any(path.iterdir()):
            path /= datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class Result:
    study: dict
    metrics: dict
    mesh: dict
    arrays: dict
    log: str = ""

    @property
    def max_displacement_mm(self):
        return self.metrics["max_displacement_mm"]

    @property
    def max_von_mises_mpa(self):
        return self.metrics["max_von_mises_mpa"]

    def _write(self, folder):
        write_json(folder / "summary.json", self.metrics)
        write_json(folder / "study.json", self.study)
        (folder / "solver.log").write_text(self.log, encoding="utf-8")
        np.savez_compressed(folder / "mesh.npz", **{k: v for k, v in self.mesh.items() if k != "quality"})
        np.savez_compressed(folder / "results.npz", **self.arrays)

    def save(self, path):
        from .report import write_report
        target = output_path(path)
        with TemporaryDirectory(dir=target.parent, prefix=".watcad-sim-") as tmp:
            stage = Path(tmp)
            self._write(stage)
            write_report(self, stage)
            stage.rename(target)
        return target

    def show(self):
        from .viewer import show_result
        return show_result(self)


def _validate(mesh, data):
    """Check the shape and connectivity before handing data to VTK."""
    def check(container, name, shape, limit=None):
        a = container[name]
        if a.shape != shape or not a.size or a.dtype.kind not in "iuf" or not np.isfinite(a).all():
            raise ValueError(f"Invalid result array: {name}.")
        if limit is not None and (a.dtype.kind not in "iu" or a.min() < 0 or a.max() >= limit):
            raise ValueError(f"Invalid indices in {name}.")

    n, m, b = (len(mesh[k]) for k in ("points", "tets", "triangles"))
    p = len(data["nodes"])
    check(mesh, "points", (n, 3))
    check(mesh, "tets", (m, 4), n)
    check(mesh, "triangles", (b, 3), n)
    check(mesh, "face_ids", (b,))
    check(mesh, "regions", (m,))
    for key in ("nodes", "displacement_mm", "reaction_N", "load_N"):
        check(data, key, (p, 3))
    check(data, "tetra10", (m, 10), p)
    check(data, "stress_MPa", (m, 6))
    check(data, "stress_xx_corners_MPa", (m, 4))
    check(data, "von_mises_MPa", (m,))
    if not np.array_equal(data["tetra10"][:, :4], mesh["tets"]) or not np.allclose(
            data["nodes"][:n], mesh["points"], rtol=1e-10, atol=1e-10):
        raise ValueError("The result and mesh do not match.")


def load_result(path):
    folder = Path(path)
    def archive(name):
        with np.load(folder / name, allow_pickle=False) as saved:
            return dict(saved)

    try:
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        if summary["format"] != 1:
            raise ValueError("Unsupported result version.")
        study = json.loads((folder / "study.json").read_text(encoding="utf-8"))
        mesh = archive("mesh.npz")
        mesh["quality"] = summary["quality"]
        arrays = archive("results.npz")
        _validate(mesh, arrays)
        return Result(study, summary, mesh, arrays, (folder / "solver.log").read_text(encoding="utf-8"))
    except (KeyError, TypeError, BadZipFile, EOFError, OSError, ValueError) as exc:
        raise ValueError(f"Cannot open simulation result in {folder}: {exc}") from exc
