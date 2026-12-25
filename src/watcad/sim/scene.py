"""Simulation scenes mounted in an existing Part viewport, sharing its camera."""

from dataclasses import replace
from html import escape

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
    QScrollArea, QToolButton, QVBoxLayout, QWidget,
)
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkCellPicker

from ..displaylayers import set_cell_colors
from ..viewdata import DisplayData
from ..viewport import AXES_VIEWPORT, _edge_mesh
from .viewer import ResultPlot, result_fields


def _value(condition):
    kind = condition["type"]
    if kind == "clamp":
        return ""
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
    for face in faces:
        ids = np.flatnonzero(data.face_ids == face)
        if not len(ids):
            continue
        triangles = data.points[data.triangles[ids]]
        centers = triangles.mean(axis=1)
        if kind == "force":
            # A planar rectangle may have only two triangles. Include interior
            # samples near each corner so a large face can show three arrows.
            samples = .68 * triangles + .32 * centers[:, None, :]
            centers = np.vstack((centers, samples.reshape(-1, 3)))
        chosen = np.linalg.norm(centers - centers.mean(axis=0), axis=1).argmin()
        if kind == "displacement":
            # Zero means constrained on that axis. Only None means free.
            for axis, value in zip(np.eye(3), condition["vector_mm"]):
                if value is not None:
                    yield centers[chosen], -axis if value < 0 else axis
            continue
        distance = np.full(len(centers), np.inf)
        count = {"pressure": 5, "force": 3}.get(kind, 1)
        for _ in range(min(len(centers), count)):
            if kind == "pressure":
                normal = data.normals[ids[chosen]]
                direction = -normal if condition["pressure_MPa"] >= 0 else normal
            elif kind == "force":
                direction = condition["vector_N"]
            else:
                direction = data.normals[ids[chosen]]
            yield centers[chosen], direction
            distance = np.minimum(distance, np.linalg.norm(centers - centers[chosen], axis=1))
            chosen = distance.argmax()


class _Symbols(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.guides = []
        self.hits = []
        self.hide()

    def set_conditions(self, conditions, data):
        self.hits.clear()
        self.guides = [(c, list(_guides(c, indices, data))) for c, indices in conditions
                       if c.get("visible", True)] if data else []
        self.setVisible(bool(self.guides))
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
            for condition, guides in self.guides:
                kind = condition["type"]
                color = QColor("#57f1a2" if kind in ("clamp", "displacement") else
                               "#deb0ff" if kind == "gravity" else "#ff7069")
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
                    if kind == "force":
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
                    held = kind == "displacement" and condition["vector_mm"][np.argmax(abs(delta))] == 0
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
                if label is None:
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


def _button(layout, title, callback, checkable=False):
    button = QToolButton()
    button.setText(title)
    button.setCheckable(checkable)
    button.clicked.connect(callback)
    layout.addWidget(button, 1)
    return button


class _Controls(QScrollArea):
    """A compact overlay; scrolling keeps controls reachable in a tiled window."""

    def __init__(self, scene):
        super().__init__(scene.view)
        self.scene = scene
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("analysis")
        self.setWidget(body)
        body.setStyleSheet("""
        QWidget#analysis { background: #203246; border: 1px solid #7990a6; }
        QLabel, QCheckBox { color: #f2f7fc; font-size: 12px; }
        QToolButton { background: #394f65; color: white; padding: 4px; border-radius: 3px; }
        QToolButton:checked { background: #ffad37; color: #162336; }
        QToolButton:disabled { color: #97a4b0; }
        """)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(7, 7, 7, 7)
        layout.setSpacing(4)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.modes = {mode: _button(row, mode.title(), lambda _, m=mode: scene.switch(m), True)
                      for mode in ("setup", "mesh", "results")}
        self.fold = _button(row, "−", self.collapse, True)
        self.fold.setToolTip("Collapse results")
        self.fold.setFixedWidth(22)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.results = QWidget()
        layout.addWidget(self.results)
        details = QVBoxLayout(self.results)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(4)
        ab = QHBoxLayout()
        details.addLayout(ab)
        self.ab = [_button(ab, letter, lambda _, i=i: scene.choose(i), True) for i, letter in enumerate("AB")]
        self.field = QComboBox()
        details.addWidget(self.field)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        details.addWidget(self.summary)
        details.addWidget(QLabel("Deformation scale"))
        row = QHBoxLayout()
        details.addLayout(row)
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0., 1e6)
        self.scale.setKeyboardTracking(False)
        self.scale.setSuffix(" ×")
        row.addWidget(self.scale)
        self.auto = _button(row, "Auto", lambda: self.set_scale(None), True)
        _button(row, "1×", lambda: self.set_scale(1.))
        self.reference = QCheckBox("Show undeformed mesh")
        self.edges = QCheckBox("Show element edges")
        for box, prop in ((self.reference, "reference"), (self.edges, "edges")):
            details.addWidget(box)
            box.setChecked(bool(scene.doc.view.get(prop)))
            box.toggled.connect(scene.deform)
        self.field.currentTextChanged.connect(scene.field_changed)
        self.scale.valueChanged.connect(self.set_scale)
        self.results.hide()
        self.hide()

    def collapse(self, collapsed):
        self.fold.setText("+" if collapsed else "−")
        self.fold.setToolTip("Expand results" if collapsed else "Collapse results")
        self.results.setVisible(not collapsed)
        self.place()

    def set_scale(self, value):
        self.scene.doc.view["scale"] = value
        self.auto.setChecked(value is None)
        with QSignalBlocker(self.scale):
            self.scale.setValue(self.scene.auto_scale if value is None else value)
        self.scene.deform()

    def place(self):
        view = self.scene.view
        self.widget().layout().activate()
        size = self.widget().sizeHint()
        wide = len(self.scene.results) == 2 and not self.fold.isChecked()
        width = min(view.width(), 318 if wide else max(238, min(252, size.width())))
        # Reserve the lower strip for the scalar bar, including its maximum.
        bottom = int(view.height()*.87) if self.scene.mode == "results" else view.height() - 12
        height = min(size.height(), max(52, bottom - 34))
        top = min(int(view.height()*.23), max(5, bottom - height))
        self.setGeometry(max(0, view.width() - width - 12), top, width, height)
        self.raise_()


class SimulationScene(QObject):
    mode_changed = Signal(str)

    def __init__(self, view, doc, on_select, on_edit):
        super().__init__(view)
        self.view, self.doc = view, doc
        self.on_select, self.on_edit = on_select, on_edit
        self.mode, self.selected, self.hovered = "", [], None
        self.busy = False
        self.conditions = []
        self.setup_snapshot = None
        self.data = self.plot = self.current_mesh = None
        self.actors = []
        self.results = self.fields = ()
        self.overlay = _Symbols(view)
        self.overlay.setGeometry(view.rect())
        self.controls = _Controls(self)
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
        view.interactor.installEventFilter(self)

    def set_busy(self, value):
        self.busy = bool(value)
        self.controls.setEnabled(not self.busy)
        self._hover(None)

    def _reset(self):
        self.view.cancel_navigation()
        if self.plot is not None:
            self.plot.clear()
        self.view.surface_picker.InitializePickList()
        if self.actors:
            self.view.remove_actor(self.actors, reset_camera=False, render=False)
        self.actors = []
        self.overlay.set_conditions([], None)
        self.setup_snapshot = None
        self.data = self.current_mesh = self.plot = self.hovered = None
        self.results = self.fields = ()

    def _mesh(self):
        if self.doc.active is None:
            return None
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
        for name, button in c.modes.items():
            button.setChecked(name == mode)
        c.fold.setVisible(mode == "results")
        c.results.setVisible(mode == "results" and not c.fold.isChecked())
        c.note.setText(note)
        c.note.setVisible(bool(note))
        c.show()
        c.place()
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
            self.select(selected)
            self._show("setup")
            return
        self._reset()
        if part is None:
            self._show("setup", "Empty PartBody" if getattr(self.doc, "empty_body", False) else
                       "Part unavailable. Relink to edit conditions.")
            return
        data = DisplayData.from_snapshot(part.snapshot["bodies"][0])
        self.ids = np.array([f.index for f in part.faces])[data.face_ids]
        self.data = replace(data, face_ids=self.ids)
        surface = pv.PolyData(data.points, np.column_stack((np.full(len(data.triangles), 3), data.triangles)))
        surface.cell_data["Normals"] = data.normals
        surface.GetCellData().SetActiveNormals("Normals")
        self.actor = self.view.add_mesh(surface, color="#aec2d0", ambient=.38, diffuse=.62,
                                        reset_camera=False, render=False)
        self.actors.append(self.actor)
        self.view.surface_picker.AddPickList(self.actor)
        if data.edges:
            edge = self.view.add_mesh(_edge_mesh(data.edges), color="#132739", line_width=2, lighting=False,
                                      pickable=False, reset_camera=False, render=False)
            edge.mapper.SetResolveCoincidentTopologyToPolygonOffset()
            edge.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -2)
            self.actors.append(edge)
        self.setup_snapshot = part.snapshot
        self.selected = list(dict.fromkeys(selected))
        self._paint()
        self.overlay.set_conditions(self.conditions, self.data)
        self._show("setup")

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

    def _paint(self):
        colors = np.tile(np.array([174, 194, 208], np.uint8), (len(self.ids), 1))
        if self.hovered is not None:
            colors[self.ids == self.hovered] = (5, 212, 222)
        if self.selected:
            colors[np.isin(self.ids, self.selected)] = (255, 174, 60)
        set_cell_colors(self.actor, colors)
        self.view.redraw()

    def symbols(self, conditions):
        self.conditions = list(conditions)
        self.overlay.set_conditions(self.conditions, self.data)
        self.controls.raise_()

    def mesh(self, mesh):
        if mesh is None:
            self.setup()
            return
        tri = mesh["triangles"]
        self._reset()
        self.current_mesh = mesh
        surface = pv.PolyData(mesh["points"], np.column_stack((np.full(len(tri), 3), tri)))
        self.actor = self.view.add_mesh(surface, show_edges=True, color="#9bc9d7", edge_color="#142333",
                                        reset_camera=False, render=False)
        self.view.surface_picker.AddPickList(self.actor)
        self.actors.append(self.actor)
        count = len(mesh["tets"])
        note = f"{count:,} tetrahedra  ·  {len(mesh['points']):,} vertices"
        if self.doc.part is None:
            note += "\nSaved mesh  ·  " + self.doc.status(self.doc.active)
        self._show("mesh", note)

    def highlight_region(self, region):
        mesh = self.current_mesh
        if mesh is not None:
            vertices = mesh["tets"][mesh["regions"] == region].ravel()
            selected = np.isin(mesh["triangles"][:, 0], vertices)
            colors = np.where(selected[:, None], [255, 91, 70], [155, 201, 215]).astype(np.uint8)
            set_cell_colors(self.actor, colors)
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
        r = self.results[index]
        self.plot = ResultPlot(self.view, r, self.fields[index])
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
            self.doc.view.update(edges=c.edges.isChecked(), reference=c.reference.isChecked())
            self.plot.redraw(c.scale.value(), c.reference.isChecked(), c.edges.isChecked())

    def _pick(self, x, y):
        hit = self.view.pick_surface(x, y)
        return int(self.ids[hit[0]]) if hit else None

    def click(self, x, y):
        if self.busy or self.data is None or self.overlay.hit(QPointF(x, y)):
            return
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
            self._hover(self._pick(point.x(), point.y()))
        elif kind in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel,
                      QEvent.Type.NativeGesture, QEvent.Type.FocusOut):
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
