"""Simulation scenes mounted in an existing Part viewport, sharing its camera."""

from html import escape

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget
from vtkmodules.vtkRenderingCore import vtkCellPicker

from ..displaylayers import set_cell_colors
from ..viewport import AXES_VIEWPORT
from .conditions_display import CONDITION_COLORS, FOCUS_COLOR, ConditionDisplay
from .mesh_display import MeshTargets, quality_overlay
from .scene_controls import ViewControls
from .scene_plot import CADShape, WorkbenchPlot, lines, perimeter
from .section_controls import SectionController
from .section_geometry import MeshSection, cad_cap, clip
from .viewer import result_fields
from .evaluation_display import Evaluations


def _value(condition):
    kind = condition["type"]
    if kind == "clamp":
        return ""
    if kind == "traction":
        return "XYZ [MPa]"
    if kind == "vertex_displacement":
        kind = "displacement"
    if kind == "pressure":
        return f"{condition['pressure_MPa']:g} MPa"
    field, unit = {"force": ("vector_N", "N"), "displacement": ("vector_mm", "mm"),
                   "gravity": ("vector_m_s2", "m/s²")}[kind]
    items = [f"{axis} {v:g}" for axis, v in zip("XYZ", condition[field]) if v is not None and
             (v or kind == "displacement")]
    return (", ".join(items) or "0") + " " + unit


def _comparison(results, fields, title):
    """Always subtract A from B, including when showing case B."""
    rows = []
    for letter, result in zip("AB", results):
        material = result.metrics.get("material", {}).get("name", "—")
        force = ", ".join(f"{v:.4g}" for v in result.metrics.get("force_N", ()))
        rows.append(f"<b>{letter}</b> &nbsp;{escape(material)} &nbsp; F ({force}) N")
    units = title.split("[")[-1].rstrip("]")
    numbers = (
        (f"Min [{units}]", [f[title][0].min() for f in fields]),
        (f"Max [{units}]", [f[title][0].max() for f in fields]),
        ("Mesh [mm]", [r.mesh.get("quality", {}).get("size_mm", 0.) for r in results]),
        ("|U| max [mm]", [f["Displacement [mm]"][0].max() for f in fields]),
        ("VM max [MPa]", [f["Von Mises [MPa]"][0].max() for f in fields]),
        ("|F| [N]", [np.linalg.norm(r.metrics.get("force_N", ())) for r in results]),
        ("|R| [N]", [np.linalg.norm(r.arrays["reaction_N"].sum(axis=0)) for r in results]),
    )
    body = "".join(
        f"<tr><td>{label}</td><td>{a:.5g}</td><td>{b:.5g}</td><td>{b-a:.4g}</td></tr>"
        for label, (a, b) in numbers)
    return ("<br>".join(rows) + "<table width='100%'><tr><th></th><th>A</th><th>B</th>"
            f"<th>B − A</th></tr>{body}</table>")


def _guides(condition, faces, data):
    """Place symbols on the actual triangles, including holes and curved faces."""
    kind = condition["type"]
    if kind == "gravity":
        yield (data.points.max(axis=0) + data.points.min(axis=0)) / 2, condition["vector_m_s2"]
        return
    if kind == "vertex_displacement":
        point = condition["point_mm"]
        if np.any(np.linalg.norm(data.points - point, axis=1) <= 1e-7):
            for axis, value in zip(np.eye(3), condition["vector_mm"]):
                if value is not None:
                    yield point, -axis if value < 0 else axis
        return
    for face in faces:
        ids = np.flatnonzero(data.face_ids == face)
        if not len(ids):
            continue
        triangles = data.points[data.triangles[ids]]
        centers = triangles.mean(axis=1)
        if kind in ("force", "traction"):
            # A planar rectangle may have only two triangles. Include interior
            # samples near each corner so a large face can show three arrows.
            samples = .68 * triangles + .32 * centers[:, None, :]
            centers = np.vstack((centers, samples.reshape(-1, 3)))
        chosen = np.linalg.norm(centers - centers.mean(axis=0), axis=1).argmin()
        if kind == "traction":
            from .traction import traction_values
            # For a deformed view, use the original coordinates and normals.
            ref = getattr(data, "reference", None)
            source = triangles if ref is None else ref[data.triangles[ids]]
            mids = source.mean(axis=1)
            samples = .68 * source + .32 * mids[:, None, :]
            sample_xyz = np.vstack((mids, samples.reshape(-1, 3)))
            sample_normal = data.normals[np.r_[ids, np.repeat(ids, 3)]]

        if kind == "displacement":
            # Zero means constrained on that axis. Only None means free.
            for axis, value in zip(np.eye(3), condition["vector_mm"]):
                if value is not None:
                    yield centers[chosen], -axis if value < 0 else axis
            continue
        distance = np.full(len(centers), np.inf)
        count = {"pressure": 5, "force": 3, "traction": 5}.get(kind, 1)
        for _ in range(min(len(centers), count)):
            if kind == "pressure":
                normal = data.normals[ids[chosen]]
                direction = -normal if condition["pressure_MPa"] >= 0 else normal
            elif kind == "traction":
                try:
                    direction = traction_values(condition["vector_MPa"], sample_xyz[chosen], sample_normal[chosen])
                except ValueError:
                    # An undefined visual sample must never prevent load inspection.
                    direction = np.zeros(3)
            elif kind == "force":
                direction = condition["vector_N"]
            else:
                direction = data.normals[ids[chosen]]
            if kind != "traction" or np.linalg.norm(direction) > 1.e-12:
                yield centers[chosen], direction
            distance = np.minimum(distance, np.linalg.norm(centers - centers[chosen], axis=1))
            chosen = distance.argmax()


class _Symbols(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.labels = True
        self.highlighted = None
        self.guides = []
        self.hits = []
        self.hide()

    def set_conditions(self, conditions, data):
        self.hits.clear()
        self.guides = [(c, list(_guides(c, indices, data))) for c, indices in conditions
                       if c.get("visible", True)] if data else []
        layer = getattr(self, "evaluations", None)
        self.setVisible(bool(self.guides or layer and (layer.rows or layer.draft)))
        self.update()

    def hit(self, pos):
        return next((ident for box, ident in reversed(self.hits) if box.contains(pos)), None)

    def paintEvent(self, event):
        view = self.parentWidget()
        if view._disposed or min(view.render_window.GetSize()) <= 0:
            return
        self.hits.clear()
        basis = view.qt_positions(np.eye(3)) - view.qt_position((0., 0., 0.))
        basis /= max(1e-10, np.linalg.norm(basis[:, 0]))
        labels, markers = [], set()
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if hasattr(self, "evaluations"):
                self.evaluations.paint(painter)
            for condition, guides in self.guides:
                kind = condition["type"]
                selected = self.highlighted and self.highlighted == condition.get("id")
                color = QColor(*(FOCUS_COLOR if selected else CONDITION_COLORS[kind]))
                label = None
                force_tips = []
                for point, vector in guides:
                    tip = QPointF(*view.qt_position(point))
                    if not self.rect().adjusted(-40, -40, 40, 40).contains(tip.toPoint()):
                        continue
                    delta = np.asarray(vector, float)
                    projected = (delta / max(1e-12, np.linalg.norm(delta))) @ basis
                    norm = np.linalg.norm(projected)
                    direction = QPointF(*(projected / norm)) if norm > .04 else QPointF(0, -1)
                    side = QPointF(direction.y(), -direction.x())
                    if kind in ("force", "traction"):
                        # Avoid a stack of parallel arrows on a foreshortened face.
                        if any(abs(QPointF.dotProduct(tip - p, side)) < 12 and
                               (tip - p).manhattanLength() < 55 for p in force_tips):
                            continue
                        force_tips.append(tip)
                    # Offset coincident symbols but keep a leader to the face.
                    anchor = tip
                    for offset in (0, 1, -1, 2, -2, 3, -3):
                        tip = anchor + side * (offset * 22)
                        cell = (round(tip.x()/18), round(tip.y()/18))
                        if cell not in markers:
                            break
                    markers.add(cell)
                    if tip != anchor:
                        painter.setPen(QPen(color, 1.2))
                        painter.drawLine(anchor, tip)
                    held = (kind in ("displacement", "vertex_displacement")
                            and condition["vector_mm"][np.argmax(abs(delta))] == 0)
                    end = tip - direction * 35
                    for stroke, width in ((QColor("#132434"), 5), (color, 2.5)):
                        painter.setPen(QPen(stroke, width))
                        if kind == "clamp":
                            painter.drawLine(tip - side*16, tip + side*16)
                            for n in (-12, -6, 0, 6, 12):
                                p = tip + side*n
                                painter.drawLine(p, p + direction*8 - side*4)
                            end = tip + direction*12
                        elif norm <= .04:
                            painter.drawEllipse(tip, 8, 8)
                            if not held and delta @ view.camera.direction < 0:
                                painter.drawPoint(tip)
                            else:
                                painter.drawLine(tip-QPointF(4, 4), tip+QPointF(4, 4))
                                painter.drawLine(tip-QPointF(4, -4), tip+QPointF(4, -4))
                            end = tip + QPointF(0, -10)
                        else:
                            painter.drawLine(tip, end)
                            head = tip - direction * 10
                            if held:
                                painter.drawLine(tip - side*7, tip + side*7)
                                painter.drawLine(end - side*7, end + side*7)
                            else:
                                painter.drawPolyline(QPolygonF([head - side*5, tip, head + side*5]))
                    if condition.get("id"):
                        self.hits.append((QRectF(tip, end).normalized().adjusted(-8, -8, 8, 8), condition["id"]))
                    if label is None:
                        label = end
                if label is None or not self.labels:
                    continue
                labels.append((label, color, condition))
            boxes = [QRectF(view.sim_scene.controls.geometry())]
            metrics = painter.fontMetrics()
            for label, color, condition in labels:
                name = condition.get("name", condition["type"].title())
                value = _value(condition)
                room = max(0, self.width() - 22)
                name = metrics.elidedText(name, Qt.TextElideMode.ElideRight,
                                          max(0, room - metrics.horizontalAdvance("  " + value)))
                text = metrics.elidedText((name + "  " + value).strip(), Qt.TextElideMode.ElideMiddle, room)
                box = QRectF(0, 0, metrics.horizontalAdvance(text)+16, 24)
                box.moveCenter(label + QPointF(0, -17))
                box.moveLeft(max(3., min(box.left(), self.width() - box.width() - 3)))
                box.moveTop(max(3., min(box.top(), self.height() - box.height() - 3)))
                if any(box.intersects(other) for other in boxes):
                    options = (box.translated(0, sign * y) for y in range(26, self.height(), 26)
                               for sign in (-1, 1))
                    box = next((b for b in options if b.top() >= 3 and b.bottom() < self.height()
                                and not any(b.intersects(other) for other in boxes)), box)
                boxes.append(box)
                painter.setPen(QPen(color, 1.4))
                painter.drawLine(label, box.center())
                painter.setBrush(QColor("#e8192b3b"))
                painter.drawRoundedRect(box, 4, 4)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
                if condition.get("id"):
                    self.hits.append((box, condition["id"]))


class SimulationScene(QObject):
    mode_changed = Signal(str)
    evaluate_requested = Signal(str)

    def __init__(self, view, doc, on_select, on_edit):
        super().__init__(view)
        self.view, self.doc = view, doc
        self.on_select, self.on_edit = on_select, on_edit
        self.mode, self.selected, self.hovered = "", [], None
        self.busy = False
        self.conditions = []
        self.setup_snapshot = None
        self.data = self.plot = self.current_mesh = None
        self.actor = self.plane = self.mesh_section = self.region = None
        self._cad_snapshot = self._cad = None
        self.result_index = 0
        self.actors = []
        self.targets = MeshTargets(self)
        self.highlighted_cells = None
        self.results = self.fields = ()
        self.overlay = _Symbols(view)
        self.overlay.evaluations = self.evaluations = Evaluations(self)
        self.overlay.setGeometry(view.rect())
        self.controls = ViewControls(self)
        self.condition_display = ConditionDisplay(self)
        # Suspend the existing CAD drawing and picker. Do not clear the
        # renderer or recreate the Qt/VTK widget when changing workbenches.
        view.cancel_navigation()
        self.saved = view.data, view.surface_picker
        self.visible = [a for a in view.renderer.GetViewProps() if a.GetVisibility()]
        for actor in self.visible:
            actor.VisibilityOff()
        self.layers = [layer for layer in (getattr(view.geometry_layer, "wire", None),
                                          getattr(view.sketch_display, "renderer", None))
                       if layer and layer.GetDraw()]
        for layer in self.layers:
            layer.DrawOff()
        view.sim_scene = self
        view.data = None
        view.surface_picker = vtkCellPicker()
        view.surface_picker.PickFromListOn()
        view.surface_picker.SetTolerance(1e-6)
        if not hasattr(view, "global_axes"):
            view.global_axes = view.add_axes(interactive=False, viewport=AXES_VIEWPORT, color="white")
        self.axes_viewport = view.renderer.axes_widget.GetViewport()
        view.interactor.installEventFilter(self)
        self.section = SectionController(self)

    def position_axes(self):
        # VTK uses a normalized lower-left origin, Qt uses top-left logical pixels.
        w, h = self.view.width(), self.view.height()
        if not w or not h:
            return
        right = max(1, self.controls.x() - 8)
        size = min(right, 140, .20 * min(w, h))
        top = min(12, h - size)
        self.view.renderer.axes_widget.SetViewport(
            (right - size)/w, 1 - (top + size)/h, right/w, 1 - top/h)

    def set_busy(self, value):
        self.busy = bool(value)
        self.controls.setEnabled(not self.busy)
        self.section.set_busy(self.busy)
        self._hover(None)

    def _clear_geometry(self):
        self.view.surface_picker.InitializePickList()
        if self.actors:
            self.view.remove_actor(self.actors, reset_camera=False, render=False)
        self.actors = []
        self.actor = None

    def _reset(self):
        self.view.cancel_navigation()
        self.targets.clear()
        self.highlighted_cells = None
        self.evaluations.clear()
        self.condition_display.clear()
        if self.plot is not None:
            self.plot.clear()
        self._clear_geometry()
        self.setup_snapshot = None
        self.mesh_section = self.region = None
        self.data = self.current_mesh = self.plot = self.hovered = None
        self.results = self.fields = ()

    def _shape(self):
        if self._cad_snapshot is not self.doc.part.snapshot:
            self._cad = CADShape(self.doc.part)
            self._cad_snapshot = self.doc.part.snapshot
        return self._cad

    def set_plane(self, plane):
        """Temporary world-space section, shared across views but never persisted."""
        self.plane = plane
        if self.mode == "setup" and self.data is not None:
            self.hovered = None
            self._draw_setup()
        elif self.mode == "mesh" and self.current_mesh is not None:
            self._draw_mesh()
        elif self.mode == "results" and self.plot is not None:
            self.deform()
            return
        self.condition_display.refresh()
        self.view.redraw()

    @property
    def mesh_id(self):
        """Standalone meshes can be displayed before a case exists."""
        return self.doc.view.get("mesh_id")

    @mesh_id.setter
    def mesh_id(self, uid):
        if uid:
            self.doc.view["mesh_id"] = uid
        else:
            self.doc.view.pop("mesh_id", None)

    def _mesh(self):
        if self.mesh_id and any(s["id"] == self.mesh_id for s in self.doc.specs):
            mesh = self.doc.generated_mesh(self.mesh_id)
            if mesh is not None:
                return mesh
        if self.doc.active is None:
            return next((mesh for spec in self.doc.specs
                         if (mesh := self.doc.generated_mesh(spec["id"])) is not None), None)
        if self.doc.part is None:
            saved = self.doc.meshes.get(self.doc.saved_mesh_key(self.doc.active))
            if saved is not None:
                return saved
            result = self.doc.results.get(self.doc.active_id)
            return result.mesh if result else None
        return self.doc.meshes.get(self.doc.mesh_key(self.doc.active))

    def _show(self, mode, note=""):
        self.mode = self.doc.view["mode"] = mode
        c = self.controls
        c.modes["setup"].setEnabled(self.doc.part is not None)
        c.modes["mesh"].setEnabled(self._mesh() is not None)
        c.modes["results"].setEnabled(self.doc.active_id in self.doc.results)
        c.set_mode(mode, note)
        self.condition_display.refresh()
        self.view.redraw()
        self.mode_changed.emit(mode)

    def switch(self, mode):
        try:
            if mode == "setup":
                self.setup(self.selected)
            elif mode == "mesh":
                self.mesh(self._mesh())
            else:
                self.result(self.doc.results[self.doc.active["id"]])
        except (ValueError, OSError) as exc:
            self._show(self.mode, f"Data unavailable. {exc}")

    def setup(self, selected=()):
        part = self.doc.part
        # Editing a condition or switching studies only changes annotations.
        # Keep the native picker and actors for the same PartBody.
        if part is not None and self.setup_snapshot is part.snapshot:
            if self.targets.targets:
                self.targets.show([])
            self.select(selected)
            self._show("setup")
            return
        self._reset()
        if part is None:
            self._show("setup", "Empty PartBody" if getattr(self.doc, "empty_body", False) else
                       "Part unavailable. Relink to edit conditions.")
            return
        self.data = self._shape().data
        self.setup_snapshot = part.snapshot
        self.selected = list(dict.fromkeys(selected))
        self._draw_setup()
        self._show("setup")

    def _draw_setup(self):
        self._clear_geometry()
        shape = self._shape()
        surface = clip(shape.surface, self.plane)
        self.ids = surface.cell_data["face_id"] if surface.n_cells else np.empty(0, int)
        if surface.n_cells:
            self.actor = self.view.add_mesh(surface, color="#aec2d0", ambient=.38, diffuse=.62,
                                            reset_camera=False, render=False)
            self.actors.append(self.actor)
            self.view.surface_picker.AddPickList(self.actor)
            self._paint(render=False)
        if "cad_edge" not in shape.outline.cell_data:
            shape.outline.cell_data["cad_edge"] = np.arange(shape.outline.n_cells)
        edges = clip(shape.outline, self.plane)
        edge_actor = None
        if edges.n_cells:
            edge_actor = lines(self.view, edges, "#132739", 2)
            edge_actor.PickableOn()
            self.actors.append(edge_actor)
        self.targets.setup(edge_actor)
        cap = cad_cap(shape.surface, self.plane)
        if cap.n_cells:
            # The cap blocks picking through it and supports middle-click pivot,
            # but _pick accepts only real CAD faces for loads and restraints.
            actor = self.view.add_mesh(cap, color="#edcca1", lighting=False, reset_camera=False, render=False)
            self.actors.append(actor)
            self.view.surface_picker.AddPickList(actor)
            rim = perimeter(cap)
            if rim.n_cells:
                self.actors.append(lines(self.view, rim, "#584733", 2))

    def select(self, indices):
        selected = list(dict.fromkeys(indices))
        if self.selected == selected and self.mode == "setup":
            return
        self.selected = selected
        if self.data:
            self._paint()

    def _hover(self, index):
        if self.data and self.hovered != index:
            self.hovered = index
            self._paint()

    def _paint(self, *, render=True):
        if self.actor is None:
            return
        colors = np.tile(np.array([174, 194, 208], np.uint8), (len(self.ids), 1))
        if self.hovered is not None:
            colors[self.ids == self.hovered] = (5, 212, 222)
        if self.selected:
            colors[np.isin(self.ids, self.selected)] = (255, 174, 60)
        set_cell_colors(self.actor, colors)
        if render:
            self.view.redraw()

    def symbols(self, conditions):
        self.conditions = list(conditions)
        self.condition_display.refresh()
        self.controls.raise_()

    def mesh(self, mesh):
        if mesh is None:
            self.setup()
            return
        section = MeshSection(mesh)
        self._reset()
        self.current_mesh = mesh
        self.mesh_section = section
        self._draw_mesh()
        count = len(mesh["tets"])
        quality = mesh.get("quality", {})
        order = quality.get("order", 2)
        nodes = f"{quality['nodes']:,} nodes" if "nodes" in quality else f"{len(mesh['points']):,} vertices"
        note = f"{count:,} TET{4 if order == 1 else 10}  ·  {nodes}"
        if self.mesh_id and any(s["id"] == self.mesh_id for s in self.doc.specs):
            if self.doc.generated_mesh(self.mesh_id) is mesh:
                note = self.doc.spec(self.mesh_id)["name"] + "\n" + note
        if self.doc.part is None and self.doc.active:
            note += "\nSaved mesh  ·  " + self.doc.status(self.doc.active)
        self._show("mesh", note)

    def _draw_mesh(self):
        self._clear_geometry()
        surface = self.mesh_section.surface(self.plane)
        if not surface.n_cells:
            return
        wire = self.mesh_section.wire
        self.actor = self.view.add_mesh(surface, show_edges=wire is None, color="#9bc9d7", edge_color="#142333",
                                        reset_camera=False, render=False)
        self.view.surface_picker.AddPickList(self.actor)
        self.actors.append(self.actor)
        if wire is not None:
            self.actors.append(lines(self.view, wire, "#142333"))
        self._mesh_colors()
        quality_overlay(self)

    def highlight_cells(self, ids):
        self.highlighted_cells = np.asarray(ids, dtype=int)
        self._draw_mesh()
        self.condition_display.refresh()
        self.view.redraw()

    def _mesh_colors(self):
        surface = self.actor.mapper.dataset
        colors = np.where((surface["boundary"] < 0)[:, None], [245, 200, 137], [155, 201, 215]).astype(np.uint8)
        if self.region is not None:
            colors[self.current_mesh["regions"][surface["element"]] == self.region] = (255, 91, 70)
        set_cell_colors(self.actor, colors)

    def highlight_region(self, region):
        if self.current_mesh is not None and self.actor is not None:
            self.region = region
            self._mesh_colors()
            self.view.redraw()

    def result(self, result):
        self._results((result,))

    def compare(self, a, b):
        self._results((a, b))

    def _case_name(self, result):
        return next((case["name"] for case in self.doc.cases if self.doc.results.get(case["id"]) is result),
                    result.study["name"])

    def _results(self, results):
        fields = tuple(result_fields(r) for r in results)
        self._reset()
        self.results = results
        self.fields = fields
        c = self.controls
        with QSignalBlocker(c.field):
            c.field.clear()
            c.field.addItems(list(self.fields[0]))
            c.field.setCurrentText(str(self.doc.view.get("field", "Displacement [mm]")))
        for button, result in zip(c.ab, results):
            button.setToolTip(self._case_name(result))
        for button in c.ab:
            button.setVisible(len(results) > 1)
        span = max(np.linalg.norm(np.ptp(r.arrays["nodes"], axis=0)) for r in results)
        maximum = max(f["Displacement [mm]"][0].max() for f in self.fields)
        self.auto_scale = max(1, .08 * span / maximum) if maximum else 1
        scale = self.doc.view.get("scale")
        c.set_scale(scale if type(scale) in (int, float) and 0 <= scale <= 1e6 else None)
        self.choose(0)

    def choose(self, index):
        if self.plot:
            self.plot.clear()
        self.result_index = index
        r = self.results[index]
        cad = self._shape() if self.doc.matches_shape(r) else None
        self.plot = WorkbenchPlot(self.view, r, self.fields[index], cad)
        for i, button in enumerate(self.controls.ab):
            button.setChecked(i == index)
        self.field_changed(self.controls.field.currentText())
        name = self._case_name(r)
        active = self.doc.active
        if len(self.results) == 1:
            name = active["name"]
            status = self.doc.status(active)
            if status != "Up to date":
                name += f"  ·  {status}\nLast successful run"
        self.evaluations.refresh()
        self._show("results", name)

    def field_changed(self, title):
        if self.plot is None:
            return
        self.doc.view["field"] = title
        values = [f[title][0] for f in self.fields]
        low, high = min(v.min() for v in values), max(v.max() for v in values)
        text = self.plot.plot(title, (low, high))
        if len(values) == 2:
            text = _comparison(self.results, self.fields, title)
        else:
            text += "\nReaction XYZ [N]\n" + ", ".join(
                f"{x:.4g}" for x in self.results[0].arrays["reaction_N"].sum(axis=0))
        self.controls.summary.setText(text)
        self.controls.place()
        self.deform()

    def deform(self):
        if self.plot:
            c = self.controls
            reference, mesh = c.reference.isChecked(), c.edges.isChecked()
            transparency = c.transparency.value()
            self.doc.view.update(edges=mesh, reference=reference, transparency=transparency)
            c.opacity_row.setVisible(reference)
            c.fallback.setVisible(reference and self.plot.cad is None)
            c.percent.setText(f"{transparency}%")
            c.place()
            self.plot.redraw(c.scale.value(), reference, mesh, plane=self.plane, transparency=transparency)
            if self.mode == "results":
                self.condition_display.refresh()

    def _pick(self, x, y):
        hit = self.view.pick_surface(x, y)
        if (hit and self.data is not None and self.actor is not None
                and self.view.surface_picker.GetActor() == self.actor and 0 <= hit[0] < len(self.ids)):
            return int(self.ids[hit[0]])
        return None

    def click(self, x, y):
        if self.evaluations.editor and not self.busy:
            self.evaluations.editor.pick(x, y)
            return
        if self.targets.editor and self.data is not None:
            hit = self.targets.pick(x, y)
            if hit:
                self.targets.editor.toggle_target(*hit)
            return
        if self.busy or self.data is None or self.overlay.hit(QPointF(x, y)):
            return
        if self.targets.targets:
            self.targets.show([])
            self.select([])
        index = self._pick(x, y)
        if index is not None:
            ids = list(self.selected)
            if index in ids:
                ids.remove(index)
            else:
                ids.append(index)
            self.select(ids)
            self.on_select(ids)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Resize:
            self.overlay.setGeometry(self.view.rect())
            self.controls.place()
        if self.busy or self.data is None:
            return False
        if kind == QEvent.Type.MouseMove and not event.buttons() and not self.view.navigating:
            point = event.position()
            if self.targets.editor:
                self.targets.move(self.targets.pick(point.x(), point.y()))
            else:
                self._hover(self._pick(point.x(), point.y()))
        elif kind in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel,
                      QEvent.Type.NativeGesture, QEvent.Type.FocusOut):
            self.targets.move(None)
            self._hover(None)
        elif kind == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
            target = self.overlay.hit(event.position())
            if target:
                self.on_edit(target)
                return True
        return False

    def clear(self):
        view = self.view
        if view.sim_scene is not self:
            return
        view.interactor.removeEventFilter(self)
        self.section.dispose()
        view.renderer.axes_widget.SetViewport(*self.axes_viewport)
        self._reset()
        view.sim_scene = None
        view.data, view.surface_picker = self.saved
        for layer in self.layers:
            layer.DrawOn()
        for actor in self.visible:
            actor.VisibilityOn()
        for widget in (self.overlay, self.controls):
            widget.hide()
            widget.deleteLater()
        view.redraw()
        self.deleteLater()
