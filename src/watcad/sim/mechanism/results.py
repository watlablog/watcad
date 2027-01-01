"""Read-only SI histories. Body and marker vectors are world components by default."""
from dataclasses import dataclass
from datetime import datetime, timezone
from types import MappingProxyType

import numpy as np
from scipy.spatial.transform import Rotation

from .model import _find


def _array(data):
    result = np.asarray(data, dtype=float)
    if not np.isfinite(result).all():
        raise ValueError("Non-finite kinematic result.")
    return np.frombuffer(result.tobytes(), dtype=result.dtype).reshape(result.shape)


def _align_signs(q):
    flip = np.sum(q[:-1] * q[1:], axis=1) < 0
    q[1:] *= np.cumprod(np.where(flip, -1, 1))[:, None]


def _continuous(matrices):
    q = Rotation.from_matrix(matrices).as_quat()
    _align_signs(q)
    return _array(q)


def _apply(r, vectors):
    return np.einsum("nij,nj->ni", r, vectors)


@dataclass(frozen=True)
class FrameResult:
    position: np.ndarray
    quaternion: np.ndarray
    velocity: np.ndarray
    acceleration: np.ndarray
    angular_velocity: np.ndarray
    angular_acceleration: np.ndarray
    relative_to: str = "World"
    expressed_in: str = "World"
    _displacement: np.ndarray | None = None

    @property
    def displacement(self):
        # The initial position is subtracted in the observer's coordinate
        # system before re-expression in another set of axes.
        if self._displacement is not None:
            return self._displacement
        return _array(self.position - self.position[0])

    @property
    def rotation(self):
        return Rotation.from_quat(self.quaternion).as_matrix()

    def offset(self, local):
        r = self.rotation
        d = r @ local[:3, 3]
        w, alpha = self.angular_velocity, self.angular_acceleration
        tangent = np.cross(w, d)
        return FrameResult(_array(self.position + d), _continuous(r @ local[:3, :3]),
                           _array(self.velocity + tangent),
                           _array(self.acceleration + np.cross(alpha, d) + np.cross(w, tangent)),
                           w, alpha)

    def observed(self, origin, axes, relative_to, expressed_in):
        p, v, a = self.position, self.velocity, self.acceleration
        w, alpha, rot = self.angular_velocity, self.angular_acceleration, self.rotation
        displacement = self.displacement
        if origin is not None:
            p = p - origin.position
            u, beta = origin.angular_velocity, origin.angular_acceleration
            v = v - origin.velocity - np.cross(u, p)
            a = (a - origin.acceleration - np.cross(beta, p)
                 - np.cross(u, np.cross(u, p)) - 2 * np.cross(u, v))
            w = w - u
            alpha = alpha - beta - np.cross(u, w)
            reference = origin.rotation
            displacement = p - reference @ (reference[0].T @ p[0])
        if axes is not None:
            rt = axes.rotation.transpose(0, 2, 1)
            p, v, a, w, alpha, displacement = (
                _apply(rt, value) for value in (p, v, a, w, alpha, displacement))
            rot = rt @ rot
        return FrameResult(_array(p), _continuous(rot), _array(v), _array(a), _array(w),
                           _array(alpha), relative_to, expressed_in, _array(displacement))


@dataclass(frozen=True)
class JointResult:
    kind: str
    q: np.ndarray
    v: np.ndarray
    a: np.ndarray

    def _angular(self, data, *, angle=False):
        if self.kind in ("revolute", "cylindrical"):
            return data[:, -1]
        if self.kind == "universal":
            return data
        if self.kind in ("free", "spherical") and not angle:
            return data[:, -3:]
        raise ValueError("This joint has no scalar angular coordinate. Use q for orientation.")

    def _linear(self, data):
        if self.kind in ("prismatic", "cylindrical"):
            return data[:, 0]
        if self.kind == "free":
            return data[:, :3]
        raise ValueError("This joint has no translation.")

    @property
    def angle(self):
        return self._angular(self.q, angle=True)

    @property
    def angular_velocity(self):
        return self._angular(self.v)

    @property
    def angular_acceleration(self):
        return self._angular(self.a)

    @property
    def displacement(self):
        position = self._linear(self.q)
        return _array(position - position[0])

    @property
    def velocity(self):
        return self._linear(self.v)

    @property
    def acceleration(self):
        return self._linear(self.a)


class KinematicsResult:
    units = MappingProxyType(dict(time="s", position="m", displacement="m", angle="rad",
                                  velocity="m/s", acceleration="m/s²", angular_velocity="rad/s",
                                  angular_acceleration="rad/s²", quaternion="1"))

    def __init__(self, graph, frames, diagnostics, provenance):
        self.time = _array([f.time for f in frames])
        self.diagnostics = tuple(diagnostics)
        self.provenance = MappingProxyType(dict(provenance, created=datetime.now(timezone.utc).isoformat()))
        self._bodies, self._markers, self._joints = graph.bodies, graph.markers, graph.joints
        self._motion, self._coordinates = {}, {}
        for uid in self._bodies:
            states = [f.poses[uid] for f in frames]
            self._motion[uid] = FrameResult(
                _array([s.p for s in states]), _continuous([s.r for s in states]),
                _array([s.linear @ f.v for s, f in zip(states, frames)]),
                _array([s.linear @ f.a + s.bias for s, f in zip(states, frames)]),
                _array([s.angular @ f.v for s, f in zip(states, frames)]),
                _array([s.angular @ f.a + s.spin for s, f in zip(states, frames)]))
        for uid, e in graph.edges.items():
            q = np.array([f.q[e.qs] for f in frames])
            if e.ball:
                _align_signs(q[:, -4:])
            self._coordinates[uid] = JointResult(e.kind, _array(q),
                _array([f.v[e.vs] for f in frames]), _array([f.a[e.vs] for f in frames]))

    @property
    def bodies(self):
        """Definitions as solved, even if the live mechanism has since changed."""
        return tuple(self._bodies.values())

    @property
    def joints(self):
        return tuple(self._joints.values())

    @property
    def markers(self):
        return tuple(self._markers.values())

    def body(self, name):
        return self._motion[_find(self._bodies, name).id]

    def joint(self, name):
        return self._coordinates[_find(self._joints, name).id]

    def _frame(self, name):
        frame = _find({**self._markers, **self._bodies}, name)
        if frame.id in self._bodies:
            return self.body(frame), frame.id
        return self.marker(frame), frame.id

    def marker(self, name, *, relative_to=None, expressed_in=None):
        m = _find(self._markers, name)
        state = self._motion[m.body_id].offset(m.pose)
        if relative_to is None and expressed_in is None:
            return state
        origin, observer = (None, "World") if relative_to is None else self._frame(relative_to)
        axes, basis = (origin, observer) if expressed_in is None else self._frame(expressed_in)
        return state.observed(origin, axes, observer, basis)
