"""Fixed SI gates. Compare entire time histories, including vector directions."""
from __future__ import annotations

import numpy as np

# Field -> unit, absolute tolerance, relative tolerance when the history is nonzero.
LIMITS = {
    "position": ("m", 1e-8, None),
    "angle": ("rad", 1e-6, None),
    "velocity": ("m/s", 1e-8, 1e-4),
    "angular_velocity": ("rad/s", 1e-8, 1e-4),
    "acceleration": ("m/s²", 1e-7, 1e-3),
    "angular_acceleration": ("rad/s²", 1e-7, 1e-3),
}


def compare(reference, actual, times, *, theory=None):
    """Use max ||computed − exact|| / max ||exact|| for nonzero derivatives."""
    if not reference or reference.keys() != actual.keys():
        raise ValueError("Missing or unexpected kinematic quantity.")
    metrics = {}
    for key, exact in reference.items():
        field = key.rstrip("0123456789")
        if field not in LIMITS:
            raise ValueError(f"Unknown kinematic quantity: {key}.")
        unit, absolute, relative = LIMITS[field]
        exact = np.asarray(exact, dtype=float)
        values = np.asarray(actual[key], dtype=float)
        if (exact.shape != values.shape or exact.shape not in ((len(times), 1), (len(times), 3))
                or not np.isfinite(exact).all() or not np.isfinite(values).all()):
            raise ValueError(f"Invalid shape or non-finite values for {key}.")
        with np.errstate(over="raise", invalid="raise"):
            delta = np.linalg.norm(values - exact, axis=1)
            # A roundoff-sized baseline must not become the normalising scale
            # for an analytically zero signal when two runs are compared.
            scale = float(np.linalg.norm(exact if theory is None else theory[key], axis=1).max())
        worst = int(delta.argmax())
        maximum = float(delta[worst])
        normalized = bool(scale and relative)
        error = maximum / scale if normalized else maximum
        if not np.isfinite(error):
            raise ValueError(f"Invalid error for {key}.")
        tolerance = relative if normalized else absolute
        metrics[key] = dict(unit=unit, reference_peak=scale, max_abs=maximum,
                            time_s=float(times[worst]), theory=exact[worst].tolist(),
                            computed=values[worst].tolist(), normalized=normalized,
                            error=error, tolerance=tolerance, passed=error <= tolerance)
    return metrics


def convergence(diagnostics, end, step):
    """Include every accepted substep, not just the frames requested by the user."""
    times = np.array([d.time for d in diagnostics])
    if (len(times) < 2 or not np.isfinite(times).all() or abs(times[0]) > 1e-12
            or abs(times[-1] - end) > 1e-12 or (np.diff(times) <= 0).any()
            or (np.diff(times) > step + 1e-12).any()):
        raise ValueError("Incomplete internal step history or maximum step exceeded.")
    for d in diagnostics:
        values = (d.step_s, d.condition, d.position_residual_m, d.angle_residual_rad, *d.history)
        if not np.isfinite(values).all() or min(values) < 0:
            raise ValueError(f"Invalid convergence data at t={d.time:g} s.")
    position = float(max(d.position_residual_m for d in diagnostics))
    angle = float(max(d.angle_residual_rad for d in diagnostics))
    return dict(steps=len(times) - 1, max_position_residual_m=position, max_angle_residual_rad=angle,
                max_iterations=int(max(d.iterations for d in diagnostics)),
                max_condition=float(max(d.condition for d in diagnostics)),
                warnings=sorted({w for d in diagnostics for w in d.warnings}),
                converged=all(d.status == "Ready" and d.remaining_dof == 0 for d in diagnostics)
                and position <= LIMITS["position"][1] and angle <= LIMITS["angle"][1])
