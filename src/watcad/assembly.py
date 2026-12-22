"""Assembly constraints on rigid occurrences in the active product's coordinates.

Solving operates on copied poses and analytic Part geometry. No feature history
is rebuilt and no Part or shared topology is modified by an assembly update.
"""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import math
from time import monotonic

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from .assemblyrefs import contact_overlap, resolve_target
from .references import ANGLE_TOL, DIST_TOL

IDENTITY = [0., 0., 0., 0., 0., 0., 1.]
KINDS = ("Fix", "Fix Together", "Coincidence", "Contact", "Offset", "Angle")


class AssemblyError(ValueError):
    def __init__(self, message, problems=None):
        super().__init__(message)
        self.problems = problems or {}


def matrix(pose):
    values = np.asarray(pose, float)
    if values.shape != (7,) or not np.isfinite(values).all() or np.linalg.norm(values[3:]) < 1.e-12:
        raise ValueError("A component needs a finite position and rotation.")
    result = np.eye(4)
    result[:3, :3] = Rotation.from_quat(values[3:]).as_matrix()
    result[:3, 3] = values[:3]
    return result


def _pose(m):
    q = Rotation.from_matrix(m[:3, :3]).as_quat(canonical=True)
    return [*m[:3, 3].tolist(), *q.tolist()]


def _inverse(m):
    result = np.eye(4)
    result[:3, :3] = m[:3, :3].T
    result[:3, 3] = -m[:3, :3].T @ m[:3, 3]
    return result


def compose(a, b):
    return _pose(matrix(a) @ matrix(b))


def inverse(a):
    return _pose(_inverse(matrix(a)))


def world_poses(doc):
    return doc.world_poses()


def owner(doc, node, parent="root"):
    """Direct rigid child controlled by a constraint at the given level."""
    key = node["id"] if isinstance(node, dict) else node
    child = doc.branch(key, parent)
    if child is None:
        raise AssemblyError("Select a component below the active Product.")
    return child


def _owners(doc, constraint):
    kind = constraint["kind"]
    if kind not in KINDS:
        raise ValueError("Unknown assembly constraint.")
    targets = constraint["targets"]
    if kind == "Fix Together":
        if len(targets) < 2:
            raise ValueError("Select at least two components to fix together.")
    elif len(targets) != (1 if kind == "Fix" else 2):
        raise ValueError("Select one component." if kind == "Fix" else "Select two elements.")
    ids = [owner(doc, t["node"], constraint.get("parent", "root")) for t in targets]
    if len(set(ids)) != len(ids):
        raise ValueError("Select different components of the active Product.")
    return ids


def capture_lock(doc, constraint):
    """Freeze the current local pose, or the relative poses in selection order."""
    if constraint["kind"] not in ("Fix", "Fix Together"):
        return
    poses = {n["id"]: n["pose"] for n in doc.nodes}
    selected = [poses[i] for i in _owners(doc, constraint)]
    if constraint["kind"] == "Fix":
        constraint["locks"] = deepcopy(selected)
    else:
        base = inverse(selected[0])
        constraint["locks"] = [IDENTITY.copy(), *(compose(base, p) for p in selected[1:])]


def _transform(g, m, *, patch=False):
    r, t = m[:3, :3], m[:3, 3]
    result = dict(g, origin=r @ g["origin"] + t)
    if g["direction"] is not None:
        result["direction"] = r @ g["direction"]
    if patch and g.get("triangles") is not None:
        result["triangles"] = g["triangles"] @ r.T + t
    return result


def _type(kind, g):
    if kind == "Contact":
        return g["kind"]
    return {"cylinder": "line", "sphere": "point"}.get(g["kind"], g["kind"])


def _prepare(doc, c, parts):
    ids = _owners(doc, c)
    kind = c["kind"]
    if kind in ("Fix", "Fix Together"):
        if c.get("locks"):
            if len(c["locks"]) != len(ids):
                raise ValueError("Reselect the components to fix.")
            for locked in c["locks"]:
                matrix(locked)
        return ids, []
    primitives = [resolve_target(t, parts, patch=kind == "Contact") for t in c["targets"]]
    pair = sorted(_type(kind, g) for g in primitives)
    if kind == "Contact" and pair not in (["plane", "plane"], ["cylinder", "plane"], ["plane", "sphere"],
                                           ["cylinder", "cylinder"], ["sphere", "sphere"]):
        raise ValueError("Select compatible plane, cylinder or sphere faces for contact.")
    if kind == "Contact" and any(g["triangles"] is None for g in primitives):
        raise ValueError("Contact requires two finite faces. Use Coincidence for a reference plane.")
    if kind == "Contact" and c.get("mode", "external") not in ("external", "internal"):
        raise ValueError("Choose external or internal contact.")
    if kind == "Angle" and c.get("mode", "angle") not in ("angle", "parallel", "perpendicular"):
        raise ValueError("Choose Angle, Parallel or Perpendicular.")
    if kind in ("Angle", "Offset"):
        value = float(c.get("value", 0.))
        if not math.isfinite(value):
            raise ValueError("Enter a finite dimension.")
        if kind == "Offset" and value < 0 and "plane" not in pair:
            raise ValueError("Use a non-negative distance unless a plane sets the sign.")
        if kind == "Angle" and ("point" in pair or not 0 <= value <= 180):
            raise ValueError("Select two axes, lines or planes and an angle from 0° to 180°.")
    if c.get("orientation", "auto").lower() not in ("auto", "same", "opposite"):
        raise ValueError("Choose Auto, Same or Opposite orientation.")
    if c.get("sector", 1) not in (1, 2, 3, 4):
        raise ValueError("Select an angle sector from 1 to 4.")
    # A nested child keeps its placement relative to the rigid owner. Linked
    # product paths have already been transformed in resolve_target.
    for i, (target, direct) in enumerate(zip(c["targets"], ids)):
        key = target["node"]
        m = np.eye(4)
        while key != direct:
            child = doc.node(key)
            m = matrix(child["pose"]) @ m
            key = child["parent"]
        primitives[i] = _transform(primitives[i], m, patch=True)
    return ids, primitives


def validate_constraint(doc, constraint, parts):
    try:
        _prepare(doc, constraint, parts)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else "The selected reference is missing or incomplete."
        raise AssemblyError(message, {constraint.get("id", ""): message}) from exc


def _same_pose(a, b):
    return (np.linalg.norm(a[:3, 3] - b[:3, 3]) <= DIST_TOL
            and Rotation.from_matrix(a[:3, :3].T @ b[:3, :3]).magnitude() <= ANGLE_TOL)


def _perp(v):
    d = np.eye(3)[np.argmin(abs(v))]
    d -= (v @ d) * v
    return d / np.linalg.norm(d)


def _pick_sign(orientation, dot):
    if orientation == "same":
        return 1
    if orientation == "opposite":
        return -1
    return 1 if dot >= -1.e-12 else -1


@dataclass
class _Mate:
    constraint: dict
    ids: tuple
    surfaces: list
    distance: float = 0.
    angle: float | None = None
    rule: str = ""
    side: int = 1
    reverse_branch: bool = False
    undirected: bool = False
    first: str = ""

    def setup(self, poses, previous):
        c = self.constraint
        kind = c["kind"]
        orientation = c.get("orientation", "auto").lower()
        mode = c.get("mode", "").lower()
        value = float(c.get("value", 0.))
        self.first = self.ids[0]
        a, b = self.geometry(poses)
        ka, kb = _type(kind, a), _type(kind, b)
        # The directing plane or axis always comes first in the residual.
        priority = {"plane": 0, "cylinder": 1, "line": 1, "sphere": 2, "point": 2}
        if priority[kb] < priority[ka]:
            self.ids = self.ids[::-1]
            self.surfaces = self.surfaces[::-1]
            a, b, ka, kb = b, a, kb, ka
        u, v = a["direction"], b["direction"]
        delta = b["origin"] - a["origin"]
        self.undirected = (orientation == "auto" and ka == kb
                           and (kind == "Coincidence" or kind == "Offset"
                                or kind == "Contact" and ka == "cylinder"
                                or kind == "Angle" and mode == "parallel"))
        if kind == "Angle":
            self.rule = "angle"
            mixed = ka != kb
            if mode in ("parallel", "perpendicular"):
                if (mode == "parallel") == mixed:
                    self.angle = math.pi / 2
                else:
                    self.angle = 0. if _pick_sign(orientation, u @ v) > 0 else math.pi
            else:
                self.angle = math.radians(abs(90 - value) if mixed else value)
                if (c.get("sector", 1) in (2, 4)) != (orientation == "opposite"):
                    self.angle = math.pi - self.angle
                self.side = -1 if c.get("sector", 1) in (3, 4) else 1
                # Sector 3/4 use the other solution around the current hinge.
                # Reverse only on a change of side, never on every rebuild.
                was_reversed = (previous.get("mode") == "angle" and previous.get("sector", 1) in (3, 4))
                self.reverse_branch = was_reversed != (self.side == -1)
            return
        if ka == "plane":
            self.rule = "plane"
            if kb == "plane":
                sign = -1 if kind == "Contact" else _pick_sign(orientation, u @ v)
                self.angle = 0. if sign > 0 else math.pi
            elif kb in ("line", "cylinder"):
                self.angle = math.pi / 2
            if kind == "Contact" and kb != "plane":
                self.distance = b["radius"] * _pick_sign(orientation, u @ delta)
            elif kind == "Offset":
                self.distance = value
        else:
            self.rule = "axis" if ka in ("line", "cylinder") else "point"
            if kb in ("line", "cylinder"):
                self.angle = 0. if _pick_sign(orientation, u @ v) > 0 else math.pi
            if kind == "Contact":
                self.distance = (abs(a["radius"] - b["radius"]) if mode == "internal"
                                 else a["radius"] + b["radius"])
            elif kind == "Offset":
                self.distance = value

    def geometry(self, poses, *, patch=False):
        return [_transform(g, poses[i], patch=patch) for g, i in zip(self.surfaces, self.ids)]

    def position(self, a, b):
        """Vector from the first support to the second, in parent coordinates."""
        d = b["origin"] - a["origin"]
        u = a["direction"]
        if self.rule == "plane":
            return u * ((d @ u) - self.distance)
        if self.rule == "axis":
            d = d - (d @ u) * u
        return d

    def errors(self, poses):
        a, b = self.geometry(poses)
        u, v = a["direction"], b["direction"]
        angle, length = (), ()
        if self.angle is not None:
            if self.undirected:
                angle = u - v if u @ v >= 0 else u + v
            elif self.angle == 0.:
                angle = u - v
            elif self.angle == math.pi:
                angle = u + v
            else:
                angle = (math.atan2(np.linalg.norm(np.cross(u, v)), u @ v) - self.angle,)
        if self.rule != "angle":
            if self.rule == "plane":
                length = ((b["origin"] - a["origin"]) @ u - self.distance,)
            else:
                d = self.position(a, b)
                length = d if not self.distance else (np.linalg.norm(d) - self.distance,)
        return angle, length

    def ok(self, poses):
        angle, length = self.errors(poses)
        return np.linalg.norm(angle) <= ANGLE_TOL and np.linalg.norm(length) <= DIST_TOL

    def seed(self, poses, movable, mates):
        """Choose a branch before fitting. Cross products vanish at 0 and 180°."""
        if not movable.intersection(self.ids) or self.ids[0] == self.ids[1]:
            return
        first, second = self.ids
        moving = second if second in movable else first
        a, b = self.geometry(poses)
        if self.angle is not None:
            u, v = a["direction"], b["direction"]
            cross = np.cross(u, v)
            size = np.linalg.norm(cross)
            angle = math.atan2(size, u @ v)
            if size > 1.e-9:
                axis = cross / size
            else:
                # If an axis has already been aligned (e.g. shank in hole),
                # rotate about it when the selected pair starts parallel.
                axis = _perp(u)
                for other in mates:
                    if other is self or moving not in other.ids or other.angle not in (0., math.pi):
                        continue
                    direction = other.geometry(poses)[other.ids.index(moving)]["direction"]
                    if abs(direction @ u) < ANGLE_TOL:
                        axis = direction
                        break
                axis = self.side * axis
            desired = (0. if u @ v >= 0 else math.pi) if self.undirected else self.angle
            if self.reverse_branch and size > 1.e-9:
                desired = -desired
            change = desired - angle
            if abs(change) > ANGLE_TOL:
                r = Rotation.from_rotvec(axis * (change if moving == second else -change)).as_matrix()
                poses[moving][:3, :3] = r @ poses[moving][:3, :3]
                a, b = self.geometry(poses)
        if self.rule != "angle":
            shift = -self.position(a, b)
            if self.rule != "plane" and self.distance:
                size = np.linalg.norm(shift)
                if size > 1.e-10:
                    shift *= 1. - self.distance / size
                else:
                    d = _perp(a["direction"]) if self.rule == "axis" else np.array([1., 0., 0.])
                    shift = self.distance * d
            poses[moving][:3, 3] += shift if moving == second else -shift

    def check_contact(self, poses):
        if self.constraint["kind"] != "Contact":
            return True
        a, b = self.geometry(poses, patch=True)
        return contact_overlap(a, b, self.constraint.get("mode", "").lower() == "internal")


def _error(constraints, message):
    bad = {c["id"]: message for c in constraints}
    labels = ", ".join(c.get("name", c["id"]) for c in constraints)
    return AssemblyError(f"{labels}: {message}", bad)


def _rigid(nodes, locks, moved, warnings):
    """Condense fixed-together groups and turn Fix into an exact boundary condition."""
    edges = defaultdict(list)
    for c, ids in locks:
        if c["kind"] == "Fix Together":
            for child, pose in zip(ids[1:], c["locks"][1:]):
                relative = matrix(pose)
                edges[ids[0]].append((child, relative, c))
                edges[child].append((ids[0], _inverse(relative), c))
    group, local, poses = {}, {}, {}
    # Selection order is independent of tree order, even after reordering.
    for start in [*(ids[0] for c, ids in locks if c["kind"] == "Fix Together"), *nodes]:
        if start in group:
            continue
        local[start], group[start] = np.eye(4), start
        poses[start] = matrix(nodes[start]["pose"])
        queue = [start]
        for key in queue:
            for other, relative, c in edges[key]:
                candidate = local[key] @ relative
                if other in group:
                    if not _same_pose(candidate, local[other]):
                        raise _error([c], "Conflicting relative component positions.")
                else:
                    group[other], local[other] = start, candidate
                    queue.append(other)
    fixed, goals = {}, {}
    for c, ids in locks:
        if c["kind"] != "Fix":
            continue
        key = group[ids[0]]
        pose = matrix(c["locks"][0]) @ _inverse(local[ids[0]])
        if key in fixed:
            if not _same_pose(poses[key], pose):
                raise _error([fixed[key], c], "Conflicting fixed positions.")
            warnings[c["id"]] = "The component is already fixed."
        poses[key] = pose
        fixed[key] = c
    for item, desired in moved.items():
        if item in group:
            key = group[item]
            if key not in fixed:
                # Decide which side already touches before applying the drag.
                goals[key] = matrix(desired) @ _inverse(local[item])
    return group, local, poses, fixed, goals


def _components(poses, mates, fixed):
    # A fixed plate shared by many fasteners does not couple their unknowns.
    by_node = defaultdict(list)
    for m in mates:
        free = [i for i in m.ids if i not in fixed]
        if not free:
            yield list(m.ids), [m]
        for i in free:
            by_node[i].append(m)
    seen = set(fixed)
    for key in poses:
        if key in seen:
            continue
        queue, links, anchors = [key], set(), set()
        seen.add(key)
        for i in queue:
            for mate in by_node[i]:
                links.add(mate.constraint["id"])
                for other in mate.ids:
                    if other in fixed:
                        anchors.add(other)
                    if other not in seen:
                        seen.add(other)
                        queue.append(other)
        yield queue + list(anchors), [m for m in mates if m.constraint["id"] in links]


def _increment(base, keys, x, scale):
    updated = base.copy()
    for key, delta in zip(keys, x.reshape(-1, 6)):
        m = base[key].copy()
        m[:3, 3] += delta[:3]
        m[:3, :3] = Rotation.from_rotvec(delta[3:] / scale).as_matrix() @ m[:3, :3]
        updated[key] = m
    return updated


def _residual(poses, mates, scale):
    values = []
    for mate in mates:
        angles, lengths = mate.errors(poses)
        values.extend(scale * value for value in angles)
        values.extend(lengths)
    return np.asarray(values)


def _scale(mates):
    return max(1., *(np.linalg.norm(g["origin"]) for m in mates for g in m.surfaces))


def _fit(poses, keys, mates, goals, deadline):
    # The first selected occurrence is temporarily stationary when no Fix
    # exists. It remains free in the diagnostic Jacobian.
    if not keys or all(not m.reverse_branch and m.ok(poses) for m in mates):
        return
    scale = _scale(mates)
    start = {key: poses[key].copy() for key in keys}
    candidates = poses.copy()
    candidates.update({key: p.copy() for key, p in start.items()})
    for m in mates:
        if m.reverse_branch or not m.ok(candidates):
            m.seed(candidates, set(keys), mates)
    if all(m.ok(candidates) for m in mates) and not goals:
        poses.update(candidates)
        return

    def residual(x):
        if monotonic() > deadline:
            raise _error([m.constraint for m in mates], "Update timed out. Check the constraint group.")
        trial = _increment(candidates, keys, x, scale)
        # Pick a nearby solution in the null space. Manipulated components
        # attract the solution more strongly, never overriding a real mate.
        soft = []
        for key in keys:
            pose, goal = trial[key], start[key]
            weight = 1.e-5 if key in goals else 1.e-8 if goals else 1.e-6
            soft.extend((pose[:3, 3] - goal[:3, 3]) * weight)
            rot = Rotation.from_matrix(pose[:3, :3] @ goal[:3, :3].T)
            soft.extend(rot.as_rotvec() * scale * weight)
        return np.concatenate((_residual(trial, mates, scale), soft))

    n = 6 * len(keys)
    fit = least_squares(residual, np.zeros(n), jac="3-point", method="trf", ftol=1.e-12,
                        gtol=1.e-12, xtol=1.e-12, max_nfev=100)
    trial = _increment(candidates, keys, fit.x, scale)
    poses.update(trial)


def _rank(matrix):
    singular = np.linalg.svd(matrix, compute_uv=False)
    return int(np.count_nonzero(singular > 1.e-7))


def _motions(poses, keys, mates):
    """Linearize the actual constraints, excluding solver preferences."""
    scale = _scale(mates)
    n = 6 * len(keys)
    offsets = np.eye(n) * scale * 1.e-6
    jac = np.column_stack([(_residual(_increment(poses, keys, dx, scale), mates, scale)
                           - _residual(_increment(poses, keys, -dx, scale), mates, scale))
                          / (2.e-6 * scale) for dx in offsets])
    _, singular, vh = np.linalg.svd(jac, full_matrices=jac.shape[0] < n)
    rank = int(np.count_nonzero(singular > 1.e-7))
    return jac, vh[rank:]


def _limit_motion(poses, keys, mates, goals):
    """Keep a drag on the current branch of a seated pin, hinge or slider."""
    for mate in mates:
        mate.undirected = False
    _, free = _motions(poses, keys, mates)
    for key, goal in goals.items():
        start = poses[key]
        i = keys.index(key) * 6
        motion = free[:, i:i+6]
        if not _rank(motion):
            # Two isolated solutions may both satisfy the same angle or
            # distance. A locked occurrence cannot jump between them.
            goals[key] = start
            continue
        _, singular, axes = np.linalg.svd(motion[:, 3:], full_matrices=False)
        rotations = axes[singular > 1.e-7]
        if len(rotations) <= 1:
            # Preserve axial slide and spin without flipping a pin end-for-end.
            delta = Rotation.from_matrix(goal[:3, :3] @ start[:3, :3].T).as_rotvec()
            turn = rotations.T @ (rotations @ delta)
            goal[:3, :3] = Rotation.from_rotvec(turn).as_matrix() @ start[:3, :3]


def _diagnostics(poses, keys, mates, dof, warnings):
    if not keys:
        for m in mates:
            warnings[m.constraint["id"]] = "The components already have fixed relative positions."
        return
    jac, free = _motions(poses, keys, mates)
    for i, key in enumerate(keys):
        dof[key] = _rank(free[:, 6*i:6*i+6])
    rows = previous = 0
    for m in mates:
        rows += sum(map(len, m.errors(poses)))
        current = _rank(jac[:rows])
        if current == previous:
            warnings[m.constraint["id"]] = "Redundant constraint. The relation is already satisfied."
        previous = current


def _solve_level(doc, parent, constraints, parts, moved, dof, warnings, deadline, strict):
    nodes = {n["id"]: n for n in doc.nodes if n["parent"] == parent}
    locks, pairs = [], []
    for c in constraints:
        try:
            ids, surfaces = _prepare(doc, c, parts)
            if surfaces:
                pairs.append((c, ids, surfaces))
            else:
                if not c.get("locks"):
                    capture_lock(doc, c)
                locks.append((c, ids))
        except (ValueError, TypeError, IndexError, KeyError, AttributeError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "Missing or invalid assembly reference."
            if strict:
                raise _error([c], reason) from exc
            warnings[c["id"]] = reason
    groups, local, poses, fixed, goals = _rigid(nodes, locks, moved, warnings)
    mates = []
    previous = {c["id"]: c for c in doc.applied if c.get("enabled", True)}
    for c, ids, surfaces in pairs:
        mate = _Mate(c, tuple(groups[i] for i in ids),
                     [_transform(g, local[i], patch=True) for i, g in zip(ids, surfaces)])
        mate.setup(poses, previous.get(c["id"], {}))
        mates.append(mate)
    freedom = {key: 0 if key in fixed else 6 for key in poses}
    for group, connected in _components(poses, mates, fixed):
        desired = {i: goals[i] for i in group if i in goals}
        if not connected:
            poses.update(desired)
            continue
        free = [i for i in group if i not in fixed]
        variable = free.copy()
        if len(free) == len(group):
            anchor = next((i for i in group if i in goals), connected[-1].first)
            variable.remove(anchor)
        elif desired and all(m.ok(poses) for m in connected):
            _limit_motion(poses, free, connected, desired)
        poses.update(desired)
        _fit(poses, variable, connected, desired, deadline)
        failed = [m.constraint for m in connected if not m.ok(poses)]
        if failed:
            raise _error(failed, "The assembly constraints conflict. Check the fixed components and orientations.")
        _diagnostics(poses, free, connected, freedom, warnings)
        for mate in connected:
            if not mate.check_contact(poses):
                warnings[mate.constraint["id"]] = "The supporting surfaces touch but the trimmed faces do not overlap."
    for key, item in nodes.items():
        transform = poses[groups[key]] @ local[key]
        if not _same_pose(transform, matrix(item["pose"])):
            item["pose"] = _pose(transform)
        dof[key] = freedom[groups[key]]


def solve_product(doc, parts, applied=False, *, moved=None, strict=True):
    """Solve a copy from deepest level upward, preserving the last accepted model on failure.

    A manipulation can solve the previously applied set, leaving pending edits
    intact. Desired positions are parent-local and may be limited by constraints.
    """
    solved = doc.clone()
    constraints = solved.applied if applied else solved.constraints
    by_parent = defaultdict(list)
    parents = {"root": None, **{n["id"]: n["parent"] for n in solved.nodes}}
    for c in constraints:
        if c.get("enabled", True):
            if c["parent"] not in parents:
                raise _error([c], "The constraining Product is missing.")
            by_parent[c["parent"]].append(c)
    goals = moved or {}
    if any(key not in parents or key == "root" for key in goals):
        raise AssemblyError("Select an existing component to move.")
    warnings, dof = {}, {}
    depth = {}
    for parent in parents:
        key, seen = parent, set()
        while key is not None:
            if key in seen or key not in parents:
                raise AssemblyError("The Product hierarchy is invalid.")
            seen.add(key)
            key = parents[key]
        depth[parent] = len(seen)
    deadline = monotonic() + 10.
    levels = {key for key in parents.values() if key is not None}
    for parent in sorted((p for p in parents if p in levels), key=depth.get, reverse=True):
        _solve_level(solved, parent, by_parent[parent], parts, goals, dof, warnings, deadline, strict)
    if not applied:
        solved.applied = deepcopy(solved.constraints)
        solved.pending = False
    return solved, warnings, dof
