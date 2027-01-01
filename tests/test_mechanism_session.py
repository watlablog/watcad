"""Headless Product Simulation transactions and worker result publication."""
from types import SimpleNamespace

import pytest

from watcad.sim.mechanism import MechanismModel
from watcad.sim.mechanism.session import MechanismSession


def rotor(source=None):
    session = MechanismSession(source)
    model = MechanismModel()
    body = model.add_body("Rotor", instance_id="part")
    hinge = model.revolute("Spin", model.ground, body)
    first = session.add_study(model)
    with session.edit_study(first) as draft:
        draft.time(end_s=.1, output_step_s=.05, max_step_s=.05)
        draft.drive(hinge, rz=60)
    return session, first.id, body.id, hinge.id


def test_insert_delete_and_select_preserve_mechanism_ownership():
    session = MechanismSession()
    assert session.active is None and not session.dirty and not session.can_undo
    first = session.add_study()
    assert session.active is first and session.dirty
    assert session.undo() and not session.models and not session.studies and not session.dirty
    assert session.redo() and session.active_id == first.id
    second = session.add_study(first.mechanism_id)
    assert session.studies[first.id].model is second.model
    assert len(second.model.affected_cases) == 2
    third = session.add_study(MechanismModel())
    assert third.model.name == "Mechanism.2" and third.name == "Kinematics.3"
    assert session.select(first.id) is session.active
    with pytest.raises(ValueError, match="referenced by"):
        session.delete_model(first.model)
    with pytest.raises(ValueError, match="unique name"):
        with session.edit_study(second) as draft:
            draft.rename(first.name)
    with pytest.raises(ValueError, match="unique name"):
        with session.edit_model(second.model) as draft:
            draft.rename(third.model.name)
    session.delete_study(first)
    assert session.active_id == second.id and len(session.active.model.affected_cases) == 1
    session.delete_study(second)
    assert session.active_id == third.id
    session.delete_model(first.mechanism_id)
    assert session.undo() and session.undo() and session.undo()
    assert session.active_id == first.id and len(session.active.model.affected_cases) == 2
    assert session.redo() and session.add_model().name == "Mechanism.3"
    assert not session.can_redo
    with pytest.raises(TypeError):
        del session.models[first.mechanism_id]


def test_fork_remaps_joint_coupling_drive_and_geometry_in_one_undo():
    session, a, body, joint = rotor()
    model = session.active.model
    with session.edit_model(model) as draft:
        follower = draft.add_body("Follower", instance_id="part2")
        shaft = draft.revolute("Follower axis", draft.ground, follower)
        gear = draft.gear("Gear", joint, shaft, 10, 20)
        session.bindings(draft)[shaft.b] = "tooth"
    # Mutating the retained draft cannot leak into current or past definitions.
    draft.rename("Discard")
    assert session.models[model.id].name == model.name
    with pytest.raises(TypeError):
        session.bindings(model)[shaft.b] = "invalid"
    result = session.solve(a)
    b = session.duplicate_study(a)
    assert b.last_result is None
    assert b.drives.keys().isdisjoint(session.studies[a].drives)
    slow = session.solve(b)
    with session.edit_mechanism(b, mode="fork") as draft:
        draft.edit(gear, teeth2=80)
        session.bindings(draft)[shaft.b] = "other tooth"
    assert len(session.models) == 2
    fork = session.active.model
    assert session.status(a) == "Up to date" and session.studies[a].last_result is result
    assert session.status(b) == "Update Required" and session.active.last_result is slow
    assert session.bindings(model) == {shaft.b: "tooth"}
    assert len(fork.affected_cases) == len(session.models[model.id].affected_cases) == 1
    drive, = session.active.drives.values()
    coupling, = fork.couplings.values()
    assert coupling.terms[1][0] == drive.joint_id != joint
    new_shaft = fork.joints[coupling.terms[0][0]]
    assert session.bindings(fork) == {new_shaft.b: "other tooth"}
    assert fork.bodies[fork.markers[new_shaft.b].body_id].instance_id == "part2"
    assert session.undo() and len(session.models) == 1
    assert session.active.model is session.studies[a].model
    assert session.status(b) == "Up to date" and session.active.last_result is slow
    assert session.redo() and session.active.mechanism_id == fork.id
    assert session.bindings(fork) == {new_shaft.b: "other tooth"}
    duplicate = session.duplicate_model(fork.id)
    assert not duplicate.affected_cases
    assert set(session.bindings(duplicate)).issubset(duplicate.markers)
    assert tuple(session.bindings(duplicate).values()) == ("other tooth",)


def test_shared_edit_validation_atomicity_and_result_preservation():
    session, a, body, joint = rotor()
    b = session.duplicate_study(a)
    before = session.solve(a)
    other = session.solve(b)
    for mode in ("shared", "fork", None):
        with pytest.raises(ValueError):
            with session.edit_mechanism(a, mode=mode) as draft:
                draft.delete(joint)
        assert session.status(a) == session.status(b) == "Up to date"
    with pytest.raises(RuntimeError):
        with session.edit_model(b.model) as draft:
            draft.rename("Discard")
            raise RuntimeError()
    with pytest.raises(ValueError, match="explicit"):
        with session.edit_study(a) as draft:
            draft.model.rename("Discard")
    with pytest.raises(ValueError, match="Finish editing"):
        with session.edit_model(b.model):
            session.delete_study(b)
    assert session.models[b.mechanism_id].name == b.model.name
    with session.edit_model(b.model) as draft:
        draft.edit(body, name="Renamed", mass_kg=.2)
    assert session.status(a) == session.status(b) == "Up to date"
    with session.edit_mechanism(a, mode="shared") as draft:
        draft.edit(body, position_m=(.2, 0., 0.))
    assert session.status(a) == session.status(b) == "Update Required"
    assert session.studies[a].last_result is before and session.studies[b.id].last_result is other
    with pytest.raises(ValueError, match="Inconsistent Constraint"):
        session.solve(b)
    assert session.status(a) == "Update Required" and session.status(b) == "Error"
    assert session.active.last_result is other and session.active.last_error
    assert session.undo() and session.status(b) == session.status(a) == "Up to date"
    assert session.redo() and session.status(b) == "Error"
    session.delete_study(a)
    assert session.undo() and session.studies[a].last_result is before


def test_late_replaced_modified_and_cancelled_jobs_do_not_publish():
    session, a, body, joint = rotor()
    previous = session.solve(a)
    first = session.snapshot(a)
    second = session.snapshot(a)
    first.solve()
    assert not session.publish(first)
    second.solve()
    with session.edit_study(a) as draft:
        draft.set_drive(joint, rz=30)
    assert session.undo()
    assert not session.publish(second)
    with pytest.raises(InterruptedError):
        session.solve(a, cancelled=lambda: True)
    assert session.studies[a].last_result is previous
    mutated = session.snapshot(a)
    mutated.set_drive(joint, rz=150)
    mutated.solve()
    assert not session.publish(mutated) and session.status(a) == "Up to date"
    fresh = session.snapshot(a)
    b = session.duplicate_study(a)
    result = fresh.solve()
    assert session.publish(fresh) and not session.publish(fresh)
    assert session.active_id == b.id and session.studies[a].last_result is result
    assert session.active.last_result is None
    overdue = session.snapshot(a)
    session.delete_study(a)
    overdue.solve()
    assert not session.publish(overdue)


class Product:
    def __init__(self, part="a", extra="b", broken=False):
        self.signature = part, extra, broken
        self.occurrences = {"part": SimpleNamespace(signature=part),
                            "other": SimpleNamespace(signature=extra)}
        self.broken = broken
        self.refreshes = 0

    def refresh(self, model, bindings):
        self.refreshes += 1
        if self.broken and "face" in bindings.values():
            raise ValueError("Pick the face again.")


def test_product_revision_invalidates_only_affected_results_and_preserves_editable_errors():
    src = Product()
    session, a, body, joint = rotor(src)
    with session.edit_model(session.active.model) as draft:
        marker = draft.add_marker("Point", body)
        session.bindings(draft)[marker.id] = "face"
    good = session.solve(a)
    other = MechanismModel()
    other.rigid("Bracket", other.ground, other.add_body("Other", instance_id="other"))
    b = session.add_study(other)
    session.solve(b)
    checks = src.refreshes
    assert not session.refresh(src) and checks == src.refreshes
    stale = session.snapshot(a)
    stale.solve()
    assert not session.refresh(Product(part="updated")) and not session.publish(stale)
    assert session.status(a) == "Update Required" and session.status(b) == "Up to date"
    assert not session.refresh(src) and session.status(a) == "Up to date"
    assert session.refresh(Product(broken=True)) and session.status(a) == "Missing Reference"
    assert session.status(b) == "Up to date"
    with pytest.raises(ValueError, match="Pick"):
        session.snapshot(a)
    assert session.studies[a].last_result is good
    with session.edit_model(session.studies[a].model) as draft:
        draft.delete(marker)
    assert not session.errors and not session.bindings(draft)
    assert session.undo() and session.status(a) == "Missing Reference"
    assert session.redo() and not session.errors


def test_geometry_link_changes_are_shared_or_forked_even_for_coincident_picks():
    session, a, _, joint = rotor(Product())
    marker = session.active.model.joints[joint].b
    b = session.duplicate_study(a)
    with session.edit_mechanism(a, mode="shared") as draft:
        session.bindings(draft)[marker] = "face"
    before = session.solve(a)
    session.solve(b)
    with pytest.raises(ValueError, match="explicit"):
        with session.edit_study(a) as draft:
            session.bindings(draft.model)[marker] = "second"
    with session.edit_mechanism(a, mode="shared") as draft:
        session.bindings(draft)[marker] = "second"
    assert session.status(a) == session.status(b) == "Update Required"
    assert session.undo() and session.status(a) == session.status(b) == "Up to date"
    with session.edit_mechanism(a, mode="fork") as draft:
        session.bindings(draft)[marker] = "third"
    assert session.status(a) == "Update Required" and session.studies[a].last_result is before
    assert session.status(b) == "Up to date"
    assert tuple(session.bindings(session.studies[a].model).values()) == ("third",)
    assert session.bindings(b.model) == {marker: "face"}
