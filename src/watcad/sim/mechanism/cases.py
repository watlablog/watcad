"""Kinematics cases refer to shared models; drives belong to individual cases."""
from __future__ import annotations

from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from math import pi, tau
from types import MappingProxyType
from weakref import WeakSet

from .model import (DOFS, MechanismModel, MissingReferenceError, _History, _find,
                    _id, _name, _number, _updated)

_ROTATION = {"rad/s": 1., "rpm": tau/60, "deg/s": pi/180}
_TRANSLATION = {"m/s": 1., "mm/s": .001}


@dataclass(frozen=True)
class ConstantVelocity:
    """Signed SI rates relative to the initial joint coordinates."""

    components: tuple

    def evaluate(self, dof, elapsed_s):
        rate = dict(self.components)[dof]
        return rate * _number(elapsed_s), rate, 0.


@dataclass(frozen=True)
class Drive:
    id: str
    name: str
    joint_id: str
    law: ConstantVelocity
    enabled: bool = True

    @property
    def rates(self):
        return dict(self.law.components) if self.enabled else {}

    def values(self, *, rotation_unit="rpm", translation_unit="m/s"):
        """Values for editing, even when disabled. Changing units never edits the law."""
        if rotation_unit not in _ROTATION or translation_unit not in _TRANSLATION:
            raise ValueError("Use rpm, deg/s or rad/s for rotation and mm/s or m/s for translation.")
        return {key: value / (_ROTATION[rotation_unit] if key.startswith("r")
                              else _TRANSLATION[translation_unit])
                for key, value in self.law.components}


def _drive(uid, name, joint, enabled, rotation_unit, translation_unit, components):
    if type(enabled) is not bool or not components or not components.keys() <= set(DOFS[joint.kind]):
        raise ValueError(f"Specify valid components for a {joint.kind} joint and a Boolean enabled flag.")
    rotations = {"rx", "ry", "rz"}
    if joint.kind in ("spherical", "free") and len(components.keys() & rotations) in (1, 2):
        raise ValueError("Specify rx, ry and rz together for spatial angular velocity.")
    if rotation_unit not in _ROTATION or translation_unit not in _TRANSLATION:
        raise ValueError("Use rpm, deg/s or rad/s for rotation and mm/s or m/s for translation.")
    rates = []
    for key in DOFS[joint.kind]:
        if key in components:
            scale = _ROTATION[rotation_unit] if key in rotations else _TRANSLATION[translation_unit]
            rates.append((key, _number(_number(components[key]) * scale)))
    return Drive(uid, _name(name), joint.id, ConstantVelocity(tuple(rates)), enabled)


class KinematicsStudy(_History):
    """Constant-rate motion relative to the joint's initial position."""

    _tracked = _History._tracked.union(("model", "drives", "start_s", "end_s", "output_step_s", "max_step_s"))

    def __init__(self, model, name="Kinematics.1"):
        super().__init__(name)
        if not isinstance(model, MechanismModel):
            raise ValueError("Select a mechanism for this study.")
        self.model = model
        self.drives = MappingProxyType({})
        self.start_s, self.end_s = 0., 2.
        self.output_step_s = self.max_step_s = 1 / 120
        self.last_result = self._result_key = self.last_error = self._error_key = None
        model._studies.add(self)

    @property
    def mechanism_id(self):
        return self.model.id

    def _apply(self, updates):
        old = self.model
        previous = super()._apply(updates)
        if old is not self.model:
            old._studies.discard(self)
            self.model._studies.add(self)
        return previous

    def validate(self):
        for drive in self.drives.values():
            if drive.joint_id not in self.model.joints:
                raise MissingReferenceError(f"Missing joint for {drive.name} in {self.name}.")
            joint = self.model.joints[drive.joint_id]
            _drive(drive.id, drive.name, joint, drive.enabled, "rad/s", "m/s",
                   dict(drive.law.components))
        start, end, output, maximum = map(_number, (
            self.start_s, self.end_s, self.output_step_s, self.max_step_s))
        if end <= start or min(output, maximum) <= 0.:
            raise ValueError("End must follow start and both time steps must be positive.")
        if max((end - start) / output, (end - start) / maximum) >= 1_000_000:
            raise ValueError("Too many time steps. Increase the interval or shorten the study.")

    def time(self, *, start_s=0., end_s=2., output_step_s=1 / 120, max_step_s=1 / 120):
        self._change(start_s=_number(start_s), end_s=_number(end_s),
                     output_step_s=_number(output_step_s), max_step_s=_number(max_step_s))
        return self

    def drive(self, joint, *, name=None, enabled=True, rotation_unit="rpm", translation_unit="m/s", **components):
        """Add an independent Drive. A specified zero rate is a constraint."""
        joint = _find(self.model.joints, joint)
        if name is None:
            labels = {d.name for d in self.drives.values()}
            name = next(f"Drive.{n}" for n in range(1, len(labels)+2) if f"Drive.{n}" not in labels)
        drive = _drive(_id(), name, joint, enabled, rotation_unit, translation_unit, components)
        self._change(drives=_updated(self.drives, drive))
        return drive

    def set_drive(self, joint, *, name=None, enabled=None, rotation_unit="rpm", translation_unit="m/s", **components):
        """Replace an existing Drive by ID or by an unambiguous joint, or add one."""
        key = getattr(joint, "id", joint)
        if key in self.drives:
            previous = self.drives[key]
            joint = self.model.joints[previous.joint_id]
        else:
            joint = _find(self.model.joints, joint)
            found = [item for item in self.drives.values() if item.joint_id == joint.id]
            if not found:
                return self.drive(joint, name=name, enabled=True if enabled is None else enabled,
                                  rotation_unit=rotation_unit, translation_unit=translation_unit, **components)
            if len(found) > 1:
                raise ValueError("Choose the specific Drive to edit.")
            previous, = found
        if not components:
            components = dict(previous.law.components)
            rotation_unit, translation_unit = "rad/s", "m/s"
        drive = _drive(previous.id, previous.name if name is None else name, joint,
                       previous.enabled if enabled is None else enabled, rotation_unit,
                       translation_unit, components)
        self._change(drives=_updated(self.drives, drive))
        return drive

    def delete_drive(self, drive):
        uid = _find(self.drives, drive).id
        self._change(drives=MappingProxyType({k: v for k, v in self.drives.items() if k != uid}))

    def duplicate(self, name=None):
        study = KinematicsStudy(self.model, self.name + " Copy" if name is None else name)
        drives = _updated({}, *(replace(d, id=_id()) for d in self.drives.values()))
        study._apply(dict(drives=drives, start_s=self.start_s, end_s=self.end_s,
                          output_step_s=self.output_step_s, max_step_s=self.max_step_s))
        return study

    def fork_model(self, name=None):
        return self._adopt_fork(self.model, name)

    def _adopt_fork(self, draft, name):
        return self._redirect_fork(*draft._fork(name))

    def _redirect_fork(self, model, ids):
        """Redirect the case using the same ID map as external marker references."""
        if any(d.joint_id not in ids for d in self.drives.values()):
            raise MissingReferenceError("Cannot delete a joint referenced by a Drive in this study.")
        drives = _updated({}, *(replace(d, joint_id=ids[d.joint_id]) for d in self.drives.values()))
        self._change(model=model, drives=drives)
        return model

    @contextmanager
    def edit_mechanism(self, *, mode):
        """Commit a detached draft atomically. Undo on the model (shared) or case (fork)."""
        if mode not in ("shared", "fork"):
            raise ValueError("Choose shared or fork before editing a mechanism.")
        original = self.model
        before = (original.version, self.version)
        affected = original.affected_cases
        # Definitions and collections are immutable. The draft starts with the
        # original IDs, so callers can use existing handles throughout the edit.
        draft = copy(original)
        draft._studies = WeakSet()
        draft._undo, draft._redo = [], []
        yield draft
        if self.model is not original or before != (original.version, self.version):
            raise ValueError("The case or mechanism changed. Review the edit again.")
        if mode == "shared" and original.affected_cases != affected:
            raise ValueError("The list of affected cases changed. Review the shared edit again.")
        if mode == "fork":
            self._adopt_fork(draft, draft.name if draft.name != original.name else None)
        elif draft.version != original.version:
            original._change(name=draft.name, bodies=draft.bodies, markers=draft.markers,
                             joints=draft.joints, couplings=draft.couplings)

    def diagnose(self):
        from .kinematics import diagnose
        return diagnose(self)

    def to_spec(self):
        """Return a plain-data SI snapshot. Results and undo state are excluded."""
        from .specification import study_spec
        return study_spec(self)

    def fingerprint(self):
        data = self.model.kinematic_inputs()
        data["time"] = [self.start_s, self.end_s, self.output_step_s, self.max_step_s]
        data["drives"] = [(d.joint_id, d.law.components) for d in self.drives.values() if d.enabled]
        return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()

    @property
    def status(self):
        current = self.fingerprint()
        if current == self._error_key:
            return "Error"
        if self.last_result is None:
            return "Ready"
        return "Up to date" if current == self._result_key else "Update Required"

    def solve(self, *, cancelled=None, progress=None):
        """Publish only a complete, current solution.

        Optional progress(completed, total, time_s) reports output samples
        from the calling thread. Cancellation and errors preserve prior results.
        """
        from .kinematics import solve
        key = self.fingerprint()
        try:
            result = solve(self, cancelled=cancelled, progress=progress)
        except InterruptedError:
            raise
        except Exception as exc:
            if self.fingerprint() == key:
                self.last_error, self._error_key = str(exc), key
            raise
        if self.fingerprint() != key:
            raise ValueError("The study changed during calculation. Run it again.")
        # Retain the solved revision for both standalone API and document runs.
        result._inputs = self.to_spec()
        self.last_result, self._result_key = result, key
        self.last_error = self._error_key = None
        return result
