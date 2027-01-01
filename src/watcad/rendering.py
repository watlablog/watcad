"""Orthographic software depth buffer for the kernel's triangle mesh.

Matplotlib's 3D painter ordering can show an interior hole wall through a
large exterior face. Resolve visibility per pixel before composing the PNG.
No geometry or mesh connectivity is altered by this renderer.
"""

import numpy as np

CAMERA = np.array([np.cos(np.deg2rad(55)) * np.cos(np.deg2rad(28)),
                   -np.sin(np.deg2rad(55)) * np.cos(np.deg2rad(28)), np.sin(np.deg2rad(28))])
RIGHT = np.cross([0, 0, 1], CAMERA)
RIGHT /= np.linalg.norm(RIGHT)
UP = np.cross(CAMERA, RIGHT)
BASIS = np.column_stack((RIGHT, UP, CAMERA))


def rasterize(mesh: dict, width: int = 1200) -> tuple[np.ndarray, tuple]:
    normals = np.asarray(mesh["face_normals"], dtype=float)
    corners = np.array([[x, y, z] for x in (-4, 104) for y in (-4, 64) for z in (-2, 12)]) @ BASIS
    minimum, maximum = corners[:, :2].min(axis=0), corners[:, :2].max(axis=0)
    light = np.array([-.3, -.5, .8])
    light /= np.linalg.norm(light)
    colors = np.clip((.6 + .4 * np.maximum(0, normals @ light))[:, None] * [.38, .63, .78], 0, 1)
    image = rasterize_view(mesh, width, BASIS, minimum, maximum, colors)
    return image, (minimum[0], maximum[0], minimum[1], maximum[1])


def rasterize_view(mesh, width, basis, minimum, maximum, colors, *, background=1.):
    """Draw triangles with per-triangle RGB and an orthographic view in model units."""
    points = np.asarray(mesh["points"], dtype=float)
    indices = np.asarray(mesh["triangles"], dtype=int)
    normals = np.asarray(mesh["face_normals"], dtype=float)
    size = maximum - minimum
    height = max(2, round(width * size[1] / size[0]))
    projected = points @ basis
    projected[:, :2] = (projected[:, :2] - minimum) / size * [width - 1, height - 1]
    image = np.empty((height, width, 3), dtype=float)
    image[...] = background
    depth = np.full((height, width), -np.inf)
    for ids, normal, color in zip(indices, normals, colors, strict=True):
        if normal @ basis[:, 2] <= 1e-8:
            continue
        triangle = projected[ids]
        low = np.maximum(0, np.floor(triangle[:, :2].min(axis=0)).astype(int))
        high = np.minimum([width - 1, height - 1], np.ceil(triangle[:, :2].max(axis=0)).astype(int))
        x0, y0 = low
        x1, y1 = high
        if x1 < x0 or y1 < y0:
            continue
        yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        x, y = xx + .5, yy + .5
        a, b, c = triangle
        denominator = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(denominator) < 1e-12:
            continue
        wa = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / denominator
        wb = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / denominator
        wc = 1 - wa - wb
        z = wa * a[2] + wb * b[2] + wc * c[2]
        target = depth[y0:y1 + 1, x0:x1 + 1]
        visible = (wa >= -1e-10) & (wb >= -1e-10) & (wc >= -1e-10) & (z > target)
        target[visible] = z[visible]
        image[y0:y1 + 1, x0:x1 + 1][visible] = color

    # Draw sampled BRep edges only where their depth agrees with the visible
    # surface. The tolerance accounts for the mesh's 0.01 mm chord error.
    for edge in mesh.get("edges", []):
        edge = np.asarray(edge) @ basis
        edge[:, :2] = (edge[:, :2] - minimum) / size * [width - 1, height - 1]
        for start, end in zip(edge[:-1], edge[1:], strict=True):
            count = max(2, int(np.ceil(np.max(np.abs(end[:2] - start[:2])))) + 1)
            samples = np.linspace(start, end, count)
            x, y = np.floor(samples[:, :2]).astype(int).T
            inside = (x >= 0) & (x < width) & (y >= 0) & (y < height)
            x, y, z = x[inside], y[inside], samples[inside, 2]
            visible = z >= depth[y, x] - .02
            image[y[visible], x[visible]] = np.array([36, 55, 70]) / 255
    return image
