"""Interactive circular patterns with inexpensive guides and a transactional solid preview."""

import numpy as np
from PySide6.QtCore import QPointF, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget,
)

from .cadview import to_world
from .document import outline
from .featureview import _rotate
from .measurement import solid_target
from .panels import SelectionField, number, panel_button
from .pattern import angles, axis_geometry, intervals, spacing
from .pitchview import PitchDimensions
from .references import LINEAR, reference_name
from .sketch import materialize
from .sketchcanvas import SELECTED


def _axes(document):
    for axis in "XYZ":
        yield {"kind": "global", "axis": axis}
    for geometry in document.geometry_features:
        if geometry["kind"] in ("Line", "Circle", "Arc"):
            yield {"kind": "geometry", "geometry": geometry["id"]}
    for sketch in document.sketches:
        for entity in sketch["entities"]:
            if entity["kind"] in ("line", "circle", "arc"):
                yield {"kind": "line" if entity["kind"] == "line" else "sketch_circle",
                       "sketch_id": sketch["id"], "entity_id": entity["id"]}


class PatternPanel(QDialog):
    changed = Signal()

    def __init__(self, window, feature, inputs, seeds):
        super().__init__(window, Qt.WindowType.Tool)
        self.feature = feature
        self.solid_roles = feature.get("role_map")
        self.document = inputs
        self.valid = False
        self.setWindowTitle("Circular Pattern Definition")
        self.setStyleSheet('QComboBox[armed="true"] {background-color: #2163a9; color: white;'
                           'border: 1px solid #134780; border-radius: 3px; padding: 3px;}')
        layout = QVBoxLayout(self)
        self.fields = QWidget()
        form = QFormLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addWidget(self.fields)
        form.addRow("Target body", QLabel(inputs.body(feature["body_id"])["name"]))
        self.seed = SelectionField(self)
        self.seed.addItem("Select an object", "pending")
        self.seed.addItem("Current Solid")
        for fid, item in seeds.items():
            self.seed.addItem(item["name"], fid)
        self.seed.setCurrentIndex(1 if feature["seed_id"] is None else max(0, self.seed.findData(feature["seed_id"])))
        form.addRow("Object", self.seed)
        self.axis = SelectionField(self)
        self.axis.addItem("Select an axis")
        for ref in _axes(inputs):
            self.axis.addItem(reference_name(inputs, ref), ref)
        form.addRow("Reference axis", self.axis)
        self.set_axis(feature["axis_ref"])

        self.mode = QComboBox()
        self.mode.addItem("Complete Crown", "complete")
        self.mode.addItem("Instances & Angular Spacing", "spacing")
        self.mode.addItem("Instances & Total Angle", "total")
        self.mode.setCurrentIndex(self.mode.findData(feature["mode"]))
        form.addRow("Parameters", self.mode)
        self.instances = QSpinBox()
        self.instances.setRange(2, 360)
        self.instances.setKeyboardTracking(False)
        self.instances.setValue(feature["instances"])
        self.instances.setToolTip("Total number including the original")
        form.addRow("Instances", self.instances)
        self.angle_label = QLabel()
        self.angle = number(feature["angle"], maximum=360.)
        self.angle.setMinimum(0.)
        self.angle.setKeyboardTracking(True)
        self.angle.setSuffix("°")
        form.addRow(self.angle_label, self.angle)
        self.variable = QCheckBox("Variable pitch")
        self.variable.setChecked(feature.get("variable_pitch", False))
        self.overrides = dict(feature.get("pitches", {}))
        self._listed_intervals = None
        form.addRow("", self.variable)
        self.pitch_row = QWidget()
        pitch_layout = QHBoxLayout(self.pitch_row)
        pitch_layout.setContentsMargins(0, 0, 0, 0)
        self.interval = QComboBox()
        self.interval.setAccessibleName("Angular interval")
        self.interval.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.interval.setMinimumContentsLength(8)
        self.edit_pitch = panel_button(pitch_layout, "Edit…", self._edit_pitch)
        self.reset_pitch = panel_button(pitch_layout, "Reset", self._reset_pitch)
        self.reset_pitch.setToolTip("Reset to Automatic")
        pitch_layout.insertWidget(0, self.interval, 1)
        pitch_layout.insertWidget(0, QLabel("Interval"))
        form.addRow(self.pitch_row)
        self.form = form
        self._intervals()
        self.reverse = QCheckBox("Reverse direction")
        self.reverse.setChecked(feature["reverse"])
        form.addRow("", self.reverse)

        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b43628;")
        layout.addWidget(self.error)
        row = QHBoxLayout()
        self.ok = panel_button(row, "OK", lambda: window.evaluate_feature(True), primary=True)
        self.preview = panel_button(row, "Exit Preview", lambda: window.evaluate_feature(False))
        self.cancel = panel_button(row, "Cancel", self.reject)
        layout.addLayout(row)
        self.setFixedWidth(max(360, self.minimumSizeHint().width(), self.pitch_row.minimumSizeHint().width() + 40))
        self.set_preview(False)
        self.set_busy(False)
        self.seed.pick_requested.connect(lambda: self.arm("seed"))
        self.axis.pick_requested.connect(lambda: self.arm("axis"))
        self.seed.currentIndexChanged.connect(self._selection)
        self.axis.currentIndexChanged.connect(self._selection)
        self.mode.currentIndexChanged.connect(self._switch_mode)
        self.instances.valueChanged.connect(self._parameters)
        self.angle.valueChanged.connect(self._parameters)
        self.reverse.toggled.connect(self._parameters)
        self.variable.toggled.connect(self._parameters)
        self.interval.currentIndexChanged.connect(self._interval_selected)
        self._selection()

    def set_axis(self, ref):
        index = next((i for i in range(self.axis.count()) if self.axis.itemData(i) == ref), -1)
        if index == -1:
            index = self.axis.count()
            self.axis.addItem(reference_name(self.document, ref), ref)
        self.axis.setCurrentIndex(index)

    def _selection(self):
        self.feature.update(seed_id=self.seed.currentData(), axis_ref=self.axis.currentData())
        if self.feature["seed_id"] is not None:
            self.feature.pop("role_map", None)
        elif self.solid_roles is not None:
            self.feature["role_map"] = self.solid_roles
        self.arm("seed" if self.seed.currentIndex() == 0 else "axis" if self.axis.currentIndex() == 0 else "")

    def arm(self, target):
        self.target = target
        for widget, field in ((self.seed, "seed"), (self.axis, "axis")):
            widget.setProperty("armed", target == field)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        self.changed.emit()

    def _parameters(self):
        old_count = self.feature["instances"]
        count = self.instances.value()
        if count != old_count or self.mode.currentData() != "complete":
            # The closing gap belongs to the original last/first pair only.
            self.overrides = {k: v for k, v in self.overrides.items() if int(k) < min(count, old_count) - 1}
        self.feature.update(mode=self.mode.currentData(), instances=self.instances.value(),
                            reverse=self.reverse.isChecked())
        if self.feature["mode"] != "complete":
            self.feature["angle"] = self.angle.value()
        self._intervals()
        self.changed.emit()

    def _intervals(self):
        active = self.variable.isChecked()
        self.form.setRowVisible(self.pitch_row, active)
        if not active:
            self.feature.pop("variable_pitch", None)
            self.feature.pop("pitches", None)
            return
        self.feature.update(variable_pitch=True, pitches=self.overrides.copy())
        n = self.instances.value()
        last = n if self.mode.currentData() == "complete" else n - 1
        key = n, last, frozenset(self.overrides)
        if self._listed_intervals == key:
            return
        self._listed_intervals = key
        with QSignalBlocker(self.interval):
            previous = self.interval.currentIndex()
            self.interval.clear()
            for i in range(last):
                marker = " •" if str(i) in self.overrides else ""
                self.interval.addItem(f"{i+1} → {(i+1) % n + 1}{marker}")
            self.interval.setCurrentIndex(max(0, min(last - 1, previous)))
        self.reset_pitch.setEnabled(str(self.interval.currentIndex()) in self.overrides)

    def _interval_selected(self, index):
        self.reset_pitch.setEnabled(str(index) in self.overrides)
        self.parent().pattern_command.guides.dimensions.select(index)

    def _edit_pitch(self):
        self.parent().pattern_command.guides.dimensions.edit(self.interval.currentIndex())

    def _reset_pitch(self):
        self.set_pitch(self.interval.currentIndex(), None)

    def set_pitch(self, index, value):
        proposed = self.overrides.copy()
        if value is None:
            proposed.pop(str(index), None)
        else:
            proposed[str(index)] = value
            # Keep the existing, valid preview while correcting a bad input.
            intervals(dict(self.feature, pitches=proposed))
        self.overrides = proposed
        self._intervals()
        self.changed.emit()

    def _switch_mode(self):
        # Preserve the existing distribution when expressing it in another mode.
        try:
            step = abs(spacing(self.feature))
        except ValueError:
            pass  # Keep invalid entries editable in the newly selected mode.
        else:
            with QSignalBlocker(self.angle):
                self.angle.setValue(step * (self.instances.value()-1) if self.mode.currentData() == "total" else step)
        self._parameters()

    def update_spacing(self):
        complete = self.feature["mode"] == "complete"
        self.angle.setEnabled(not complete)
        self.angle_label.setText("Total angle" if self.feature["mode"] == "total" else "Angular spacing")
        if complete:
            with QSignalBlocker(self.angle):
                self.angle.setValue(360 / self.feature["instances"])
        self.summary.clear()
        step = spacing(self.feature)
        count = self.feature["instances"]
        if self.variable.isChecked():
            suffix = "" if len(self.overrides) == 1 else "s"
            self.summary.setText(f"{count} instances including original   ·   {len(self.overrides)} manual interval{suffix}")
        else:
            self.summary.setText(f"{count} instances including original   ·   {step:.6g}° per step")
        return step

    def set_busy(self, busy):
        self.fields.setEnabled(not busy)
        self.ok.setEnabled(self.valid and not busy)
        self.preview.setEnabled(self.valid and not busy)

    def set_preview(self, active):
        self.preview.setText("Exit Preview" if active else "Preview")

    def reject(self):
        self.parent().cancel_command()

    def closeEvent(self, event):
        event.ignore()
        self.reject()


class PatternGuides(QWidget):
    """Show the axis, the positions and lightweight copies of the seed profile."""

    def __init__(self, view, window):
        super().__init__(view)
        self.view = view
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._track)
        self.dimensions = PitchDimensions(self, window)
        self.clear()

    def clear(self):
        self.timer.stop()
        self.dimensions.clear()
        self.hide()

    def refresh(self, document, snapshot, seed, axis, feature, preview):
        self.clear()
        if axis is None:
            return
        self.preview = preview
        origin, direction = axis
        self.copies = []
        self.positions = self.orbit = None
        span = max(5., self.view.camera.parallel_scale * .45)
        center = np.asarray(self.view.camera.focal_point)
        points = None
        if seed:
            sid = seed["sketch_id"]
            sketch = snapshot.get("resolved_sketches", {}).get(sid, document.sketch(sid))
            entities = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
            curves = [to_world(snapshot["frames"][sid], outline(e, samples=48)) for e in entities
                      if not e.get("construction") and e["kind"] != "point"]
        elif feature["seed_id"] is None:
            mesh = snapshot["bodies"][feature["body_id"]]["mesh"]
            curves = [np.asarray(path) for path in mesh["edges"]] if mesh else []
            if mesh and not curves:
                # A smooth closed solid can lack any display edges.
                points = np.asarray(mesh["points"])
        else:
            curves = []
        if curves:
            points = np.vstack(curves)
        if points is not None:
            center = (points.max(axis=0) + points.min(axis=0)) / 2
            if np.linalg.norm(np.cross(direction, center-origin)) < 1e-5:
                center = points[np.linalg.norm(np.cross(direction, points-origin), axis=1).argmax()]
            theta = np.radians(angles(feature))
            self.positions = _rotate(center[None, :], origin, direction, theta[:, None])
            self.orbit = _rotate(center[None, :], origin, direction, np.linspace(0, theta[-1], 121)[:, None])
            # Keep navigation responsive even with dense profiles or a large count.
            if not preview and len(points)*len(theta) <= 5000:
                self.copies = [_rotate(c, origin, direction, angle) for angle in theta[1:] for c in curves]
        mid = origin + ((center-origin) @ direction)*direction
        self.axis = mid + np.outer([-span, span], direction)
        if points is not None and feature.get("variable_pitch"):
            extent = np.linalg.norm(np.cross(direction, points-origin), axis=1).max()
            self.dimensions.configure(mid, center - mid, direction, extent, intervals(feature))
        self._camera = None
        self._track()
        self.show()
        self.timer.start(16)

    def _track(self):
        key = self.view.camera.GetMTime(), self.view.size()
        if self._camera != key:
            self._camera = key
            self.setGeometry(self.view.rect())
            self.update()

    def paintEvent(self, event):
        if min(self.view.render_window.GetSize()) <= 0:
            return
        zero = np.asarray(self.view.qt_position((0, 0, 0)))
        basis = np.array([self.view.qt_position(v) for v in np.eye(3)]) - zero

        def path(points):
            return QPolygonF([QPointF(*p) for p in zero + points @ basis])

        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if not self.preview:
                painter.setPen(QPen(QColor("#fbdb67"), 2, Qt.PenStyle.DashDotLine))
                painter.drawPolyline(path(self.axis))
            if self.positions is None:
                return
            if not self.preview:
                painter.setPen(QPen(QColor(SELECTED), 1.6, Qt.PenStyle.DashLine))
                painter.drawPolyline(path(self.orbit))
                for curve in self.copies:
                    painter.drawPolyline(path(curve))
                painter.setPen(QColor("#273d4c"))
                painter.setBrush(QColor(SELECTED))
                for point in path(self.positions):
                    painter.drawEllipse(point, 3.5, 3.5)
            self.dimensions.draw(painter, zero, basis)


class PatternCommand:
    def __init__(self, window):
        self.window, self.view = window, window.viewport
        self.ready = False

    def start(self, identifier, *, pasted_document=None):
        w = self.window
        draft = pasted_document if pasted_document is not None else w.history.draft()
        if identifier is None:
            owner = self._selected_body()
            if owner is None:
                w.statusBar().showMessage("Select a single Body, Pad or Pocket for Circular Pattern.")
                return
            self.feature = draft.add_pattern(None, None, body_id=owner)
        else:
            self.feature = next(f for f in draft.features if f["id"] == identifier)
        self.inputs = draft.before_feature(self.feature["id"])
        owner = self.feature["body_id"]
        self.seeds = {f["id"]: f for f in self.inputs.features
                      if f["kind"] in LINEAR and f["body_id"] == self.feature["body_id"]}
        if identifier is None and not w.history.snapshot["bodies"].get(owner, {}).get("mesh"):
            w.statusBar().showMessage("Create a solid in the target body before starting Circular Pattern.")
            return
        if identifier is None:
            self._preselect()
        w.draft_document = draft
        w._reveal_target(self.feature)
        self.view.select(None)
        w._saved_mode = self.view.mode
        if self.view.mode == "point":
            w._selection_mode("all")
        w.mode_combo.model().item(w.mode_combo.findData("point")).setEnabled(False)
        w.state = "PatternDefinition"
        self.panel = w.panel = PatternPanel(w, self.feature, self.inputs, self.seeds)
        self.guides = PatternGuides(self.view, w)
        w.pattern_command = self
        self.panel.changed.connect(self.refresh)
        w._place_panel(self.panel)
        w._set_busy(False)
        if identifier is not None or self.inputs.step_ids() != w.history.document.step_ids():
            w._evaluate(self.inputs, self._prepared, "Preparing selectable geometry…")
        else:
            self._prepared(w._work_snapshot(owner))

    def _selected_body(self):
        w = self.window
        if w.part_selection.items:
            faces = [self.view.snapshot["faces"][pick.index] for pick in w.part_selection.items if pick.kind == "face"]
            keys = {("feature", face["feature"]) for face in faces if face["planar"]}
        else:
            keys = set(w.part_tree.keys())
        owners = {i for k, i in keys if k == "body"}
        owners.update(f["body_id"] for f in w.history.document.features
                      if f["kind"] in LINEAR and ("feature", f["id"]) in keys)
        if len(owners) > 1:
            return None
        return owners.pop() if owners else w.active_body_id

    def _prepared(self, snapshot):
        self.window.reference_snapshot = snapshot
        self.ready = True
        self.refresh()

    def close(self):
        self.ready = False
        self.window.preselection.clear()
        self.guides.clear()
        self.guides.dimensions.close()
        self.guides.close()
        self.window.reference_snapshot = None
        self.window.mode_combo.model().item(self.window.mode_combo.findData("point")).setEnabled(True)

    def prompt(self):
        if self.panel.error.text():
            return self.panel.error.text()
        if self.feature.get("variable_pitch") and self.panel.valid:
            return "Double-click an angle to edit it. Right-click a manual angle to reset it, or use Interval."
        if self.window.preview_active:
            return "Preview ready. Choose OK to commit or Exit Preview to pick again."
        if self.panel.target == "seed":
            return "Select Current Solid, a Pad or a Pocket from the target body."
        if self.panel.target == "axis":
            return "Select a straight line, circular edge or cylindrical face, or choose X, Y or Z in Reference axis."
        return "Instances includes the original. Set the count and angle, then choose Preview or OK."

    def pick(self, x, y):
        mode = self.view.mode
        if mode != "face" and self.panel.target != "seed":
            sketches = self.window.sketch_display
            sid = sketches.pick(x, y)
            if sid is not None:
                cell = sketches.picker.GetCellId()
                refs = sketches.cell_refs.get(sid, ())
                if 0 <= cell < len(refs):
                    self.sketch_ref = refs[cell]
                    return "sketch", sid
            match = self.view.geometry_layer.pick(x, y, mode)
            if match and self.view.geometry_layer.values[match[0]]["kind"] in ("Line", "Circle", "Arc"):
                return "geometry", match[0]
            hit = self.view.pick(x, y, "edge", automatic=mode == "all")
            if hit:
                return "edge", hit.index
        if mode == "face" or mode == "all" and self.view.render_style != "wireframe":
            hit = self.view.pick(x, y, "face")
            if hit:
                return "face", hit.index

    def _seed_id(self, key):
        kind, index = key
        if kind == "face":
            index = self.view.snapshot["faces"][index]["feature"]
        if kind in ("feature", "face") and index in self.seeds:
            return index

    def _axis_ref(self, key, sketch_ref=None):
        kind, index = key
        if kind == "geometry":
            if any(g["id"] == index and g["kind"] in ("Line", "Circle", "Arc") for g in self.inputs.geometry_features):
                return {"kind": "geometry", "geometry": index}
        if kind == "sketch" and sketch_ref and sketch_ref[0] == "e":
            for ref in _axes(self.inputs):
                if ref.get("sketch_id") == index and ref.get("entity_id") == sketch_ref[1]:
                    return ref
        snapshot = self.view.snapshot
        if kind == "edge" and (edge := snapshot["edge_refs"][index]):
            return {"kind": "edge", "faces": edge["faces"]}
        if kind in ("face", "edge"):
            target = solid_target(snapshot, kind, index)
            if "key" not in target:
                raise ValueError("Ambiguous axis. Select a different edge, cylinder or line.")
            return {"kind": "center_axis", "target": target}
        raise ValueError("Choose an earlier line, circle, arc or cylinder for the axis.")

    def _preselect(self):
        seeds, axes = set(), []
        w = self.window
        if not w.part_selection.items:
            for key in w.part_tree.keys():
                if key == ("body", self.feature["body_id"]):
                    seeds.add(None)
                elif key[0] == "feature" and key[1] in self.seeds:
                    seeds.add(key[1])
                elif key[0] == "geometry":
                    try:
                        axes.append(self._axis_ref(key))
                    except ValueError:
                        pass
        for pick in w.part_selection.items:
            key = (pick.kind, pick.index)
            if pick.kind == "face" and self.view.snapshot["faces"][pick.index]["planar"]:
                if (fid := self._seed_id(key)) is not None:
                    seeds.add(fid)
                continue
            try:
                ref = self._axis_ref(key, pick.sketch_ref)
                axis_geometry(self.inputs, w._work_snapshot(), ref)
            except ValueError:
                continue
            axes.append(ref)
        if len(seeds) == 1:
            self.feature["seed_id"] = seeds.pop()
        elif seeds or axes:
            # When only an axis was picked the intended object is still unknown.
            self.feature["seed_id"] = "pending"
        if len(axes) == 1:
            self.feature["axis_ref"] = axes[0]

    def _candidate(self, key):
        if key[0] == "body":
            if key[1] != self.feature["body_id"]:
                raise ValueError("Choose the target body for Current Solid.")
            return "seed", None
        if key[0] == "feature" or key[0] == "face" and self.panel.target == "seed":
            fid = self._seed_id(key)
            if fid is None:
                raise ValueError("Choose an earlier Pad or Pocket from the target body.")
            return "seed", fid
        ref = self._axis_ref(key, getattr(self, "sketch_ref", None))
        axis_geometry(self.inputs, self.window.reference_snapshot, ref)
        return "axis", ref

    def hover(self, key):
        try:
            target, value = self._candidate(key)
        except ValueError as exc:
            return str(exc), ""
        if target == "seed":
            if value is None:
                return "", "Click to repeat the entire current solid."
            return "", f"Click to repeat {self.seeds[value]['name']}."
        return "", f"Click to use {reference_name(self.inputs, value)}."

    def choose(self, key):
        if not self.ready or self.window.preview_active:
            return
        try:
            field, value = self._candidate(key)
        except ValueError as exc:
            self.window.statusBar().showMessage(str(exc))
            return
        if field == "seed":
            with QSignalBlocker(self.panel.seed):
                self.panel.seed.setCurrentIndex(1 if value is None else self.panel.seed.findData(value))
        else:
            with QSignalBlocker(self.panel.axis):
                self.panel.set_axis(value)
        self.panel._selection()

    def visibility_changed(self):
        w = self.window
        if not self.ready:
            return
        hidden = self.feature["body_id"] in w.manager.active.display_hidden
        self.panel.edit_pitch.setEnabled(self.panel.valid and not hidden)
        if hidden or w.preview_active and not self.feature.get("variable_pitch"):
            self.guides.clear()
            return
        seed = self.seeds.get(self.feature["seed_id"])
        if not w.preview_active:
            rows = [("feature", seed["id"])] if seed else []
            if self.feature["seed_id"] is None:
                rows = [("body", self.feature["body_id"])]
            w._highlight_rows(rows)
        self.guides.refresh(self.inputs, w.reference_snapshot, seed, self.axis, self.feature, w.preview_active)

    def refresh(self):
        w = self.window
        if not self.ready or w.busy:
            return
        w._feature_preview = None
        w.preselection.clear()
        self.panel.set_preview(False)
        if (w.preview_active or w.manager.active.source_snapshot is not w.reference_snapshot
                or w.manager.active.display_hidden != w._display_hidden(w.reference_snapshot)):
            w.preview_active = False
            w._show_snapshot(w.reference_snapshot)
            w.sketch_display.refresh()
        self.axis = self.step = None
        self.panel.error.clear()
        try:
            self.step = self.panel.update_spacing()
            intervals(self.feature)
            if not w.reference_snapshot["bodies"].get(self.feature["body_id"], {}).get("mesh"):
                raise ValueError("The target body must contain a solid before a circular pattern.")
            if self.feature["axis_ref"]:
                self.axis = axis_geometry(self.inputs, w.reference_snapshot, self.feature["axis_ref"])
        except ValueError as exc:
            self.panel.error.setText(str(exc))
        self.panel.valid = self.axis is not None and self.panel.seed.currentIndex() > 0
        self.panel.set_busy(False)
        self.panel.adjustSize()
        self.visibility_changed()
        w.selection_label.setText(self.panel.seed.currentText())
        w._prompt()

    def show_error(self, message):
        self.refresh()
        self.panel.error.setText(message)
        self.panel.adjustSize()
        self.window.statusBar().showMessage(message)

    def evaluate(self, commit):
        w = self.window
        if not self.ready or w.busy or not self.panel.ok.isEnabled():
            return
        if w.preview_active and not commit:
            self.refresh()
            return

        def preview(snapshot):
            w.preview_active = True
            self.panel.error.clear()
            self.panel.set_preview(True)
            w._show_snapshot(snapshot)
            if notice := snapshot.get("boolean_warnings", {}).get(self.feature["id"]):
                w.rebuild_warning.display(f'{self.feature["name"]} · {notice}')
            w.sketch_display.refresh()
            w._highlight_rows([("feature", self.feature["id"])])
            self.visibility_changed()
            w._prompt()

        w._evaluate_solid_feature(w.draft_document.clone(), self.feature["name"], commit, preview)
