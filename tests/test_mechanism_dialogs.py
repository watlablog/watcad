"""Hidden Qt inputs for kinematics. No window, renderer, or desktop events."""
from math import pi

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QDialog

from watcad.sim.mechanism import KinematicsStudy, MechanismModel
from watcad.sim.mechanism.product import Pick
from watcad.sim.mechanism.dialogs import (
    CouplingDialog, DriveDialog, JointDialog, MarkerDialog, SettingsDialog,
)


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication(["kinematics-inputs", "-platform", "offscreen"])


def choose(combo, key):
    index = combo.findData(key)
    assert index >= 0
    combo.setCurrentIndex(index)


def mechanism(*types):
    model = MechanismModel()
    for n, kind in enumerate(types):
        body = model.add_body(f"Body.{n}", instance_id=f"part{n}")
        getattr(model, kind)(kind, model.ground, body)
    return model


def accepted(dialog):
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted, dialog.error.text()
    assert not dialog.isVisible()


def test_settings_validate_on_a_copy_without_changing_live_history():
    study = KinematicsStudy(mechanism("revolute"))
    initial = study.version
    dialog = SettingsDialog(None, study)
    dialog.fields["end_s"].setText("-1")
    dialog.accept()
    assert dialog.error.text() and not dialog.result()
    dialog.fields["end_s"].setText("3")
    accepted(dialog)
    assert study.version == initial and not study.undo()
    dialog.apply(study)
    assert study.end_s == 3 and study.output_step_s == 1 / 120


def test_drive_checkboxes_and_units_preserve_zero_and_full_precision():
    study = KinematicsStudy(mechanism("rigid", "cylindrical", "free"))
    dialog = DriveDialog(None, study)
    assert dialog.joint.count() == 2
    assert list(dialog.axes) == ["x", "y", "z", "rx", "ry", "rz"]
    assert [key for key, box in dialog.axes.items() if box.isEnabled()] == ["z", "rz"]
    dialog.accept()
    assert not dialog.result() and dialog.error.text()
    for key in ("z", "rz"):
        dialog.axes[key].setChecked(True)
    dialog.values["rz"].setText("-120")
    dialog.values["z"].setText(".125")
    dialog.rotation.setCurrentText("deg/s")
    dialog.translation.setCurrentText("mm/s")
    assert float(dialog.values["rz"].text()) == -720
    assert float(dialog.values["z"].text()) == 125
    dialog.rotation.setCurrentText("rad/s")
    dialog.values["z"].setText("0")
    accepted(dialog)
    assert not study.drives
    drive = dialog.apply(study)
    assert drive.rates == {"z": 0., "rz": -4 * pi}
    second = DriveDialog(None, study, drive)
    second.rotation.setCurrentText("deg/s")
    second.enabled.setChecked(False)
    accepted(second)
    edited = second.apply(study)
    assert not edited.rates and edited.law == drive.law
    assert edited.id == drive.id and len(study.drives) == 1


def test_joint_scope_rejects_partial_rotation_and_disables_unused_axes():
    study = KinematicsStudy(mechanism("spherical", "prismatic", "universal"))
    dialog = DriveDialog(None, study)
    dialog.axes["rz"].setChecked(True)
    dialog.accept()
    assert not dialog.result() and "together" in dialog.error.text()
    joints = list(study.model.joints)
    choose(dialog.joint, joints[2])
    assert not dialog.axes["rz"].isChecked()
    assert dialog.axes["rx"].isEnabled() and dialog.axes["ry"].isEnabled()
    choose(dialog.joint, joints[1])
    assert not dialog.rotation.isEnabled()
    assert dialog.axes["z"].isChecked()
    dialog.values["z"].setText("invalid")
    dialog.translation.setCurrentText("mm/s")
    assert dialog.translation.currentText() == "m/s"
    dialog.values["z"].setText("2")
    assert dialog.apply(study).rates == {"z": 2}


@pytest.mark.parametrize("kind", ["gear", "rack_and_pinion", "screw"])
def test_coupling_creation_and_edit(kind):
    model = mechanism("revolute", "revolute" if kind == "gear" else "prismatic")
    dialog = CouplingDialog(None, model)
    choose(dialog.kind, kind)
    dialog.internal.setChecked(True)
    dialog.phase.setText("90")
    dialog.radius.setText("30")
    dialog.lead.setText("1.25")
    choose(dialog.sign, -1)
    accepted(dialog)
    assert not model.couplings
    coupling = dialog.apply(model)
    if kind == "gear":
        assert coupling.parameters == (20, 40, True, pi / 2)
    else:
        assert coupling.parameters == (.03 if kind == "rack_and_pinion" else .00125, -1, 0.)
    editor = CouplingDialog(None, model, coupling)
    editor.name.setText("Renamed")
    accepted(editor)
    new = editor.apply(model)
    assert new.name == "Renamed" and new.id == coupling.id
    assert new.parameters == coupling.parameters and new.terms == coupling.terms


def test_gears_require_two_distinct_rotation_coordinates():
    model = mechanism("revolute")
    dialog = CouplingDialog(None, model)
    dialog.teeth1.setText("0")
    dialog.accept()
    assert "tooth counts" in dialog.error.text() and not dialog.result()
    dialog.teeth1.setText("10")
    dialog.accept()
    assert "distinct" in dialog.error.text() and not model.couplings


def test_common_world_frame_becomes_two_local_markers_and_validates_axis():
    m = MechanismModel()
    b = m.add_body("Rotor", position_m=(.1, .2, .3))
    dialog = JointDialog(None, m)
    dialog.frame.origin[0].setText("200")
    dialog.frame.axis[2].setText("0")
    dialog.accept()
    assert not dialog.result() and dialog.error.text()
    dialog.frame.axis[0].setText("1")
    accepted(dialog)
    assert not m.markers and not m.joints
    j = dialog.apply(m)
    a, b = m.markers[j.a], m.markers[j.b]
    np.testing.assert_allclose(a.pose[:3, 3], [.2, 0, 0])
    np.testing.assert_allclose(b.pose[:3, 3], [.1, -.2, -.3])
    np.testing.assert_allclose(b.pose[:3, 2], [1, 0, 0])
    edit = JointDialog(None, m, j)
    accepted(edit)
    assert edit.apply(m) == j


def test_existing_markers_and_preserving_name_only_edits():
    m = MechanismModel()
    b = m.add_body("Rotor")
    a = m.add_marker("Fixed", m.ground)
    dialog = MarkerDialog(None, m, body_id=b.id)
    dialog.frame.origin[0].setText("40")
    accepted(dialog)
    marker = dialog.apply(m)
    assert marker.pose[0, 3] == .04 and marker.body_id == b.id
    joint_dialog = JointDialog(None, m)
    choose(joint_dialog.source, "markers")
    accepted(joint_dialog)
    joint = joint_dialog.apply(m)
    assert joint.a == a.id and joint.b == marker.id and len(m.markers) == 2
    links = {marker.id: object()}
    editor = MarkerDialog(None, m, marker)
    editor.name.setText("Rotor tip")
    result = editor.apply(m, bindings=links)
    assert result.name == "Rotor tip" and result.id in links
    editor.frame.origin[1].setText("12")
    editor.apply(m, bindings=links)
    assert not links


def test_geometry_pick_colocates_joint_and_binds_only_picked_end():
    model = MechanismModel()
    rotor = model.add_body("Rotor", position_m=(.01, 0, 0), instance_id="rotor")
    pick = Pick("rotor", "cylinder", (.01, .02, 0), (0, 1, 0), "{}")
    dialog = JointDialog(None, model, pick=pick)
    accepted(dialog)
    links = {}
    joint = dialog.apply(model, bindings=links)
    assert links == {joint.b: pick}
    np.testing.assert_allclose(model.markers[joint.a].pose, rotor.pose @ model.markers[joint.b].pose)
    editor = JointDialog(None, model, joint)
    choose(editor.source, "manual")
    editor.frame.origin[0].setText("25")
    editor.apply(model, bindings=links)
    assert not links
    np.testing.assert_allclose(model.markers[joint.b].pose[:3, 3], [.015, .02, 0])


def test_selected_point_marker_uses_explicit_world_direction():
    model = MechanismModel()
    body = model.add_body("Rotor", position_m=(.01, 0, 0), instance_id="rotor")
    pick = Pick("rotor", "point", (.01, .02, 0), None, "{}")
    dialog = MarkerDialog(None, model, pick=pick)
    dialog.point_axis.itemAt(1).widget().setText("3")
    dialog.point_axis.itemAt(2).widget().setText("4")
    accepted(dialog)
    links = {}
    marker = dialog.apply(model, bindings=links)
    assert links == {marker.id: pick} and marker.body_id == body.id
    np.testing.assert_allclose(marker.pose[:3, 2], [0., .6, .8], atol=1e-15)
    np.testing.assert_allclose(marker.pose[:3, 3], [0., .02, 0.])
    editor = MarkerDialog(None, model, marker, bound=True)
    editor.detach.setChecked(True)
    accepted(editor)
    detached = editor.apply(model, bindings=links)
    assert not links
    np.testing.assert_array_equal(marker.pose, detached.pose)
