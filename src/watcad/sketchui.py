"""Sketcher interaction controller and transient, in-canvas annotations/input."""

from collections import deque
from copy import deepcopy
from dataclasses import replace
import math

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer
from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QFrame, QPushButton

from .cadview import to_world
from . import external, sketch as sk
from .constraintpanel import ConstraintPanel
from .graphics import prune_sketch_appearance
from .sketchrefs import SketchReferences
from .dimensions import DIMENSIONS, DimensionController
from .sketchcanvas import SketchCanvas
from .sketchdrag import SketchDrag
from .sketchprojection import SelectionWindow, SketchProjection
from .smartpick import SmartPick, apply_pick
from .worker import SketchProcess

class NumericInput(QFrame):
    """A child of the canvas, only visible during one numerical interaction."""
    def __init__(self, editor, fields, callback, title="Numeric Input"):
        super().__init__(editor.view)
        self.setObjectName("SketchNumericInput")
        self.editor, self.callback = editor, callback
        self.setStyleSheet("QFrame#SketchNumericInput { background: #e2e6ec; border: 1px solid #8194aa; }"
                           "QLabel { color: #203650; } QDoubleSpinBox { background: white; color: #203650; }")
        layout = QFormLayout(self)
        self.fields = {}
        for name,value in fields:
            box=QDoubleSpinBox(self)
            box.setDecimals(6); box.setRange(-1e6,1e6); box.setValue(value)
            box.setKeyboardTracking(False)
            box.setObjectName(name)
            self.fields[name]=box; layout.addRow(name,box)
            box.lineEdit().returnPressed.connect(self.accept)
        button=QPushButton("Apply",self); button.clicked.connect(self.accept)
        layout.addRow(title,button)
        self.adjustSize()
        self.anchor = editor.hover if editor.hover is not None else [0, 0]
        self.place()
        self.show(); self.raise_()
        first=next(iter(self.fields.values()))
        first.setFocus(); first.selectAll()

    def place(self):
        x, y = self.editor.screen(self.anchor)
        view = self.editor.view
        self.move(max(4, min(int(x)+18, view.width()-self.width()-8)),
                  max(4, min(int(y)+16, view.height()-self.height()-8)))

    def accept(self):
        for box in self.fields.values():
            box.interpretText()
        values={name:box.value() for name,box in self.fields.items()}
        self.editor.close_input()
        try:
            self.callback(values)
        except (ValueError, KeyError) as error:
            self.editor.show_error(str(error))


class SketchEditor(QObject):
    """Owns interaction only; SketchSession owns definitions and undo history."""
    def __init__(self, sketch, window):
        super().__init__(window)
        self.window, self.view = window, window.viewport
        self.session = sk.SketchSession(sketch)
        self.tool = "Select"
        self.grid = self.auto = self.show_constraints = True
        self.spacing = 1.
        self.construction = False
        self.problem, self.label_hits = [], []
        self.label_bounds = {}
        self.input = None
        self.solving = self.closed = False
        self.worker = SketchProcess()
        self.show_dimensions = True
        self.repeat = False
        self.queue = deque()
        self.provisional = []
        self.picker = SmartPick()
        self.dimensions = DimensionController(self)
        self.dimensions.use_radius = window.sketch_tools.radius.isChecked()
        self.relations = SketchReferences(self)
        self.constraint_panel = ConstraintPanel(self)
        self.clear_guides()
        self.view.sketch_editor = self
        self.transform = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(16)
        self.annotations = SketchCanvas(self)
        self.view.installEventFilter(self)
        self.draw()

    @property
    def sketch(self):
        return self.session.sketch

    @property
    def selection_sketch(self):
        return self.relations.working

    @property
    def selection(self):
        return self.session.selection

    @property
    def displayed_selection(self):
        return self.selection_box.selection if self.selection_box else self.selection

    drawing = {"line", "rectangle", "circle", "arc", "profile", "axis", "point"}

    def screen(self, p):
        return self.projection.screen(p)

    def unproject(self, point):
        return self.projection.unproject(point)

    def update_transform(self):
        view = self.view
        key = (view.camera.GetMTime(), view.width(), view.height(),
               view.render_window.GetSize(), view.devicePixelRatioF())
        if self.closed or key == self.transform or min(view.render_window.GetSize()) <= 0:
            return False
        self.transform = key
        previous = getattr(self, "projection", None)
        self.projection = SketchProjection.from_view(view)
        self.scale = self.projection.scale
        self.annotations.background = None
        self.label_hits = []
        self.label_bounds = {}
        self.box_start = self.selection_box = None
        self.picker.reset()
        if self.input:
            self.input.place()
        if previous and previous.edge_on != self.projection.edge_on:
            self.suspend_hover()
            self.feedback()
        return True

    def ensure_visible(self):
        bounds = self.view.rect().adjusted(12, 12, -12, -12)
        if any(not bounds.contains(QPointF(*self.screen(p)).toPoint())
               for curve in self.annotations.curves.values() for p in sk.samples(curve)):
            self.fit()

    def fit(self):
        curves = self.annotations.curves.values()
        points = (np.vstack([sk.samples(e) for e in curves]) if curves else
                  np.array([[-50, -50], [-50, 50], [50, 50], [50, -50]]))
        view = self.view
        self.update_transform()
        projected = points @ self.projection.matrix.T
        middle = (projected.min(0)+projected.max(0))/2
        xy = ((points.min(0)+points.max(0))/2 if self.projection.edge_on
              else self.projection.inverse @ middle)
        center = to_world(view.sketch_frame, [xy])[0]
        offset = center - np.array(view.camera.focal_point)
        view.camera.position = np.array(view.camera.position) + offset
        view.camera.focal_point = center
        view.rotation_center = center
        width, height = 2*np.max(np.abs(projected - self.projection.matrix @ xy), axis=0) / self.scale
        if self.projection.edge_on:
            # A segment parallel to the eye may project to just one pixel.
            # Keep the full profile in frame on return to Normal View.
            width, height = np.maximum([width, height], np.ptp(points, axis=0))
        view.camera.parallel_scale = max(1., height*.65, width*.65*view.height()/max(1, view.width()))
        view.redraw()
        self.draw()

    def poll(self):
        self.worker.poll()
        if not self.closed and self.update_transform():
            self.annotations.update()

    def open_input(self, fields, callback, title="Numeric Input"):
        self.close_input()
        self.input = NumericInput(self, fields, callback, title)
        self.window.sketch_tools.sync(self)
        self.annotations.update()
        self.feedback()

    def close_input(self):
        if self.input is not None:
            widget, self.input = self.input, None
            widget.hide()
            widget.deleteLater()
            if not self.closed:
                self.window.sketch_tools.sync(self)
            self.annotations.update()
            self.feedback()
        self.view.setFocus()

    def shutdown(self):
        self.closed = True
        self.constraint_panel.close_preview()
        self.constraint_panel.deleteLater()
        self.window.sketch_tools.radius_action.setVisible(False)
        self.view.removeEventFilter(self)
        self.queue.clear()
        self.timer.stop()
        self.worker.close()
        self.dimensions.cancel()
        self.close_input()
        self.annotations.hide()
        self.annotations.deleteLater()
        self.view.set_tool_cursor(None)

    def show_error(self, text, identifiers=()):
        self.problem = list(identifiers)
        self.draw()
        self.window.statusBar().showMessage(text)

    @property
    def closing_profile(self):
        return (not self.hover_hidden and self.tool == "profile" and len(self.pending) > 1
                and self.hover is not None and math.dist(self.hover, self.pending[0]) < sk.DIST_TOL)

    def prompt(self):
        if self.projection.edge_on:
            return "Sketch plane is edge-on. Rotate the view or use Normal View."
        if self.solving:
            return "Solving sketch constraints…"
        if self.input:
            return "Enter a value. Press Enter to apply or Esc to cancel."
        if self.selection_box:
            return "Release to select fully enclosed elements. Esc cancels the selection window."
        if self.hover_error:
            return self.hover_error
        if self.dimensions.active:
            return self.dimensions.prompt()
        if self.tool == "constraints":
            text = self.constraint_panel.prompt()
        elif self.tool in DIMENSIONS:
            required = 1 if self.tool == "dimension" else sk.constraint_count(self.tool)
            count = len([r for r in self.selection if r[0] != "c"])
            if self.tool == "dimension" and count:
                required = 2
            which = ("first", "second", "next")[min(count, 2)]
            text = f"Select the {which} element for {DIMENSIONS[self.tool]}. ({count}/{required})"
        else:
            text = {
                "Select": "Click or drag from empty space to select (Ctrl/Command toggles), then open Constraints.",
                "point": "Click a point position.",
                "line": "Click the endpoint." if self.pending else "Click the first line point.",
                "rectangle": "Click the opposite corner or enter Width and Height." if self.pending else "Click the first corner.",
                "circle": "Click the radius point or enter Diameter." if self.pending else "Click the circle center.",
                "arc": ("Click the arc center.", "Click the arc start point.",
                        "Click the arc end point (counterclockwise).")[min(len(self.pending), 2)],
                "profile": "Click the next point. Click the start to close or press Enter to finish.",
                "axis": "Click the second axis point." if self.pending else "Click the first axis point.",
                "trim": "Hover to preview removal. Click the red segment to trim.",
            }.get(self.tool, "")
            if self.tool in self.drawing:
                if self.closing_profile:
                    text = "Click to close the profile."
                elif self.pick and self.pick.kind:
                    text = f"{self.pick.label}  ·  {text}  Shift disables snapping."
                else:
                    text += "  N for numbers. Shift disables snapping."
            elif self.tool == "trim" and self.preview:
                text = f"{self.trim_warning}." if self.trim_warning else "Click to remove the red segment."
                if self.removed:
                    text += f" {len(self.removed)} constraint(s) to remove: " + ", ".join(map(str, self.removed))
            elif self.drag_pick:
                text = "Drag to move the point. Shift disables snapping."
                if self.drag_pick.kind:
                    text = f"{self.drag_pick.label}  ·  {text}"
            elif self.dimensions.tooltip:
                text = self.dimensions.tooltip
            if self.tool == "Select" and (ref := self.drag_ref or self.preselection):
                if ref in self.annotations.circle_centers:
                    text = "Drag the center to move the circle without resizing it."
                    if self.drag_pick and self.drag_pick.kind:
                        text = f"{self.drag_pick.label}  ·  {text} Shift disables snapping."
                elif ref[0] == "e" and self.annotations.curves.get(ref[1], {}).get("kind") == "circle":
                    radius = self.annotations.curves[ref[1]]["radius"]
                    text = f"Drag the rim to resize about the center.  ·  R {radius:.6g} mm  ·  Ø {2*radius:.6g} mm"
        if self.repeat:
            text += "  Repeat · Click the active tool again or press Esc to stop."
        dof = self.session.result.dof
        return text + f"  |  {'Fully constrained' if dof == 0 else f'Under-constrained: {dof} DOF'}"

    def clear_hover(self):
        self.picker.reset()
        self.dimensions.clear_hover()
        self.hover_error = self.trim_warning = ""
        self.hover_hidden = False
        self.hover = self.raw = self.pick = self.drag_pick = self.preselection = self.preview = None
        self.cuts, self.removed = [], []

    def clear_guides(self):
        self.clear_hover()
        self.anchored = False
        self.numeric_anchor = self.numeric_arc_start = False
        self.pending, self.picks = [], []
        self.profile_ends = None
        self.drag = self.drag_ref = self.drag_label = self.drag_before = None
        self.box_start = self.selection_box = None
        self.enclosed_labels = set()
        self.dimensions.cancel()

    def set_tool(self, tool, repeat=False):
        if self.solving:
            self.defer(lambda: self.set_tool(tool, repeat))
            return
        self.close_input()
        if self.tool == "constraints":
            self.constraint_panel.close_preview()
        if self.drag_label is not None:
            self.session.sketch = self.drag_before
        self.clear_guides()
        self.problem = []
        self.tool, self.repeat = tool, repeat
        selecting = tool in DIMENSIONS
        # Preserve the selected set for the panel, even when the user needs
        # to remove one or more elements before a relation becomes available.
        prior = self.selection.copy()
        self.selection.clear()
        if tool == "constraints":
            self.selection.extend(r for r in prior if r[0] != "c")
            self.constraint_panel.refresh()
            return
        if selecting and len(prior) <= (2 if tool == "dimension" else sk.constraint_count(tool)):
            for ref in prior:
                if ref[0] == "c":
                    continue
                self.hover_error = self.selection_error(ref, False)
                if self.hover_error:
                    break
                self.selection.append(ref)
        self.draw()
        if selecting and not self.hover_error:
            self.dimensions.begin(self.tool)

    def finish_operation(self):
        self.clear_guides()
        if not self.repeat:
            self.tool = "Select"

    def end_profile(self):
        if self.solving:
            self.defer(self.end_profile)
        elif self.tool == "profile":
            self.finish_operation()
            self.draw()

    def draw(self, sketch=None):
        if self.closed or self.view.sketch_frame is None:
            return
        self.update_transform()
        self.annotations.setGeometry(self.view.rect())
        preview = self.constraint_panel.preview
        self.annotations.refresh(sketch or (preview.sketch if preview else self.sketch))
        if self.input:
            self.input.raise_()
        self.window.sketch_tools.sync(self)
        self.window.appearance.refresh()
        self.feedback()

    def feedback(self):
        if self.closed or self.view.navigating or self.window.busy:
            return
        cursor = Qt.CursorShape.ArrowCursor
        if self.projection.edge_on or self.hover_error or self.dimensions.hover_error:
            cursor = Qt.CursorShape.ForbiddenCursor
        elif self.selection_box:
            cursor = Qt.CursorShape.CrossCursor
        elif self.tool == "trim":
            cursor = self.annotations.trim_cursor
        elif self.tool in self.drawing:
            cursor = Qt.CursorShape.CrossCursor
        elif self.dimensions.active:
            cursor = Qt.CursorShape.PointingHandCursor if self.dimensions.candidate else Qt.CursorShape.SizeAllCursor
        elif any(r and r[0] in ("external", "h", "v") for r in (self.drag_ref, self.preselection)):
            cursor = Qt.CursorShape.PointingHandCursor
        elif self.drag_ref and self.drag_ref != sk.ORIGIN:
            cursor = Qt.CursorShape.ClosedHandCursor
        elif self.preselection and self.preselection != sk.ORIGIN:
            if self.tool != "Select":
                cursor = Qt.CursorShape.PointingHandCursor
            else:
                cursor = Qt.CursorShape.SizeAllCursor if self.preselection[0] == "c" else Qt.CursorShape.OpenHandCursor
        self.view.set_tool_cursor(cursor)
        label = f"{len(self.displayed_selection)} selected"
        if self.tool in self.drawing and not self.pending and self.hover is not None and not self.hover_hidden:
            label = f"X {self.hover[0]:.2f}   Y {self.hover[1]:.2f}"
        self.window.selection_label.setText(label)
        text = self.prompt()
        bar = self.window.statusBar()
        if text != bar.currentMessage():
            bar.showMessage(text)

    def suspend_hover(self):
        if self.preselection and self.preselection[0] == "c":
            self.annotations.background = None
        # Keep the last coordinates for numeric entry from the toolbar.
        last = self.hover
        self.clear_hover()
        self.hover, self.hover_hidden = last, True
        self.annotations.update()

    def eventFilter(self, obj, event):
        if obj is self.view and not self.closed:
            kind = event.type()
            if kind == QEvent.Type.Leave and self.view._left_start is None:
                self.suspend_hover()
                self.feedback()
            elif kind in (QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate, QEvent.Type.UngrabMouse):
                self.cancel_selection_box()
                self.suspend_hover()
                if self.drag_ref is not None and not self.solving:
                    # An interrupted drag has no matching release. Restore
                    # labels and solved positions without pushing an undo step.
                    self.worker.cancel()
                    self.session.sketch = self.drag_before
                    self.drag = self.drag_ref = self.drag_label = self.drag_before = None
                    self.draw()
                else:
                    self.feedback()
        return False

    def navigation_changed(self, active):
        """Suspend transients while preserving the command, placed points and chosen references."""
        if self.closed:
            return
        if active:
            self.suspend_hover()
            self.window.selection_label.setText(f"{len(self.selection)} selected")
        else:
            point = self.view.navigation_position
            if point is not None and self.view.rect().contains(point.toPoint()) and not self.input:
                xy = self.view.plane_coordinates(point.x(), point.y())
                if xy is not None:
                    self.pointer("hover", *xy, False)
            self.feedback()

    def hit(self, xy, include_labels=True):
        projection = self.projection
        if xy is None or projection.edge_on:
            return None
        cursor = self.screen(xy)
        self.relations.reason = ""
        allow_3d = self.tool in ("Select", "constraints", "dimension")
        if allow_3d and self.view.mode in ("point", "edge"):
            return self.relations.pick(xy)
        if include_labels:
            for rect, identifier in reversed(self.label_hits):
                if rect.contains(QPointF(*cursor)):
                    return ("c", identifier)
        if self.tool != "trim":
            handle, point = min(self.annotations.handles.items(), key=lambda pair: projection.distance(xy, pair[1]))
            distance = projection.distance(xy, point)
            if distance < 8:
                if self.tool == "Select":
                    centers = self.annotations.circle_centers
                    if handle == sk.ORIGIN:
                        handle = next((r for r in centers if self.annotations.handles[r] == point), handle)
                    # On small or tilted circles the center's pick tolerance
                    # can cover the rim. Compare the two in screen pixels.
                    if handle in centers:
                        rim = centers[handle]
                        nearest = projection.nearest(xy, self.annotations.curves[rim[1]], min(distance, 7.))
                        if nearest is not None and projection.distance(xy, nearest) < distance:
                            return rim
                return handle
        best, limit = None, 7.
        for key, curve in reversed(self.annotations.curves.items()):
            if curve["kind"] == "point":
                continue
            point = projection.nearest(xy, curve, limit)
            if point is not None and (distance := projection.distance(xy, point)) < limit:
                best, limit = ("e", key), distance
        if best:
            return best
        # Only the finite arrows and labels are pickable. Constraint
        # evaluation still uses the exact infinite H and V lines.
        if (self.tool in ("Select", "constraints") or self.tool in DIMENSIONS) and not self.dimensions.active:
            for i, ref in enumerate((sk.H_AXIS, sk.V_AXIS)):
                tip, label = projection.axis(i)
                direction = tip - projection.origin
                t = np.clip((cursor - projection.origin) @ direction / (direction @ direction), 0, 1)
                if math.dist(cursor, label) < 9 or math.dist(cursor, projection.origin + t*direction) < 5:
                    return ref
        if allow_3d and self.view.mode == "all":
            return self.relations.pick(xy)
        return None

    def refresh_pick(self, bypass=False):
        if self.projection.edge_on or self.raw is None or self.tool not in self.drawing:
            return
        self.pick = self.picker.pick(self.sketch, self.raw, 1/self.scale, self.tool, self.pending,
                                     grid=self.spacing if self.grid else None, auto=self.auto, bypass=bypass,
                                     projection=self.projection)
        self.hover = self.pick.xy
        self.annotations.update()
        self.feedback()

    def shift_changed(self, pressed):
        if not self.solving:
            if self.drag_pick and self.drag_ref:
                self.select_or_drag("move", self.raw, True, pressed)
            else:
                self.refresh_pick(bypass=pressed)

    def defer(self, callback, move=False):
        # Coalesce only adjacent motion events. Preserve both edges of every click.
        if move and self.queue and self.queue[-1][0]:
            self.queue.pop()
        self.queue.append((move, callback))

    def drain(self):
        while self.queue and not self.solving and not self.closed and not self.window.busy:
            self.queue.popleft()[1]()

    def apply(self, candidate, done=None, reject_redundant=False, fallback=None, *, dimension=None):
        if self.solving:
            return
        external.prune(candidate)
        prune_sketch_appearance(candidate)
        self.solving = True
        self.problem = []
        self.window.statusBar().showMessage(self.prompt())
        self.annotations.update()
        old_dof = self.session.result.dof

        def completed(result, error):
            nonlocal fallback, candidate
            if self.closed:
                return
            if not error and not result.success and fallback is not None:
                candidate, fallback = fallback, None
                self.worker.submit(candidate, completed)
                return
            self.solving = False
            self.provisional = []
            if error or not result.success:
                self.queue.clear()
                if self.tool in DIMENSIONS:
                    self.selection.clear()
                    self.finish_operation()
                self.show_error(error or result.message, () if error else result.problem)
                return
            if reject_redundant and result.dof == old_dof:
                last = candidate["constraints"][-1]
                # A solved, redundant measure can still be kept as a label.
                last["reference"] = True
                last["value"] = sk.measure(candidate, last["kind"], last["refs"])
                result = replace(self.session.result, sketch=candidate)
            self.session.commit(candidate, result)
            self.selection.clear()
            if done:
                done()
            else:
                self.finish_operation()
            self.draw()
            self.drain()

        self.worker.submit(candidate, completed, dimension=dimension)

    def pointer(self, stage, h, v, dragged, shift=None, multi=None):
        if shift is None:
            shift = bool(self.view.sketch_modifiers & Qt.KeyboardModifier.ShiftModifier)
        if multi is None:
            multi = bool(self.view.sketch_modifiers & (Qt.KeyboardModifier.ControlModifier |
                                                        Qt.KeyboardModifier.MetaModifier))
        if self.solving:
            self.defer(lambda: self.pointer(stage, h, v, dragged, shift, multi), move=stage in ("hover", "move"))
            return
        self.update_transform()
        raw = [h, v]
        if self.projection.edge_on or self.input or (self.view.navigating and stage == "hover"):
            return
        self.hover_hidden = False
        if self.dimensions.pointer(stage, raw, dragged):
            if stage != "release" or self.dimensions.hover_error:
                self.feedback()
            return
        if self.tool in self.drawing:
            if stage == "release" and self.anchored and not dragged:
                self.anchored = False
                return
            self.raw = raw
            self.refresh_pick(shift)
            if stage == "press":
                self.anchored = not self.pending and self.tool != "point"
                if self.anchored:
                    self.create_click(self.hover)
            elif stage == "release":
                self.anchored = False
                self.create_click(self.hover)
            return
        if self.tool == "trim":
            self.trim(stage, raw)
            return
        if stage == "hover":
            ref = self.hit(raw, include_labels=self.tool == "Select")
            self.hover_error = self.relations.reason
            if self.tool in DIMENSIONS and ref:
                self.hover_error = self.selection_error(ref, shift)
                if self.hover_error:
                    ref = None
            if ref != self.preselection:
                old, self.preselection = self.preselection, ref
                if any(r and r[0] == "c" for r in (old, ref)):
                    self.annotations.background = None
                self.annotations.update()
            self.feedback()
            return
        if self.tool == "Select":
            self.select_or_drag(stage, raw, dragged, shift, multi)
        elif self.tool == "constraints":
            if stage == "press":
                ref = self.hit(raw, include_labels=False)
                if not ref and self.relations.reason:
                    self.hover_error = self.relations.reason
                    self.feedback()
                    return
                self.clear_hover()
                if self._select(ref, multi or shift):
                    self.constraint_panel.refresh()
                else:
                    self.annotations.update()
                    self.feedback()
        elif stage == "release":
            ref = self.hit(raw, include_labels=False)
            if ref:
                self.hover_error = self.selection_error(ref, shift)
                self.preselection = None
                if self.hover_error:
                    self.feedback()
                    self.annotations.update()
                    return
                if ref not in self.selection:
                    self.selection.append(ref)
                elif shift:
                    self.selection.remove(ref)
                self.hover = raw
                self.draw()
                self.dimensions.begin(self.tool)

    def selection_error(self, ref, shift):
        if shift and ref in self.selection:
            return ""
        if self.tool == "dimension":
            if len(self.selection) >= 2:
                return "Select at most two elements."
            if ref in self.selection:
                return "Select a different element."
            return ""
        try:
            sk.check_selection(self.selection_sketch, self.tool, [*self.selection, ref], partial=True)
        except sk.SketchError as error:
            return str(error)
        return ""

    def _select(self, ref, multi):
        """Keep the relative order of survivors and append reselected elements."""
        previous = self.selection.copy()
        if not multi:
            self.selection[:] = [] if ref is None else [ref]
        elif ref is not None:
            if ref in self.selection:
                self.selection.remove(ref)
            else:
                self.selection.append(ref)
        return self.selection != previous

    def select_or_drag(self, stage, raw, dragged, shift, multi=False):
        if stage == "press":
            ref = self.hit(raw)
            if self.preselection and self.preselection[0] == "c":
                self.annotations.background = None
            self.clear_hover()
            if ref is None:
                # Preserve the selection until release. Esc or losing focus
                # discards the preview without changing selection or history.
                self.box_start = (self.screen(raw), multi or shift)
                self.annotations.update()
                self.feedback()
                return
            self._select(ref, multi or shift)
            self.enclosed_labels.intersection_update(self.selection)
            if multi:
                # A Ctrl/Command-click changes the set without moving geometry.
                ref = None
            self.drag = None
            self.drag_ref, self.drag_start, self.drag_label = ref, raw, None
            self.drag_before = self.sketch
            self.draw()
            return
        if self.box_start is not None:
            start, toggle = self.box_start
            if dragged:
                if self.selection_box is None:
                    self.selection_box = SelectionWindow(
                        start, self.projection, self.annotations.curves.values(),
                        self.label_bounds.items(), self.selection, toggle)
                    # Clear any previously selected label colours once. The
                    # drag overlay itself doesn't invalidate the static cache.
                    if any(ref[0] == "c" for ref in self.selection):
                        self.annotations.background = None
                self.selection_box.move(self.screen(raw))
            if stage == "release":
                if self.selection_box is not None:
                    self.selection[:] = self.selection_box.selection
                    self.enclosed_labels = {ref for ref in self.selection if ref[0] == "c"}
                elif not toggle:
                    self.selection.clear()
                    self.enclosed_labels.clear()
                self.box_start = self.selection_box = None
                self.draw()
            else:
                self.annotations.update()
                self.feedback()
            return
        ref = self.drag_ref
        if stage == "release":
            self.drag_ref = self.drag_pick = None
            self.hover_error = ""
            self.feedback()
            self.annotations.update()
        if not ref or ref[0] in ("external", "o", "h", "v") or not dragged:
            return
        if ref[0] == "c":
            after = deepcopy(self.drag_before)
            next(c for c in after["constraints"] if c["id"] == ref[1])["label"] = raw
            if stage == "release":
                self.session.sketch = self.drag_before
                self.session.commit(after, replace(self.session.result, sketch=after))
                self.drag_label = None
            else:
                self.drag_label = raw
                self.session.sketch = after
            self.draw()
            return
        before = self.drag_before
        if self.drag is None:
            self.drag = SketchDrag(before, ref, self.drag_start)
            self.annotations.background = None
        drag = self.drag
        if drag.point:
            # Existing geometry tracks the mouse continuously between snaps.
            # Grid rounding is only for placing new geometry.
            target = self.picker.pick(before, raw, 1/self.scale, "point", [],
                                      grid=None, auto=self.auto, bypass=shift,
                                      exclude=ref, projection=self.projection)
            if stage == "move":
                self.raw, self.drag_pick = raw, target
                self.annotations.update()
                self.feedback()
            raw = target.xy
        targets = drag.targets(raw)

        def preview(part, error):
            if self.closed or self.drag is not drag or self.drag_ref is None:
                return
            self.hover_error = error or ""
            if error:
                self.annotations.update()
            else:
                self.annotations.preview_drag(part)
            self.feedback()

        def released(result, error):
            if self.closed or self.drag is not drag:
                return
            self.drag = None
            self.solving = False
            if error or not result.success:
                self.queue.clear()
                self.show_error(error or result.message or "Cannot drag without breaking constraints.",
                                () if error else result.problem)
                return
            self.session.commit(before, result)
            self.draw()
            self.drain()

        if stage == "release":
            self.solving = True
            drag.finish(self.worker, targets, released)
        else:
            drag.preview(self.worker, targets, preview)

    def trim(self, stage, raw):
        ref = self.hit(raw, include_labels=False)
        self.raw = raw
        self.preview = None
        self.trim_warning = ""
        self.cuts, self.removed = [], []
        self.annotations.update()
        if not ref or ref[0] != "e":
            self.feedback()
            return
        try:
            point = self.projection.nearest(raw, self.annotations.curves[ref[1]], 7.)
            candidate, self.preview, self.removed = sk.trim(self.sketch, ref, point)
            self.cuts = sk.trim_intersections(self.sketch, ref)
            if not any(e["id"] == ref[1] for e in candidate["entities"]):
                self.trim_warning = "Delete entire element"
            self.feedback()
            if stage == "release":
                self.apply(candidate)
        except ValueError as error:
            self.show_error(str(error))

    def create_click(self, xy, numeric=False):
        self.hover_hidden = False
        pick = None if numeric else self.pick
        if self.tool != "point" and not self.pending:
            self.numeric_anchor = numeric
            self.pending, self.picks = [xy], [pick]
            self.hover = xy
            self.feedback()
            self.annotations.update()
            return
        if self.tool == "arc" and len(self.pending) == 1:
            if math.dist(xy, self.pending[0]) < sk.EPS:
                self.show_error("Select a start point away from the center.")
                return
            self.numeric_arc_start = numeric
            self.pending.append(xy)
            self.picks.append(pick)
            self.hover = xy
            self.window.statusBar().showMessage(self.prompt())
            self.annotations.update()
            return
        try:
            self.create_geometry(xy, numeric, pick)
        except ValueError as error:
            self.show_error(str(error))

    def create_geometry(self, xy, numeric, pick):
        candidate = deepcopy(self.sketch)
        start = self.pending[-1] if self.pending else None
        first = self.picks[0] if self.picks else None
        snaps = []
        continuing = False
        if self.tool == "point":
            anchor = sk.point(candidate, xy)
            identifier = sk.allocate(candidate)
            candidate["entities"].append({"id": identifier, "kind": "point", "point": anchor[1], "construction": True})
            if numeric:
                self.coordinate_dimensions(candidate, anchor, xy)
            snaps.append((pick, anchor))
        elif self.tool in ("line", "axis", "profile"):
            ref = sk.add_line(candidate, start, xy, self.construction or self.tool == "axis", auto=False)
            if self.tool == "axis":
                sk.entity(candidate, ref)["axis"] = True
            anchor, endpoint = sk.endpoints(candidate, ref)
            if self.profile_ends:
                sk.add_constraint(candidate, "coincident", [anchor, self.profile_ends[1]])
            else:
                snaps.append((first, anchor, ref))
            if numeric:
                self.coordinate_dimensions(candidate, endpoint, xy)
            if self.profile_ends and math.dist(xy, self.pending[0]) < sk.DIST_TOL:
                sk.add_constraint(candidate, "coincident", [endpoint, self.profile_ends[0]])
            else:
                continuing = self.tool == "profile"
                snaps.append((pick, endpoint, ref))
        elif self.tool == "rectangle":
            refs = sk.add_rectangle(candidate, start, xy, dimensions=numeric, auto=False)
            for e in candidate["entities"][-4:]:
                e["construction"] = self.construction
            anchor = sk.endpoints(candidate, refs[0])[0]
            snaps.extend([(first, anchor), (pick, sk.endpoints(candidate, refs[2])[0])])
        elif self.tool == "circle":
            radius = math.dist(xy, start)
            ref = sk.add_circle(candidate, start, radius, self.construction)
            anchor = sk.endpoints(candidate, ref)[0]
            snaps.extend([(first, anchor), (pick, None, ref)])
            if numeric:
                sk.add_constraint(candidate, "diameter", [ref], 2*radius)
        elif self.tool == "arc":
            center, start = map(np.array, self.pending)
            d, end = start-center, np.subtract(xy, center)
            if numeric and abs(np.linalg.norm(end)-np.linalg.norm(d)) > sk.DIST_TOL:
                raise sk.SketchError("The numeric endpoint must have the same radius as the start point.")
            a = math.atan2(d[1], d[0])
            b = (math.atan2(end[1], end[0])-a) % sk.TAU+a
            ref = sk.add_arc(candidate, center, float(np.linalg.norm(d)), a, b, self.construction)
            anchor = ("p", sk.entity(candidate, ref)["center"])
            s, t = sk.endpoints(candidate, ref)
            snaps.extend([(first, anchor), (self.picks[1], s, ref), (pick, t, ref)])
            if self.numeric_arc_start:
                self.coordinate_dimensions(candidate, s, start)
            if numeric:
                self.coordinate_dimensions(candidate, t, xy)
        else:
            return
        if self.numeric_anchor:
            self.coordinate_dimensions(candidate, anchor, self.pending[0])

        # User dimensions and the topology of rectangles/profiles take precedence
        # over optional snap relations. Solve the unassisted version on conflict.
        manual = deepcopy(candidate)
        try:
            for args in snaps:
                apply_pick(candidate, *args)
        except sk.SketchError:
            candidate = manual
        added = [("e", e["id"]) for e in candidate["entities"][len(self.sketch["entities"]):]]
        self.provisional = [sk.curve(candidate, r) for r in added]
        self.hover = None

        def done():
            if continuing:
                self.profile_ends = (self.profile_ends[0] if self.profile_ends else anchor, endpoint)
                self.pending.append(sk.position(self.sketch, endpoint).tolist())
                self.numeric_anchor = False
                self.picker.reset()
                self.pick = None
            else:
                self.finish_operation()
            if not self.repeat:
                self.selection[:] = added

        self.apply(candidate, done, fallback=manual if manual != candidate else None)

    def coordinate_dimensions(self, candidate, ref, xy):
        for kind, value in zip(("dx", "dy"), xy):
            sk.add_constraint(candidate, kind, [sk.ORIGIN, ref], float(value))

    def type_number(self, text):
        if self.solving:
            self.defer(lambda: self.type_number(text))
            return
        if self.input is None:
            self.numeric()
        if self.input:
            next(iter(self.input.fields.values())).lineEdit().insert(text)

    def numeric(self):
        if self.tool == "constraints":
            return
        if self.solving:
            self.defer(self.numeric)
            return
        self.close_input()
        if self.dimensions.numeric():
            return
        xy = self.hover or [0., 0.]
        if self.tool == "Select" or self.tool in DIMENSIONS:
            self.dimensions.begin("dimension" if self.tool == "Select" else self.tool)
            self.dimensions.numeric()
            return
        if self.tool not in self.drawing:
            return
        if self.pending and self.tool == "rectangle":
            a = self.pending[0]
            dx, dy = xy[0]-a[0], xy[1]-a[1]

            def rectangle(values):
                width, height = values["Width (mm)"], values["Height (mm)"]
                if min(width, height) <= sk.EPS:
                    raise sk.SketchError("Width and height must be positive.")
                self.create_click([a[0]+math.copysign(width, dx), a[1]+math.copysign(height, dy)], True)

            self.open_input([("Width (mm)", abs(dx) or 20), ("Height (mm)", abs(dy) or 10)], rectangle)
        elif self.pending and self.tool == "circle":
            a = self.pending[0]

            def circle(values):
                diameter = values["Diameter (mm)"]
                if diameter <= 2*sk.EPS:
                    raise sk.SketchError("Diameter must be positive.")
                self.create_click([a[0]+diameter/2, a[1]], True)

            self.open_input([("Diameter (mm)", 2*math.dist(a, xy) or 10)], circle)
        else:
            self.open_input([("X (mm)", xy[0]), ("Y (mm)", xy[1])],
                            lambda v: self.create_click([v["X (mm)"], v["Y (mm)"]], numeric=True))

    def edit_dimension(self, identifier, position=None):
        c = next(c for c in self.sketch["constraints"] if c["id"] == identifier)
        self.close_input()
        self.selection[:] = [("c", identifier)]
        if position is not None:
            self.hover = list(position)
        self.draw()
        if c.get("reference"):
            self.window.statusBar().showMessage("Reference dimension · Edit the driving geometry to change its value.")
            return
        if "value" not in c:
            return

        def apply(v):
            candidate=deepcopy(self.sketch)
            changed=next(c for c in candidate["constraints"] if c["id"] == identifier)
            value=next(iter(v.values()))
            if changed["kind"] in ("length","radius","diameter") and value<=sk.EPS or changed["kind"] == "distance" and value<0:
                raise sk.SketchError("Enter a positive dimension.")
            changed["value"]=value
            self.apply(candidate, dimension=changed)
        field = "Value (deg)" if c["kind"] == "angle" else "Value (mm)"
        self.open_input([(field, c["value"])], apply, "Edit Dimension")

    def cancel_selection_box(self):
        if self.box_start is None:
            return False
        self.box_start = self.selection_box = None
        self.view._left_start = None
        self.draw()
        return True

    def delete(self):
        if self.solving:
            self.defer(self.delete)
            return
        if (not self.selection or self.input or self.dimensions.active or self.tool == "constraints"
                or self.box_start is not None):
            return
        candidate = sk.remove_elements(self.sketch, self.selection)
        if candidate != self.sketch:
            self.apply(candidate)

    def undo(self):
        if self.solving:
            self.defer(self.undo)
            return
        self.set_tool("Select")
        self.session.undo()
        self.draw()

    def redo(self):
        if self.solving:
            self.defer(self.redo)
            return
        self.set_tool("Select")
        self.session.redo()
        self.draw()

    def escape(self):
        if self.cancel_selection_box():
            return
        if self.input:
            self.close_input()
            return
        self.view._left_start = None
        if self.drag and self.solving:
            # The visible preview is still provisional until final validation.
            self.solving = False
            self.queue.clear()
        if self.solving:
            # Keep submitted clicks in order, including completed profile segments.
            self.defer(self.escape)
            return
        self.worker.cancel()
        self.set_tool("Select")

    def toggle_construction(self):
        if self.solving:
            self.defer(self.toggle_construction)
            return
        self.construction=not self.construction
        candidate=deepcopy(self.sketch)
        for e in candidate["entities"]:
            if ("e",e["id"]) in self.selection:
                e["construction"]=self.construction
        if candidate != self.sketch:
            self.apply(candidate)
        else:
            self.draw()
