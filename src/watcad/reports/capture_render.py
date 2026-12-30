"""Orthographic report renderer. Reuse CAD and Simulation display meshes without an OpenGL window."""
from copy import copy

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .images import _dimensions, from_rgba


def _unit(v):
    norm = np.linalg.norm(v)
    if norm < 1e-12 or not np.isfinite(norm):
        raise ValueError("Invalid camera direction.")
    return v / norm


def _vector(v):
    a = np.asarray(v, float)
    if a.shape != (3,) or not np.isfinite(a).all():
        raise ValueError("Invalid view vector.")
    return a


class Frame:
    def __init__(self, settings):
        self.s = settings
        w, h = self.w, self.h = int(settings["width"]), int(settings["height"])
        _dimensions(w, h)
        camera = settings["camera"]
        self.at = _vector(camera["focal_point"])
        z = _unit(_vector(camera["position"]) - self.at)
        x = _unit(np.cross(_vector(camera["up"]), z))
        self.basis = np.column_stack((x, np.cross(x, z), z))
        scale = float(camera["parallel_scale"])
        if not 0 < scale < 1e20:
            raise ValueError("Invalid camera scale.")
        self.scale = h / (2 * scale)
        self.unit = max(1, round(min(w, h) / 500))
        self.dark = settings.get("background") == "Dark"
        self.ink = "#ffffff" if self.dark else "#243443"
        self.pixels = np.empty((h, w, 4), np.uint8)
        self.pixels[:] = ((32, 65, 90, 255) if self.dark else
                          (255, 255, 255, 0 if settings.get("background") == "Transparent" else 255))
        self.depth = np.full((h, w), -np.inf, np.float32)
        self.clipped = self.visible = False
        self.notes = []
        self.legend = None

    def project(self, points):
        result = (np.asarray(points) - self.at) @ self.basis
        result[..., :2] *= self.scale
        result[..., :2] += [self.w / 2, self.h / 2]
        if not np.isfinite(result).all():
            raise ValueError("Invalid model coordinates.")
        return result

    def solid(self, points, triangles, colors, *, nodal=None, palette=None, light=True):
        triangles = np.asarray(triangles)
        if not len(triangles):
            return
        vertices = self.project(points)
        self.clipped |= bool(np.any((vertices[:, :2] < 0) | (vertices[:, :2] > [self.w, self.h])))
        a, b, c = np.asarray(points)[triangles].transpose(1, 0, 2)
        if light:
            n = np.cross(b-a, c-a)
            n /= np.maximum(1e-15, np.linalg.norm(n, axis=1, keepdims=True))
            shade = .68 + .32 * np.abs(n @ self.basis @ _unit(np.array([-.3, -.6, .65])))
            colors = np.broadcast_to(colors, (len(triangles), len(colors) if np.ndim(colors) == 1 else colors.shape[1]))
            colors = colors.copy()
            colors[:, :3] = colors[:, :3] * shade[:, None]
        projected = vertices[triangles]
        # Bound scratch arrays for large flat faces independently of the output resolution.
        lo = np.floor(np.clip(projected[:, :, :2].min(axis=1), 0, [self.w, self.h])).astype(int)
        hi = np.ceil(np.clip(projected[:, :, :2].max(axis=1), 0, [self.w, self.h])).astype(int)
        for i in np.flatnonzero((lo < hi).all(axis=1)):
            a, b, c = projected[i]
            x0, y0 = lo[i]
            x1, y1 = hi[i]
            d = (b[1]-c[1])*(a[0]-c[0]) + (c[0]-b[0])*(a[1]-c[1])
            if abs(d) < 1e-9:
                continue
            x = np.arange(x0, x1) + .5 - c[0]
            rows = max(1, 100000 // (x1-x0))
            for top in range(y0, y1, rows):
                end = min(y1, top + rows)
                y = np.arange(top, end)[:, None] + .5 - c[1]
                u = ((b[1]-c[1])*x + (c[0]-b[0])*y)/d
                v = ((c[1]-a[1])*x + (a[0]-c[0])*y)/d
                z = c[2] + u*(a[2]-c[2]) + v*(b[2]-c[2])
                buf = self.depth[top:end, x0:x1]
                mask = (u >= -1e-8) & (v >= -1e-8) & (u+v <= 1.00000001) & (z > buf)
                if not mask.any():
                    continue
                if nodal is not None:
                    p, q, r = nodal[triangles[i]]
                    rgb = palette(r + u[mask]*(p-r) + v[mask]*(q-r))
                else:
                    rgb = colors[i]
                    if len(rgb) == 4 and rgb[3] == 0:
                        continue
                buf[mask] = z[mask]
                target = self.pixels[top:end, x0:x1]
                if rgb.shape[-1] == 3:
                    target[..., :3][mask] = rgb
                    target[..., 3][mask] = 255
                else:
                    target[mask] = rgb
                self.visible = True

    def edge(self, path, color=(36, 52, 67), *, through=False):
        if not len(path):
            return
        p = self.project(path)
        for a, b in zip(p[:-1], p[1:]):
            if np.any(np.maximum(a, b)[:2] < 0) or np.any(np.minimum(a, b)[:2] > [self.w, self.h]):
                continue
            count = min(self.w*4 + self.h*4, int(np.ceil(np.max(abs(a-b)[:2])))+2)
            xyz = np.linspace(a, b, count)
            valid = ((xyz[:, :2] >= 0) & (xyz[:, :2] < [self.w, self.h])).all(axis=1)
            x, y = xyz[valid, :2].astype(int).T
            if not through:
                ok = xyz[valid, 2] >= self.depth[y, x] - max(.02, .8/self.scale)
                x, y = x[ok], y[ok]
            if len(x):
                self.visible = True
            for k in range(self.unit):
                j = np.minimum(x + k, self.w-1) if abs(a[1]-b[1]) > abs(a[0]-b[0]) else x
                i = np.minimum(y + k, self.h-1) if j is x else y
                self.pixels[i, j, :len(color)] = color
                if len(color) == 3:
                    self.pixels[i, j, 3] = 255

    def wire(self, poly):
        if poly is not None and poly.n_lines:
            ids = poly.lines
            start = 0
            while start < len(ids):
                end = start + ids[start] + 1
                self.edge(poly.points[ids[start+1:end]])
                start = end

    def finish(self):
        if not self.visible:
            raise ValueError("Nothing visible in the saved view. Check visibility, section and camera.")
        image = Image.fromarray(self.pixels)
        pen = ImageDraw.Draw(image)
        size = max(12, round(min(self.w/38, self.h/25)))
        font = ImageFont.load_default(size=size)
        for pt, vec, color, text in self.notes:
            x, y = pt
            end = (x, y)
            if np.linalg.norm(vec) > 1.e-6:
                dx, dy = _unit(vec) * size
                start = (x - 2.4*dx, y - 2.4*dy)
                pen.line((start, end), fill=color, width=3*self.unit)
                pen.polygon((end, (x-.65*dx+.26*dy, y-.65*dy-.26*dx),
                             (x-.65*dx-.26*dy, y-.65*dy+.26*dx)), fill=color)
            else:
                pen.ellipse((x-4, y-4, x+4, y+4), fill=color)
            if text:
                label = text[:96].replace("\n", " ")
                width = font.getlength(label)
                left = max(5, min(self.w-width-10, x-width/2))
                top = y-4*size if y > 5*size else y+3*size
                pen.rectangle((left-5, top-4, left+width+5, top+size+6), fill=color)
                pen.text((left, top), label, fill="white", font=font)
        if self.legend:
            title, low, high, palette = self.legend
            x, y = self.w//4, self.h-2*size
            length = self.w//2
            gradient = palette(np.linspace(low, high, length))
            image.paste(Image.fromarray(np.repeat(gradient[None], max(2, size//2), axis=0)), (x, y))
            pen.text((self.w/2, y-6), title, anchor="mb", font=font, fill=self.ink)
            for j in range(5):
                pen.text((x+j*length/4, y+size*.7), f"{low+(high-low)*j/4:.4g}",
                         font=font, fill=self.ink, anchor="mt")
        if self.s.get("axes"):
            for d, label, color in zip(self.basis, "XYZ", ("#dc4639", "#25a658", "#368be0")):
                start = np.array([3*size, self.h-3*size])
                pen.line([tuple(start), tuple(start+1.8*size*d[:2])], fill=color, width=3*self.unit)
                pen.text(tuple(start+2.4*size*d[:2]), label, anchor="mm", fill=color, font=font)
        crop = self.s.get("crop", [0, 0, 1, 1])
        if len(crop) != 4 or not (0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1):
            raise ValueError("Invalid capture area.")
        if crop != [0, 0, 1, 1]:
            image = image.crop(tuple(round(f*d) for f, d in zip(crop, image.size * 2)))
        return from_rgba(*image.size, image.tobytes()), self.clipped


def _conditions(frame, data, conditions):
    from ..sim.scene import _guides, _value
    if data is None or not frame.s.get("annotations"):
        return
    for condition, faces in conditions:
        kind = condition["type"]
        color = "#16816b" if kind in ("clamp", "displacement", "vertex_displacement") else "#c94722"
        for i, (point, vector) in enumerate(_guides(condition, faces, data)):
            text = ""
            if not i and frame.s.get("labels", True):
                text = f"{condition.get('name', kind.title())}  {_value(condition)}".strip()
            frame.notes.append((frame.project(point)[:2], (np.asarray(vector) @ frame.basis)[:2], color, text))


def _simulation(frame, doc):
    from ..sim.conditions_display import (_Surface, _normals, _result_conditions, _ResultBoundary,
                                           visible_conditions, CONDITION_COLORS)
    from ..sim.section_geometry import MeshSection, cad_cap, clip, cut_result
    from ..sim.scene_plot import CADShape
    from ..sim.viewer import _surface, result_fields
    from matplotlib import colormaps
    s = frame.s
    plane = s.get("plane")
    if plane is not None:
        plane = _vector(plane[0]), _unit(_vector(plane[1]))
    if s["mode"] != "results":
        doc = copy(doc)
        doc.active_id = s.get("case")
        conditions = list(visible_conditions(doc)) if s.get("annotations") else []
        if s["mode"] == "setup":
            cad = CADShape(doc.part)
            surface = clip(cad.surface, plane).triangulate()
            if not surface.n_cells:
                return
            cap = cad_cap(cad.surface, plane)
            if cap.n_cells:
                frame.solid(cap.points, cap.triangulate().regular_faces, [215, 190, 145])
            ids, wire = surface["face_id"], clip(cad.outline, plane)
        else:
            mesh = doc.generated_mesh(s["mesh"])
            section = MeshSection(mesh)
            surface = section.surface(plane)
            if not surface.n_cells:
                return
            boundary = surface["boundary"]
            ids = np.where(boundary >= 0, np.asarray(mesh["face_ids"])[boundary], -1)
            wire = section.wire if section.wire is not None else surface.extract_all_edges()
        points, tri = surface.points, surface.regular_faces
        colors = np.tile([174, 194, 208], (len(tri), 1))
        for cond, faces in conditions:
            colors[np.isin(ids, faces)] = CONDITION_COLORS[cond["type"]]
        frame.solid(points, tri, colors)
        frame.wire(wire)
        _conditions(frame, _Surface(points, tri, ids, _normals(points, tri)), conditions)
        return

    result = doc.results[s["case"]]
    results = [result] + [doc.results[uid] for uid in s.get("compare", ())]
    title = s["field"]
    fields = [result_fields(r) for r in results]
    values, assoc = fields[0][title]
    low, high = min(f[title][0].min() for f in fields), max(f[title][0].max() for f in fields)
    limit = max(abs(low), abs(high))
    cmap = colormaps["coolwarm" if low < 0 else "turbo"]
    low, high = (-limit if low < 0 else 0), limit or 1
    lut = cmap(np.linspace(0, 1, 256), bytes=True)[:, :3]

    def palette(v):
        return lut[np.clip((v-low) * (255/(high-low)), 0, 255).astype(int)]

    scale = s.get("scale")
    if scale is None:
        maximum = max(f["Displacement [mm]"][0].max() for f in fields)
        span = max(np.linalg.norm(np.ptp(r.arrays["nodes"], axis=0)) for r in results)
        scale = max(1, .08*span/maximum) if maximum else 1.
    elif not 0 <= scale <= 1e6:
        raise ValueError("Invalid deformation scale.")
    if s.get("legend"):
        frame.legend = f"{title}   /   Deformation x {scale:.3g}", low, high, palette
    a = result.arrays
    surface, wire = _surface(a)
    wire.points = surface.points = surface.points + scale * a["displacement_mm"][surface["node"]]
    target = surface.point_data if assoc == "node" else surface.cell_data
    target["field"] = values[surface[assoc]]
    cap, cut_wire = cut_result(a, scale, plane, (values, assoc))
    for patch in (clip(surface, plane), cap):
        if patch.n_cells:
            patch = patch.triangulate()
            if assoc == "node":
                frame.solid(patch.points, patch.regular_faces, None, nodal=patch["field"], palette=palette, light=False)
            else:
                frame.solid(patch.points, patch.regular_faces, palette(patch["field"]), light=False)
    if s.get("edges"):
        frame.wire(clip(wire, plane))
        frame.wire(cut_wire)
    if s.get("annotations"):
        _conditions(frame, _ResultBoundary(result).surface(scale, plane), _result_conditions(doc, result))


def _design(frame, snapshot, doc, styles):
    from ..graphics import mesh_colors, rgba
    from ..geometryview import _pieces, visible, properties, to_world
    s = frame.s
    style = s.get("style", "edges")
    mesh = snapshot["mesh"]
    if mesh:
        if style != "wireframe":
            colors = mesh_colors(snapshot, "face", styles)[mesh["triangle_face_ids"]]
            frame.solid(mesh["points"], mesh["triangles"], colors)
        if style != "shading":
            for i, (edge, color) in enumerate(zip(mesh["edges"], mesh_colors(snapshot, "edge", styles))):
                if mesh["edge_seam"][i] or style == "sharp" and mesh["edge_tangent"][i]:
                    continue
                frame.edge(edge, color, through=style == "wireframe")
    geometry = snapshot.get("geometries", {})
    for uid, value in geometry.items():
        if not visible(doc, ("geometry", uid), set(s.get("hidden_geometry", ())), s.get("hidden_bodies", ())):
            continue
        color = rgba(properties(doc, geometry, ("geometry", uid), doc.appearance))
        for item in _pieces(value):
            if "mesh" in item:
                mesh = item["mesh"]
                frame.solid(mesh["points"], mesh["triangles"], color)
                for edge in item["edges"]:
                    frame.edge(edge)
            elif item["kind"] == "Plane":
                frame.edge(to_world(item["frame"], [[-12,-12],[12,-12],[12,12],[-12,12],[-12,-12]]), color)
            elif item["kind"] == "Point":
                point = np.asarray(item["point"])
                for d in np.eye(3):
                    frame.edge([point-d, point+d], color)
            else:
                frame.edge(item["points"], color)


def render_view(owner, settings, ws=None, snapshot=None):
    from ..viewdata import assemble_snapshot
    frame = Frame(settings)
    if settings["mode"] == "part":
        raw = snapshot if snapshot is not None else owner.snapshot
        hidden = set(settings["hidden_bodies"]) | set(raw.get("consumed", ()))
        _design(frame, assemble_snapshot(raw, hidden), owner.document, owner.document.appearance)
    elif settings["mode"] == "product":
        _design(frame, ws.scene.snapshot, ws.scene.graphic, ws.scene.styles)
    else:
        _simulation(frame, owner)
    return frame.finish()
