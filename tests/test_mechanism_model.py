"""Headless contracts for the mechanism graph, cases and declarative edits."""
import json
from math import pi, tau
from uuid import uuid4

import numpy as np
import pytest

from watcad.sim.mechanism.cases import KinematicsStudy
from watcad.sim.mechanism.model import DOFS, MechanismModel, MissingReferenceError
from watcad.sim.mechanism.specification import validate_intent, validate_spec


def gear_case():
    m = MechanismModel("Reducer")
    a = m.add_body("Input", instance_id="shaft-1", mass_kg=0.,
                   center_m=(0., 0., .02), inertia_kg_m2=np.eye(3))
    b = m.add_body("Follower", instance_id="shaft-2", position_m=(.06, 0, 0))
    j = m.revolute("J", m.ground, a)
    k = m.revolute("K", m.ground, b, origin_m=(.06, 0, 0))
    m.gear("Gear", j, k, 20, 40)
    study = KinematicsStudy(m).time(end_s=.02)
    study.drive(j, rz=-60)
    return study


@pytest.mark.parametrize("kind", DOFS)
def test_local_joint_frames_are_coincident_initially(kind):
    m = MechanismModel()
    body = m.add_body("Shaft", position_m=(1, 2, 3), quaternion=(0, 0, 1, 1))
    joint = getattr(m, kind)("J", m.ground, body, origin_m=(.1, .2, .3), axis=(0, 1, 1))
    world = m.markers[joint.a].pose
    np.testing.assert_allclose(body.pose @ m.markers[joint.b].pose, world, atol=1e-14)
    np.testing.assert_allclose(world[:3, 2], np.array([0, 1, 1]) / np.sqrt(2))
    assert np.linalg.det(world[:3, :3]) == pytest.approx(1.)
    with pytest.raises(ValueError):
        body.pose[0, 0] = 0
    assert m.undo() and not m.markers and not m.joints
    assert m.redo() and m.joints[joint.id] == joint


def test_explicit_markers_and_input_rejections_do_not_mutate_model():
    m = MechanismModel()
    b = m.add_body("B", instance_id="i")
    a_frame = m.add_marker("A", m.ground)
    b_frame = m.add_marker("B", b, position_m=(0, 0, .1))
    m.prismatic("J", m.ground, b, marker_a=a_frame, marker_b=b_frame)
    key = m.version
    for kwargs in [dict(marker_a=b_frame, marker_b=a_frame), dict(marker_a=a_frame),
                   dict(marker_a=a_frame, marker_b=b_frame, origin_m=(0, 0, 0)),
                   dict(axis=(0, 0, 0)), dict(axis=(0, 0, 1), x_axis=(0, 0, 2))]:
        with pytest.raises(ValueError):
            m.revolute("New", m.ground, b, **kwargs)
    for kwargs in [dict(instance_id="i"), dict(mass_kg=-1), dict(inertia_kg_m2=-np.eye(3)),
                   dict(center_m=(1, 2)), dict(position_m=(1, np.inf, 3)), dict(quaternion=(0, 0, 0, 0))]:
        with pytest.raises(ValueError):
            m.add_body("Invalid", **kwargs)
    for target in (b, m.ground, a_frame):
        with pytest.raises(ValueError):
            m.delete(target)
    assert m.version == key and len(m.markers) == len(m.bodies) == 2


def test_signed_couplings_and_scalar_coordinates():
    m = gear_case().model
    gear, = m.couplings.values()
    a, b = m.joints.values()
    assert gear.terms == ((b.id, "rz", 1.), (a.id, "rz", .5))
    internal = m.edit(gear, internal=True, teeth2=80, phase_rad=.2)
    assert internal.terms[-1][-1] == -.25 and internal.offset == .2
    c = m.cylindrical("C", m.ground, m.add_body("Sleeve"))
    rack = m.rack_and_pinion("Rack", a, c, .03, sign=-1, offset_m=.1)
    assert rack.terms == ((c.id, "z", 1.), (a.id, "rz", .03)) and rack.offset == .1
    screw = m.screw("Lead", c, c, .008)
    assert screw.terms == ((c.id, "z", 1.), (c.id, "rz", -.008/tau))
    for args in [(a, a, 20, 40), (a, b, True, 3), (a, b, 0, 1), (a, b, 1.5, 2)]:
        with pytest.raises(ValueError):
            m.gear("Invalid", *args)
    with pytest.raises(ValueError):
        m.screw("Invalid", a, b, .1)
    with pytest.raises(ValueError):
        m.edit(screw, lead_m=-1)
    with pytest.raises(ValueError):
        m.edit(rack, sign=0)
    with pytest.raises(MissingReferenceError):
        m.delete(a)


def test_joint_edit_preserves_phase_and_cannot_relocate_shared_markers():
    m = MechanismModel()
    first = m.add_body("Sleeve")
    j = m.prismatic("J", m.ground, first)
    m.edit(j.b, position_m=(0, 0, .15))
    m.edit(j, origin_m=(1, 0, 0), axis=(1, 0, 0))
    np.testing.assert_allclose(m.markers[j.a].pose[:3, 3], [1, 0, 0])
    np.testing.assert_allclose(m.markers[j.b].pose[:3, 3], [1.15, 0, 0])
    second = m.add_body("Nut")
    tip = m.add_marker("Tip", second)
    m.prismatic("K", m.ground, second, marker_a=j.a, marker_b=tip)
    with pytest.raises(ValueError, match="shared"):
        m.edit(j, origin_m=(0, 0, 0))
    assert m.undo() and len(m.joints) == 1


def test_si_conversion_and_zero_vs_missing():
    m = MechanismModel()
    j = m.cylindrical("J", m.ground, m.add_body("B"))
    s = KinematicsStudy(m)
    d = s.drive(j, rz=-60)
    assert d.rates == {"rz": -tau}
    assert d.law.evaluate("rz", .5) == (-pi, -tau, 0.)
    changed = s.set_drive(j, z=125, rz=0, translation_unit="mm/s")
    assert changed.id == d.id and changed.rates == {"z": .125, "rz": 0.}
    assert not s.set_drive(d, enabled=False).rates
    assert s.set_drive(d, enabled=True).rates == changed.rates
    assert s.set_drive(j, rz=180, rotation_unit="deg/s").rates == {"rz": pi}
    assert s.set_drive(j, rz=-3, rotation_unit="rad/s").rates == {"rz": -3}
    for kwargs in [dict(rz=True), dict(rz=np.inf), dict(rz=1, rotation_unit="deg"),
                   dict(x=0), dict(z=0, translation_unit="mm"), {}]:
        with pytest.raises(ValueError):
            s.drive(j, **kwargs)
    ball = m.spherical("Ball", m.ground, m.add_body("Sphere"))
    with pytest.raises(ValueError):
        s.drive(ball, rx=12)
    s.drive(ball, rx=0, ry=0, rz=0)
    s.delete_drive(d)
    assert s.undo() and d.id in s.drives


@pytest.mark.parametrize("kwargs", [
    {"start_s": 3.}, {"end_s": np.nan}, {"output_step_s": 0.},
    {"output_step_s": 1e-12}, {"max_step_s": -1.}, {"max_step_s": 1e-12},
])
def test_time_edits_are_atomic(kwargs):
    s = gear_case()
    before = s.to_spec()
    with pytest.raises(ValueError):
        s.time(**kwargs)
    assert s.to_spec() == before


def test_case_duplicate_shared_and_fork_edit_with_atomic_undo():
    a = gear_case()
    b = a.duplicate("Other")
    m = a.model
    gear, = m.couplings.values()
    assert a.id != b.id and a.drives.keys().isdisjoint(b.drives)
    assert a.model is b.model and a.fingerprint() == b.fingerprint()
    before = a.to_spec()
    with a.edit_mechanism(mode="shared") as draft:
        draft.rename("Renamed")
        draft.edit(gear, teeth1=10)
        assert a.to_spec() == before
    assert a.model is b.model and b.model.name == "Renamed"
    assert b.model.couplings[gear.id].parameters[:2] == (10, 40)
    assert m.undo() and a.to_spec() == before
    assert m.redo() and b.model.name == "Renamed"
    shared = a.to_spec()
    with b.edit_mechanism(mode="fork") as draft:
        draft.rename("Alternative Mechanism")
        draft.edit(gear, teeth2=75)
    assert a.to_spec() == shared and b.model.name == "Alternative Mechanism"
    assert b.mechanism_id != a.mechanism_id
    for field in ("bodies", "joints", "couplings", "markers"):
        assert getattr(m, field).keys().isdisjoint(getattr(b.model, field))
    drive, = b.drives.values()
    coupling, = b.model.couplings.values()
    assert coupling.terms[1][0] == drive.joint_id
    assert coupling.parameters[:2] == (10, 75)
    assert m.affected_cases == ((a.id, a.name),)
    fork = b.to_spec()
    assert b.undo() and b.model is m and len(m.affected_cases) == 2
    assert b.redo() and b.to_spec() == fork


def test_unchanged_mass_metadata_and_protected_success():
    s = gear_case()
    body = next(b for b in s.model.bodies.values() if b.name == "Input")
    assert body.mass_kg == 0 and s.model.ground.mass_kg is None
    assert s.status == "Ready"
    result = s.solve()
    np.testing.assert_allclose(result.joint("K").angle, pi * result.time, atol=1.e-8)
    s.model.edit(body, mass_kg=1., name="New name")
    s.rename("New case")
    assert s.status == "Up to date"
    s.model.edit(body, position_m=(1, 2, 3))
    assert s.status == "Update Required"
    with pytest.raises(InterruptedError):
        s.solve(cancelled=lambda: True)
    assert s.status == "Update Required" and s.last_result is result
    with pytest.raises(ValueError, match="Inconsistent Constraint"):
        s.solve()
    assert s.status == "Error" and s.last_result is result
    assert s.model.undo() and s.status == "Up to date"
    assert s.model.redo() and s.status == "Error"


def test_nonzero_offset_requires_matching_initial_markers():
    m = MechanismModel()
    b = m.add_body("Nut")
    joint = m.cylindrical("C", m.ground, b)
    m.screw("Screw", joint, joint, .01, offset_m=.025)
    s = KinematicsStudy(m).time(end_s=.25, output_step_s=.05)
    s.drive(joint, rz=60)
    assert s.diagnose().status == "Inconsistent Constraint"
    m.edit(joint.b, position_m=(0, 0, .025))
    assert s.diagnose().ready
    result = validate_spec(s.to_spec()).solve()
    np.testing.assert_allclose(result.joint("C").q[:, 0], .025 + .01 * result.time, atol=1.e-10)


@pytest.mark.parametrize("mode", ["fork", "shared"])
def test_draft_rejects_dangling_drives_failed_edits_and_concurrent_changes(mode):
    s = gear_case()
    before = s.to_spec()
    with pytest.raises(ValueError):
        with s.edit_mechanism(mode=mode) as draft:
            draft.delete(next(iter(draft.couplings)))
            draft.delete(next(iter(draft.joints)))
    assert s.to_spec() == before
    with pytest.raises(RuntimeError):
        with s.edit_mechanism(mode=mode) as draft:
            draft.rename("Discard")
            raise RuntimeError
    assert s.to_spec() == before
    with pytest.raises(ValueError, match="changed"):
        with s.edit_mechanism(mode=mode) as draft:
            draft.rename("Discard")
            s.time(end_s=.1)
    assert s.model.name == before["mechanism"]["name"]


def test_intent_checks_current_targets_and_explicit_scope():
    a = gear_case()
    b = a.duplicate()
    intent = dict(mechanism_id=a.model.id, mechanism_version=a.model.version,
                  case_id=a.id, case_version=a.version)
    assert set(validate_intent(a, mode="shared", **intent)) == {(a.id, a.name), (b.id, b.name)}
    assert validate_intent(a, mode="fork", **intent) == ((a.id, a.name),)
    with pytest.raises(ValueError):
        validate_intent(a, mode=None, **intent)
    for field in intent:
        with pytest.raises(ValueError):
            validate_intent(a, mode="fork", **{**intent, field: str(uuid4())})
    a.model.rename("New version")
    with pytest.raises(ValueError):
        validate_intent(a, mode="shared", **intent)


def test_pending_shared_edits_cannot_widen_scope():
    a = gear_case()
    before = a.to_spec()
    with pytest.raises(ValueError, match="affected cases changed"):
        with a.edit_mechanism(mode="shared") as draft:
            draft.rename("Discard")
            b = a.duplicate()
    assert a.model is b.model and a.to_spec() == before


def test_edits_cannot_bypass_versioned_methods():
    s = gear_case()
    with pytest.raises(AttributeError):
        s.start_s = .001
    with pytest.raises(AttributeError):
        s.model.joints = {}
    with pytest.raises(AttributeError):
        del s.id
    with pytest.raises(TypeError):
        del s.model.bodies[s.model.ground.id]
    old = s.model.version
    s.model.rename("Updated")
    assert old != s.model.version


def test_si_data_roundtrip_is_detached_and_does_not_solve():
    s = gear_case()
    spec = json.loads(json.dumps(s.to_spec(), allow_nan=False))
    copy = validate_spec(spec)
    assert copy.model is not s.model and copy.to_spec() == spec
    assert copy.fingerprint() == s.fingerprint()
    assert copy.status == "Ready" and not copy.undo() and not copy.model.undo()
    copy.set_drive("J", rz=30)
    assert copy.fingerprint() != s.fingerprint()


@pytest.mark.parametrize("path,value", [
    (("schema",), True), (("units",), "mm"), (("command",), "exec"),
    (("case", "drives", 0, "law"), "arbitrary_python"),
    (("case", "drives", 0, "joint_id"), "J"),
    (("case", "drives", 0, "rates", "rz"), float("nan")),
    (("case", "mechanism_id"), str(uuid4())), (("case", "max_step_s"), 0),
    (("mechanism", "markers", 0, "body_id"), str(uuid4())),
    (("mechanism", "joints", 0, "kind"), "unknown"),
    (("mechanism", "couplings", 0, "parameters", "teeth2"), 0),
    (("mechanism", "bodies", 0, "pose", 0, 3), .1),
    (("mechanism", "bodies", 1, "pose", 2, 2), -1),
])
def test_strict_declarative_inputs(path, value):
    spec = gear_case().to_spec()
    target = spec
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        validate_spec(spec)
