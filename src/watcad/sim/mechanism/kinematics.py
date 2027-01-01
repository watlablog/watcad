"""Position continuation and implicit differentiation in joint velocity space."""
from dataclasses import dataclass, replace
from time import perf_counter

import numpy as np
from scipy.optimize import least_squares

from .adapters import Capabilities
from .cases import ConstantVelocity
from .compiler import MechanismCompiler
from .diagnostics import ANGLE_TOL, POS_TOL, Diagnostic, Factor, MechanismError
from .results import KinematicsResult

SOLVER_VERSION = "1"
_MAX_ITERATIONS = 30
_MAX_HALVINGS = 12


@dataclass
class _State:
    time: float
    q: np.ndarray
    v: np.ndarray
    a: np.ndarray
    poses: dict
    diagnostic: Diagnostic
    basis: np.ndarray | None


def _stop(cancelled):
    if cancelled is not None and cancelled():
        raise InterruptedError("Kinematics calculation cancelled.")


def _names(eq, indices):
    return tuple(dict.fromkeys(eq.labels[i] for i in indices))


def _ranks(eq):
    return Factor(eq.matrix[:eq.mechanism_rows]), Factor(eq.matrix)


def _diagnostic(eq, t, step, history, mechanical, all_rows):
    n = eq.n
    warnings = []
    if mechanical.rank < eq.mechanism_rows:
        warnings.append("Redundant Constraint")
    if len(eq.rows) - eq.mechanism_rows > all_rows.rank - mechanical.rank:
        warnings.append("Redundant Drive")
    return Diagnostic("Ready", float(t), step_s=float(step), iterations=len(history) - 1,
                      rank=all_rows.rank, mechanism_rank=mechanical.rank,
                      condition=all_rows.condition, position_residual_m=eq.linear_error,
                      angle_residual_rad=eq.angular_error, mechanism_dof=n - mechanical.rank,
                      remaining_dof=n - all_rows.rank, warnings=tuple(warnings),
                      history=tuple(history))


def _nearby_ranks(graph, q, t):
    """Reference rank for an initial posture without a preceding sample.

    Perturb along the mechanism tangent only. Off-manifold random probes can
    spuriously remove permanent row dependencies of a spatial closed chain.
    """
    eq = graph.equations(q, t)
    rows = eq.matrix[:eq.mechanism_rows]
    mech, all_rows = _ranks(eq)
    ranks = []
    for delta in mech.nullspace(rows):
        trial = graph.plus(q, graph.units * delta * 1.e-4)
        probe = graph.equations(trial, t)
        # Project nearby configurations onto the mechanism alone.
        for _ in range(4):
            m = probe.mechanism_rows
            if np.max(abs(probe.error[:m]), initial=0.) < 1e-13:
                break
            correction = Factor(probe.matrix[:m]).solve(-probe.error[:m])
            trial = graph.plus(trial, graph.units * correction)
            probe = graph.equations(trial, t)
        if np.max(abs(probe.error[:probe.mechanism_rows]), initial=0.) < 1e-11:
            ranks.append(tuple(f.rank for f in _ranks(probe)))
    return max([(mech.rank, all_rows.rank), *ranks])


def _singularity(graph, eq, q, d, previous):
    if previous is None:
        if not graph.loops:
            # Open chains and scalar couplings have constant ranks.
            return None
        ref_m, ref_a = _nearby_ranks(graph, q, d.time)
    else:
        ref_m, ref_a = previous.mechanism_rank, previous.rank
    if d.mechanism_rank < ref_m:
        return replace(d, status="Mechanism Singularity", targets=_names(eq, range(eq.mechanism_rows)),
                       message="The linkage lost rank. Inspect joint alignment and the assembly branch.")
    if d.rank < ref_a:
        return replace(d, status="Drive Singularity",
                       warnings=tuple(w for w in d.warnings if w != "Redundant Drive"),
                       targets=_names(eq, range(eq.mechanism_rows, len(eq.rows))),
                       message="The drive cannot determine motion here. Choose another input joint.")
    return None


def _derivative(eq, d, factor, rhs):
    matrix = eq.matrix
    vector = factor.solve(rhs)
    # At a nearly singular posture the passive rates can dwarf the inputs.
    # One iterative refinement recovers small components (e.g. a zero drive
    # acceleration) without changing the rank threshold or the acceptance test.
    if factor.condition > 1.e4:
        vector += factor.solve(rhs - matrix @ vector)
    residual = abs(matrix @ vector - rhs)
    # The absolute tolerance is in SI even for an unusually large mechanism.
    tolerance = 1e-10 * eq.row_scale + 1e-9 * np.maximum(abs(rhs), np.abs(matrix) @ abs(vector))
    if not np.isfinite(residual).all() or not np.isfinite(vector).all():
        raise MechanismError(replace(d, status="Convergence Failure",
                                     message="Non-finite derivative. Check drive rates and dimensions."))
    bad = np.flatnonzero(residual > tolerance)
    if len(bad):
        raise MechanismError(replace(d, status="Inconsistent Drive", targets=_names(eq, bad),
                                     message="The drives cannot satisfy all the joint and coupling conditions."))
    return vector


def _locate_singularity(graph, q, d, previous, factor, cancelled):
    """Confirm a nearby loss of rank, including events between requested frames.

    At a fold the position residual is quadratic in the joint error. Even a
    machine-precision residual can give a spuriously full-rank tangent. Solve
    for the event time and a unit null vector together. Numerical differences
    here are confined to the diagnostic, never the velocities/accelerations.
    """
    n = graph.nv
    if not graph.loops or not n or previous.rank != n or factor.rank < n:
        return None

    def system(x):
        _stop(cancelled)
        trial = graph.plus(q, graph.units * x[:n])
        eq = graph.equations(trial, d.time + x[n] * d.step_s)
        r = x[n+1:]
        return np.r_[eq.error, eq.matrix @ r, r @ r - 1]

    options = dict(max_nfev=24, gtol=1e-14, ftol=1e-14, xtol=1e-14)
    fit = least_squares(system, np.r_[np.zeros(n+1), factor.vh[-1]], **options)
    # A solution on a different branch or beyond this step is not evidence.
    if (np.max(abs(fit.fun)) > 1e-12 or np.linalg.norm(fit.x[:n]) > .25
            or not -1. <= fit.x[n] <= 1.e-10):
        return None
    t = d.time + min(0., fit.x[n]) * d.step_s
    trial = graph.plus(q, graph.units * fit.x[:n])
    eq = graph.equations(trial, t)
    mech, full = _ranks(eq)
    # At a change point the mechanism and driven system can *both* lose
    # rank. The driven null equations alone may leave a double zero in time.
    # Confirm a second null direction independent of the regular mechanism
    # tangent before declaring the drive responsible for the loss of rank.
    rank = previous.mechanism_rank
    if rank and mech.rank == rank and mech.condition > 1.e4:
        rows = eq.mechanism_rows
        null = mech.nullspace(eq.matrix[:rows])

        def change_point(x):
            z = x[2*n+1:]
            candidate = graph.plus(q, graph.units * x[:n])
            jac = graph.equations(candidate, d.time + x[n] * d.step_s).matrix[:rows]
            return np.r_[system(x[:2*n+1]), jac @ z, null @ z, z @ z - 1]

        refined = least_squares(change_point, np.r_[fit.x, mech.vh[rank-1]], **options)
        if (np.max(abs(refined.fun)) <= 1e-12 and -1. <= refined.x[n] <= 1e-10
                and np.linalg.norm(refined.x[:n] - fit.x[:n]) < 1e-4):
            t = d.time + min(0., refined.x[n]) * d.step_s
            trial = graph.plus(q, graph.units * refined.x[:n])
            eq = graph.equations(trial, t)
            mech, full = _ranks(eq)
    event = _diagnostic(eq, t, t-previous.time, (*d.history, eq.max_error), mech, full)
    return _singularity(graph, eq, trial, event, previous)


def _solve_frame(graph, q, t, step, previous, cancelled, previous_basis=None):
    graph.drive_guess(q, t)
    history = []
    initial = previous is None
    for iteration in range(_MAX_ITERATIONS + 1):
        _stop(cancelled)
        eq = graph.equations(q, t)
        history.append(eq.max_error)
        if not np.isfinite(eq.max_error) or not np.isfinite(eq.matrix).all():
            raise MechanismError(Diagnostic("Convergence Failure", t, "Non-finite residual. Check input scales."))
        factor = Factor(eq.matrix)
        valid = eq.linear_error <= POS_TOL and eq.angular_error <= ANGLE_TOL
        # Drive-only trees already satisfy position equations exactly.
        if initial or (valid and eq.max_error <= 2e-13):
            break
        if iteration == _MAX_ITERATIONS:
            break
        delta = graph.units * factor.solve(-eq.error)
        if not np.any(delta):
            break
        # Backtrack before crossing onto a different solution branch.
        for halves in range(10):
            trial = graph.plus(q, delta * 2.**-halves)
            if graph.equations(trial, t).max_error < eq.max_error:
                q = trial
                break
        else:
            break
    mech = Factor(eq.matrix[:eq.mechanism_rows])
    d = _diagnostic(eq, t, step, history, mech, factor)
    # Compare the oriented column spaces, including rectangular systems with
    # redundant rows. A sign change brackets a possible missed singularity.
    basis = factor.u @ factor.vh if graph.loops else None
    flipped = previous_basis is not None and np.linalg.slogdet(previous_basis.T @ basis)[0] <= 0
    if not initial and (not valid or d.condition > 1.e5 or flipped):
        error = _locate_singularity(graph, q, d, previous, factor, cancelled)
        if error is not None:
            raise MechanismError(error)
    if flipped and not d.remaining_dof and mech.rank >= previous.mechanism_rank:
        raise MechanismError(replace(d, status="Convergence Failure",
                                     message="Cannot confirm continuation on this branch. Reduce the step."))
    if not valid:
        bad = np.flatnonzero(abs(eq.phi) > np.where(eq.is_angle, ANGLE_TOL, POS_TOL))
        status = "Inconsistent Constraint" if initial else "Convergence Failure"
        hint = ("Check joint offsets, coupling phase and the initial assembly." if initial
                else "No consistent position found. Check limits and the time step.")
        raise MechanismError(replace(d, status=status, message=hint, targets=_names(eq, bad)))
    if d.remaining_dof or (previous is not None and mech.rank < previous.mechanism_rank):
        error = _singularity(graph, eq, q, d, previous)
        if error is not None:
            raise MechanismError(error)
    rhs = eq.rate * eq.row_scale
    rates = _derivative(eq, d, factor, rhs)
    if d.remaining_dof:
        free = factor.nullspace(eq.matrix)
        names = tuple(e.name for e in graph.edges.values() if np.linalg.norm(free[:, e.vs]) > 1.e-8)
        raise MechanismError(replace(d, status="Under-driven", targets=names,
            message=f"{d.remaining_dof} free motion(s) remain. Add a joint or enable a Drive."))
    v = graph.units * rates
    dynamic = graph.equations(q, t, v)
    rhs = dynamic.accel * dynamic.row_scale
    acceleration = _derivative(eq, d, factor, rhs)
    return _State(t, q, v, graph.units * acceleration, dynamic.bodies, d, basis)


def _diagnose(case):
    """Inspect the specified initial state, without committing a result."""
    try:
        graph = MechanismCompiler().compile(case)
        return _solve_frame(graph, graph.q0.copy(), case.start_s, 0., None, None).diagnostic
    except MechanismError as error:
        return error.diagnostics


def _schedule(case):
    interval = case.end_s - case.start_s
    count = max(1, int(np.ceil(interval / case.output_step_s)))
    times = case.start_s + np.arange(count) * case.output_step_s
    if len(times) > 1 and case.end_s - times[-1] <= interval * 1e-14:
        times = times[:-1]
    times = np.append(times, case.end_s)
    if np.any(np.diff(times) <= 0):
        raise ValueError("Choose a resolvable output time interval.")
    return times


def _advance(graph, state, target, maximum, cancelled):
    remaining = target - state.time
    maximum = min(maximum, np.pi / 8 / max(_spin(graph, state.v), 1e-30))
    step = remaining if remaining <= maximum * (1 + 1.e-12) else maximum
    for attempt in range(_MAX_HALVINGS + 1):
        _stop(cancelled)
        t = target if step == remaining else state.time + step
        if t <= state.time:
            raise MechanismError(Diagnostic("Convergence Failure", t, "Time step below machine resolution."))
        delta = step * (state.v + .5 * step * state.a)
        predicted = graph.plus(state.q, delta)
        try:
            new = _solve_frame(graph, predicted, t, step, state.diagnostic, cancelled, state.basis)
            if np.max(abs((new.q - state.q)[graph.rotation_indices]), initial=0.) > np.pi / 3:
                raise MechanismError(replace(new.diagnostic, status="Convergence Failure",
                                             message="The solution left the current assembly branch."))
            return new
        except MechanismError as err:
            if err.diagnostics.status != "Convergence Failure" or attempt == _MAX_HALVINGS:
                raise
            step *= .5


def _spin(graph, v):
    return np.max(abs(v[graph.rotational]), initial=0.)


def _integrate(case, graph, *, cancelled, start, progress):
    signature = case.fingerprint()
    origin = dict(case_id=case.id, mechanism_id=case.model.id,
                  case_version=case.version, mechanism_version=case.model.version)
    schedule = _schedule(case)
    estimate = (48 * graph.nv + 640) * len(graph.bodies) + 64 * graph.nq + 1024
    if estimate * len(schedule) > 256 * 1024**2:
        raise ValueError("Output would exceed the memory budget. Increase the output interval.")
    maximum = case.max_step_s
    state = _solve_frame(graph, graph.q0.copy(), case.start_s, 0., None, cancelled)
    # The tangent basis is needed only by the next continuation step.
    frames, diagnostics = [replace(state, basis=None)], [state.diagnostic]
    # Avoid flooding a GUI event queue when many samples are requested.
    last_update = start
    try:
        for target in schedule[1:]:
            while state.time < target:
                if len(diagnostics) >= 1_000_000:
                    raise MechanismError(Diagnostic("Convergence Failure", state.time,
                                                  "Too many internal steps. Shorten the study."))
                state = _advance(graph, state, float(target), maximum, cancelled)
                diagnostics.append(state.diagnostic)
            frames.append(replace(state, basis=None))
            if progress and (len(frames) == len(schedule) or perf_counter() - last_update >= .1):
                progress(len(frames), len(schedule), float(target))
                last_update = perf_counter()
    except MechanismError as exc:
        raise MechanismError(exc.diagnostics, diagnostics) from exc
    _stop(cancelled)
    if case.fingerprint() != signature:
        raise ValueError("The study changed during calculation. Run it again.")
    return KinematicsResult(graph, frames, diagnostics,
        dict(solver="Native Kinematics", version=SOLVER_VERSION, calculation_s=perf_counter()-start,
             input_key=signature, **origin))


class NativeKinematics:
    version = SOLVER_VERSION
    # Explicit allowlists prevent newly added model types from silently using
    # a fallback transform or a different physical law.
    capabilities = Capabilities(
        "kinematics",
        frozenset(("rigid", "revolute", "prismatic", "cylindrical", "universal", "spherical", "free")),
        frozenset(("gear", "rack_and_pinion", "screw")),
        frozenset((ConstantVelocity,)),
    )

    def diagnose(self, case):
        self.capabilities.require(case)
        return _diagnose(case)

    def solve(self, case, *, cancelled=None, cut=(), progress=None):
        start = perf_counter()
        _stop(cancelled)
        self.capabilities.require(case)
        graph = MechanismCompiler().compile(case, cut=cut)
        return _integrate(case, graph, cancelled=cancelled, start=start, progress=progress)


_native = NativeKinematics()
diagnose = _native.diagnose
solve = _native.solve
