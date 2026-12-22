"""Closest witnesses in world millimetres. Finite faces always keep their trims."""

import math

import numpy as np

EPS = 1e-9
LINES = ("line", "axis", "ray")
ROUNDS = ("circle", "arc")


def unit(vector):
    v = np.asarray(vector, float)
    if np.linalg.norm(v) < EPS:
        raise ValueError("A direction is undefined.")
    return v / np.linalg.norm(v)


def _best(pairs):
    return min(pairs, key=lambda ab: math.dist(*ab))


def _line(g):
    if g["kind"] == "line":
        p, q = np.asarray(g["points"], float)[[0, -1]]
        return p, unit(q-p), 0., math.dist(p, q)
    return (np.asarray(g["origin"], float), unit(g["direction"]),
            -math.inf if g["kind"] == "axis" else 0., math.inf)


def _clamp(t, lo, hi):
    return max(lo, min(t, hi))


def _lines(a, b):
    p, u, lo, hi = _line(a)
    q, v, low, high = _line(b)
    pairs = []
    if np.linalg.norm(np.cross(u, v)) <= EPS:
        # Parallel axes have infinitely many witnesses. Pick a local one
        # instead of intersecting numerical noise far outside the model.
        if a["kind"] == b["kind"] == "axis":
            pairs.append((p, q+((p-q)@v)*v))
    else:
        s, t = np.linalg.lstsq(np.column_stack((u, -v)), q-p, rcond=None)[0]
        if lo <= s <= hi and low <= t <= high:
            pairs.append((p+s*u, q+t*v))
    # A constrained optimum must otherwise be an endpoint on at least one line.
    for s in (lo, hi):
        if math.isfinite(s):
            x = p+s*u
            pairs.append((x, q+_clamp((x-q)@v, low, high)*v))
    for t in (low, high):
        if math.isfinite(t):
            y = q+t*v
            pairs.append((p+_clamp((y-p)@u, lo, hi)*u, y))
    return _best(pairs)


def _basis(g):
    c, n = np.asarray(g["center"]), unit(g["normal"])
    if g.get("points") is not None:
        u = unit(np.subtract(g["points"][0], c))
    else:
        u = unit(np.cross(n, np.eye(3)[np.argmin(abs(n))]))
    v = np.cross(n, u)
    stop = math.tau
    if g["kind"] == "arc":
        mid, end = np.asarray(g["points"][1:])-c
        stop = math.atan2(end@v, end@u) % math.tau
        if math.atan2(mid@v, mid@u) % math.tau > stop:
            v, stop = -v, math.tau-stop
    return c, u, v, stop


def _round_point(g, t):
    c, u, v, _ = _basis(g)
    return c+g["radius"]*(u*math.cos(t)+v*math.sin(t))


def _closest(p, g):
    kind = g["kind"]
    if kind == "point":
        return np.asarray(g["point"])
    if kind in LINES:
        q, d, lo, hi = _line(g)
        return q+_clamp((p-q)@d, lo, hi)*d
    if kind == "plane":
        n = unit(g["direction"])
        return p-((p-g["origin"])@n)*n
    c, u, v, stop = _basis(g)
    t = math.atan2((p-c)@v, (p-c)@u) % math.tau
    if t > stop:
        t = 0. if math.tau-t < t-stop else stop
    return c+g["radius"]*(u*math.cos(t)+v*math.sin(t))


def _plane(a, b):
    p, n = np.asarray(a["origin"]), unit(a["direction"])
    if b["kind"] in LINES:
        q, d, lo, hi = _line(b)
        t = (p-q)@n / (d@n) if abs(d@n) > EPS else 0.
        y = q+_clamp(t, lo, hi)*d
    elif b["kind"] == "plane":
        q, m = np.asarray(b["origin"]), unit(b["direction"])
        line = np.cross(n, m)
        if np.linalg.norm(line) > EPS:
            y = q+np.cross(m, line)*((p-q)@n)/(line@line)
            return y, y
        y = q
    else:
        c, u, v, stop = _basis(b)
        phi = math.atan2(v@n, u@n)
        r = b["radius"] * math.hypot(u@n, v@n)
        offset = 0. if r < EPS else math.acos(_clamp((p-c)@n / r, -1., 1.))
        angles = [0, stop, (phi+offset) % math.tau, (phi-offset) % math.tau]
        y = min((_round_point(b, t) for t in angles if t <= stop), key=lambda x: abs((x-p)@n))
    return _closest(y, a), y


def _circle_line(a, b):
    c, u, v, stop = _basis(a)
    p, d, lo, hi = _line(b)
    # Stationary distances to the supporting line, using t = tan(angle/2).
    # The derivative after projection onto the plane normal to d is quartic.
    proj = np.eye(3)-np.outer(d, d)
    x, y = proj@u*a["radius"], proj@v*a["radius"]
    w = proj@(c-p)
    coeffs = [y@(w+x), 2*(y@y-x@(w+x)), -6*(x@y), 2*(x@(x-w)-y@y), y@(x-w)]
    angles = [0., stop, math.pi]
    angles.extend((2*math.atan(z.real)) % math.tau for z in np.roots(coeffs[::-1]) if abs(z.imag) < 1e-7)
    # A tangent produces a repeated root. Include its projection explicitly.
    points = [_closest(_closest(c, b), a)]
    points.extend(_round_point(a, t) for t in angles if t <= stop)
    points.extend(_closest(p+t*d, a) for t in (lo, hi) if math.isfinite(t))
    return _best((x, _closest(x, b)) for x in points)


def _parallel_rounds(a, b):
    p, u, _, stop = _basis(a)
    q, _, _, end = _basis(b)
    n = unit(a["normal"])
    delta = q-p-n*((q-p)@n)
    distance = np.linalg.norm(delta)
    r, s = a["radius"], b["radius"]
    if distance > EPS:
        u = delta/distance
    samples = [_round_point(a, 0.), _round_point(a, stop)]
    for sign in (1, -1):
        samples.append(_closest(p+sign*r*u, a))
    if distance > EPS and abs(r-s) <= distance <= r+s:
        along = (distance**2+r*r-s*s)/(2*distance)
        across = math.sqrt(max(0., r*r-along*along))
        samples.extend(_closest(p+along*u+sign*across*np.cross(n, u), a) for sign in (1, -1))
    samples.extend(_closest(_round_point(b, t), a) for t in (0., end))
    return _best((x, _closest(x, b)) for x in samples)


def analytic(a, b):
    """Return None when the pair needs the native solver or a mesh fallback."""
    if any(g.get("native", {}).get("kind") == "face" for g in (a, b)):
        return None
    order = {"point": 0, "plane": 1, "circle": 2, "arc": 2, "line": 3, "axis": 3, "ray": 3}
    k, l = a["kind"], b["kind"]
    if k not in order or l not in order:
        return None
    if order[k] > order[l]:
        return analytic(b, a)[::-1]
    if k == "point":
        p = np.asarray(a["point"], float)
        return p, _closest(p, b)
    if k == "plane":
        return _plane(a, b)
    if k in LINES:
        return _lines(a, b)
    if l in LINES:
        return _circle_line(a, b)
    if np.linalg.norm(np.cross(a["normal"], b["normal"])) < EPS:
        return _parallel_rounds(a, b)
    return None


def _primitives(g):
    if "paths" in g:
        # Never introduce a fictitious segment across two separate contours.
        return np.concatenate([_primitives({"kind": "curve", "polyline": path}) for path in g["paths"]])
    if "face_mesh" in g:
        mesh = g["face_mesh"]
        if "native" not in g:
            return np.asarray(mesh["points"], float)[np.asarray(mesh["triangles"])]
        mask = np.asarray(mesh["triangle_face_ids"]) == g["native"]["index"]
        return np.asarray(mesh["points"], float)[np.asarray(mesh["triangles"])[mask]]
    if "triangles" in g:
        return g["triangles"]
    if g["kind"] == "point":
        return np.array([[g["point"]]], float)
    points = np.asarray(g["polyline"] if "polyline" in g else g["points"], float)
    return np.stack((points[:-1], points[1:]), axis=1)


def _divide(x, y):
    return np.divide(x, y, out=np.zeros_like(x, dtype=float), where=abs(y) > 1e-22)


def _dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def _batch(a, b):
    """Minimum over matching arrays of point/segment/triangle pairs."""
    best = math.inf, None

    def consider(p, q, mask=True, swap=False):
        nonlocal best
        delta = p-q
        distances = np.where(mask, _dot(delta, delta), math.inf)
        i = distances.argmin()
        if distances[i] < best[0]:
            best = distances[i], (q[i], p[i]) if swap else (p[i], q[i])

    def edges(t):
        return zip(t, t[1:]+t[:1]) if len(t) == 3 else zip(t, t[1:])

    a, b = list(a.transpose(1, 0, 2)), list(b.transpose(1, 0, 2))
    for left, right, swap in ((a, b, False), (b, a, True)):
        if len(right) == 1:
            consider(left[0], right[0], swap=swap)
        for x, y in edges(right):
            u = y-x
            for p in left:
                t = np.clip(_divide(_dot(p-x, u), _dot(u, u)), 0., 1.)
                consider(p, x+t[:, None]*u, swap=swap)
        if len(right) == 3:
            origin, q, r = right
            n = np.cross(q-origin, r-origin)
            nn = _dot(n, n)

            def inside(p):
                mask = nn > 1e-22
                for x, y in edges(right):
                    mask &= _dot(np.cross(y-x, p-x), n) >= -1e-12*nn
                return mask

            for x in left:
                p = x-_divide(_dot(x-origin, n), nn)[:, None]*n
                consider(x, p, inside(p), swap)
            for x, y in edges(left):
                den = _dot(y-x, n)
                t = _divide(_dot(origin-x, n), den)
                p = x+t[:, None]*(y-x)
                consider(p, p, (abs(den) > 1e-22) & (t >= 0) & (t <= 1) & inside(p))
    for p, q in edges(a):
        for x, y in edges(b):
            u, v = q-p, y-x
            n = np.cross(u, v)
            nn = _dot(n, n)
            s = _divide(_dot(np.cross(x-p, v), n), nn)
            t = _divide(_dot(np.cross(x-p, u), n), nn)
            consider(p+s[:, None]*u, x+t[:, None]*v,
                     (nn > 1e-22) & (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1))
    return best


def approximate(a, b):
    """Use complete mesh cells, including segment crossings and interior projections."""
    if b["kind"] in ("plane", "axis", "ray") and "native" not in b:
        return approximate(b, a)[::-1]
    right = _primitives(b)
    if a["kind"] == "plane" and "native" not in a:
        n = unit(a["direction"])
        distances = (right-a["origin"])@n
        for i in range(right.shape[1]):
            j = (i+1) % right.shape[1]
            crossing = np.flatnonzero(distances[:, i]*distances[:, j] < 0)
            if len(crossing):
                k = crossing[0]
                t = distances[k, i]/(distances[k, i]-distances[k, j])
                p = right[k, i]+t*(right[k, j]-right[k, i])
                return p, p
        p = right.reshape(-1, 3)[np.argmin(abs(distances))]
        return _closest(p, a), p
    if a["kind"] in ("axis", "ray"):
        p, d, lo, _ = _line(a)
        bounds = (right-p)@d
        left = np.array([[p+d*max(lo, t) for t in (bounds.min(), bounds.max())]])
    else:
        left = _primitives(a)
    best = math.inf, None
    # Limit temporary allocations independently of face tessellation density.
    for i in range(0, len(left), 128):
        first = left[i:i+128]
        for j in range(0, len(right), 256):
            second = right[j:j+256]
            gap = np.maximum(0., np.maximum(first.min(1)[:, None]-second.max(1),
                                             second.min(1)-first.max(1)[:, None]))
            row, col = np.nonzero(_dot(gap, gap) < best[0])
            if len(row):
                dist, pair = _batch(first[row], second[col])
                if dist < best[0]:
                    best = dist, pair
                    if dist <= EPS**2:
                        return pair
    if best[1] is None:
        raise ValueError("The selected geometry cannot be measured.")
    return best[1]
