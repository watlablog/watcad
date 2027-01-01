"""Compile a graph into a spanning tree and six-equation loop closures.

A cut joint retains its own coordinates. Its closure compares the two poses
of the same marker; no driven or coupled coordinate is lost at the cut.
"""
from collections import deque
from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation

from .diagnostics import Diagnostic, MechanismError, ANGLE_TOL, POS_TOL
from .frames import FrameMotion, inverse, rotate, skew, difference, log_jacobian
from .model import DOFS, MissingReferenceError

_X, _Y, _Z = np.eye(3)


@dataclass
class Edge:
    uid: str
    name: str
    kind: str
    parent: str
    child: str
    first: np.ndarray
    second: np.ndarray
    qs: slice
    vs: slice
    reverse: bool = False

    @property
    def ball(self):
        return self.kind in ("free", "spherical")

    def initial(self, t):
        """Coordinates allowed by each joint; caller checks the full transform."""
        r, p = t[:3, :3], t[:3, 3]
        if self.ball:
            quat = Rotation.from_matrix(r).as_quat()
            return np.r_[p, quat] if self.kind == "free" else quat
        if self.kind == "universal":
            return [np.arctan2(r[2, 1], r[1, 1]), np.arctan2(r[0, 2], r[0, 0])]
        values = {"z": p[2], "rz": np.arctan2(r[1, 0], r[0, 0])}
        return [values[d] for d in DOFS[self.kind]]

    def motion(self, q, n, v=None):
        xyz, r, alpha = np.zeros(3), np.eye(3), np.zeros(3)
        linear, angular = np.zeros((3, n)), np.zeros((3, n))
        x = q[self.qs]
        i = self.vs.start
        if self.kind == "free":
            xyz = x[:3]
            linear[:, i:i+3] = np.eye(3)
            i += 3
        if self.ball:
            r = Rotation.from_quat(x[-4:]).as_matrix()
            angular[:, i:i+3] = np.eye(3)
        elif self.kind == "universal":
            rx = Rotation.from_rotvec(_X * x[0]).as_matrix()
            r = rx @ Rotation.from_rotvec(_Y * x[1]).as_matrix()
            angular[:, i] = _X
            angular[:, i+1] = rx[:, 1]
            if v is not None:
                alpha = skew(_X) @ rx[:, 1] * v[i] * v[i+1]
        else:
            if self.kind in ("prismatic", "cylindrical"):
                xyz = _Z * x[0]
                linear[:, i] = _Z
                i += 1
            if self.kind in ("revolute", "cylindrical"):
                r = Rotation.from_rotvec(_Z * x[-1]).as_matrix()
                angular[:, i] = _Z
        return FrameMotion(r, xyz, linear, angular, np.zeros(3), alpha)


class Equations:
    """World-frame residuals, velocity Jacobians and acceleration right sides."""
    def __init__(self, n, bodies):
        self.bodies = bodies
        self.rows, self.angular, self.labels = [], [], []
        self.n = n

    def add(self, name, angular, residual, jac, rate=0., accel=0.):
        self.rows.append((residual, jac, rate, accel))
        self.angular.append(angular)
        self.labels.append(name)

    def block(self, name, angular, residual, jac, rate, accel):
        for value, row, vel, a in zip(residual, jac, rate, accel):
            self.add(name, angular, value, row, vel, a)

    def finish(self, scale, units):
        self.is_angle = np.asarray(self.angular, dtype=bool)
        self.row_scale = np.where(self.is_angle, 1., 1. / scale)
        self.phi = np.array([r[0] for r in self.rows], dtype=float)
        self.jac = (np.array([r[1] for r in self.rows]) if self.rows
                    else np.empty((0, self.n)))
        self.matrix = self.row_scale[:, None] * self.jac * units
        self.rate = np.array([r[2] for r in self.rows])
        self.accel = np.array([r[3] for r in self.rows])
        self.error = self.row_scale * self.phi
        self.max_error = float(np.max(abs(self.error), initial=0))
        self.linear_error = float(np.max(abs(self.phi[~self.is_angle]), initial=0))
        self.angular_error = float(np.max(abs(self.phi[self.is_angle]), initial=0))
        return self


class CompiledMechanism:
    def __init__(self, case, *, cut=()):
        model = case.model
        self.ground = model.ground.id
        self.start = case.start_s
        self.edges, self.joints, self.loops, self.tree = {}, {}, [], []
        self.q0, lengths = [], []
        self.units = []
        self.bodies, self.markers = dict(model.bodies), dict(model.markers)
        self.dof = {}
        for uid, joint in model.joints.items():
            a, b = model.markers[joint.a], model.markers[joint.b]
            nq, nv = len(self.q0), len(self.units)
            labels = DOFS[joint.kind]
            extra = int(joint.kind in ("spherical", "free"))
            edge = Edge(uid, joint.name, joint.kind, a.body_id, b.body_id, a.pose, b.pose,
                        slice(nq, nq + len(labels) + extra), slice(nv, nv + len(labels)))
            self.edges[uid] = edge
            self.joints[uid] = joint
            ta = model.bodies[a.body_id].pose @ a.pose
            tb = model.bodies[b.body_id].pose @ b.pose
            rel = inverse(ta) @ tb
            self.q0.extend(edge.initial(rel))
            lengths.append(np.linalg.norm(rel[:3, 3]))
            for marker in (a, b):
                if marker.body_id != self.ground:
                    lengths.append(np.linalg.norm(marker.pose[:3, 3]))
            for k, key in enumerate(labels):
                self.dof[uid, key] = (nq+k, nv+k)
                self.units.append(key.startswith("r"))

        self.q0 = np.array(self.q0, dtype=float)
        self.nv = len(self.units)
        self.nq = len(self.q0)
        # Bound the dense Jacobians and SVD working set before allocating
        # body Jacobians or one dense row per coupling. Diagnostics use these too.
        constraints = (6 * max(0, len(self.edges) + 1 - len(self.bodies))
                       + len(model.couplings) + sum(len(d.rates) for d in case.drives.values()))
        workspace = 8 * self.nv * (12 * len(self.bodies) + 12 * constraints + 4 * self.nv)
        if workspace > 256 * 1024**2:
            raise ValueError("Dense kinematics would exceed the memory budget. Reduce the mechanism size.")
        self.scale = max((d for d in lengths if d > 1.e-12), default=1.)
        self.rotational = np.asarray(self.units, dtype=bool)
        self.rotation_indices = np.array([
            i for e in self.edges.values() if not e.ball
            for i, key in enumerate(DOFS[e.kind], e.qs.start) if key.startswith("r")
        ], dtype=int)
        self.units = np.where(self.units, 1., self.scale)
        self.ground_motion = FrameMotion.fixed(np.eye(4), self.nv)
        for e in self.edges.values():
            a = self.bodies[e.parent].pose @ e.first
            b = self.bodies[e.child].pose @ e.second
            delta = inverse(a) @ b
            allowed = e.motion(self.q0, self.nv)
            pos = float(np.linalg.norm(allowed.p - delta[:3, 3]))
            ang = float(Rotation.from_matrix(allowed.r.T @ delta[:3, :3]).magnitude())
            if pos > POS_TOL or ang > ANGLE_TOL:
                raise MechanismError(Diagnostic("Inconsistent Constraint", self.start,
                    f"Check the initial joint frames of {e.name}: {pos:g} m, {ang:g} rad.",
                    (e.name,), position_residual_m=pos, angle_residual_rad=ang))
        cut = {getattr(item, "id", item) for item in cut}
        if cut - self.edges.keys():
            raise MissingReferenceError("Identify each cut by a joint or its persistent ID.")
        self._traverse(cut)
        self.couplings = []
        for c in model.couplings.values():
            row = np.zeros(self.nv)
            positions = []
            for uid, dof, factor in c.terms:
                qi, vi = self.dof[uid, dof]
                row[vi] += factor
                positions.append((qi, factor))
            self.couplings.append((c, row, positions))
        self.drives, self.spins = [], []
        prescribed = {}
        for d in case.drives.values():
            edge = self.edges[d.joint_id]
            if edge.ball and "rx" in d.rates:
                w = np.array([d.rates[a] for a in ("rx", "ry", "rz")])
                self.spins.append((d.name, slice(edge.qs.stop-4, edge.qs.stop),
                                   slice(edge.vs.stop-3, edge.vs.stop), w))
            for key, rate in d.rates.items():
                other, reference = prescribed.setdefault((edge.uid, key), (d.name, rate))
                if not np.isclose(rate, reference, rtol=1e-13, atol=0.):
                    raise MechanismError(Diagnostic(
                        "Inconsistent Drive", self.start,
                        f"Specify only one rate for {edge.name} {key.upper()}.",
                        (other, d.name)))
                if edge.ball and key.startswith("r"):
                    continue
                qi, vi = self.dof[edge.uid, key]
                self.drives.append((d.name, key, qi, vi, d.law))

    def _traverse(self, cut):
        # Deterministic BFS. Explicit cuts are for equivalence tests and must
        # leave a spanning tree. Rigid edges carry no generalized coordinates.
        neighbors = {uid: [] for uid in self.bodies}
        for uid, e in self.edges.items():
            if uid not in cut:
                neighbors[e.parent].append(e)
                neighbors[e.child].append(e)
        queue = deque([self.ground])
        seen, used = {self.ground}, set()
        while queue:
            current = queue.popleft()
            for e in neighbors[current]:
                other = e.child if current == e.parent else e.parent
                if other in seen:
                    continue
                e.reverse = e.child == current
                first, second = (e.second, e.first) if e.reverse else (e.first, e.second)
                self.tree.append((current, other, e, first, inverse(second)))
                used.add(e.uid)
                seen.add(other)
                queue.append(other)
        missing = tuple(b.name for uid, b in self.bodies.items() if uid not in seen)
        if missing:
            raise MechanismError(Diagnostic("Disconnected Body", self.start,
                "Connect each body to Ground through joints, including explicit Free joints.", missing))
        self.loops = [e for uid, e in self.edges.items() if uid not in used]

    def plus(self, q, step):
        updated = q.copy()
        for e in self.edges.values():
            a, d = q[e.qs], step[e.vs]
            if e.ball:
                if e.kind == "free":
                    updated[e.qs][:3] += d[:3]
                updated[e.qs][-4:] = rotate(a[-4:], d[-3:])
            else:
                updated[e.qs] += d
        return updated

    def drive_guess(self, q, time):
        elapsed = time - self.start
        for _, key, qi, _, law in self.drives:
            q[qi] = self.q0[qi] + law.evaluate(key, elapsed)[0]
        for _, qs, _, w in self.spins:
            target = rotate(self.q0[qs], w * elapsed)
            q[qs] = target if q[qs] @ target >= 0 else -target
        return q

    def equations(self, q, time, v=None):
        poses = {self.ground: self.ground_motion}
        for parent, child, e, first, inv_second in self.tree:
            motion = e.motion(q, self.nv, v)
            if e.reverse:
                motion = motion.reversed(v)
            poses[child] = poses[parent].offset(first, v).compose(motion, v).offset(inv_second, v)
        eq = Equations(self.nv, poses)
        # The bias acceleration is evaluated with generalized rates held
        # constant. It includes moving-axis and centrifugal/Coriolis terms.
        for e in self.loops:
            a = poses[e.parent].offset(e.first, v).compose(e.motion(q, self.nv, v), v)
            b = poses[e.child].offset(e.second, v)
            zero = np.zeros(3)
            eq.block(e.name, False, a.p - b.p, a.linear - b.linear, zero, b.bias - a.bias)
            r = a.r @ b.r.T
            err = Rotation.from_matrix(r).as_rotvec()
            jac = log_jacobian(err) @ (a.angular - r @ b.angular)
            eq.block(e.name, True, err, jac, zero, b.spin - a.spin)
        for c, row, positions in self.couplings:
            value = sum(q[i] * coef for i, coef in positions) - c.offset
            eq.add(c.name, c.kind == "gear", value, row)
        eq.mechanism_rows = len(eq.rows)
        elapsed = time - self.start
        for name, key, qi, vi, law in self.drives:
            row = np.zeros(self.nv)
            row[vi] = 1.
            value, rate, acceleration = law.evaluate(key, elapsed)
            eq.add(name, key.startswith("r"), q[qi] - (self.q0[qi] + value), row, rate, acceleration)
        for name, qs, vs, w in self.spins:
            err = difference(q[qs], rotate(self.q0[qs], w * elapsed))
            jac = np.zeros((3, self.nv))
            jac[:, vs] = log_jacobian(err)
            eq.block(name, True, err, jac, w, np.zeros(3))
        return eq.finish(self.scale, self.units)


class MechanismCompiler:
    def compile(self, case, *, cut=()):
        try:
            case.model.validate()
            case.validate()
            if len(case.model.bodies) == 1:
                raise MissingReferenceError("Add at least one body and connect it to Ground.")
            return CompiledMechanism(case, cut=cut)
        except MechanismError:
            raise
        except (KeyError, MissingReferenceError) as exc:
            raise MechanismError(Diagnostic("Missing Reference", case.start_s,
                                 f"Reassign the missing mechanism reference {exc}.")) from exc
