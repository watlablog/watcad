"""Orthographic map between sketch millimetres and Qt logical pixels."""

import math

import numpy as np


class SketchProjection:
    """A single affine transform for drawing, picking and cursor input."""

    def __init__(self, origin, h, v):
        self.origin = np.asarray(origin, dtype=float)
        self.matrix = np.column_stack((h, v)).astype(float)
        # The larger singular value is the unforeshortened pixels/mm.
        _, (self.scale, self.min_scale), self.axes = np.linalg.svd(self.matrix)
        self.edge_on = self.min_scale <= self.scale * math.sin(math.radians(3))
        self.inverse = None if self.edge_on else np.linalg.inv(self.matrix)
        self._h, self._v = self.matrix.T.tolist()

    @classmethod
    def from_view(cls, view):
        frame = view.sketch_frame
        o = np.asarray(frame["o"])
        origin = np.asarray(view.qt_position(o))
        return cls(origin, view.qt_position(o + frame["u"]) - origin,
                   view.qt_position(o + frame["v"]) - origin)

    def screen(self, xy):
        return self.origin + self.matrix @ xy

    def unproject(self, pixel):
        if self.edge_on:
            return None
        return self.inverse @ (pixel - self.origin)

    def distance(self, a, b):
        x, y = a[0]-b[0], a[1]-b[1]
        h, v = self._h, self._v
        return math.hypot(x*h[0] + y*v[0], x*h[1] + y*v[1])

    def project_line(self, p, start, direction):
        """Closest point on a projected line, with its original plane parameter."""
        h, v = self._h, self._v
        dx, dy = p[0]-start[0], p[1]-start[1]
        x = direction[0]*h[0] + direction[1]*v[0]
        y = direction[0]*h[1] + direction[1]*v[1]
        t = (x*(dx*h[0]+dy*v[0]) + y*(dx*h[1]+dy*v[1])) / max(1e-24, x*x+y*y)
        return [start[0]+t*direction[0], start[1]+t*direction[1]], t

    def nearest(self, p, curve, limit):
        """Return a point on the finite curve within limit screen pixels."""
        if curve["kind"] == "line":
            a, b = curve["points"]
            q, t = self.project_line(p, a, (b[0]-a[0], b[1]-a[1]))
            if t < 0 or t > 1:
                q = a if t < 0 else b
        else:
            center, radius = curve["center"], curve["radius"]
            if abs(math.dist(p, center) - radius) * self.min_scale > limit:
                return None
            q = self._nearest_round(p, curve)
        return q if self.distance(p, q) <= limit else None

    def _nearest_round(self, p, curve):
        """Minimise pixel distance to a projected circle, including short arcs."""
        center, r = np.asarray(curve["center"]), curve["radius"]
        delta = p - center
        # In principal axes, squared screen distance is proportional to
        # (r cos(a) - x)^2 + k (r sin(a) - y)^2. Test all stationary
        # angles, not just the radial direction (wrong for a tilted circle).
        x, y = self.axes @ delta
        k = (self.min_scale / self.scale) ** 2
        if abs(k - 1) < 1e-9:
            angles = [math.atan2(delta[1], delta[0])]
        else:
            d = r*(k-1)
            # Substitute t = tan(a/2). The omitted point at pi is
            # stationary when y=0 and must also be considered.
            roots = np.roots([k*y, 2*(x-d), 0, 2*(x+d), -k*y])
            candidates = [2*math.atan(t.real) for t in roots if abs(t.imag) < 1e-8]
            candidates.append(math.pi)
            angles = []
            for a in candidates:
                u, v = self.axes.T @ [math.cos(a), math.sin(a)]
                angles.append(math.atan2(v, u))
        if curve["kind"] == "arc":
            start, end = curve["start"], curve["end"]
            angles = [a for a in angles if (a-start) % math.tau <= end-start]
            angles.extend((start, end))
        points = (center + r*np.array([math.cos(a), math.sin(a)]) for a in angles)
        return min(points, key=lambda q: self.distance(p, q))

    def grid_lines(self, width, height, spacing):
        """Thin each line family separately using perpendicular pixel spacing."""
        if self.edge_on:
            return
        center = np.array([width/2, height/2])
        for row in self.inverse:
            norm = np.linalg.norm(row)
            # Each row maps pixel displacements to one plane coordinate.
            minimum = 10 * norm / spacing
            decade = 10 ** max(0, math.floor(math.log10(minimum)))
            step = spacing * next(i*decade for i in (1, 2, 5, 10) if i*decade >= minimum)
            middle = row @ (center-self.origin)
            half = abs(row[0])*width/2 + abs(row[1])*height/2
            direction = np.array([-row[1], row[0]]) * math.hypot(width, height) / norm
            for i in range(math.ceil((middle-half)/step), math.floor((middle+half)/step)+1):
                point = center + (i*step-middle)*row/(norm*norm)
                yield point-direction, point+direction, i % 5 == 0

    def axis(self, index):
        """Return the screen tip and label centre of a finite H or V arrow."""
        delta = self.matrix[:, index] * (75 / self.scale)
        length = np.linalg.norm(delta)
        unit = delta / max(length, 1e-12)
        tip = self.origin + max(20., length)*unit
        label = tip + unit*12
        # Seen almost edge-on, both arrows can point in nearly the same
        # direction. Keep each label clear of the other selectable shaft.
        other = self.matrix[:, 1 - index]
        if unit @ other > 0:
            offset = label - self.origin
            separation = offset - other * ((offset @ other) / (other @ other))
            gap = np.linalg.norm(separation)
            if 0 < gap < 16:
                label += separation * ((16 - gap) / gap)
        return tip, label
