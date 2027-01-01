"""Dashed spans of CAD boundaries behind opaque triangles in parallel views."""

import numpy as np


def _overlaps(lines, facets, margin=0.):
    """Cull in the view plane, limiting the size of each temporary matrix."""
    low_x, low_y = (facets[:, :, :2].min(axis=1) - margin).T.copy()
    high_x, high_y = (facets[:, :, :2].max(axis=1) + margin).T.copy()
    start, end = lines[:, :, :2].min(axis=1), lines[:, :, :2].max(axis=1)
    step = max(1, 262144 // max(len(facets), 1))
    for i in range(0, len(lines), step):
        a, b = start[i:i + step], end[i:i + step]
        hits = np.flatnonzero((a[:, 0, None] <= high_x) & (b[:, 0, None] >= low_x)
                              & (a[:, 1, None] <= high_y) & (b[:, 1, None] >= low_y))
        if hits.size:
            row, col = np.divmod(hits, len(facets))
            yield i + row, col


def _clip(indices, distances):
    """Clip t in [0, 1] to affine half-spaces given at both line endpoints."""
    first, last = distances[:, 0], distances[:, 1]
    delta = last - first
    roots = np.divide(-first, delta, out=np.zeros_like(first), where=delta != 0)
    enter = np.max(roots, axis=1, where=delta > 0, initial=0.)
    leave = np.min(roots, axis=1, where=delta < 0, initial=1.)
    keep = (enter < leave - 1e-10) & ~((delta == 0) & (first < 0)).any(axis=1)
    return indices[keep], enter[keep], leave[keep]


def _merge(spans):
    """Union overlapping intervals per segment, including adjacent triangles."""
    if not any(len(s[0]) for s in spans):
        return np.empty(0, int), np.empty(0), np.empty(0)
    indices, start, end = (np.concatenate(column) for column in zip(*spans))
    order = np.lexsort((start, indices))
    indices, start = indices[order], start[order]
    # Map different segments to disjoint unit intervals for one running max.
    high = np.maximum.accumulate(2 * indices + end[order])
    split = np.flatnonzero(2 * indices[1:] + start[1:] > high[:-1] + 1e-9) + 1
    first, last = np.r_[0, split], np.r_[split - 1, -1]
    return indices[first], start[first], high[last] - 2 * indices[last]


def _complement(count, spans):
    """Visible spans are the gaps before, between and after the hidden spans."""
    indices, start, end = spans
    counts = np.bincount(indices, minlength=count)
    owners = np.repeat(np.arange(count), counts + 1)
    lower, upper = np.zeros(len(owners)), np.ones(len(owners))
    lower[np.arange(len(end)) + indices + 1] = end
    upper[np.arange(len(start)) + indices] = start
    keep = upper > lower + 1e-9
    return owners[keep], lower[keep], upper[keep]


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def hidden_intervals(lines, triangles):
    """Camera x, y are in mm. Increasing z points away from the viewer.

    In a parallel projection barycentric coordinates and depth difference are
    affine along each segment. Clip against all four at once, including when
    an edge crosses the face plane within a projected triangle.
    """
    origin = triangles[:, 0]
    ab, ac = triangles[:, 1] - origin, triangles[:, 2] - origin
    area = _cross(ab, ac)
    valid = np.abs(area) > 1e-12
    far = lines[:, :, 2].max(axis=1)
    near = triangles[:, :, 2].min(axis=1)
    spans = []
    for i, j in _overlaps(lines, triangles):
        # Ignore edge-on facets and geometry behind both endpoints.
        keep = valid[j] & (far[i] > near[j] + 1e-6)
        i, j = i[keep], j[keep]
        local = lines[i] - origin[j, None]
        u = _cross(local, ac[j, None]) / area[j, None]
        v = _cross(ab[j, None], local) / area[j, None]
        w = 1 - u - v
        # Most broad-phase hits miss the actual triangle, e.g. slender fans
        # around a hole. Reject these before solving for depth and clipping.
        inside = ((np.maximum(u[:, 0], u[:, 1]) >= -1e-10)
                  & (np.maximum(v[:, 0], v[:, 1]) >= -1e-10)
                  & (np.maximum(w[:, 0], w[:, 1]) >= -1e-10))
        i, j, u, v, w = i[inside], j[inside], u[inside], v[inside], w[inside]
        dz = local[inside, :, 2] - u * ab[j, None, 2] - v * ac[j, None, 2]
        spans.append(_clip(i, np.stack((u + 1e-10, v + 1e-10, w + 1e-10, dz - 1e-6), axis=2)))
    return _merge(spans)


def _portions(lines, indices, start, end):
    a, b = lines[indices, 0], lines[indices, 1]
    return a[:, None] + (b - a)[:, None] * np.column_stack((start, end))[:, :, None]


def _mask_visible(dashes, ids, visible):
    """Cut out the solid strokes, in particular coincident front/back rims."""
    occluded = []
    for i, j in _overlaps(dashes, visible, 1.):
        axis = visible[j, 1] - visible[j, 0]
        lengths = np.linalg.norm(axis, axis=1)
        keep = lengths > 1e-8
        i, j = i[keep], j[keep]
        unit = (axis[keep] / lengths[keep, None])[:, None]
        local = dashes[i] - visible[j, 0, None]
        along = (local * unit).sum(axis=2)
        across = _cross(local, unit)
        occluded.append(_clip(i, np.stack((along, lengths[keep, None] - along,
                                           1. + across, 1. - across), axis=2)))
    if not occluded:
        return dashes, ids
    k, a, b = _complement(len(dashes), _merge(occluded))
    return _portions(dashes, k, a, b), ids[k]


def dashed_lines(lines, edge_ids, hidden, size, ratio, alpha=None):
    """Create dashes in display pixels, keeping the phase across curve samples."""
    bounds = np.asarray(size, float)
    i, a, b = hidden
    spans = _portions(lines, i, a, b)
    # Clip to the viewport before counting dashes at extreme zoom levels.
    k, p, q = _clip(np.arange(len(i)), np.concatenate((spans, bounds - spans), axis=2))
    low, high = a[k], b[k]
    i = i[k]
    lengths = np.linalg.norm(lines[:, 1] - lines[:, 0], axis=1)
    offsets = np.cumsum(lengths) - lengths
    offsets -= offsets[np.r_[0, np.flatnonzero(np.diff(edge_ids)) + 1]][edge_ids]
    x = offsets[i] + lengths[i] * (low + (high - low) * p)
    y = offsets[i] + lengths[i] * (low + (high - low) * q)
    period = 9 * ratio
    first = np.floor(x / period)
    counts = np.maximum(0, np.ceil(y / period) - first).astype(int)
    owner = np.repeat(np.arange(len(i)), counts)
    phase = first[owner] + np.arange(len(owner)) - (np.cumsum(counts) - counts)[owner]
    left = np.maximum(x[owner], phase * period)
    right = np.minimum(y[owner], phase * period + 5 * ratio)
    keep = right - left > 1e-6
    row = i[owner[keep]]
    dashes = _portions(lines, row, (left[keep] - offsets[row]) / lengths[row],
                       (right[keep] - offsets[row]) / lengths[row])
    j, start, end = _complement(len(lines), hidden)
    visible = _portions(lines, j, start, end)
    if alpha is not None:
        # Fully transparent strokes neither show dashes nor mask another edge.
        visible = visible[alpha[edge_ids[j]] > 0]
        keep = alpha[edge_ids[row]] > 0
        dashes, row = dashes[keep], row[keep]
    return _mask_visible(dashes, edge_ids[row], visible)


class HiddenLines:
    """One non-pickable overlay below the sketch and global axes renderers."""

    def __init__(self, view):
        self.view = view
        self.actor = None
        self.paused = False
        self.clear()

    def clear(self):
        if self.actor is not None:
            renderer = self.view.renderer
            renderer.RemoveObserver(self._observer)
            renderer.RemoveViewProp(self.actor)
            self.actor = self._observer = None
        self._data = self._orientation = self._projection = None
        self._colors = self._opaque = self._ids = self._lines = self._hidden = None

    def update(self, data, face_opaque, edge_colors):
        from vtkmodules.vtkRenderingCore import vtkActor2D, vtkPolyDataMapper2D

        # Kinematics can replace the static assembly actors with moving ones.
        # The static projection would leave a ghost of the original assembly.
        if self.paused or not data.edges or not np.any(face_opaque):
            self.clear()
            return
        if self.actor is None:
            mapper = vtkPolyDataMapper2D()
            mapper.SetColorModeToDirectScalars()
            mapper.SetScalarModeToUseCellData()
            self.actor = vtkActor2D()
            self.actor.SetMapper(mapper)
            self.actor.PickableOff()
            self.actor.UseBoundsOff()
            self.view.renderer.AddViewProp(self.actor)
            # Resizing and restoring a camera can trigger VTK renders directly.
            self._observer = self.view.renderer.AddObserver("StartEvent", self._draw)
        if self._data is not data or not np.array_equal(face_opaque, self._opaque):
            self._data = data
            self._opaque = np.copy(face_opaque)
            self._orientation = None
        if self._orientation is None or not np.array_equal(edge_colors, self._colors):
            self._colors = np.copy(edge_colors)
            self._projection = None
        self._draw()

    def _draw(self, *_):
        import pyvista as pv

        camera = self.view.camera
        direction = np.asarray(camera.direction)
        orientation = tuple(direction.round(12)), tuple(np.round(camera.up, 12))
        if orientation != self._orientation:
            right = np.cross(direction, camera.up)
            norm = np.linalg.norm(right)
            if norm < 1e-12:
                # VTK can briefly align up and direction while changing views.
                return
            right /= norm
            self._basis = np.column_stack((right, np.cross(right, direction), direction))
            data = self._data
            self._ids = np.repeat(np.arange(len(data.edges)), [len(e) - 1 for e in data.edges])
            paths = np.concatenate(data.edges) @ self._basis
            offsets = np.arange(len(self._ids)) + self._ids
            self._lines = np.stack((paths[offsets], paths[offsets + 1]), axis=1)
            facets = (data.points @ self._basis)[data.triangles[self._opaque]]
            self._hidden = hidden_intervals(self._lines, facets)
            self._orientation = orientation
            self._projection = None
        size = self.view.render_window.GetSize()
        ratio = size[0] / max(1, self.view.interactor.width())
        projection = size, ratio, camera.parallel_scale, tuple(camera.focal_point)
        if min(size) <= 0 or projection == self._projection:
            return
        center = np.asarray(camera.focal_point) @ self._basis[:, :2]
        scale = size[1] / (2 * camera.parallel_scale)
        xy = (self._lines[:, :, :2] - center) * scale + np.asarray(size) / 2
        alpha = self._colors[:, 3] if self._colors.shape[1] == 4 else None
        dashes, ids = dashed_lines(xy, self._ids, self._hidden, size, ratio, alpha)
        self.actor.SetVisibility(bool(len(ids)))
        if len(ids):
            points = np.column_stack((dashes.reshape(-1, 2), np.zeros(2 * len(ids))))
            cells = np.column_stack((np.full(len(ids), 2), np.arange(len(points)).reshape(-1, 2)))
            mesh = pv.PolyData(points, lines=cells.ravel())
            mesh.cell_data["colors"] = self._colors[ids]
            mesh.GetCellData().SetActiveScalars("colors")
            self.actor.GetMapper().SetInputData(mesh)
            self.actor.GetProperty().SetOpacity(.6)
            self.actor.GetProperty().SetLineWidth(max(1., ratio))
        self._projection = projection
