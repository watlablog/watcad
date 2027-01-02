"""Play sampled poses in the Product viewport without changing the assembly."""
from collections import Counter
from time import monotonic

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QSizePolicy, QSlider, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout,
)
from vtkmodules.vtkCommonMath import vtkMatrix4x4

from ...displaylayers import set_cell_colors
from . import frames
from .model import DOFS
from .product import ProductSource


class MotionScene:
    """Partition the visible CAD batches once, then move only actor matrices."""

    def __init__(self, view):
        self.view = view
        self.style = view.render_style
        self.temporary = []
        self.hidden = []
        self.originals = []
        self.motions = {}
        self.bounds = view.region_bounds
        self.paused = view.hidden_lines.paused

    def attach(self, scene, source, result):
        view = self.view
        for body in result.bodies:
            if body.instance_id is None:
                continue
            item = source.occurrences.get(body.instance_id)
            if item is None:
                raise ValueError("A solved component is missing. Update the Product and run Kinematics.")
            key = item.node, item.path
            # World-space CAD meshes include every ancestor's placement in mm.
            # The solved pose already includes those ancestors, including any
            # rotations inside an external subassembly.
            if key in scene.poses:
                self.motions[key] = (result.body(body), frames.inverse(scene.poses[key]), vtkMatrix4x4())

        view.hidden_lines.paused = True
        view.hidden_lines.clear()
        if view.data is not None:
            for actor, kind in ((view.layers.opaque, "face"), (view.layers.translucent, "face"),
                                (view.edge_actor, "edge"), (view.point_markers, "point")):
                if actor is not None and actor.visibility:
                    self._batch(scene, actor, kind)
        for ident, (key, _) in scene.shapes.items():
            if key in self.motions:
                for actor in view.geometry_layer.actors.get(ident, ()):
                    self._move(actor, key)

    def _move(self, actor, key):
        self.originals.append((actor, actor.GetUserMatrix()))
        actor.SetUserMatrix(self.motions[key][2])

    def _batch(self, scene, actor, kind):
        mesh = actor.mapper.dataset
        ids = self.view._shown_points if kind == "point" else mesh.cell_data[kind + "_id"]
        # Keep non-participating occurrences together in one stationary batch.
        groups = {}
        for cell, index in enumerate(ids):
            key = scene.lookup[kind][index][0]
            groups.setdefault(key if key in self.motions else None, []).append(cell)
        if len(groups) == 1:
            key = next(iter(groups))
            if key is not None:
                self._move(actor, key)
            return

        self.hidden.append(actor)
        actor.visibility = False
        for key, rows in groups.items():
            part = actor.copy()
            part.mapper.dataset = mesh.extract_cells(rows)
            set_cell_colors(part, mesh.cell_data["colors"][rows])
            if key is not None:
                part.SetUserMatrix(self.motions[key][2])
            self.view.add_actor(part, reset_camera=False, render=False, pickable=False)
            self.temporary.append(part)

    def seek(self, index):
        for state, initial_inverse, matrix in self.motions.values():
            current = frames.pose(state.position[index] * 1000, state.quaternion[index])
            matrix.DeepCopy((current @ initial_inverse).ravel())
        # Fit All remains available at the displayed time. Never fit the camera
        # automatically as the mechanism moves.
        bounds = self.view.renderer.ComputeVisiblePropBounds()
        if bounds[0] <= bounds[1]:
            self.view.region_bounds = bounds
        self.view.redraw()

    def restore(self):
        view = self.view
        for actor in self.temporary:
            view.remove_actor(actor, reset_camera=False, render=False)
        for actor, matrix in self.originals:
            actor.SetUserMatrix(matrix)
        # A style change already repainted the underlying CAD layers.
        for actor in self.hidden:
            if self.style == view.render_style or actor is view.point_markers:
                actor.visibility = True
        view.region_bounds = self.bounds
        view.hidden_lines.paused = self.paused
        view.redraw()


def _rows(kind, state, i):
    """Columns are vector components in world axes or joint coordinate order."""
    if kind != "joint":
        return [
            ("Position (mm)", 1000 * state.position[i]),
            ("Δ position (mm)", 1000 * (state.position[i] - state.position[0])),
            ("Velocity (m/s)", state.velocity[i]),
            ("Accel. (m/s²)", state.acceleration[i]),
            ("ω (rad/s)", state.angular_velocity[i]),
            ("α (rad/s²)", state.angular_acceleration[i]),
            ("Quaternion", state.quaternion[i]),
        ]
    if state.kind == "rigid":
        return [("Rigid · 0 DOF", ())]
    rows = []
    if state.kind in ("free", "spherical"):
        if state.kind == "free":
            points = state.q[:, :3]
            rows.extend([("Position (mm)", 1000 * points[i]),
                         ("Δ position (mm)", 1000 * (points[i] - points[0])),
                         ("Velocity (m/s)", state.v[i, :3]),
                         ("Accel. (m/s²)", state.a[i, :3])])
        return rows + [("ω (rad/s)", state.v[i, -3:]), ("α (rad/s²)", state.a[i, -3:]),
                       ("Quaternion", state.q[i, -4:])]
    for n, dof in enumerate(DOFS[state.kind]):
        unit = "rad" if dof.startswith("r") else "m"
        label = dof.title() + " (" + unit + ")"
        rows.append((label, (state.q[i, n], state.q[i, n] - state.q[0, n],
                             state.v[i, n], state.a[i, n])))
    return rows


class MotionPlayback:
    """A per-tab transport. The solver and the CAD history are never called."""

    def __init__(self, tab):
        self.tab = tab
        self.view = tab.ws.viewport
        self.scene = self.result = self.study = self.state = None
        self.panel = QFrame(self.view)
        self.panel.setObjectName("MotionPlayback")
        self.panel.setStyleSheet("""
            QFrame#MotionPlayback {background:#203246; border:1px solid #7990a6;}
            QLabel {color:#f2f7fc; font-size:12px;}
            QToolButton {background:#394f65; color:white; padding:5px; border-radius:3px;}
            QToolButton:checked {background:#ffad37; color:#162336;}
            QToolButton:disabled {color:#97a4b0;}
            QTableWidget, QHeaderView {font-size:12px;}
        """)
        self.panel.hide()
        box = QVBoxLayout(self.panel)
        box.setContentsMargins(8, 8, 8, 8)
        box.setSpacing(5)
        self.target = QComboBox()
        self.target.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.target.setAccessibleName("Body, marker or joint")
        self.target.currentIndexChanged.connect(self._select)
        box.addWidget(self.target)
        self.table = QTableWidget(0, 4)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.table.setMinimumHeight(0)
        box.addWidget(self.table, 1)
        line = QHBoxLayout()
        self.time = QLabel()
        self.time.setTextFormat(Qt.TextFormat.PlainText)
        line.addWidget(self.time)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Time sample")
        self.slider.sliderPressed.connect(self.pause)
        self.slider.valueChanged.connect(self.seek)
        line.addWidget(self.slider, 1)
        box.addLayout(line)
        row = QHBoxLayout()
        box.addLayout(row)

        def button(label, slot=None, toggle=False):
            widget = QToolButton()
            widget.setText(label)
            widget.setCheckable(toggle)
            if slot:
                widget.clicked.connect(slot)
            row.addWidget(widget)
            return widget

        self.previous = button("◀", lambda: self.seek(self.index - 1))
        self.previous.setToolTip("Previous sample")
        self.previous.setAccessibleName("Previous sample")
        self.play = button("Play", self.toggle)
        self.play.setMinimumWidth(self.play.fontMetrics().horizontalAdvance("Pause") + 14)
        self.next = button("▶", lambda: self.seek(self.index + 1))
        self.next.setToolTip("Next sample")
        self.next.setAccessibleName("Next sample")
        self.stop = button("Stop", self._stop)
        self.stop.setToolTip("Close playback and restore Product positions")
        self.speed = QComboBox()
        for factor in (.1, .25, .5, 1., 2., 4.):
            self.speed.addItem(f"{factor:g}×", factor)
        self.speed.setCurrentIndex(3)
        self.speed.setToolTip("Playback speed")
        self.speed.currentIndexChanged.connect(self._reset_clock)
        row.addWidget(self.speed)
        self.repeat = button("Repeat", toggle=True)
        row.addStretch(1)
        self.values = button("Values", self.layout, True)
        self.values.setChecked(True)
        self.timer = QTimer(self.panel, interval=16)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.view.render_style_changed.connect(self._style_changed)

    @property
    def active(self):
        return self.scene is not None

    def open(self):
        if self.active:
            return
        tab = self.tab
        ws = tab.ws
        study = tab.session.active
        if (not tab.active or not study or not study.last_result or tab.session.status(study.id) != "Up to date"
                or not tab.source or not tab.session.source or not ws.scene
                or ProductSource.from_workspace(ws).signature != tab.session.source.signature):
            raise ValueError("Playback requires current results. Update the Product and run Kinematics.")
        self.study, self.result = study, study.last_result
        self.product = ws.scene
        self.source = tab.session.source
        self.document = ws.history.document
        self.version = study.version, study.model.version
        self.index = 0
        ws.clear()
        tab.picked = None
        tab.w.selection_label.setText("No selection")
        tab.overlay.hide()
        self.product.select(self.view, [])
        self.scene = MotionScene(self.view)
        try:
            self.scene.attach(self.product, self.source, self.result)
            self._fill_targets()
            with QSignalBlocker(self.slider):
                self.slider.setRange(0, len(self.result.time)-1)
            self._show(0)
            if self.active:
                self.layout()
                self.panel.show()
        except Exception:
            self.close()
            raise

    def _fill_targets(self):
        model = self.study.model
        with QSignalBlocker(self.target):
            self.target.clear()
            for kind, items in (("body", model.bodies.values()), ("marker", model.markers.values()),
                                ("joint", model.joints.values())):
                names = Counter(item.name for item in items)
                for item in items:
                    if kind == "body" and item.instance_id is None:
                        continue
                    label = f"{kind.title()} · {item.name}"
                    if names[item.name] > 1:
                        label += " · " + item.id[:8]
                    self.target.addItem(label, (kind, item.id))
        self._select()

    def _select(self):
        if self.active and self.target.currentIndex() >= 0:
            self.kind, uid = self.target.currentData()
            # In particular, offset a marker's trajectory only once per selection.
            self.state = getattr(self.result, self.kind)(uid)
            self.target.setToolTip(self.target.currentText())
            self.markers = ()
            if self.kind == "marker":
                self.markers = (self.study.model.markers[uid],)
            elif self.kind == "joint":
                joint = self.study.model.joints[uid]
                self.markers = tuple(self.study.model.markers[mid] for mid in (joint.a, joint.b))
            self.layout()

    def _values(self, *, headers=False):
        overlay = self.tab.overlay
        if self.state is None or not self.values.isChecked():
            overlay.hide()
            return
        i = self.index
        if self.markers:
            poses = []
            for marker in self.markers:
                body = self.result.body(marker.body_id)
                poses.append(frames.pose(body.position[i], body.quaternion[i]) @ marker.pose)
            overlay.show_poses(poses)
        else:
            overlay.hide()
        rows = _rows(self.kind, self.state, self.index)
        table = self.table
        if headers:
            scalar = self.kind == "joint" and self.state.kind not in ("spherical", "free")
            labels = ["q", "Δq", "v (/s)", "a (/s²)"] if scalar else ["X", "Y", "Z", "W"]
            table.setHorizontalHeaderLabels(labels)
            table.setRowCount(len(rows))
            table.setVerticalHeaderLabels([label for label, _ in rows])
        for row, (_, values) in enumerate(rows):
            for col in range(4):
                cell = table.item(row, col)
                if cell is None:
                    cell = QTableWidgetItem()
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    table.setItem(row, col, cell)
                cell.setText(f"{values[col]:.6g}" if col < len(values) else "")
                cell.setToolTip(f"{values[col]:.16g}" if col < len(values) else "")

    def layout(self):
        if not self.active:
            return
        expanded = self.values.isChecked()
        self.target.setVisible(expanded)
        self.table.setVisible(expanded)
        self._values(headers=True)
        width = min(490, self.view.width()-20)
        height = self.panel.sizeHint().height()
        if expanded:
            height = min(self.view.height()-20, height + self.table.verticalHeader().length()
                         + self.table.horizontalHeader().sizeHint().height() + 6)
        self.panel.setGeometry(max(0, self.view.width()-10-width), max(0, self.view.height()-10-height),
                               max(1, width), max(1, height))
        self.panel.raise_()

    def _current(self):
        ws = self.tab.ws
        # Saving a camera path clones the study definitions but preserves the
        # solved data. An edit to a drive, mechanism or result still stops play.
        current = self.tab.session.active
        return (self.tab.active and current is not None and current.id == self.study.id
                and current.last_result is self.result and self.tab.session.source is self.source
                and self.version == (current.version, current.model.version)
                and ws.scene is self.product and self.document is ws.history.document
                and not (ws.stale or ws.errors or self.document.pending))

    def _show(self, index):
        if not self.active:
            return
        if not self._current():
            self.close()
            self.tab.ws.error("The mechanism or Product changed. Review the results before playback.")
            return
        self.index = index
        times = self.result.time
        self.time.setText(f"{times[index]:.8g} s   ·   {index+1} / {len(times)}")
        with QSignalBlocker(self.slider):
            self.slider.setValue(index)
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index < len(times)-1)
        self._values()
        self.scene.seek(index)

    def seek(self, index):
        if self.active:
            self.pause()
            self._show(max(0, min(index, self.slider.maximum())))

    def pause(self):
        self.timer.stop()
        self.play.setText("Play")

    def _reset_clock(self):
        if self.active:
            self.started = monotonic()
            self.start_time = self.result.time[self.index]

    def toggle(self):
        if self.timer.isActive():
            self.pause()
        elif self.active:
            if self.index == self.slider.maximum():
                self._show(0)
            if self.active:
                self._reset_clock()
                self.play.setText("Pause")
                self.timer.start()

    def _tick(self):
        if not self.active or not self.timer.isActive():
            return
        times = self.result.time
        elapsed = (monotonic() - self.started) * self.speed.currentData()
        t = self.start_time + elapsed
        if t >= times[-1]:
            if self.repeat.isChecked():
                t = times[0] + (t-times[0]) % (times[-1]-times[0])
            else:
                self.pause()
                self._show(len(times)-1)
                return
        index = int(np.searchsorted(times, t, side="right")) - 1
        if index != self.index:
            self._show(index)

    def _style_changed(self):
        if self.active:
            self._stop()

    def _stop(self):
        self.close()
        self.tab.selection_changed()
        self.tab.w._prompt()

    def close(self):
        if not self.active:
            return
        self.pause()
        self.panel.hide()
        self.tab.overlay.hide()
        scene, self.scene = self.scene, None
        self.result = self.study = self.product = self.source = self.document = self.state = None
        scene.restore()

    def dispose(self):
        self.close()
        self.view.render_style_changed.disconnect(self._style_changed)
        self.panel.deleteLater()
