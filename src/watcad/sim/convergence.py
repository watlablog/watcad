"""Non-destructive mesh sweeps and regional edge / hole distribution comparisons."""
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
    parameter: str | None = None

    def summary(self):
        """Return plain values for JSON, without mesh arrays or solver logs."""
        data = dict(specification=self.specification, region=self.region, faces=list(self.faces),
                    quantities=list(self.quantities), max_dofs=self.max_dofs,
                    tolerance=deepcopy(self.tolerance), rows=deepcopy(self.rows),
                    converged=self.rows[-1]["converged"])
        if self.parameter:
            data["parameter"] = self.parameter
        return data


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
    return _thresholds(quantities, tolerance)


def _thresholds(quantities, tolerance):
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


def _mesh_stats(row, quality, rule=None):
    row.update(nodes=quality["nodes"], elements=quality["elements"], dofs=quality["dofs"],
               quality={k: quality[k] for k in ("min_quality", "max_aspect_ratio", "min_scaled_jacobian",
                                                 "negative_jacobians", "max_deviation_mm") if k in quality})
    if not rule or rule["type"] not in ("edge", "hole"):
        return
    counts = [n for d in quality["distributions"] if d["name"] == rule["name"] for n in d["counts"]]
    expected = len(rule["targets"]) * (2 if rule["type"] == "hole" else 1)
    if len(counts) != expected:
        raise ValueError("Missing measured divisions on one or more selected edges or rims.")
    # When sag takes precedence, holes of different radii can legitimately
    # need different counts. Keep the measured counts for every rim.
    row.update(actual_divisions=counts[0] if len(set(counts)) == 1 else None, counts=counts)


def _trial(study):
    part = copy(study.part)
    part.groups = dict(part.groups)
    return type(study).from_dict(part, study.to_dict())


def _stage(study, row, report, faces, previous, progress):
    settings = study.mesh.settings
    rule = next(r for r in settings["local"] if r["name"] == report.specification)
    rule["divisions"] = row["divisions"]
    study.mesh.replace(settings)
    _mesh_stats(row, study.mesh.generate(progress=progress)["quality"], rule)
    if row["dofs"] > report.max_dofs:
        row.update(status="skipped", reason=f"Mesh exceeds the {report.max_dofs:,} DOF limit.")
        return
    if previous and row["counts"] == previous["counts"]:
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
    trial = _trial(study)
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


# Parameter -> optional local rule type, setting key. Size and sag in mm.
_PARAMETERS = {
    "global_size": (None, "size_mm"), "absolute_sag": (None, "sag_mm"),
    "growth_rate": (None, "growth"), "element_order": (None, "order"),
    "local_size": ("size", "size_mm"), "local_sag": ("sag", "sag_mm"),
    "edge_distribution": ("edge", "divisions"), "hole_distribution": ("hole", "divisions"),
}


def _levels(study, parameter, values, specification):
    """Validate the entire requested series before starting the first worker."""
    from .specification import resolved
    if parameter not in _PARAMETERS:
        raise ValueError("Choose a mesh parameter from " + ", ".join(_PARAMETERS) + ".")
    kind, key = _PARAMETERS[parameter]
    if not kind and specification is not None:
        raise ValueError("Global parameters do not take a local specification.")
    levels = []
    for value in values:
        if isinstance(value, np.generic):
            value = value.item()
        if type(value) not in (int, float) or not isfinite(value):
            raise ValueError("Choose finite numeric mesh parameters.")
        settings = study.mesh.settings
        rule = None
        if kind:
            rule = next((r for r in settings["local"] if r["name"] == specification), None)
            if not rule or not rule["enabled"] or rule["type"] != kind:
                raise ValueError(f"Choose an enabled {parameter} specification by name.")
            rule[key] = value
        else:
            settings[key] = value
            if key == "order" and value == 1:
                settings["geometry"] = "straight"
        resolved(study.part, settings)
        levels.append((value, settings, rule))
    if len(levels) < 2:
        raise ValueError("Supply at least two mesh levels.")
    return levels


def _measure(result, evaluate):
    if evaluate is None:
        return {"displacement": result.max_displacement_mm, "von_mises": result.max_von_mises_mpa}
    raw = evaluate(result)
    if not isinstance(raw, dict):
        raw = {"value": raw}
    if not raw or not all(isinstance(k, str) and k for k in raw):
        raise ValueError("Return a measurement or a nonempty dictionary of named measurements.")
    values = {}
    for key, x in raw.items():
        a = np.asarray(x, dtype=float)
        if a.ndim > 1 or not a.size or not np.isfinite(a).all():
            raise ValueError(f"Expected a finite scalar or vector for {key}.")
        values[key] = a.tolist()
    return values


def _refined(current, previous, parameter):
    if "counts" in current:
        delta = np.subtract(current["counts"], previous["counts"])
        return bool((delta >= 0).all() and (delta > 0).any())
    if parameter == "element_order":
        return current["value"] > previous["value"]
    return current["value"] < previous["value"] and current["dofs"] > previous["dofs"]


def sweep(study, parameter, values, *, specification=None, evaluate=None,
          max_dofs=180_000, tolerance=None, progress=print):
    """Compare a scalar or named measurements over a sequence of mesh settings.

    Counts and order increase with refinement. Size, sag and growth rate
    decrease. Convergence requires two consecutive, effective refinements
    satisfying every requested limit. Failed or skipped trials break the run.
    """
    from .solver import MAX_DOFS
    if type(max_dofs) is not int or max_dofs < 1:
        raise ValueError("Set a positive integer DOF budget.")
    limit = min(MAX_DOFS, max_dofs)
    levels = _levels(study, parameter, values, specification)
    if evaluate is not None and not callable(evaluate):
        raise ValueError("Pass a callable evaluate(result).")
    names = ("displacement", "von_mises") if evaluate is None else ()
    if isinstance(tolerance, dict) and not names:
        names = tuple(tolerance)
    limits = _thresholds(names or ("value",), tolerance) if tolerance is not None else None
    rows = []
    trial = _trial(study)
    previous = None
    streak = 0
    for value, settings, rule in levels:
        if progress:
            progress(f"{specification or parameter} · {value}")
        row = dict(value=value, mesh=settings, converged=None, relative_changes=None)
        started = perf_counter()
        try:
            trial.mesh.replace(settings)
            quality = trial.mesh.generate(progress=progress)["quality"]
            row["mesh_s"] = perf_counter() - started
            _mesh_stats(row, quality, rule)
            row["distributions"] = deepcopy(quality.get("distributions", []))
            if row["dofs"] > limit:
                row.update(status="skipped", reason=f"Mesh exceeds the {limit:,} DOF limit.")
            elif previous and (previous["value"] == value or
                               ("counts" in row and previous["counts"] == row["counts"])):
                row.update(status="skipped", reason="No change in the effective mesh level.")
            else:
                result = trial.solve(progress=progress)
                for k in ("assembly_s", "solve_s", "peak_rss_MiB"):
                    if k in result.metrics:
                        row[k] = result.metrics[k]
                measurements = _measure(result, evaluate)
                if names and set(measurements) != set(names):
                    raise ValueError("Return the same measurements and tolerance names at each level.")
                if not names:
                    names = tuple(measurements)
                if tolerance is None:
                    limits = {k: .01 if k.startswith("displacement") else .02 for k in names}
                elif not isinstance(tolerance, dict):
                    limits = _thresholds(names, tolerance)
                row.update(status="solved", values=measurements)
                if previous:
                    old = previous["values"]
                    if any(np.shape(old[k]) != np.shape(measurements[k]) for k in names):
                        raise ValueError("The number of components changed during the sweep.")
                    changes = {k: _change(measurements[k], old[k]) for k in names}
                    refined = _refined(row, previous, parameter)
                    within = all(v is not None and v <= limits[k] for k, v in changes.items())
                    streak = streak + 1 if refined and within else 0
                    row.update(relative_changes=changes, compared_to=previous["value"],
                               refined=refined, converged=streak >= 2)
        except (ValueError, RuntimeError, OSError, MemoryError) as exc:
            row.update(status="error", reason=str(exc) or type(exc).__name__)
        previous = row if row["status"] == "solved" else None
        if previous is None:
            streak = 0
        row.update(elapsed_s=perf_counter()-started, successive_refinements=streak)
        rows.append(row)
    return ConvergenceReport(specification or parameter, (), names, limit, limits, rows, None, parameter)
