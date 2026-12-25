"""Compare an edge or hole distribution without changing the reference study."""
from copy import copy, deepcopy
from dataclasses import dataclass
from math import isfinite
from time import perf_counter

import numpy as np

from .facets import boundary, connectivity, surface_areas
from .part import Face

_METRICS = {"von_mises": "max_von_mises_mpa", "displacement": "max_displacement_mm",
            "reaction": "reaction_N"}


@dataclass(frozen=True)
class ConvergenceReport:
    specification: str
    faces: tuple
    quantities: tuple
    max_dofs: int
    tolerance: dict | None
    rows: list
    region: str | None

    def summary(self):
        """Return plain values for JSON, without mesh arrays or solver logs."""
        return dict(specification=self.specification, region=self.region, faces=list(self.faces),
                    quantities=list(self.quantities), max_dofs=self.max_dofs,
                    tolerance=deepcopy(self.tolerance), rows=deepcopy(self.rows),
                    converged=self.rows[-1]["converged"])


def _region(study, region):
    if isinstance(region, str):
        if region in study.groups:
            region = study.groups[region]
        elif region in study.part.groups:
            region = study.part.groups[region]
        else:
            region = [region]
    elif isinstance(region, Face):
        region = [region]
    if not isinstance(region, (list, tuple)):
        raise ValueError("Choose a face group or PartBody faces to compare.")
    by_label = {f.label: f for f in study.part.faces}
    faces = [by_label.get(f) if isinstance(f, str) else f for f in region]
    return study.part._checked_group("Convergence region", faces)


def _limits(quantities, tolerance):
    if (not quantities or any(not isinstance(q, str) or q not in _METRICS for q in quantities)
            or len(set(quantities)) != len(quantities)):
        raise ValueError("Choose distinct quantities from von_mises, displacement and reaction.")
    if tolerance is None:
        return None
    limits = tolerance if isinstance(tolerance, dict) else dict.fromkeys(quantities, tolerance)
    if (set(limits) != set(quantities) or any(type(v) not in (int, float) or not isfinite(v) or v < 0
                                            for v in limits.values())):
        raise ValueError("Provide a non-negative relative tolerance for every requested quantity.")
    return dict(limits)


def _change(current, previous):
    baseline = float(np.linalg.norm(previous))
    delta = float(np.linalg.norm(np.subtract(current, previous)))
    return delta / baseline if baseline else (0. if delta == 0 else None)


def _surface(result, faces):
    """Return selected boundary nodes and owner cells in CAD triangle order."""
    mesh, arrays = result.mesh, result.arrays
    selected = np.isin(mesh["face_ids"], faces)
    if np.unique(mesh["face_ids"][selected]).size != len(faces):
        raise ValueError("The mesh does not cover every face of the convergence region.")
    owners, polygons, _ = boundary(mesh, connectivity(arrays))
    facets = polygons[selected]
    if facets.shape[1] == 6:
        # Convert perimeter order to corners 0, 1, 2 then midpoints 01, 12, 20.
        facets = facets[:, [0, 2, 4, 1, 3, 5]]
    return facets, owners[selected]


def _areas(xyz):
    """Integrate the undeformed face Jacobian, including curved quadratic facets."""
    shifts = None
    if xyz.shape[1] == 6:
        shifts = xyz[:, 3:] - (xyz[:, :3] + xyz[:, [1, 2, 0]]) / 2.
    return surface_areas(xyz[:, :3], shifts)


def _values(result, faces, quantities):
    facets, owners = _surface(result, faces)
    arrays = result.arrays
    nodes = np.unique(facets)
    values = {}
    if "von_mises" in quantities:
        stress = arrays["von_mises_MPa"][owners]
        areas = _areas(arrays["nodes"][facets])
        if not np.all(areas > 0):
            raise ValueError("The convergence region contains a degenerate boundary triangle.")
        values.update(max_von_mises_mpa=float(stress.max()),
                      mean_von_mises_mpa=float(np.average(stress, weights=areas)))
    if "displacement" in quantities:
        values["max_displacement_mm"] = float(np.linalg.norm(arrays["displacement_mm"][nodes], axis=1).max())
    if "reaction" in quantities:
        values.update(reaction_N=arrays["reaction_N"][nodes].sum(axis=0).tolist(),
                      total_reaction_N=arrays["reaction_N"].sum(axis=0).tolist())
    return values


def _stage(study, row, report, faces, previous, progress):
    settings = study.mesh.settings
    rule = next(r for r in settings["local"] if r["name"] == report.specification)
    rule["divisions"] = row["divisions"]
    study.mesh.replace(settings)
    quality = study.mesh.generate(progress=progress)["quality"]
    row.update(nodes=quality["nodes"], elements=quality["elements"], dofs=quality["dofs"],
               quality={k: quality[k] for k in ("min_quality", "max_aspect_ratio", "min_scaled_jacobian",
                                                 "negative_jacobians", "max_deviation_mm") if k in quality})
    counts = [n for d in quality["distributions"] if d["name"] == report.specification for n in d["counts"]]
    expected = len(rule["targets"]) * (2 if rule["type"] == "hole" else 1)
    if len(counts) != expected:
        raise ValueError("Missing measured divisions on one or more selected edges or rims.")
    # When sag takes precedence, holes of different radii can legitimately
    # need different counts. Keep the measured counts for every rim.
    row.update(actual_divisions=counts[0] if len(set(counts)) == 1 else None, counts=counts)
    if row["dofs"] > report.max_dofs:
        row.update(status="skipped", reason=f"Mesh exceeds the {report.max_dofs:,} DOF limit.")
        return
    if previous and counts == previous["counts"]:
        row.update(status="skipped", reason="Effective distribution was not refined. Check sag priority.")
        return
    values = _values(study.solve(progress=progress), faces, report.quantities)
    row.update(status="solved", values=values)
    if previous:
        changes = {q: _change(values[_METRICS[q]], previous["values"][_METRICS[q]]) for q in report.quantities}
        row.update(relative_changes=changes, compared_to=previous["divisions"])
        if report.tolerance is not None:
            row["converged"] = all(v is not None and v <= report.tolerance[k] for k, v in changes.items())


def convergence(study, specification, divisions, region, quantities, max_dofs, tolerance, *, progress=print):
    """Compare successive refinements using region maxima and the regional reaction vector.

    Stress is sampled at the centroids of cells touching the selected faces. The
    mean is weighted by boundary area. Reaction sums count shared nodes once.
    Relative changes use the previous solved level. A zero baseline with a
    non-zero successor has undefined change and cannot satisfy a tolerance.
    """
    from .solver import MAX_DOFS

    rule = next((r for r in study.mesh.settings["local"] if r["name"] == specification), None)
    if not rule or not rule["enabled"] or rule["type"] not in ("edge", "hole"):
        raise ValueError("Choose an enabled Hole Distribution or Edge Distribution by name.")
    levels = list(divisions)
    minimum = 3 if rule["type"] == "hole" else 1
    if (len(levels) < 2 or any(type(n) is not int or n < minimum for n in levels)
            or any(a >= b for a, b in zip(levels, levels[1:]))):
        raise ValueError(f"Choose two or more increasing integer division counts, starting at {minimum} or above.")
    if type(max_dofs) is not int or max_dofs < 1:
        raise ValueError("Set a positive integer DOF budget.")
    quantities = tuple(quantities)
    limits = _limits(quantities, tolerance)
    faces = _region(study, region)
    report = ConvergenceReport(specification, tuple(f.label for f in faces), quantities, min(max_dofs, MAX_DOFS),
                               limits, [], region if isinstance(region, str) else None)
    part = copy(study.part)
    part.groups = dict(part.groups)
    trial = type(study).from_dict(part, study.to_dict())
    previous = None
    for n in levels:
        if progress:
            progress(f"{specification} · {n} divisions")
        started = perf_counter()
        row = dict(divisions=n, converged=None, relative_changes=None)
        try:
            _stage(trial, row, report, [f.index for f in faces], previous, progress)
        except (ValueError, RuntimeError, OSError, MemoryError) as exc:
            row.update(status="error", reason=str(exc) or type(exc).__name__)
        if row["status"] == "solved":
            previous = row
        row["elapsed_s"] = perf_counter() - started
        report.rows.append(row)
    return report
