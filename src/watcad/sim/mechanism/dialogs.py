"""Mechanism definition dialogs. Apply accepted inputs to a session draft only."""
from collections import Counter
from copy import copy
from math import isfinite, pi

import numpy as np
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QVBoxLayout,
)
from scipy.spatial.transform import Rotation

from . import frames
from .cases import _ROTATION, _TRANSLATION
from .model import DOFS


def _choose(combo, uid):
    index = combo.findData(uid)
    if index >= 0:
        combo.setCurrentIndex(index)


def _choices(pairs, selected=None):
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(14)
    pairs = list(pairs)
    count = Counter(label for key, label in pairs)
    for key, label in pairs:
        if key is not None and count[label] > 1:
            label = f"{label} · {str(key)[:8]}"
        combo.addItem(label, key)
    if selected is not None:
        _choose(combo, selected)
    return combo


def _name(records, stem):
    names = {obj.name for obj in records.values()}
    return next(label for n in range(1, len(names) + 2) if (label := f"{stem}.{n}") not in names)


class _Quantity(QLineEdit):
    """Store SI independently of display rounding, even across repeated unit changes."""

    def __init__(self, value, scale=1.):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(75)
        self.display(value, scale)
        self.textEdited.connect(lambda: self.setToolTip(""))

    def display(self, value, scale):
        self.si, self.scale = float(value), scale
        self._original = f"{value / scale:.12g}"
        self.setText(self._original)
        self.setToolTip(f"{value / scale:.17g}")

    def value(self):
        if self.text() == self._original:
            return self.si
        try:
            value = float(self.text()) * self.scale
        except ValueError:
            value = float("nan")
        if not isfinite(value):
            raise ValueError("Enter a finite number in each active field.")
        return value


class _Definition(QDialog):
    def __init__(self, parent, title, original, item=None):
        super().__init__(parent)
        self.original, self.item = original, item
        self.setMinimumWidth(385)
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(self.form)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setStyleSheet("color:#bd3524")
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _named(self, records, stem):
        self.name = QLineEdit(self.item.name if self.item else _name(records, stem))
        self.form.addRow("Name", self.name)

    def accept(self):
        # Exercise the same public validation as the eventual edit. Definitions
        # are immutable, but the history stacks must never alias the live ones.
        preview = copy(self.original)
        preview._undo, preview._redo = [], []
        try:
            self.apply(preview)
        except ValueError as error:
            self.error.setText(str(error))
            self.adjustSize()
            return
        super().accept()


class SettingsDialog(_Definition):
    def __init__(self, parent, study):
        super().__init__(parent, "Calculation Settings", study)
        self.fields = {}
        for key, label in (("start_s", "Start (s)"), ("end_s", "End (s)"),
                           ("output_step_s", "Output interval (s)"), ("max_step_s", "Max. internal step (s)")):
            self.fields[key] = _Quantity(getattr(study, key))
            self.form.addRow(label, self.fields[key])
        self.note.setText("Drive speeds apply from the start time. Smaller internal steps help resolve fast motion.")

    def apply(self, draft):
        return draft.time(**{key: field.value() for key, field in self.fields.items()})


class DriveDialog(_Definition):
    def __init__(self, parent, study, item=None, *, joint_id=None):
        super().__init__(parent, "Drive", study, item)
        self._named(study.drives, "Drive")
        joints = [(j.id, f"{j.name} · {j.kind.title()}") for j in study.model.joints.values() if DOFS[j.kind]]
        self.joint = _choices(joints, item.joint_id if item else joint_id)
        self.joint.setEnabled(item is None)
        self.form.addRow("Joint", self.joint)
        self.enabled = QCheckBox("Enable this drive")
        self.enabled.setChecked(item is None or item.enabled)
        self.form.addRow(self.enabled)
        self.translation = _choices((unit, unit) for unit in _TRANSLATION)
        self.rotation = _choices(((unit, unit) for unit in _ROTATION), "rpm")
        self.axes, self.values = {}, {}
        rates = dict(item.law.components) if item else {}
        for combo, units, keys, label in (
                (self.translation, _TRANSLATION, ("x", "y", "z"), "Linear velocity"),
                (self.rotation, _ROTATION, ("rx", "ry", "rz"), "Angular velocity")):
            self.form.addRow(label, combo)
            for key in keys:
                box = self.axes[key] = QCheckBox(key.upper() if len(key) == 1 else key.capitalize())
                value = self.values[key] = _Quantity(rates.get(key, 0.), units[combo.currentData()])
                box.toggled.connect(value.setEnabled)
                self.form.addRow(box, value)
            combo.currentTextChanged.connect(
                lambda _, c=combo, u=units, k=keys: self._convert(c, u, k))
        self.joint.currentIndexChanged.connect(self._scope)
        self._scope()

    def _scope(self):
        j = self.original.model.joints.get(self.joint.currentData())
        allowed = DOFS[j.kind] if j else ()
        checked = allowed if len(allowed) == 1 else ()
        if self.item:
            checked = dict(self.item.law.components)
        for key, box in self.axes.items():
            box.setEnabled(key in allowed)
            box.setChecked(key in checked)
            self.values[key].setEnabled(box.isChecked())
        self.translation.setEnabled("z" in allowed)
        self.rotation.setEnabled(any(key.startswith("r") for key in allowed))
        note = "Unchecked components are free. A checked zero holds the initial coordinate."
        if j is None:
            note = "Create a joint with at least one degree of freedom first."
        elif j.kind in ("spherical", "free"):
            note += " For a spatial angular velocity in frame A, specify all three rotation components or none."
        elif j.kind == "universal":
            note += " Ry follows the first axis rotation Rx."
        self.note.setText(note)
        self.adjustSize()

    def _convert(self, combo, units, keys):
        try:
            values = [self.values[k].value() for k in keys]
        except ValueError as error:
            self.error.setText(str(error))
            with QSignalBlocker(combo):
                _choose(combo, next(u for u, scale in units.items() if scale == self.values[keys[0]].scale))
            return
        for key, si in zip(keys, values):
            self.values[key].display(si, units[combo.currentData()])
        self.error.clear()

    def apply(self, draft):
        if self.joint.currentData() is None:
            raise ValueError("Select a joint with at least one degree of freedom.")
        rates = {key: self.values[key].value() for key, box in self.axes.items() if box.isChecked()}
        if not rates:
            raise ValueError("Check a component to prescribe its speed. Use zero to hold its initial value.")
        drive = draft.set_drive if self.item else draft.drive
        return drive(self.item.id if self.item else self.joint.currentData(), name=self.name.text().strip(),
                     enabled=self.enabled.isChecked(), rotation_unit="rad/s", **rates)


class CouplingDialog(_Definition):
    def __init__(self, parent, model, item=None):
        super().__init__(parent, "Coupling", model, item)
        self._named(model.couplings, "Coupling")
        self.kind = _choices([("gear", "Gear"), ("rack_and_pinion", "Rack and Pinion"), ("screw", "Screw")],
                             item.kind if item else None)
        self.kind.setEnabled(item is None)
        self.form.addRow("Type", self.kind)
        self.first = self._joints(("revolute", "cylindrical"))
        self.turn = self._joints(("revolute", "cylindrical"))
        self.travel = self._joints(("prismatic", "cylindrical"))
        if item:
            _choose(self.first, item.terms[1][0])
            _choose(self.turn if item.kind == "gear" else self.travel, item.terms[0][0])
        elif self.turn.count() > 1:
            self.turn.setCurrentIndex(1)
        self.form.addRow("Input · Rz", self.first)
        self.form.addRow("Output · Rz", self.turn)
        self.form.addRow("Output · Z", self.travel)
        a, b, internal, phase = item.parameters if item and item.kind == "gear" else (20, 40, False, 0.)
        self.teeth1, self.teeth2 = QLineEdit(str(a)), QLineEdit(str(b))
        self.internal = QCheckBox("Internal gear")
        self.internal.setChecked(internal)
        self.phase = _Quantity(phase, pi / 180)
        self.form.addRow("Input teeth", self.teeth1)
        self.form.addRow("Output teeth", self.teeth2)
        self.form.addRow(self.internal)
        self.form.addRow("Phase (deg)", self.phase)
        distance, sign, offset = item.parameters if item and item.kind != "gear" else (.01, 1, 0.)
        self.radius = _Quantity(distance, .001)
        self.lead = _Quantity(distance, .001)
        self.sign = _choices([(1, "+1"), (-1, "−1")], int(sign))
        self.offset = _Quantity(offset, .001)
        self.form.addRow("Pitch radius (mm)", self.radius)
        self.form.addRow("Lead (mm/rev)", self.lead)
        self.form.addRow("Direction", self.sign)
        self.form.addRow("Offset (mm)", self.offset)
        self.kind.currentIndexChanged.connect(self._scope)
        self._scope()

    def _joints(self, kinds):
        return _choices((j.id, j.name) for j in self.original.joints.values() if j.kind in kinds)

    def _scope(self):
        kind = self.kind.currentData()
        gear = kind == "gear"
        for row in (self.turn, self.teeth1, self.teeth2, self.internal, self.phase):
            self.form.setRowVisible(row, gear)
        for row in (self.travel, self.sign, self.offset):
            self.form.setRowVisible(row, not gear)
        self.form.setRowVisible(self.radius, kind == "rack_and_pinion")
        self.form.setRowVisible(self.lead, kind == "screw")
        self.note.setText("External gears rotate in opposite directions for parallel positive axes."
                          if gear else "The sign sets the direction of travel along positive Z for positive Rz.")
        self.adjustSize()

    def apply(self, draft, *, bindings=None):
        kind = self.kind.currentData()
        first = self.first.currentData()
        second = (self.turn if kind == "gear" else self.travel).currentData()
        if first is None or second is None:
            raise ValueError("Create compatible rotation and output joints first.")
        if kind == "gear":
            try:
                params = dict(teeth1=int(self.teeth1.text()), teeth2=int(self.teeth2.text()))
            except ValueError:
                raise ValueError("Enter integer tooth counts.") from None
            params.update(internal=self.internal.isChecked(), phase_rad=self.phase.value())
        else:
            params = dict(sign=self.sign.currentData(), offset_m=self.offset.value())
            if kind == "screw":
                params["lead_m"] = self.lead.value()
            else:
                params["radius_m"] = self.radius.value()
        name = self.name.text().strip()
        if self.item:
            return draft.edit(self.item.id, name=name, joint1=first, joint2=second, **params)
        return getattr(draft, kind)(name, first, second, **params)


class _Frame:
    """Position and local frame directions. A blank X direction is chosen automatically."""

    def __init__(self, form, pose):
        self.form = form
        self.grid = QGridLayout()
        self.origin, self.axis, self.x_axis = [], [], []
        for col, axis in enumerate("XYZ", start=1):
            self.grid.addWidget(QLabel(axis), 0, col, Qt.AlignmentFlag.AlignHCenter)
        for row, (label, fields, vector, scale) in enumerate((
                ("Origin (mm)", self.origin, pose[:3, 3], .001),
                ("Z direction", self.axis, pose[:3, 2], 1.),
                ("X direction", self.x_axis, pose[:3, 0], 1.)), start=1):
            self.grid.addWidget(QLabel(label), row, 0)
            for col, number in enumerate(vector, start=1):
                field = _Quantity(number, scale)
                fields.append(field)
                self.grid.addWidget(field, row, col)
        self.custom = QCheckBox("Set X direction")
        self.grid.addWidget(self.custom, 4, 1, 1, 3)
        self.custom.toggled.connect(self._x)
        self.custom.setChecked(True)
        form.addRow(self.grid)

    def _x(self, enabled):
        for field in self.x_axis:
            field.setEnabled(enabled)

    def values(self):
        return dict(origin_m=[f.value() for f in self.origin], axis=[f.value() for f in self.axis],
                    x_axis=[f.value() for f in self.x_axis] if self.custom.isChecked() else None)


def _point_axis(form, pick):
    if pick is None or pick.axis is not None:
        return None
    row = QHBoxLayout()
    for label, component in zip("XYZ", (0., 0., 1.)):
        field = _Quantity(component)
        field.setAccessibleName(f"Z direction · world {label}")
        row.addWidget(field)
    form.addRow("Z direction (world)", row)
    return row


def _axis(row):
    return tuple(row.itemAt(i).widget().value() for i in range(3)) if row else (0., 0., 1.)


def _body_for(model, pick):
    if pick is not None:
        return next((b for b in model.bodies.values() if b.instance_id == pick.instance_id), None)
    return None


def _coordinates(pick):
    origin = ", ".join(f"{v * 1000:.8g}" for v in pick.origin_m)
    text = f"World origin (mm)  ·  ({origin})"
    if pick.axis is not None:
        axis = ", ".join(f"{v:.8g}" for v in pick.axis)
        text += f"\nWorld direction  ·  ({axis})"
    return text


class MarkerDialog(_Definition):
    def __init__(self, parent, model, item=None, *, body_id=None, pick=None, bound=False):
        super().__init__(parent, "Marker", model, item)
        self._named(model.markers, "Marker")
        self.pick = pick
        body = _body_for(model, pick)
        self.body = _choices(((b.id, b.name) for b in model.bodies.values()),
                             item.body_id if item else body.id if body else body_id)
        self.body.setEnabled(item is None)
        self.form.addRow("Body", self.body)
        choices = [("manual", "Body coordinates")]
        if body and (not item or item.body_id == body.id):
            choices.append(("pick", f"Selected {pick.kind} · {body.name}"))
        self.source = _choices(choices, "manual" if item else "pick")
        self.form.addRow("Definition", self.source)
        self.frame = _Frame(self.form, item.pose if item else np.eye(4))
        self.frame.custom.setChecked(bool(item))
        self.point_axis = _point_axis(self.form, pick)
        self.detach = QCheckBox("Detach from geometry") if item and bound else None
        if self.detach:
            self.form.addRow(self.detach)
        self.source.currentIndexChanged.connect(self._scope)
        self._scope()

    def _scope(self):
        picked = self.source.currentData() == "pick"
        if picked:
            _choose(self.body, _body_for(self.original, self.pick).id)
        self.body.setEnabled(not picked and self.item is None)
        self.form.setRowVisible(self.frame.grid, not picked)
        if self.point_axis:
            self.form.setRowVisible(self.point_axis, picked)
        if self.detach:
            self.form.setRowVisible(self.detach, not picked)
        if picked:
            text = "Attached to the selected geometry. The positive Z axis follows its direction."
            if self.pick.axis is None:
                text = "Attached to the selected point. Enter the marker's Z direction in world coordinates."
            text = _coordinates(self.pick) + "\n" + text
        else:
            text = "Coordinates are relative to the selected body. Changing the frame removes its geometry link."
            if self.pick is not None and self.source.count() == 1:
                text += " Select geometry on the matching rigid body to attach it."
        self.note.setText(text)
        self.adjustSize()

    def apply(self, draft, *, bindings=None):
        name = self.name.text().strip()
        body = draft.bodies[self.body.currentData()]
        linked = self.source.currentData() == "pick"
        if linked:
            values = self.pick.local(body, _axis(self.point_axis))
        else:
            frame = self.frame.values()
            pose = frames.joint_frame(**frame)
            values = dict(position_m=frame["origin_m"], quaternion=Rotation.from_matrix(pose[:3, :3]).as_quat())
            if self.item and np.allclose(self.item.pose, pose, atol=1e-15, rtol=0):
                marker = draft.edit(self.item.id, name=name)
                if bindings is not None and self.detach and self.detach.isChecked():
                    bindings.pop(marker.id, None)
                return marker
        if self.item:
            marker = draft.edit(self.item.id, name=name, **values)
        else:
            marker = draft.add_marker(name, body.id, **values)
        if bindings is not None:
            if linked:
                bindings[marker.id] = self.pick
            else:
                bindings.pop(marker.id, None)
        return marker


class JointDialog(_Definition):
    def __init__(self, parent, model, item=None, *, parent_id=None, child_id=None, pick=None):
        super().__init__(parent, "Joint", model, item)
        self._named(model.joints, "Joint")
        self.kind = _choices(((key, key.title()) for key in DOFS), item.kind if item else "revolute")
        self.kind.setEnabled(item is None)
        self.form.addRow("Type", self.kind)
        self.pick = pick
        body = _body_for(model, pick)
        pose = np.eye(4)
        if item:
            first, second = model.markers[item.a], model.markers[item.b]
            parent_id, child_id = first.body_id, second.body_id
            pose = model.bodies[parent_id].pose @ first.pose
        else:
            parent_id = parent_id or model.ground.id
            if body and body.id != parent_id:
                child_id = body.id
            child_id = child_id or next((b for b in model.bodies if b != parent_id), None)
        choices = [("manual", "World frame"), ("markers", "Existing markers")]
        if body and (not item or body.id in (parent_id, child_id)):
            choices.append(("pick", f"Selected {pick.kind} · {body.name}"))
        self.source = _choices(choices, "markers" if item else "pick")
        self.form.addRow("Definition", self.source)
        bodies = [(b.id, b.name) for b in model.bodies.values()]
        self.first, self.second = _choices(bodies, parent_id), _choices(bodies, child_id)
        self.first.setEnabled(item is None)
        self.second.setEnabled(item is None)
        self.form.addRow("Parent body", self.first)
        self.form.addRow("Child body", self.second)
        markers = [(m.id, f"{model.bodies[m.body_id].name} · {m.name}") for m in model.markers.values()]
        self.a = _choices(markers, item.a if item else None)
        self.b = _choices(markers, item.b if item else None)
        if not item and markers:
            first = model.markers[self.a.currentData()]
            _choose(self.b, next((m.id for m in model.markers.values() if m.body_id != first.body_id), None))
        self.form.addRow("Parent marker", self.a)
        self.form.addRow("Child marker", self.b)
        self.frame = _Frame(self.form, pose)
        self.frame.custom.setChecked(bool(item))
        self.point_axis = _point_axis(self.form, pick)
        self.kind.currentIndexChanged.connect(self._scope)
        self.source.currentIndexChanged.connect(self._scope)
        self._scope()

    def _scope(self):
        mode = self.source.currentData()
        for box in (self.first, self.second):
            self.form.setRowVisible(box, mode != "markers")
        for box in (self.a, self.b):
            self.form.setRowVisible(box, mode == "markers")
        self.form.setRowVisible(self.frame.grid, mode == "manual")
        if self.point_axis:
            self.form.setRowVisible(self.point_axis, mode == "pick")
        if mode == "markers":
            note = "Choose two markers on different bodies. The first defines the positive axes."
        elif mode == "pick":
            note = "The selected body keeps a geometry link. Both bodies share the initial world frame."
            if self.pick.axis is None:
                note += " Enter the joint's Z direction in world coordinates."
            note = _coordinates(self.pick) + "\n" + note
        else:
            note = "Set a common world frame. Editing the frame moves both markers and removes geometry links."
            if self.pick and self.source.count() == 2:
                note += " Use geometry on an assigned body."
        if self.kind.currentData() == "universal":
            note += " Universal uses X, then the rotated Y."
        self.note.setText(note)
        self.adjustSize()

    def apply(self, draft, *, bindings=None):
        mode = self.source.currentData()
        name = self.name.text().strip()
        insert = getattr(draft, self.kind.currentData())
        if mode == "markers":
            a, b = self.a.currentData(), self.b.currentData()
            if a is None or b is None or draft.markers[a].body_id == draft.markers[b].body_id:
                raise ValueError("Select two markers on different bodies.")
            if self.item:
                return draft.edit(self.item.id, name=name, marker_a=a, marker_b=b)
            return insert(name, draft.markers[a].body_id, draft.markers[b].body_id, marker_a=a, marker_b=b)

        first, second = self.first.currentData(), self.second.currentData()
        linked = mode == "pick"
        if linked:
            body = _body_for(draft, self.pick)
            if body is None or body.id not in (first, second):
                raise ValueError("Include the selected geometry's body in this joint.")
            frame = self.pick.frame(_axis(self.point_axis))
        else:
            frame = self.frame.values()
        if self.item:
            if linked and body.id == second:
                # edit() positions A. Preserve any non-zero initial phase or travel
                # when the geometry used to locate the joint belongs to B.
                a = draft.bodies[first].pose @ draft.markers[self.item.a].pose
                b = draft.bodies[second].pose @ draft.markers[self.item.b].pose
                target = frames.joint_frame(**frame) @ frames.inverse(b) @ a
                frame = dict(origin_m=target[:3, 3], axis=target[:3, 2], x_axis=target[:3, 0])
            joint = draft.edit(self.item.id, name=name, **frame)
        else:
            joint = insert(name, first, second, **frame)
        if bindings is not None:
            for marker in (joint.a, joint.b):
                bindings.pop(marker, None)
            if linked:
                bindings[joint.a if body.id == first else joint.b] = self.pick
        return joint
