"""Inert mechanism definitions and SI histories shared by .watSim and scripts.

Each mechanism revision is written once. Successful results reference the
actual solved revision, even after a fork or a failed rerun.
The caller stores the numeric arrays separately, never as pickle or JSON.
"""
from copy import copy, deepcopy
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from itertools import islice
from types import MappingProxyType

import numpy as np

from ...product import _check_target
from .diagnostics import ANGLE_TOL, POS_TOL, Diagnostic
from .kinematics import _schedule
from .model import DOFS, _name, _number, _updated
from .product import Pick
from .results import FrameResult, JointResult, KinematicsResult, _array
from .session import MechanismSession
from .specification import (_fields, _read_case, _read_model, _reference, _uuid,
                            case_spec, model_spec, validate_spec)

_MOTION = ("position", "quaternion", "velocity", "acceleration", "angular_velocity", "angular_acceleration")
_WARNINGS = ("Redundant Constraint", "Redundant Drive")
_HISTORY_BLOCK = 1_000_000


def _list(data):
    if type(data) is not list or len(data) > 10_000:
        raise ValueError("Expected a list of mechanism records.")
    return data


def _mapping(data):
    if type(data) is not dict or len(data) > 10_000:
        raise ValueError("Expected a mechanism reference map.")
    return data


def _vector(data):
    if len(_list(data)) != 3:
        raise ValueError("Expected a 3D vector.")
    return tuple(map(_number, data))


def _bindings(items):
    # Preserve the reference JSON verbatim. Pick equality includes the
    # selection path and must not depend on envelope key sorting.
    return {k: dict(instance_id=p.instance_id, kind=p.kind, origin_m=list(p.origin_m),
                    axis=None if p.axis is None else list(p.axis), reference=p._reference)
            for k, p in items}


def _read_bindings(records, model=None):
    links = {}
    for uid, row in _mapping(records).items():
        _uuid(uid)
        if model is not None:
            _reference(model.markers, uid)
        _fields(row, ("instance_id", "kind", "origin_m", "axis", "reference"))
        kind = row["kind"]
        axis = None if row["axis"] is None else _vector(row["axis"])
        if (kind not in ("line", "cylinder", "plane", "point", "sphere")
                or (axis is None) != (kind in ("point", "sphere"))
                or axis is not None and abs(np.linalg.norm(axis) - 1.) > 1.e-8
                or type(row["reference"]) is not str):
            raise ValueError("Invalid geometry binding.")
        pick = Pick(_name(row["instance_id"]), kind, _vector(row["origin_m"]), axis, row["reference"])
        target = pick.target
        if type(target) is not dict:
            raise ValueError("Invalid geometry selection.")
        node = _name(target.get("node"))
        _check_target(target, {node}, {node}, lock=False)
        links[uid] = pick
    return links


def _key(key):
    fingerprint, signatures, links = key
    return dict(fingerprint=fingerprint, signatures=list(signatures), bindings=_bindings(links))


def _read_key(data):
    _fields(data, ("fingerprint", "signatures", "bindings"))
    return (_name(data["fingerprint"]), tuple(map(_name, _list(data["signatures"]))),
            tuple(sorted(_read_bindings(data["bindings"]).items())))


def _provenance(data, case):
    expected = dict(case_id=case.id, case_version=case.version, mechanism_id=case.model.id,
                    mechanism_version=case.model.version, input_key=case.fingerprint(),
                    solver="Native Kinematics", version="1")
    _fields(data, (*expected, "calculation_s", "created"))
    if (any(data[k] != v for k, v in expected.items()) or _number(data["calculation_s"]) < 0.
            or datetime.fromisoformat(_name(data["created"])).tzinfo is None):
        raise ValueError("Kinematics result does not match its solved inputs.")
    return MappingProxyType(data.copy())


def _diagnostics(log):
    # Successful steps have rank == nv and remaining_dof == 0. Store the
    # independent fields only; history holds the varying Newton residuals.
    rows = np.empty((len(log), 8))
    for i, d in enumerate(log):
        flags = sum(1 << _WARNINGS.index(w) for w in d.warnings)
        rows[i] = (d.time, d.step_s, d.mechanism_rank, d.condition, d.position_residual_m,
                   d.angle_residual_rad, flags, d.iterations)
    yield "steps", _array(rows)
    history = (x for d in log for x in d.history)
    count = sum(len(d.history) for d in log)
    for start in range(0, count, _HISTORY_BLOCK):
        size = min(count - start, _HISTORY_BLOCK)
        yield f"residuals_{start}", _array(np.fromiter(islice(history, size), dtype=float, count=size))


def _read_diagnostics(n, read, time, nv):
    if type(n) is not int or not len(time) <= n <= 1_000_000:
        raise ValueError("Invalid kinematics step count.")
    rows = read("steps", (n, 8))
    t, dt, ranks, condition, pos, angle, flags, iterations = rows.T
    if (t[0] != time[0] or t[-1] != time[-1] or dt[0] != 0. or np.any(np.diff(t) <= 0.)
            or not np.array_equal(t[np.searchsorted(t, time)], time)
            or np.any(abs(np.diff(t) - dt[1:]) > abs(np.spacing(t[1:])) + abs(np.spacing(t[:-1])))
            or np.any(rows[:, (1, 2, 4, 5, 6, 7)] < 0.) or np.any(condition < 1.)
            or np.any(pos > POS_TOL) or np.any(angle > ANGLE_TOL)
            or np.any(ranks > nv) or np.any(flags > 3) or np.any(iterations > 30)
            or any(np.any(a != np.floor(a)) for a in (ranks, flags, iterations))):
        raise ValueError("Invalid kinematics step diagnostics.")
    count = int(iterations.sum()) + n
    blocks = [read(f"residuals_{i}", (min(_HISTORY_BLOCK, count-i),))
              for i in range(0, count, _HISTORY_BLOCK)]
    if any(np.any(a < 0.) for a in blocks):
        raise ValueError("Invalid kinematic residual.")
    residuals = (float(x) for a in blocks for x in a)
    for at, step, rank, cond, p, a, mask, it in rows:
        yield Diagnostic("Ready", float(at), step_s=float(step), iterations=int(it), rank=nv,
                         mechanism_rank=int(rank), condition=float(cond), position_residual_m=float(p),
                         angle_residual_rad=float(a), mechanism_dof=nv-int(rank),
                         warnings=tuple(s for i, s in enumerate(_WARNINGS) if int(mask) & (1 << i)),
                         history=tuple(next(residuals) for _ in range(int(it)+1)))


def pack_result(result):
    """Return JSON metadata and read-only arrays for one published result."""
    prefix = result.provenance["case_id"] + "_"
    arrays = {prefix + "time": result.time}
    for uid, frame in result._motion.items():
        for field in _MOTION:
            arrays[f"{prefix}{uid}_{field}"] = getattr(frame, field)
    for uid, joint in result._coordinates.items():
        if joint.kind != "rigid":
            for field in ("q", "v", "a"):
                arrays[f"{prefix}{uid}_{field}"] = getattr(joint, field)
    for name, array in _diagnostics(result.diagnostics):
        arrays[prefix + name] = array
    return dict(inputs=deepcopy(result._inputs), provenance=dict(result.provenance),
                steps=len(result.diagnostics),
                digests={k: sha256(a).hexdigest() for k, a in arrays.items()}), arrays


def _quaternions(q):
    if np.any(abs(np.linalg.norm(q, axis=1) - 1.) > 1.e-10):
        raise ValueError("Expected normalized quaternions.")


def _unpack(data, arrays, uid, *, revisions=None):
    _fields(data, ("inputs", "provenance", "steps", "digests"))
    inputs = data["inputs"]
    if revisions is not None:
        provenance = data["provenance"]
        key = _uuid(provenance["mechanism_id"]), _uuid(provenance["mechanism_version"])
        if key not in revisions or "mechanism" in inputs:
            raise ValueError("Missing or ambiguous solved mechanism revision.")
        inputs = dict(inputs, mechanism=revisions[key])
    case = validate_spec(inputs)
    if case.id != uid or type(data["digests"]) is not dict:
        raise ValueError("Invalid owner of a kinematics result.")
    digests = data["digests"].copy()

    def read(name, shape):
        key = f"{uid}_{name}"
        a = arrays.pop(key, None)
        if (not isinstance(a, np.ndarray) or a.shape != shape or a.dtype != np.float64
                or not a.flags.c_contiguous or sha256(a).hexdigest() != digests.pop(key, None)):
            raise ValueError(f"Missing or invalid kinematics result array: {name}.")
        return _array(a)

    # Do not rebuild a compiler graph, integrate or evaluate scripts on load.
    model = case.model
    result = KinematicsResult.__new__(KinematicsResult)
    result._inputs = case.to_spec()
    result.provenance = _provenance(data["provenance"], case)
    times = _schedule(case)
    n = len(times)
    result.time = read("time", (n,))
    if not np.array_equal(times, result.time):
        raise ValueError("Kinematics result times do not match the solved study.")
    result._bodies, result._markers, result._joints = model.bodies, model.markers, model.joints
    result._motion, result._coordinates = {}, {}
    for body in model.bodies:
        frame = FrameResult(*(read(f"{body}_{field}", (n, 4 if field == "quaternion" else 3))
                              for field in _MOTION))
        _quaternions(frame.quaternion)
        result._motion[body] = frame
    nv = 0
    for joint in model.joints.values():
        count = len(DOFS[joint.kind])
        nv += count
        ball = joint.kind in ("free", "spherical")
        motion = JointResult(joint.kind, *(
            read(f"{joint.id}_{field}", (n, count + int(ball and field == "q")))
            if count else _array(np.empty((n, 0))) for field in ("q", "v", "a")))
        if ball:
            _quaternions(motion.q[:, -4:])
        result._coordinates[joint.id] = motion
    result.diagnostics = tuple(_read_diagnostics(data["steps"], read, times, nv))
    if digests:
        raise ValueError("Unexpected kinematics result fields.")
    return result


def unpack_result(metadata, arrays):
    """Restore one result, without aliasing any of the supplied arrays."""
    try:
        remaining = dict(arrays)
        result = _unpack(metadata, remaining, _uuid(metadata["provenance"]["case_id"]))
    except (TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid kinematics result data.") from exc
    if remaining:
        raise ValueError("Unexpected kinematics result arrays.")
    return result


def encode(session):
    """Return definitions and numeric histories. Scripts and reports belong to the envelope."""
    arrays, results = {}, {}
    mechanisms = [model_spec(m) for m in session.models.values()]
    revisions = {(m["id"], m["version"]): m for m in mechanisms}
    historical = []
    for uid in session.studies:
        if uid not in session._results:
            continue
        result, key, error, failed = session._results[uid]
        row = {}
        if result is not None:
            row["solution"], values = pack_result(result)
            model = row["solution"]["inputs"].pop("mechanism")
            version = model["id"], model["version"]
            if version not in revisions:
                historical.append(model)
                revisions[version] = model
            elif revisions[version] != model:
                raise ValueError("Conflicting definitions for the same mechanism revision.")
            row["key"] = _key(key)
            arrays.update(values)
        if failed is not None:
            row.update(error=error, failed=_key(failed))
        results[uid] = row
    return dict(schema=1, units="SI", product=session._requires_source,
                signatures=session._signatures(), active_id=session.active_id,
                mechanisms=mechanisms, historical=historical,
                cases=[case_spec(c) for c in session.studies.values()],
                bindings={uid: _bindings(links.items()) for uid, links in session._state.links.items()},
                results=results), arrays


def _restore(data, arrays):
    _fields(data, ("schema", "units", "product", "signatures", "active_id", "mechanisms",
                   "historical", "cases", "bindings", "results"))
    if (type(data["schema"]) is not int or data["schema"] != 1 or data["units"] != "SI"
            or type(data["product"]) is not bool):
        raise ValueError("Expected SI mechanism definitions, version 1.")
    session = MechanismSession()
    session._requires_source = data["product"]
    state = session._state
    seen = set()
    revisions = {}
    for record in _list(data["mechanisms"]):
        model = _read_model(record, seen)
        state.models[model.id] = model
        revisions[model.id, model.version] = record
    for record in _list(data["historical"]):
        key = _uuid(record["id"]), _uuid(record["version"])
        if key in revisions:
            raise ValueError("Duplicate historical mechanism revision.")
        revisions[key] = record
    for record in _list(data["cases"]):
        model = _reference(state.models, record["mechanism_id"])
        case = _read_case(record, model, seen)
        state.studies[case.id] = case
    if state.studies or data["active_id"] is not None:
        state.active_id = _reference(state.studies, data["active_id"]).id
    for uid, bindings in _fields(data["bindings"], state.models).items():
        state.links[uid] = _read_bindings(bindings, state.models[uid])
    state.validate()
    session._offline_signatures = {_name(k): _name(v) for k, v in _mapping(data["signatures"]).items()}
    if (session._signatures() != session._offline_signatures
            or not session._requires_source and session._offline_signatures):
        raise ValueError("Invalid Product occurrence signatures.")

    remaining, used = dict(arrays), set()
    for uid, row in _mapping(data["results"]).items():
        _reference(state.studies, uid)
        if not row:
            raise ValueError("Empty kinematics result record.")
        fields = ("solution", "key") if "solution" in row else ()
        _fields(row, (*fields, "error", "failed") if "error" in row else fields)
        key = result = error = failed = None
        if "solution" in row:
            result = _unpack(row["solution"], remaining, uid, revisions=revisions)
            used.add((result.provenance["mechanism_id"], result.provenance["mechanism_version"]))
            key = _read_key(row["key"])
            linked = sum(b.instance_id is not None for b in result.bodies)
            if (key[0] != result.provenance["input_key"]
                    or len(key[1]) != (linked if session._requires_source else 0)
                    or any(k not in result._markers
                           or result._bodies[result._markers[k].body_id].instance_id != pick.instance_id
                           for k, pick in key[2])):
                raise ValueError("Invalid kinematics result references.")
        if "error" in row:
            error, failed = row["error"], _read_key(row["failed"])
            if type(error) is not str or len(error) > 65536:
                raise ValueError("Invalid kinematics error.")
        session._results[uid] = result, key, error, failed
    if remaining:
        raise ValueError("Unexpected kinematics result arrays.")
    if any((m["id"], m["version"]) not in used for m in data["historical"]):
        raise ValueError("Unused historical mechanism revision.")
    session._activate(state)
    session.mark_saved()
    return session


def decode(definitions, arrays, source=None):
    """Attach only after reading all stored inputs, results and saved identities."""
    try:
        session = _restore(definitions, arrays)
    except (TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid mechanism or kinematics result data.") from exc
    if source is not None:
        session.refresh(source)
    return session


def remap(session, source, mapping):
    """Copy a session onto the verified occurrences of an independent Product copy.

    The original and the copy keep all internal IDs. Only occurrence IDs
    depend on the Product's identity. Identical geometry alone must never
    redirect a reference to another instance of a repeated Part.
    """
    previous = session.source
    if previous is None or source is None or len(set(mapping.values())) != len(mapping):
        raise ValueError("Save As requires distinct, verified Product occurrences.")
    old, new = previous.occurrences, source.occurrences
    for uid, other in mapping.items():
        a, b = old.get(uid), new.get(other)
        if (a is None or b is None or (a.node, a.path, a.revision, a.position_m, a.quaternion)
                != (b.node, b.path, b.revision, b.position_m, b.quaternion)):
            raise ValueError("A Product occurrence changed before Save As. Update the Product first.")
    if session._signatures().keys() - mapping.keys():
        raise ValueError("Not all mechanism occurrences were mapped for Save As.")

    # Keep unresolved links unresolved, including those reachable only via
    # Undo and solved inputs for occurrences since deleted from the assembly.
    signatures = {old[uid].signature: new[other].signature for uid, other in mapping.items()}

    def redirect(pick):
        return replace(pick, instance_id=mapping.get(pick.instance_id, pick.instance_id))

    def redirect_bodies(model):
        changed = [replace(b, instance_id=mapping[b.instance_id])
                   for b in model.bodies.values() if b.instance_id in mapping]
        model._apply(dict(bodies=_updated(model.bodies, *changed)))

    def redirected(key, fingerprint):
        return (fingerprint, tuple(signatures.get(v, v) for v in key[1]),
                tuple((uid, redirect(pick)) for uid, pick in key[2]))

    target = session.detached()
    failures = {}
    for state in (target._state, *target._undo, *target._redo):
        affected = [case for uid, case in state.studies.items() if uid in target._results
                    and (failure := target._results[uid][3]) and case.fingerprint() == failure[0]]
        for model in state.models.values():
            redirect_bodies(model)
            state.links[model.id] = {uid: redirect(p) for uid, p in state.links[model.id].items()}
        failures.update((case.id, case.fingerprint()) for case in affected)

    for uid, (result, key, error, failed) in target._results.items():
        if result is not None:
            solved = validate_spec(result._inputs)
            redirect_bodies(solved.model)
            result = copy(result)
            result._inputs = solved.to_spec()
            result._bodies = solved.model.bodies
            key = redirected(key, solved.fingerprint())
            result.provenance = MappingProxyType(dict(result.provenance, input_key=key[0]))
        if failed:
            failed = redirected(failed, failures.get(uid, failed[0]))
        target._results[uid] = result, key, error, failed
    target._source = source
    target._activate(target._state)
    for uid in target.studies:
        if target.status(uid) == "Up to date" and session.status(uid) != "Up to date":
            raise ValueError("Cannot verify the saved result against the copied Product.")
    return target
