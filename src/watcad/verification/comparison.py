"""Numerical measurements and a priori targets, independent of reporting."""
from dataclasses import dataclass

import numpy as np

from ..sim.convergence import _change
from ..sim.solver import beam_metrics
from .analytical import Cantilever, von_mises


def normalized_l2(numerical, analytical, weight):
    """Relative norm over path segments or physical element volumes."""
    a, b, w = map(np.asarray, (numerical, analytical, weight))
    if (a.shape != b.shape or w.shape != a.shape[:1] or np.any(w < 0)
            or not all(np.isfinite(x).all() for x in (a, b, w))):
        raise ValueError("Expected complete matching samples and nonnegative weights.")
    w = w.reshape((-1,) + (1,)*(a.ndim-1))
    denominator = np.sum(w*b*b)
    return None if denominator <= 1.e-24 else float(np.sqrt(np.sum(w*(a-b)**2)/denominator))


def metric(value, reference, tolerance=None):
    error = float(abs(value - reference))
    relative = error / abs(float(reference)) if abs(reference) > 1.e-12 else None
    return dict(value=float(value), reference=float(reference), absolute_error=error, relative_error=relative,
                tolerance=tolerance, passed=None if tolerance is None else
                (relative if relative is not None else error) <= tolerance)


@dataclass
class VerificationResult:
    """One solution and the exact path data used for its comparisons."""
    row: dict
    paths: dict

    def path(self, name, table, x, comparisons):
        x = np.asarray(x)
        if not table["valid"].all():
            raise ValueError(f"{name}: {np.count_nonzero(~table['valid'])} outside the mesh. Check the path.")
        weights = np.diff(x)/2
        weights = np.r_[weights, 0.] + np.r_[0., weights]
        path = dict(coordinate=x, requested=table["requested_mm"], actual=table["xyz_mm"],
                    elements=table["elements"], fields={})
        for field, reference in comparisons.items():
            actual = table[field]
            expected = np.broadcast_to(reference, actual.shape)
            path["fields"][field] = (actual, expected)
            error = normalized_l2(actual, expected, weights)
            self.row["l2"][name+"."+field] = error
            self.row["max_absolute_error"][name+"."+field] = float(np.max(np.abs(actual-expected)))
        self.paths[name] = path


def _beam(result, record):
    ref = Cantilever()
    m, a = result.metrics, result.arrays
    row = record.row
    tip = beam_metrics(result.mesh, a)["tip_uz_mm"]
    y, z = ref.width/2, ref.height/2
    moment = np.cross(a["nodes"]-[0., y, z], a["reaction_N"]).sum(axis=0)[1]
    checks = row["metrics"]
    checks.update(tip_mm=metric(tip, ref.displacement(ref.length), .02),
                  reaction_z_N=metric(m["reaction_N"][2], ref.force, .0001),
                  fixed_My_Nmm=metric(moment, -ref.force*ref.length, .001),
                  energy_Nmm=metric(m["strain_energy_Nmm"], ref.energy))
    x = np.linspace(0, ref.length, 201)
    for name, height in (("center", z), ("top", 2*z), ("bottom", 0.)):
        path = result.path.line((0., y, height), (ref.length, y, height), len(x)).evaluate()
        fields = {"stress_xx": ref.stress(x, height)}
        if name == "center":
            fields.update(displacement_z=ref.displacement(x))
            checks["tip_center_mm"] = metric(path["displacement_z"][-1], ref.displacement(ref.length))
        record.path(name, path, x, fields)
    for location in (ref.length/4, ref.length/2, 3*ref.length/4):
        axis = np.linspace(0., 2*z, 51)
        t = result.path.line((location, y, 0.), (location, y, 2*z), len(axis)).evaluate()
        name = f"x{location:g}"
        expected = ref.stress(location, axis)
        record.path(name, t, axis, {"stress_xx": expected})
        for side, i in (("bottom", 0), ("neutral", len(axis)//2), ("top", -1)):
            checks[f"{name}_{side}_MPa"] = metric(t["stress_xx"][i], expected[i], None if side=="neutral" else .05)
    row["monitor"] = dict(displacement=tip, stress=[v["value"] for k, v in checks.items()
                          if k.endswith(("_top_MPa", "_bottom_MPa"))])
    # Actual corner nodes along the four height edges, ignoring quadratic mids.
    points = result.mesh["points"]
    counts = [int(np.count_nonzero(np.linalg.norm(points[:, :2]-(x,y), axis=1)<1.e-7)-1)
              for x in (0., ref.length) for y in (0., ref.width)]
    row.update(height_divisions=counts, actual_divisions=min(counts))


def _plate(case, result, record):
    ref = case.reference
    row = record.row
    s, a = ref.nominal, ref.radius
    exact = case.model == "exact"
    end = 360 if case.model == "full" else 90
    arc = result.path.arc((0,0,0), a, end_deg=end, samples=end+1, surface=True).evaluate()
    theta = arc["angle_deg"]
    rr, tt, rt = ref.polar(a, np.deg2rad(theta))
    record.path("A", arc, theta, dict(hoop_stress=tt, radial_stress=rr, shear_stress=rt,
                                     von_mises=np.abs(tt)))
    row["max_path_shift_mm"] = float(np.linalg.norm(arc["xyz_mm"]-arc["requested_mm"], axis=1).max())
    for name, limit, axis in (("B", ref.width/2, 1), ("C", ref.length/2, 0)):
        points = np.zeros((201, 3))
        points[:, axis] = np.linspace(a, limit, len(points))
        stress = ref.stress(*points[:, :2].T)
        record.path(name, result.path.points(points).evaluate(), points[:, axis],
                    dict(stress_xx=stress[:, 0, 0], stress_yy=stress[:, 1, 1], von_mises=von_mises(stress)))
    # Actual physical coordinates of reference centroids. Never move a chord
    # point onto the analytic hole to make an out-of-domain comparison.
    centroids = result.centroids()
    x, y = centroids["xyz_mm"][:, :2].T
    valid = np.hypot(x, y) >= a
    expected = ref.stress(x[valid], y[valid])
    row["centroids_excluded"] = int((~valid).sum())
    row["l2"]["centroids"] = normalized_l2(centroids["stress"][valid], expected,
                                          centroids["volume_mm3"][valid])
    checks = row["metrics"]
    i = np.argmax(arc["hoop_stress"])
    kt = float(arc["hoop_stress"][i]/s)
    checks["Kt"] = metric(kt, 3., .05 if exact else None)
    checks["hoop_90_MPa"] = metric(arc["hoop_stress"][90], 3*s)
    samples = row["quality"]["distributions"]
    counts = [n for item in samples if item["name"] != "Through thickness" for n in item["counts"]]
    if len(counts) != 2 or any(n*(360//end) != case.divisions for n in counts):
        raise ValueError("Both rim distributions must match the requested full-circle count.")
    if not exact:
        row.update(gross_MPa=s, net_MPa=s*ref.width/(ref.width-2*a))
    row.update(nominal_MPa=s, peak_angle_deg=float(theta[i]),
               rim_counts=counts, actual_divisions=counts[0]*(360//end), monitor=dict(Kt=kt))
    if exact:
        # Use one physically significant component per path, fixed before
        # solving. All component errors, including traction-free ones, are reported.
        for key in ("A.hoop_stress", "B.stress_xx", "C.stress_yy"):
            checks[key+"_L2"] = metric(row["l2"][key], 0., .05)


def evaluate(case, result, row):
    m = result.metrics
    row.update({k:m[k] for k in ("material","mesh_s","assembly_s","solve_s","total_s","nodes","elements",
                                "dofs","quality","force_error","moment_error","force_N","reaction_N",
                                "force_moment_Nmm","reaction_moment_Nmm","peak_rss_MiB",
                                "traction_resultants","strain_energy_Nmm") if k in m})
    row.update(l2={}, metrics={}, max_absolute_error={}, mesh=result.study["mesh"],
               loads=result.study["loads"], restraints=result.study["restraints"])
    row["created"] = m["created"]
    row["source"] = m["source"]
    row["kernel"] = m["kernel"]
    r = VerificationResult(row, {})
    if case.model == "beam":
        _beam(result, r)
    else:
        _plate(case, result, r)
    passed = [v["passed"] for v in row["metrics"].values() if v["passed"] is not None]
    q = row["quality"]
    row["checks"] = dict(accuracy=all(passed) if passed else None,
                         equilibrium=m["force_error"] <= .0001, moment=m["moment_error"] <= .001,
                         quality=q["min_scaled_jacobian"] > 0 and q["negative_jacobians"] == 0
                         and q["max_face_area_error"] <= .02 and q["volume_error"] <= .01)
    row["status"] = "FAIL" if False in row["checks"].values() else "PASS"
    return r


class ConvergenceStudy:
    def __init__(self, displacement=.01, stress=.02):
        if any(not np.isfinite(value) or value <= 0 for value in (displacement, stress)):
            raise ValueError("Convergence tolerances must be finite and positive.")
        self.limits = dict(displacement=displacement, stress=stress)
        self.last = {}

    def append(self, row):
        key = row["model"], row["series"], row["order"]
        row.update(changes={}, consecutive=0, converged=False)
        if row["series"] == "sensitivity" or row["status"] not in ("PASS", "FAIL"):
            self.last.pop(key, None)
            return
        previous = self.last.get(key)
        self.last[key] = row
        if not previous:
            return
        refined = (row["dofs"] > previous["dofs"] if row["series"] == "global"
                   else row["actual_divisions"] > previous["actual_divisions"])
        if not refined:
            row["note"] = "Effective mesh was not refined."
            return
        row["changes"] = {k:_change(value, previous["monitor"][k]) for k, value in row["monitor"].items()}
        if all(delta is not None and delta <= self.limits.get(k, self.limits["stress"])
               for k, delta in row["changes"].items()):
            row["consecutive"] = previous["consecutive"]+1
        row["converged"] = row["consecutive"] >= 2
