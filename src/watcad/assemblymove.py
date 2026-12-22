"""Occurrence placement in the global frame, optionally using applied constraints."""

import numpy as np
from scipy.spatial.transform import Rotation
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QVBoxLayout

from . import assembly
from .assemblyicons import icon
from .assemblyrefs import resolve_target
from .assemblyui import _combo, _component, _field, _field_text, _label
from .assemblyview import primitive
from .panels import number, panel_button

_MODES = (
    ("view", "Translate in view"), ("x", "Translate X"), ("y", "Translate Y"),
    ("z", "Translate Z"), ("xy", "Translate XY"), ("yz", "Translate YZ"),
    ("zx", "Translate ZX"), ("line", "Along a direction"), ("plane", "In a plane"),
    ("rx", "Rotate about X"), ("ry", "Rotate about Y"), ("rz", "Rotate about Z"),
    ("axis", "Rotate about an axis"),
)
_CUSTOM = ("axis", "line", "plane")
_ROTATIONS = ("rx", "ry", "rz", "axis")


def _unit(vector):
    return vector / np.linalg.norm(vector)


def _camera_basis(view):
    right = _unit(np.cross(view.camera.direction, view.camera.up))
    return right, _unit(np.cross(right, view.camera.direction))


def _basis(mode, view, direction):
    if mode == "view":
        return _camera_basis(view)
    if mode == "plane":
        u = _unit(np.cross(np.eye(3)[np.argmin(np.abs(direction))], direction))
        return u, np.cross(direction, u)
    if mode in _CUSTOM:
        return (direction,)
    return tuple(np.eye(3)["xyz".index(axis)] for axis in mode.removeprefix("r"))


def _move(pose, mode, basis, values, origin):
    position = np.array(pose[:3], float)
    if mode not in _ROTATIONS:
        displacement = np.asarray(values[:len(basis)]) @ basis
        return [*(position + displacement).tolist(), *pose[3:]]
    rotation = Rotation.from_rotvec(np.radians(values[0]) * basis[0])
    # Global axes pass through the component origin. Picked axes have their own pivot.
    if mode == "axis":
        position = origin + rotation.apply(position - origin)
    quat = (rotation * Rotation.from_quat(pose[3:])).as_quat(canonical=True)
    return [*position.tolist(), *quat.tolist()]


class Manipulation(QDialog):
    def __init__(self, controls):
        super().__init__(controls.window, Qt.WindowType.Tool)
        self.controls = controls
        self.ws = controls.ws
        self.base = self.ws.history.document
        self.result_doc = self.member = self.reference = self.drag_start = None
        self.motion = QTimer(self)
        self.motion.setSingleShot(True)
        self.motion.timeout.connect(self.preview)
        self.setWindowTitle("Manipulation")
        self.setWindowIcon(icon("Manipulation"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.component_button = _field("Select…", lambda: self.arm(False))
        self.ref_button = _field("Select…", lambda: self.arm(True))
        self.mode = _combo(_MODES, "view")
        self.mode.currentIndexChanged.connect(self.configure)
        form.addRow("Component", self.component_button)
        form.addRow("Motion", self.mode)
        form.addRow("Reference", self.ref_button)
        self.values = (number(), number())
        self.labels = (QLabel(), QLabel())
        self.form = form
        for label, field in zip(self.labels, self.values):
            form.addRow(label, field)
            field.valueChanged.connect(self.preview)
        self.respect = QCheckBox("With respect to constraints")
        self.respect.setChecked(True)
        self.respect.setToolTip("Use constraints from the last Update. Turn off to move freely.")
        self.respect.toggled.connect(self.preview)
        layout.addWidget(self.respect)
        self.error = QLabel()
        self.error.setStyleSheet("color:#c33426;")
        self.error.setWordWrap(True)
        self.error.setMinimumWidth(285)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.ok = panel_button(buttons, "OK", controls.accept, primary=True)
        panel_button(buttons, "Reset", self.reset)
        panel_button(buttons, "Cancel", self.reject)
        self.rejected.connect(controls.cancel)
        self.configure()

    def arm(self, reference):
        self.component_button.setChecked(not reference)
        self.ref_button.setChecked(reference)
        self.ws.hint("Select a reference plane or direction." if reference else
                     "Select a component, then drag it or enter values.")

    def _zero(self):
        self.drag_start = None
        self.motion.stop()
        for field in self.values:
            with QSignalBlocker(field):
                field.setValue(0)

    def reset(self):
        self.base = self.ws.history.document
        self.result_doc = None
        self.ws.preview(None)
        self._zero()
        self.preview()

    def configure(self):
        # Changing direction starts a new incremental displacement within the
        # same transaction. Cancel still restores the original placement.
        if self.result_doc is not None:
            self.base = self.result_doc
        self._zero()
        self.reference = None
        _field_text(self.ref_button, "Select…")
        mode = self.mode.currentData()
        turn = mode in _ROTATIONS
        self.form.setRowVisible(self.ref_button, mode in _CUSTOM)
        self.form.setRowVisible(self.values[1], mode in ("view", "xy", "yz", "zx", "plane"))
        self.values[0].setSuffix("°" if turn else " mm")
        self.values[1].setSuffix(" mm")
        labels = ("Angle", "") if turn else (
            ("Horizontal", "Vertical") if mode == "view" else ("U", "V") if mode == "plane" else
            ("Distance", "") if mode == "line" else (*mode.upper(), ""))
        for label, title in zip(self.labels, labels):
            label.setText(title)
        self.arm(mode in _CUSTOM and self.member is not None)
        self.preview()

    def pick(self, target):
        mode = self.mode.currentData()
        if self.ref_button.isChecked():
            if target.get("kind", "node") == "node":
                raise ValueError("Select geometry on the component as a motion reference.")
            shape = resolve_target(target, self.ws.parts)
            if mode == "plane":
                if shape["kind"] != "plane":
                    raise ValueError("Select a plane or planar face.")
            elif shape["kind"] not in ("line", "plane", "cylinder"):
                raise ValueError("Select a line, axis or face normal.")
            self.reference = target
            _field_text(self.ref_button, _label(self.ws, target))
            self.arm(False)
        else:
            member = _component(self.base, target, self.controls.parent_id)
            if self.member != member:
                self.member = member
                _field_text(self.component_button, _label(self.ws, member))
                self.base = self.result_doc or self.base
                self._zero()
            self.arm(mode in _CUSTOM and self.reference is None)
        self.ws.set_selection([t for t in (self.member, self.reference) if t])
        self.preview()

    def _frame(self):
        world = assembly.world_poses(self.base)
        origin = direction = None
        if self.reference:
            origin, _, direction, _ = primitive(self.reference, self.ws.parts, world)
        return world, origin, _basis(self.mode.currentData(), self.ws.viewport, direction)

    def preview(self):
        self.motion.stop()
        self.ok.setEnabled(False)
        self.error.clear()
        mode = self.mode.currentData()
        ready = self.member is not None and (mode not in _CUSTOM or self.reference is not None)
        for field in self.values:
            field.setEnabled(ready)
        if not ready:
            return
        key = self.member["node"]
        try:
            world, origin, basis = self._frame()
            values = [f.value() for f in self.values]
            desired = _move(world[key], mode, basis, values, origin)
            pose = assembly.compose(assembly.inverse(world[self.controls.parent_id]), desired)
            if not any(values):
                draft = self.base
            elif self.respect.isChecked() and self.base.applied:
                draft, _, _ = assembly.solve_product(
                    self.base, self.ws.parts, applied=True, moved={key: pose})
            else:
                draft = self.base.clone()
                draft.node(key)["pose"] = pose
                if draft.applied:
                    draft.pending = True
            actual = draft.node(key)["pose"]
            if not np.allclose(assembly.matrix(pose), assembly.matrix(actual), rtol=0, atol=1.e-6):
                self.error.setText("Motion is limited by applied constraints.")
            self.result_doc = draft
            if self.ws.scene_doc is not draft:
                self.ws.preview(draft)
            original = {n["id"]: n["pose"] for n in self.ws.history.document.nodes}
            self.ok.setEnabled(any(not np.allclose(
                assembly.matrix(n["pose"]), assembly.matrix(original[n["id"]]),
                rtol=0, atol=1.e-9) for n in draft.nodes))
        except ValueError as exc:
            self.error.setText(str(exc))

    def drag(self, stage, x, y, target=None):
        if stage == "press":
            if not target:
                return False
            reference = self.ref_button.isChecked()
            self.controls.pick(target)
            if reference or not self.values[0].isEnabled():
                return True
            if self.base.branch(target["node"], self.controls.parent_id) != self.member["node"]:
                return True
            self.drag_start = x, y, [f.value() for f in self.values]
            return True
        if self.drag_start is None:
            return False
        x0, y0, initial = self.drag_start
        dx, dy = x - x0, y - y0
        if self.mode.currentData() in _ROTATIONS:
            deltas = ((dx - dy) * .5,)
        else:
            view = self.ws.viewport
            right, up = _camera_basis(view)
            step = 2 * view.camera.parallel_scale / max(1, view.interactor.height())
            drag = step * (dx * right - dy * up)
            _, _, basis = self._frame()
            deltas = tuple(float(drag @ u) for u in basis)
            if len(basis) == 1 and abs(view.camera.direction @ basis[0]) > .999:
                deltas = (-dy * step,)
        for field, value, delta in zip(self.values, initial, deltas):
            with QSignalBlocker(field):
                field.setValue(value + delta)
        if stage == "release":
            self.drag_start = None
            self.preview()
        elif not self.motion.isActive():
            # Coalesce high-rate pointer events into at most one geometry
            # rebuild per frame. Release always commits the last cursor sample.
            self.motion.start(16)
        return True
