"""Portable, self-contained numerical result. No CAD rebuild or GUI needed to read it."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import cached_property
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

    @cached_property
    def path(self):
        """Construct paths in the reference (undeformed) model in mm."""
        from .probe import Paths
        return Paths(self)

    def probe(self, point, *, element=None, axes=None):
        """Sample a material point, optionally on the side of a zero-based element."""
        return self.path.points([point]).evaluate(element=element, axes=axes).row(0)

    def centroids(self):
        """Solver evaluation locations, stresses, strains and physical volumes."""
        return self.path.centroids()

    def _write(self, folder, *, include_mesh=True):
        write_json(folder / "summary.json", self.metrics)
        write_json(folder / "study.json", self.study)
        (folder / "solver.log").write_text(self.log, encoding="utf-8")
        if include_mesh:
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


def _check(container, name, shape, limit=None):
    a = container[name]
    if a.shape != shape or not a.size or a.dtype.kind not in "iuf" or not np.isfinite(a).all():
        raise ValueError(f"Invalid result array: {name}.")
    if limit is not None and (a.dtype.kind not in "iu" or a.min() < 0 or a.max() >= limit):
        raise ValueError(f"Invalid indices in {name}.")


def validate_mesh(mesh):
    """Check a mesh independently of a solution, including mesh-only previews."""
    n, m, b = (len(mesh[k]) for k in ("points", "tets", "triangles"))
    _check(mesh, "points", (n, 3))
    _check(mesh, "tets", (m, 4), n)
    _check(mesh, "triangles", (b, 3), n)
    _check(mesh, "face_ids", (b,), 2**31)
    _check(mesh, "regions", (m,), m)
    quality = mesh["quality"]
    if "order" in quality:
        _check(mesh, "cell_quality", (m, 3))
        if quality["order"] == 2:
            _check(mesh, "nodes", (quality["nodes"], 3))
            _check(mesh, "tetra10", (m, 10), quality["nodes"])
            if not np.array_equal(mesh["tetra10"][:, :4], mesh["tets"]) or not np.array_equal(
                    mesh["nodes"][:n], mesh["points"]):
                raise ValueError("Quadratic mesh corner indices and nodes do not match.")
        elif quality["order"] != 1 or quality["nodes"] != n:
            raise ValueError("Invalid mesh order or node count.")
    count = quality["solid_count"]
    if (type(count) is not int or not 1 <= count <= m
            or not np.array_equal(np.unique(mesh["regions"]), np.arange(count))):
        raise ValueError("Invalid solid regions in the mesh.")


def write_mesh(folder, mesh):
    """Exchange a checked volume mesh with a private worker, without compression."""
    validate_mesh(mesh)
    np.savez(folder / "mesh.npz", **{k: v for k, v in mesh.items() if k != "quality"})
    write_json(folder / "quality.json", mesh["quality"])


def read_mesh(folder):
    with np.load(folder / "mesh.npz", allow_pickle=False) as saved:
        mesh = dict(saved)
    mesh["quality"] = json.loads((folder / "quality.json").read_text(encoding="utf-8"))
    validate_mesh(mesh)
    return mesh


def _validate(mesh, data):
    """Check the shape and connectivity before handing data to VTK."""
    validate_mesh(mesh)
    n, m = len(mesh["points"]), len(mesh["tets"])
    p = len(data["nodes"])
    for key in ("nodes", "displacement_mm", "reaction_N", "load_N"):
        _check(data, key, (p, 3))
    linear = mesh["quality"].get("order") == 1
    field, width = ("tetra4", 4) if linear else ("tetra10", 10)
    _check(data, field, (m, width), p)
    if linear and p != n:
        raise ValueError("Linear node count does not match the mesh.")
    if "tetra10" in mesh and (not np.array_equal(data[field], mesh[field]) or
                              not np.allclose(data["nodes"], mesh["nodes"], atol=1e-10, rtol=1e-10)):
        raise ValueError("Quadratic solution does not match the mesh.")
    _check(data, "stress_MPa", (m, 6))
    _check(data, "stress_xx_corners_MPa", (m, 4))
    _check(data, "von_mises_MPa", (m,))
    if not np.array_equal(data[field][:, :4], mesh["tets"]) or not np.allclose(
            data["nodes"][:n], mesh["points"], rtol=1e-10, atol=1e-10):
        raise ValueError("The result and mesh do not match.")


def load_result(path, *, mesh=None):
    folder = Path(path)
    def archive(name):
        with np.load(folder / name, allow_pickle=False) as saved:
            return dict(saved)

    try:
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
        if summary["format"] != 1:
            raise ValueError("Unsupported result version.")
        study = json.loads((folder / "study.json").read_text(encoding="utf-8"))
        if mesh is None:
            mesh = archive("mesh.npz")
            mesh["quality"] = summary["quality"]
        elif mesh["quality"] != summary["quality"]:
            raise ValueError("Solution and mesh metadata differ.")
        arrays = archive("results.npz")
        _validate(mesh, arrays)
        return Result(study, summary, mesh, arrays, (folder / "solver.log").read_text(encoding="utf-8"))
    except (KeyError, TypeError, BadZipFile, EOFError, OSError, ValueError) as exc:
        raise ValueError(f"Cannot open simulation result in {folder}: {exc}") from exc
