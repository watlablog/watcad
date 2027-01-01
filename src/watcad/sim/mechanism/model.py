"""Solver-independent, unit-explicit rigid mechanism definitions.

Joints refer to two body-local markers. Their positive axes and order never
depend on the spanning tree chosen by a solver.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite, tau
from numbers import Integral, Real
from types import MappingProxyType
from uuid import uuid4
from weakref import WeakSet

import numpy as np

from . import frames


DOFS = MappingProxyType({
    "rigid": (), "revolute": ("rz",), "prismatic": ("z",),
    "cylindrical": ("z", "rz"), "universal": ("rx", "ry"),
    "spherical": ("rx", "ry", "rz"), "free": ("x", "y", "z", "rx", "ry", "rz"),
})

COUPLING_PARAMETERS = MappingProxyType({
    "gear": ("teeth1", "teeth2", "internal", "phase_rad"),
    "rack_and_pinion": ("radius_m", "sign", "offset_m"),
    "screw": ("lead_m", "sign", "offset_m"),
})


class MissingReferenceError(ValueError):
    """A mechanism element or Drive refers to an absent persistent ID."""


def _id():
    return str(uuid4())


def _name(value):
    if (not isinstance(value, str) or not value.isprintable() or not value.strip()
            or value != value.strip() or len(value) > 256):
        raise ValueError("Enter a non-empty name of at most 256 printable characters.")
    return value


def _number(value):
    if isinstance(value, Real) and not isinstance(value, bool):
        try:
            if isfinite(value):
                return float(value)
        except OverflowError:
            pass
    raise ValueError("Use a finite real number in the indicated units.")


def _find(records, item):
    key = getattr(item, "id", item)
    if isinstance(key, str):
        if key in records:
            return records[key]
        if isinstance(item, str):
            matches = [v for v in records.values() if v.name == key]
            if len(matches) == 1:
                return matches[0]
    raise MissingReferenceError(f"Missing or ambiguous mechanism reference: {key!r}.")


def _pose(matrix):
    # A read-only view with immutable backing also protects undo snapshots.
    matrix = np.asarray(matrix)
    if (matrix.shape != (4, 4) or matrix.dtype.kind not in "fiu" or not np.isfinite(matrix).all()
            or not np.array_equal(matrix[3], (0, 0, 0, 1))):
        raise ValueError("Use a finite 4 × 4 homogeneous transform.")
    matrix = matrix.astype(float, copy=False)
    r = matrix[:3, :3]
    if not np.allclose(r.T @ r, np.eye(3), atol=1e-10, rtol=0.) or np.linalg.det(r) <= 0.:
        raise ValueError("Use a right-handed orthonormal frame.")
    return np.frombuffer(matrix.tobytes()).reshape(4, 4)


@dataclass(frozen=True, eq=False)
class Body:
    id: str
    name: str
    pose: np.ndarray
    instance_id: str | None = None
    mass_kg: float | None = None
    center_m: tuple | None = None
    inertia_kg_m2: tuple | None = None


@dataclass(frozen=True, eq=False)
class Marker:
    id: str
    name: str
    body_id: str
    pose: np.ndarray


@dataclass(frozen=True)
class Joint:
    id: str
    name: str
    kind: str
    a: str
    b: str


@dataclass(frozen=True)
class Coupling:
    """sum(coefficient * coordinate) = offset, in radians or metres."""

    id: str
    name: str
    kind: str
    terms: tuple
    offset: float
    parameters: tuple


class _History:
    """A single atomic change to immutable definitions. Results stay outside undo."""

    _tracked = frozenset(("name", "id", "version"))

    def __init__(self, name):
        self.name, self.id, self.version = _name(name), _id(), _id()
        self._undo, self._redo = [], []

    def __setattr__(self, key, value):
        if key in self._tracked and key in vars(self):
            raise AttributeError(f"Use the editing API to change {key}.")
        super().__setattr__(key, value)

    def __delattr__(self, key):
        if key in self._tracked:
            raise AttributeError(f"Cannot delete {key}.")
        super().__delattr__(key)

    def _change(self, **updates):
        updates["version"] = _id()
        previous = self._apply(updates)
        self._undo.append(previous)
        self._redo.clear()

    def _apply(self, updates):
        previous = {key: getattr(self, key) for key in updates}
        vars(self).update(updates)
        try:
            self.validate()
        except Exception:
            vars(self).update(previous)
            raise
        return previous

    def _restore(self, source, target):
        if not source:
            return False
        target.append(self._apply(source[-1]))
        source.pop()
        return True

    def undo(self):
        return self._restore(self._undo, self._redo)

    def redo(self):
        return self._restore(self._redo, self._undo)

    def rename(self, name):
        if self.name != _name(name):
            self._change(name=name)


def _updated(records, *items):
    merged = dict(records)
    merged.update((item.id, item) for item in items)
    return MappingProxyType(merged)


class MechanismModel(_History):
    """Shared model in metres, radians and seconds. Ground is a fixed world body."""

    _tracked = _History._tracked.union(("bodies", "markers", "joints", "couplings"))

    def __init__(self, name="Mechanism.1"):
        super().__init__(name)
        ground = Body(_id(), "Ground", _pose(np.eye(4)))
        self._ground = ground.id
        self.bodies = _updated({}, ground)
        self.markers = self.joints = self.couplings = MappingProxyType({})
        self._studies = WeakSet()

    @property
    def ground(self):
        return self.bodies[self._ground]

    @property
    def affected_cases(self):
        """IDs and labels of cases referencing this model, for edit confirmation."""
        return tuple(sorted((study.id, study.name) for study in self._studies))

    def add_body(self, name, *, position_m=(0, 0, 0), quaternion=(0, 0, 0, 1),
                 instance_id=None, mass_kg=None, center_m=None, inertia_kg_m2=None):
        body = Body(_id(), _name(name), _pose(frames.pose(position_m, quaternion)),
                    instance_id, *_mass(mass_kg, center_m, inertia_kg_m2))
        self._change(bodies=_updated(self.bodies, body))
        return body

    def add_marker(self, name, body, *, position_m=(0, 0, 0), quaternion=(0, 0, 0, 1)):
        marker = Marker(_id(), _name(name), _find(self.bodies, body).id,
                        _pose(frames.pose(position_m, quaternion)))
        self._change(markers=_updated(self.markers, marker))
        return marker

    def _joint(self, kind, name, parent, child, *, origin_m=None, axis=None, x_axis=None,
               marker_a=None, marker_b=None):
        name = _name(name)
        a, b = _find(self.bodies, parent), _find(self.bodies, child)
        if a.id == b.id:
            raise ValueError("A joint needs two different bodies.")
        markers = self.markers
        if marker_a is not None or marker_b is not None:
            if any(value is not None for value in (origin_m, axis, x_axis)):
                raise ValueError("Use explicit joint markers or a world frame.")
            first, second = _find(markers, marker_a), _find(markers, marker_b)
            if first.body_id != a.id or second.body_id != b.id:
                raise ValueError("Joint markers must belong to the specified parent and child, in order.")
        else:
            frame = frames.joint_frame((0, 0, 0) if origin_m is None else origin_m,
                                       (0, 0, 1) if axis is None else axis, x_axis)
            first = Marker(_id(), _name(name + ".A"), a.id, _pose(frames.inverse(a.pose) @ frame))
            second = Marker(_id(), _name(name + ".B"), b.id, _pose(frames.inverse(b.pose) @ frame))
            markers = _updated(markers, first, second)
        joint = Joint(_id(), name, kind, first.id, second.id)
        self._change(joints=_updated(self.joints, joint), markers=markers)
        return joint

    def rigid(self, name, parent, child, **frame):
        return self._joint("rigid", name, parent, child, **frame)

    def revolute(self, name, parent, child, **frame):
        return self._joint("revolute", name, parent, child, **frame)

    def prismatic(self, name, parent, child, **frame):
        return self._joint("prismatic", name, parent, child, **frame)

    def cylindrical(self, name, parent, child, **frame):
        return self._joint("cylindrical", name, parent, child, **frame)

    def universal(self, name, parent, child, **frame):
        return self._joint("universal", name, parent, child, **frame)

    def spherical(self, name, parent, child, **frame):
        return self._joint("spherical", name, parent, child, **frame)

    def free(self, name, parent, child, **frame):
        return self._joint("free", name, parent, child, **frame)

    def _couple(self, name, kind, first, second, parameters):
        a, b = _find(self.joints, first), _find(self.joints, second)
        coupling = _coupling(_id(), name, kind, a, b, parameters)
        self._change(couplings=_updated(self.couplings, coupling))
        return coupling

    def gear(self, name, joint1, joint2, teeth1, teeth2, *, internal=False, phase_rad=0.):
        """theta2 = (+internal / -external) * teeth1 / teeth2 * theta1 + phase_rad."""
        return self._couple(name, "gear", joint1, joint2, (teeth1, teeth2, internal, phase_rad))

    def rack_and_pinion(self, name, rotation, translation, radius_m, *, sign=1, offset_m=0.):
        return self._couple(name, "rack_and_pinion", rotation, translation, (radius_m, sign, offset_m))

    def screw(self, name, rotation, translation, lead_m, *, sign=1, offset_m=0.):
        return self._couple(name, "screw", rotation, translation, (lead_m, sign, offset_m))

    def _element(self, item):
        uid = getattr(item, "id", item)
        for field in ("bodies", "markers", "joints", "couplings"):
            records = getattr(self, field)
            if isinstance(uid, str) and uid in records and uid != self._ground:
                return field, records[uid]
        raise ValueError("Select an existing mechanism element other than Ground by ID.")

    def edit(self, item, **changes):
        """Replace by ID. Body and joint frames are global; marker frames are local."""
        field, item = self._element(item)
        name = _name(changes.pop("name", item.name))
        edits = {}
        if isinstance(item, (Body, Marker)):
            t = item.pose.copy()
            if "position_m" in changes:
                t[:3, 3] = frames.vector(changes.pop("position_m"))
            if "quaternion" in changes:
                t[:3, :3] = frames.pose(quaternion=changes.pop("quaternion"))[:3, :3]
            updated = replace(item, name=name, pose=_pose(t))
            if isinstance(item, Body):
                mass, center, inertia = _mass(changes.pop("mass_kg", item.mass_kg),
                                              changes.pop("center_m", item.center_m),
                                              changes.pop("inertia_kg_m2", item.inertia_kg_m2))
                updated = replace(updated, mass_kg=mass, center_m=center, inertia_kg_m2=inertia,
                                  instance_id=changes.pop("instance_id", item.instance_id))
        elif isinstance(item, Joint):
            if changes.keys() & {"origin_m", "axis", "x_axis"}:
                if changes.keys() & {"marker_a", "marker_b"}:
                    raise ValueError("Choose new markers or change the joint frame.")
                edits["markers"] = self._move_frame(item, changes)
            a = _find(self.markers, changes.pop("marker_a", item.a))
            b = _find(self.markers, changes.pop("marker_b", item.b))
            updated = replace(item, name=name, a=a.id, b=b.id)
        else:
            names = COUPLING_PARAMETERS[item.kind]
            params = tuple(changes.pop(k, v) for k, v in zip(names, item.parameters))
            first = _find(self.joints, changes.pop("joint1", item.terms[1][0]))
            second = _find(self.joints, changes.pop("joint2", item.terms[0][0]))
            updated = _coupling(item.id, name, item.kind, first, second, params)
        if changes:
            raise ValueError("Unknown edit fields: " + ", ".join(changes))
        edits[field] = _updated(getattr(self, field), updated)
        self._change(**edits)
        return updated

    def _move_frame(self, joint, changes):
        endpoints = (joint.a, joint.b)
        if any(j.id != joint.id and (j.a in endpoints or j.b in endpoints) for j in self.joints.values()):
            raise ValueError("A marker is shared by another joint. Edit the marker or reassign it first.")
        a = self.markers[joint.a]
        current = self.bodies[a.body_id].pose @ a.pose
        origin = changes.pop("origin_m", current[:3, 3])
        x_axis = changes.pop("x_axis", None if "axis" in changes else current[:3, 0])
        target = frames.joint_frame(origin, changes.pop("axis", current[:3, 2]), x_axis)
        # Move both markers rigidly, preserving any initial travel or phase.
        shift = target @ frames.inverse(current)
        moved = []
        for uid in endpoints:
            marker = self.markers[uid]
            body = self.bodies[marker.body_id].pose
            moved.append(replace(marker, pose=_pose(frames.inverse(body) @ shift @ body @ marker.pose)))
        return _updated(self.markers, *moved)

    def delete(self, item):
        """Reject dangling dependencies. Remove referencing elements first."""
        field, item = self._element(item)
        remaining = dict(getattr(self, field))
        del remaining[item.id]
        self._change(**{field: MappingProxyType(remaining)})

    def kinematic_inputs(self):
        """Values used by motion solving, independent of presentation and mass."""
        return {
            "ground": self.ground.id,
            "bodies": {b.id: [b.instance_id, b.pose.tolist()] for b in self.bodies.values()},
            "markers": {x.id: [x.body_id, x.pose.tolist()] for x in self.markers.values()},
            "joints": {j.id: [j.kind, j.a, j.b] for j in self.joints.values()},
            "couplings": {c.id: [c.kind, c.terms, c.offset] for c in self.couplings.values()},
        }

    def _fork(self, name):
        target = MechanismModel(self.name + " Copy" if name is None else name)
        ids = {k: _id() for records in (self.bodies, self.markers, self.joints,
                                        self.couplings) for k in records}
        target._ground = ids[self._ground]
        bodies = _updated({}, *(replace(b, id=ids[b.id]) for b in self.bodies.values()))
        markers = _updated({}, *(replace(x, id=ids[x.id], body_id=ids[x.body_id])
                                 for x in self.markers.values()))
        joints = _updated({}, *(replace(j, id=ids[j.id], a=ids[j.a], b=ids[j.b])
                                for j in self.joints.values()))
        couplings = _updated({}, *(replace(c, id=ids[c.id], terms=tuple(
            (ids[j], key, scale) for j, key, scale in c.terms)) for c in self.couplings.values()))
        target._apply(dict(bodies=bodies, markers=markers, joints=joints, couplings=couplings))
        return target, ids

    def duplicate(self, name=None):
        return self._fork(name)[0]

    def validate(self):
        if self._ground not in self.bodies:
            raise MissingReferenceError("Restore the Ground body.")
        instances = set()
        for body in self.bodies.values():
            if body.instance_id is not None:
                if _name(body.instance_id) in instances:
                    raise ValueError("A Product instance cannot be assigned to multiple rigid bodies.")
                instances.add(body.instance_id)
        for marker in self.markers.values():
            if marker.body_id not in self.bodies:
                raise MissingReferenceError("Missing body for " + marker.name)
        for joint in self.joints.values():
            if joint.a not in self.markers or joint.b not in self.markers:
                raise MissingReferenceError("Missing marker for " + joint.name)
            if joint.kind not in DOFS or self.markers[joint.a].body_id == self.markers[joint.b].body_id:
                raise ValueError("Invalid joint for " + joint.name)
        for coupling in self.couplings.values():
            if any(uid not in self.joints for uid, _, _ in coupling.terms):
                raise MissingReferenceError("Missing joint for " + coupling.name)
            if coupling.kind not in COUPLING_PARAMETERS or any(
                    dof not in DOFS[self.joints[uid].kind] for uid, dof, _ in coupling.terms):
                raise ValueError("Invalid coupling for " + coupling.name)
        for study in self._studies:
            study.validate()


def _mass(mass, center, inertia):
    if mass is not None:
        mass = _number(mass)
        if mass < 0:
            raise ValueError("Mass cannot be negative.")
    if center is not None:
        center = tuple(map(_number, center))
        if len(center) != 3:
            raise ValueError("Enter three centre-of-mass coordinates in metres.")
    if inertia is not None:
        matrix = np.asarray(inertia)
        if (matrix.shape != (3, 3) or matrix.dtype.kind not in "fiu" or not np.isfinite(matrix).all()
                or not np.array_equal(matrix, matrix.T) or np.linalg.eigvalsh(matrix)[0] < 0):
            raise ValueError("Enter a symmetric positive-semidefinite inertia tensor in kg m².")
        inertia = tuple(tuple(map(float, row)) for row in matrix)
    return mass, center, inertia


def _coupling(uid, name, kind, first, second, parameters):
    if kind == "gear":
        n1, n2, internal, offset = parameters
        if (type(internal) is not bool or any(not isinstance(n, Integral) or isinstance(n, bool)
                                              or n < 1 for n in (n1, n2))):
            raise ValueError("Use positive integer tooth counts and a Boolean internal flag.")
        params = (int(n1), int(n2), internal, _number(offset))
        ratio, dof = (1 if internal else -1) * _number(n1) / _number(n2), "rz"
    elif kind in ("rack_and_pinion", "screw"):
        distance, sign, offset = map(_number, parameters)
        if distance <= 0 or sign not in (-1., 1.):
            raise ValueError("Use a positive radius/lead and a sign of +1 or -1.")
        params = (distance, sign, offset)
        ratio, dof = sign * distance / (tau if kind == "screw" else 1.), "z"
    else:
        raise ValueError("Unsupported coupling.")
    if not isfinite(ratio) or not ratio:
        raise ValueError("Use a finite nonzero transmission ratio.")
    if ((first.id == second.id and dof == "rz") or "rz" not in DOFS[first.kind] or dof not in DOFS[second.kind]
            or first.kind in ("free", "spherical") or second.kind == "free"
            or (dof == "rz" and second.kind == "spherical")):
        raise ValueError("Select distinct compatible scalar coordinates.")
    terms = ((second.id, dof, 1.), (first.id, "rz", -ratio))
    return Coupling(uid, _name(name), kind, terms, params[-1], params)
