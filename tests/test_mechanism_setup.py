"""Hidden occurrence selectors for new and shared mechanisms."""
from math import pi

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from watcad.sim.mechanism.dialogs import DriveDialog, JointDialog
from watcad.sim.mechanism.product import Occurrence, ProductSource
from watcad.sim.mechanism.session import MechanismSession
from watcad.sim.mechanism.setup import BodiesDialog, KinematicsDialog


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication(["kinematics-setup", "-platform", "offscreen"])


@pytest.fixture
def source():
    # Two placements of the same Part, with the same display name.
    source = ProductSource.__new__(ProductSource)
    source.occurrences = {
        key: Occurrence(key, "Blade", (x, .01, 0), (0, 0, 0, 1), "signature", key, (), "doc", "rev")
        for key, x in (("left", -.03), ("right", .03))
    }
    return source


def test_new_uses_selected_occurrence_and_retains_accepted_ids(source):
    dialog = KinematicsDialog(None, source, MechanismSession(source))
    assert dialog.mechanism.currentData() is None and dialog.ok.isEnabled()
    assert dialog.parts.count() == 2
    assert dialog.parts.item(0).text() != dialog.parts.item(1).text()
    dialog.clear.click()
    assert not dialog.ok.isEnabled()
    dialog.select_all.click()
    assert dialog.ok.isEnabled()
    dialog.parts.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted and not dialog.isVisible()
    m = dialog.model()
    assert m is dialog.model() and m.name == "Mechanism.1"
    body, = [b for b in m.bodies.values() if b.instance_id]
    assert body.instance_id == "right"
    assert body.pose[:3, 3] == pytest.approx([.03, .01, 0])


def test_existing_uses_active_mechanism_and_can_select_an_independent_one(source):
    session = MechanismSession(source)
    first_id = session.add_study(source.model()).mechanism_id
    second = session.add_study(source.model("Mechanism.2", ["left"])).model
    first = session.models[first_id]
    dialog = KinematicsDialog(None, source, session)
    assert dialog.model() is second and dialog.selector.isHidden()
    dialog.mechanism.setCurrentIndex(0)
    dialog.clear.click()
    assert not dialog.ok.isEnabled()
    dialog.mechanism.setCurrentIndex(dialog.mechanism.findData(first.id))
    assert dialog.model() is first and dialog.ok.isEnabled()
    dialog.mechanism.setCurrentIndex(0)
    dialog.select_all.click()
    dialog.name.setText(first.name)
    dialog.accept()
    assert dialog.error.text() and not dialog.result()
    dialog.name.setText("Independent")
    dialog.accept()
    new = dialog.model()
    assert new.name == "Independent" and new.id not in session.models


def test_add_bodies_excludes_assigned_and_undoable_in_one_change(source):
    model = source.model(instance_ids=["left"])
    dialog = BodiesDialog(None, source, model)
    assert dialog.parts.count() == 1
    dialog.clear.click()
    assert not dialog.ok.isEnabled()
    dialog.select_all.click()
    dialog.accept()
    assert len(model.bodies) == 2
    body, = dialog.apply(model)
    assert body.instance_id == "right" and len(model.bodies) == 3
    none = BodiesDialog(None, source, model)
    assert not none.ok.isEnabled() and none.parts.count() == 0
    assert model.undo() and len(model.bodies) == 2


def test_define_solve_and_share_without_changing_product(source):
    session = MechanismSession(source)
    dialog = KinematicsDialog(None, source, session)
    dialog.parts.item(1).setCheckState(Qt.CheckState.Unchecked)
    dialog.accept()
    case = session.add_study(dialog.model())
    joint_dialog = JointDialog(None, case.model)
    joint_dialog.accept()
    with session.edit_model(case.model) as draft:
        joint = joint_dialog.apply(draft, bindings=session.bindings(draft))
    drive_dialog = DriveDialog(None, session.active, joint_id=joint.id)
    drive_dialog.values["rz"].setText("60")
    drive_dialog.accept()
    with session.edit_study(case) as draft:
        drive_dialog.apply(draft)
    result = session.solve(case)
    assert result.joint(joint).angle[-1] == pytest.approx(4 * pi)
    shared = KinematicsDialog(None, source, session)
    shared.accept()
    other = session.add_study(shared.model())
    assert other.model is session.studies[case.id].model and not other.drives
    assert session.status(case) == "Up to date"
    assert source.occurrences["left"].position_m == (-.03, .01, 0)
