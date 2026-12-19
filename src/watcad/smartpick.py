"""Screen-space snapping in sketch coordinates, independent of the viewer."""

from dataclasses import dataclass
from itertools import combinations
import math

from . import sketch as sk


@dataclass
class Pick:
    xy: list
    kind: str = ""
    refs: tuple = ()
    guides: tuple = ()

    @property
    def label(self):
        return {"coincident": "Point on curve", "center": "Center",
                "tangent": "Tangency"}.get(self.kind, self.kind.capitalize())


def _project_line(p, a, u):
    t = (p[0]-a[0])*u[0] + (p[1]-a[1])*u[1]
    return [a[0]+t*u[0], a[1]+t*u[1]], t


def _project_circle(p, center, radius):
    length = math.dist(p, center)
    if length < sk.DIST_TOL:
        return None
    return [c + (v-c)*radius/length for v, c in zip(p, center)]


def _contacts(p, e, u):
    """Perpendicular feet on the finite curve, also used for circle tangency."""
    if u is not None:
        a, b = e["points"]
        q, t = _project_line(p, a, u)
        if 0 <= t <= math.dist(a, b):
            yield q
    else:
        q = _project_circle(p, e["center"], e["radius"])
        if q is not None:
            opposite = [2*c-v for c, v in zip(e["center"], q)]
            for contact in (q, opposite):
                if e["kind"] == "circle" or sk._on(e, contact):
                    yield contact


def _line_tangents(start, e):
    """Possible directions from start and distances to the tangent contacts."""
    x, y = e["center"]
    d = math.dist(start, (x, y))
    r = e["radius"]
    if d < r-sk.DIST_TOL:
        return
    length = math.sqrt(max(0., d*d-r*r))
    dx, dy = x-start[0], y-start[1]
    for offset in (r, -r):
        u = ((dx*length-dy*offset)/(d*d), (dy*length+dx*offset)/(d*d))
        contact = [start[0]+u[0]*length, start[1]+u[1]*length]
        if e["kind"] == "circle" or sk._on(e, contact):
            yield u, length


class SmartPick:
    """Retain the current snap until the pointer leaves its wider release zone."""

    def __init__(self):
        self._sketch = None
        self.reset()

    def reset(self):
        self._previous = self._stage = None

    def _prepare(self, sketch, exclude):
        # A committed edit replaces the sketch. Also detect callers editing
        # a draft in place, including point moves without a new identifier.
        version = (exclude, sketch["next"], tuple((i, x, y) for i, (x, y) in sketch["points"].items()),
                   tuple((e["id"], e.get("radius"), e.get("start"), e.get("end"))
                         for e in sketch["entities"]))
        if sketch is self._sketch and version == self._version:
            return
        self._sketch, self._version = sketch, version
        self.reset()
        self._points = [([0., 0.], "origin", sk.ORIGIN)]
        self._curves = []
        self._nearby = ()
        self._crossings = []
        moving = sk.position(sketch, exclude) if exclude is not None else None
        names = {}
        for e in sketch["entities"]:
            ref = ("e", e["id"])
            if e["kind"] == "point":
                continue
            if e["kind"] == "line":
                names[e["p1"]] = names[e["p2"]] = "endpoint"
            else:
                names[e["center"]] = "center"
            if e["kind"] == "arc":
                for end in sk.endpoints(sketch, ref):
                    self._points.append((sk.position(sketch, end).tolist(), "endpoint", end))
            if moving is not None:
                handles = sk.endpoints(sketch, ref)
                if e["kind"] == "arc":
                    handles.append(("p", e["center"]))
                if any(math.dist(sk.position(sketch, r), moving) < sk.DIST_TOL for r in handles):
                    continue
            curve = sk.curve(sketch, ref)
            if e["kind"] in ("line", "arc"):
                self._points.append((sk.midpoint(curve).tolist(), "midpoint", ref))
            unit = tuple(map(float, sk._unit(curve))) if e["kind"] == "line" else None
            self._curves.append((ref, curve, unit))
        for i, p in sketch["points"].items():
            self._points.append((p, names.get(i, "point"), ("p", i)))
        if moving is not None:
            # Coincident corners can have different IDs. Exclude all copies so
            # a short drag never snaps back to its own starting location.
            self._points = [item for item in self._points if math.dist(item[0], moving) > sk.DIST_TOL]

    def pick(self, sketch, xy, mm_per_pixel, tool, pending, grid=1., auto=True, bypass=False,
             exclude=None, projection=None):
        raw = list(map(float, xy))
        fallback = raw if not grid or bypass else [round(v/grid)*grid for v in raw]
        if bypass or not auto:
            self.reset()
            return Pick(fallback)
        self._prepare(sketch, exclude)
        stage = tool, tuple(map(tuple, pending)), grid
        previous = self._previous if self._stage == stage else None
        self._stage = stage
        scale = max(mm_per_pixel, 1e-12)
        pixels = projection.distance if projection else lambda a, b: math.dist(a, b) / scale
        start = pending[-1] if pending else None
        linear = pending and tool in ("line", "profile", "axis")
        radial = pending and tool in ("circle", "arc")
        # An arc endpoint has only one free angle. Never advertise a target
        # which would require moving its center or changing the chosen radius.
        locus = None
        if tool == "arc" and len(pending) == 2:
            radius = math.dist(*pending)
            locus = {"kind": "circle", "center": pending[0], "radius": radius}
            raw = _project_circle(raw, pending[0], radius) or raw
            fallback = _project_circle(fallback, pending[0], radius) or raw

        best = Pick(fallback)
        score = (math.inf,)

        def offer(p, kind, refs=(), guides=(), *, priority=0, tolerance=8):
            nonlocal score, best
            dist = pixels(p, raw)
            if dist > tolerance+4:
                return
            if start is not None and math.dist(p, start) < sk.EPS:
                return
            if tool == "rectangle" and pending and min(abs(p[i]-start[i]) for i in (0, 1)) < sk.EPS:
                return
            if locus and abs(math.dist(p, pending[0])-radius) > sk.DIST_TOL:
                return
            held = (previous is not None and previous.kind == kind and previous.refs == refs
                    and (priority or math.dist(p, previous.xy) <= sk.DIST_TOL))
            if dist > tolerance and not held:
                return
            # Exact points win over directional hints or projections. At a
            # shared location prefer endpoints, then intersections, then midpoints.
            order = {"midpoint": 2, "intersection": 1, "tangent": -1}.get(kind, 0)
            key = (priority, dist-(4 if held else 0), order)
            if key < score:
                best, score = Pick(list(map(float, p)), kind, refs, guides), key

        for p, kind, ref in self._points:
            offer(p, kind, (ref,))
        nearby = []
        contacts = []
        for ref, e, u in self._curves:
            if projection:
                point = projection.nearest(raw, e, 12)
                candidates = [] if point is None else [point]
            else:
                candidates = [p for p in _contacts(raw, e, u) if pixels(p, raw) <= 12]
            if candidates:
                nearby.append((ref, e))
                contacts.extend((ref, p) for p in candidates)
        # Reuse intersections as the pointer moves across the same curves.
        nearby_refs = tuple(ref for ref, _ in nearby)
        if self._nearby != nearby_refs:
            self._nearby = nearby_refs
            self._crossings = [(p.tolist(), (a, b))
                               for (a, first), (b, second) in combinations(nearby, 2)
                               for p in sk.intersections(first, second)]
        for p, refs in self._crossings:
            offer(p, "intersection", refs)

        if radial and locus is None:
            for ref, e, u in self._curves:
                for p in _contacts(start, e, u):
                    offer(p, "tangent", (ref,), ((start, p),), tolerance=6)
        elif score[0] != 0:
            if locus:
                for ref, e in nearby:
                    for p in sk.intersections(locus, e):
                        offer(p, "coincident", (ref,))
            else:
                if linear and pixels(raw, start) > 5:
                    self._directions(start, raw, grid, offer, pixels,
                                     projection.project_line if projection else _project_line)
                for ref, p in contacts:
                    offer(p, "coincident", (ref,), priority=1, tolerance=5)
        self._previous = best
        return best

    def _directions(self, start, raw, grid, offer, pixels, project_line):
        # Check the raw direction before rounding the unconstrained coordinate.
        # A short stroke must also fall inside a narrow angular cone.
        limit = pixels(start, raw)*math.sin(math.radians(6))

        def direction(kind, u, refs=(), contact=None):
            p, t = project_line(raw, start, u)
            if pixels(p, raw) > limit:
                return
            if contact is not None and contact > sk.DIST_TOL and t < contact:
                return
            if kind in ("horizontal", "vertical") and grid:
                axis = int(kind == "vertical")
                p[axis] = round(p[axis]/grid)*grid
            offer(p, kind, refs, ((start, p),), priority=1, tolerance=6)

        direction("horizontal", (1., 0.))
        direction("vertical", (0., 1.))
        for ref, e, u in self._curves:
            if u is not None:
                if min(map(abs, u)) > sk.ANGLE_TOL:
                    direction("parallel", u, (ref,))
                    direction("perpendicular", (-u[1], u[0]), (ref,))
            else:
                for tangent, length in _line_tangents(start, e):
                    direction("tangent", tangent, (ref,), length)


def apply_pick(sketch, pick, point_ref, curve_ref=None):
    """Attach only constraints already satisfied by the final geometry."""
    if not pick or not pick.kind:
        return
    if point_ref is not None and math.dist(sk.position(sketch, point_ref), pick.xy) > sk.DIST_TOL:
        return

    def attach(kind, refs):
        if len(set(refs)) < len(refs):
            return
        if any(c["kind"] == kind and set(c["refs"]) == set(refs) for c in sketch["constraints"]):
            return
        before = sketch["next"]
        c = sk.add_constraint(sketch, kind, refs)
        if max(map(abs, sk.constraint_residual(sketch, c))) > sk.DIST_TOL:
            sketch["constraints"].pop()
            sketch["next"] = before

    if pick.kind in ("horizontal", "vertical", "parallel", "perpendicular", "tangent"):
        if curve_ref is not None:
            attach(pick.kind, [curve_ref, *pick.refs])
    elif point_ref is not None:
        kind = "midpoint" if pick.kind == "midpoint" else "coincident"
        for ref in pick.refs:
            attach(kind, [point_ref, ref])
    elif curve_ref is not None and pick.kind in ("origin", "point", "endpoint", "center"):
        attach("coincident", [pick.refs[0], curve_ref])
