"""3D mechanism and failure-path regression tests, without Qt or the CAD kernel."""
from dataclasses import replace
from math import pi

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from watcad.sim.mechanism import (
    KinematicsStudy, MechanismCompiler, MechanismError, MechanismModel,
    NativeKinematics, solve, validate_spec,
)
from watcad.verification.mechanism.models import CASES


def short(model):
    return KinematicsStudy(model).time(end_s=.2, output_step_s=.1, max_step_s=.03)


def test_public_sim_namespace():
    from watcad import sim
    from watcad.sim.mechanism import KinematicsResult
    from watcad.sim.study import StaticStudy

    assert sim.MechanismModel is MechanismModel
    assert sim.KinematicsStudy is KinematicsStudy
    assert sim.KinematicsResult is KinematicsResult
    assert sim.StaticStudy is StaticStudy


def test_empty_disconnected_underdriven_and_missing_reference():
    model = MechanismModel()
    case = short(model)
    assert case.diagnose().status == "Missing Reference"
    body = model.add_body("Floating")
    d = case.diagnose()
    assert d.status == "Disconnected Body" and d.targets == ("Floating",)
    j = model.free("Free", model.ground, body)
    case.drive(j, x=0, y=0, z=.01)
    d = case.diagnose()
    assert d.status == "Under-driven" and d.remaining_dof == 3
    assert d.mechanism_dof == 6 and d.targets == ("Free",)
    case.drive(j, rx=0, ry=0, rz=0)
    assert case.diagnose().ready
    # Simulate an incomplete incoming reference even though live edits guard it.
    object.__setattr__(model, "markers", {})
    assert case.diagnose().status == "Missing Reference"


def test_fully_fixed_assembly_keeps_world_frames():
    m = MechanismModel()
    body = m.add_body("Mount", position_m=(1, 2, 3))
    m.rigid("Fix", m.ground, body)
    r = short(m).solve()
    assert r.joint("Fix").q.shape == (3, 0)
    np.testing.assert_allclose(r.body(body).position, [[1., 2., 3.]] * 3)
    assert not r.body(body).acceleration.any()


def test_diagnosis_separates_duplicate_drives_from_conflict():
    m = MechanismModel()
    j = m.revolute("Bearing", m.ground, m.add_body("Shaft"))
    s = short(m)
    s.drive(j, name="First", rz=45)
    d = s.drive(j, name="Second", rz=45)
    assert s.diagnose().warnings == ("Redundant Drive",)
    good = s.solve()
    s.set_drive(d, rz=-45)
    with pytest.raises(MechanismError) as error:
        s.solve()
    assert error.value.diagnostics.status == "Inconsistent Drive"
    assert set(error.value.diagnostics.targets) == {"First", "Second"}
    assert s.last_result is good and s.status == "Error"
    assert s.undo() and s.status == "Up to date"


def test_redundant_loop_is_solvable_but_geometric_conflict_is_not():
    m = MechanismModel()
    b = m.add_body("Rotor")
    j = m.revolute("Shaft", m.ground, b)
    j2 = m.revolute("Support", m.ground, b, origin_m=(0, 0, .1))
    s = short(m)
    s.drive(j, rz=60)
    r = s.solve()
    assert "Redundant Constraint" in r.diagnostics[0].warnings
    np.testing.assert_allclose(r.joint(j2).angle, r.time*2*pi, atol=1e-12)
    m.edit(j2.b, position_m=(.002, 0, .1))
    d = s.diagnose()
    assert d.status == "Inconsistent Constraint" and d.targets == ("Support",)
    assert d.position_residual_m == pytest.approx(.002)
    assert s.last_result is r and s.status == "Update Required"


def test_geometric_singularity_at_collinear_parallelogram():
    m = MechanismModel()
    a, b, c = [m.add_body(name) for name in ("Crank", "Bar", "Rocker")]
    s = short(m)
    s.drive(m.revolute("A", m.ground, a), rz=60)
    m.revolute("B", a, b, origin_m=(.05, 0, 0))
    m.revolute("C", b, c, origin_m=(.25, 0, 0))
    m.revolute("D", m.ground, c, origin_m=(.2, 0, 0))
    assert s.diagnose().status == "Mechanism Singularity"


def test_initial_input_singularity_with_regular_mechanism():
    m = MechanismModel()
    a, b, c = [m.add_body(name) for name in ("Crank", "Bar", "Piston")]
    s = short(m)
    spin = m.revolute("A", m.ground, a)
    m.revolute("B", a, b, origin_m=(.05, 0, 0))
    m.revolute("C", b, c, origin_m=(.25, 0, 0))
    drive = s.drive(m.prismatic("D", m.ground, c, axis=(1, 0, 0)), z=-.1)
    d = s.diagnose()
    assert d.status == "Drive Singularity" and d.mechanism_dof == 1
    s.delete_drive(drive)
    s.drive(spin, rz=60)
    assert s.diagnose().ready
    assert s.solve().body(c).velocity[0, 0] == pytest.approx(0., abs=1e-12)


def test_terminal_fold_between_frames_and_last_good_solution():
    s = CASES[-1].build()
    s.time(end_s=.999999999, output_step_s=1., max_step_s=.1)
    good = s.solve()
    assert abs(good.joint("Slide").acceleration[-1]) < 1e-9
    s.time(end_s=1.2, output_step_s=.4, max_step_s=.03)
    with pytest.raises(MechanismError) as error:
        s.solve()
    d = error.value.diagnostics
    assert d.status == "Drive Singularity" and d.time == pytest.approx(1., abs=1e-10)
    assert .9 < error.value.history[-1].time < d.time
    assert d.remaining_dof == 1 and d.targets
    assert s.last_result is good


def test_convergence_limit_never_publishes_partial_history(monkeypatch):
    from watcad.sim.mechanism import kinematics
    s = CASES[3].build()
    s.time(end_s=.25, max_step_s=.03, output_step_s=.05)
    good = s.solve()
    monkeypatch.setattr(kinematics, "_MAX_ITERATIONS", 0)
    monkeypatch.setattr(kinematics, "_MAX_HALVINGS", 2)
    with pytest.raises(MechanismError) as exc:
        s.solve()
    d = exc.value.diagnostics
    assert d.status == "Convergence Failure" and d.step_s == pytest.approx(.03/4)
    assert d.targets and d.history and s.last_result is good


def test_start_time_and_repeated_instance_identity_in_same_study():
    m = MechanismModel()
    a, b = [m.add_body("Part", instance_id=f"product/part.{index}") for index in (1, 2)]
    j = m.prismatic("Slide", m.ground, a)
    m.rigid("Weld", m.ground, b)
    s = KinematicsStudy(m).time(start_s=2., end_s=2.23, output_step_s=.1, max_step_s=.07)
    s.drive(j, z=.01)
    r = validate_spec(s.to_spec()).solve()
    np.testing.assert_allclose(r.time, [2, 2.1, 2.2, 2.23])
    np.testing.assert_allclose(r.body(a).position[:, 2], .01*(r.time-2))
    assert not r.body(b).position.any()
    with pytest.raises(ValueError, match="ambiguous"):
        r.body("Part")
    assert r.provenance["input_key"] == s.fingerprint()


@pytest.mark.parametrize("reverse", (True, False))
def test_universal_independent_rotation_rates_and_reverse_traversal(reverse):
    m = MechanismModel()
    b = m.add_body("Joint")
    first, second = (b, m.ground) if reverse else (m.ground, b)
    j = m.universal("Cross", first, second)
    tip = m.add_marker("Tip", b, position_m=(.04, 0, .02))
    s = short(m)
    s.drive(j, rx=2, ry=-3, rotation_unit="rad/s")
    r = s.solve()
    # Independent: expand Rx(2t) Ry(-3t) or its inverse and differentiate
    # the smooth reference function around each sample, without solver frames.
    def position(t):
        rot = Rotation.from_euler("XY", np.column_stack((2*t, -3*t)))
        return rot.apply([.04, 0., .02], inverse=reverse)
    t, h = r.time, 1.e-4
    np.testing.assert_allclose(r.marker(tip).position, position(t), atol=1e-12)
    np.testing.assert_allclose(r.marker(tip).velocity, (position(t+h)-position(t-h))/(2*h), atol=1e-8)
    np.testing.assert_allclose(r.marker(tip).acceleration,
                               (position(t+h)+position(t-h)-2*position(t))/h**2, atol=1e-7)


def test_rotation_relative_observer_vs_component_axes_and_nonzero_initial_offset():
    m = MechanismModel()
    b = m.add_body("Fan", position_m=(1., 0., 0.))
    j = m.revolute("Spin", m.ground, b)
    mark = m.add_marker("Blade", b, position_m=(0., 1., 0.))
    case = short(m)
    case.drive(j, rz=1., rotation_unit="rad/s")
    r = case.solve()
    local = r.marker(mark, relative_to=b)
    for field in ("velocity", "acceleration", "angular_velocity", "angular_acceleration", "displacement"):
        np.testing.assert_allclose(getattr(local, field), 0., atol=1e-13)
    expressed = r.marker(mark, expressed_in=b)
    np.testing.assert_allclose(expressed.velocity, [[-1., 1., 0.]] * 3, atol=1e-13)
    np.testing.assert_allclose(expressed.acceleration, [[-1., -1., 0.]] * 3, atol=1e-13)
    assert expressed.relative_to == "World" and expressed.expressed_in == b.id


def test_spatial_joint_rates_and_position_have_different_dimensions():
    m = MechanismModel()
    body = m.add_body("Vehicle")
    j = m.free("Motion", m.ground, body)
    s = short(m)
    s.drive(j, x=1, y=2, z=3, rx=5, ry=-4, rz=2, rotation_unit="rad/s")
    graph = MechanismCompiler().compile(s)
    assert (graph.nq, graph.nv) == (7, 6)
    r = s.solve()
    np.testing.assert_allclose(r.body(body).position, np.outer(r.time, [1, 2, 3]), atol=1e-14)
    np.testing.assert_allclose(r.body(body).rotation, Rotation.from_rotvec(np.outer(r.time, [5,-4,2])).as_matrix(),
                               atol=1e-13)
    assert r.joint(j).q.shape[1] == 7 and r.joint(j).v.shape[1] == 6
    assert not r.body(body).velocity.flags.writeable


def test_adapter_rejects_unsupported_conditions_and_unknown_cut():
    s = CASES[5].build()
    adapter = NativeKinematics()
    with pytest.raises(ValueError, match="Unsupported coupling"):
        replace(adapter.capabilities, couplings=frozenset()).require(s)
    with pytest.raises(ValueError, match="Unsupported motion law"):
        replace(adapter.capabilities, laws=frozenset()).require(s)
    with pytest.raises(ValueError, match="KinematicsStudy"):
        adapter.solve(object())
    with pytest.raises(MechanismError, match="Missing Reference"):
        solve(s, cut=("stale",))



@pytest.mark.parametrize("interval", [1/32, 1/17, .1])
def test_change_point_between_outputs_cannot_jump_to_another_branch(interval):
    m = MechanismModel()
    a, b, c = [m.add_body(name) for name in ("Crank", "Bar", "Rocker")]
    s = KinematicsStudy(m).time(end_s=1., max_step_s=interval, output_step_s=interval)
    r, d, length, arm, phase = .04, .18, .12, .10, .03
    pin = r*np.exp(1j*phase)
    h = .5*(1 + (length**2-arm**2)/abs(d-pin)**2)
    end = pin + (d-pin)*(h + 1j*np.sqrt((length/abs(d-pin))**2 - h**2))
    s.drive(m.revolute("A", m.ground, a), rz=60)
    m.revolute("B", a, b, origin_m=(pin.real, pin.imag, 0))
    m.revolute("C", b, c, origin_m=(end.real, end.imag, 0))
    m.revolute("D", m.ground, c, origin_m=(d, 0, 0))
    with pytest.raises(MechanismError) as caught:
        s.solve()
    diag = caught.value.diagnostics
    assert diag.status == "Mechanism Singularity"
    assert diag.time == pytest.approx((pi-phase)/(2*pi), abs=1e-9)
    assert diag.mechanism_rank == 2 and s.last_result is None


@pytest.mark.parametrize("number", [11, 12])
def test_quaternion_signs_are_continuous_on_the_output_grid(number):
    s = CASES[number-1].build().time(end_s=2., output_step_s=.75, max_step_s=1/16)
    r = s.solve()
    q = r.joint("Joint").q[:, -4:]
    assert np.all(np.sum(q[1:]*q[:-1], axis=1) > 0.)
    with pytest.raises(ValueError):
        r.body("Moving").position.setflags(write=True)


@pytest.mark.parametrize("origin", [0., 1e5])
def test_duplicate_input_conflict_is_independent_of_origin(origin):
    m = MechanismModel()
    frame = (origin, 0, 0)
    j = m.prismatic("Slide", m.ground, m.add_body("Follower", position_m=frame), origin_m=frame)
    s = KinematicsStudy(m).time(end_s=.001, output_step_s=.001, max_step_s=.001)
    s.drive(j, z=0)
    s.drive(j, z=1e-5)
    with pytest.raises(MechanismError, match="Inconsistent Drive"):
        s.solve()


def test_unit_display_and_shared_mass_change_never_dirty_valid_runs():
    m = MechanismModel()
    part = m.add_body("Shaft", instance_id="Root/shaft.1")
    j = m.cylindrical("Spin", m.ground, part)
    first = short(m)
    d = first.drive(j, rz=-60, z=25, translation_unit="mm/s")
    second = first.duplicate()
    results = [s.solve() for s in (first, second)]
    assert d.values(rotation_unit="deg/s") == pytest.approx({"rz": -360, "z": .025})
    assert d.values(translation_unit="mm/s", rotation_unit="rad/s") == pytest.approx({"rz": -2*pi, "z": 25})
    m.edit(part, mass_kg=.25, name="Moved label")
    assert first.status == second.status == "Up to date"
    with first.edit_mechanism(mode="shared") as draft:
        draft.edit(j, axis=(0., 1., 0.))
    assert first.status == second.status == "Update Required"
    assert [first.last_result, second.last_result] == results
    assert m.undo() and first.status == second.status == "Up to date"
    with second.edit_mechanism(mode="fork") as draft:
        draft.edit(j, axis=(0., 1., 0.))
    assert first.status == "Up to date" and second.status == "Update Required"
    assert second.undo() and second.status == "Up to date"


def test_sample_progress_counts_output_times_including_both_endpoints(monkeypatch):
    from watcad.sim.mechanism import kinematics
    s = CASES[3].build().time(end_s=.125, max_step_s=.01, output_step_s=.05)
    updates = []
    clock = iter(range(100))
    monkeypatch.setattr(kinematics, "perf_counter", lambda: next(clock))
    result = s.solve(progress=lambda *update: updates.append(update))
    assert updates == [(2, 4, .05), (3, 4, .1), (4, 4, .125)]
    assert updates[-1][0] == len(result.time)


def test_cancel_while_solving_and_stale_input_protect_last_success():
    s = CASES[3].build()
    s.time(end_s=.2, max_step_s=.01, output_step_s=.1)
    result = s.solve()
    calls = 0

    def cancel():
        nonlocal calls
        calls += 1
        return calls > 8

    with pytest.raises(InterruptedError):
        s.solve(cancelled=cancel)
    assert s.status == "Up to date" and s.last_result is result

    def edit():
        nonlocal calls
        calls += 1
        if calls == 15:
            s.set_drive("Spin", rz=30)
        return False

    with pytest.raises(ValueError, match="changed"):
        s.solve(cancelled=edit)
    assert s.status == "Update Required" and s.last_result is result
    assert s.undo() and s.status == "Up to date"


@pytest.mark.parametrize("scale", [1.e-4, 1.e3])
def test_closed_chain_in_an_oblique_plane_across_scales(scale):
    rot = Rotation.from_rotvec([.4, -.3, .1]).as_matrix()
    origin = np.array([.3, .03, .4])

    def point(x, y):
        return origin + scale * (rot @ [x, y, 0])

    model = MechanismModel()
    x = np.sqrt(.2**2 - .05**2)
    a = model.add_body("crank", position_m=origin)
    b = model.add_body("rod", position_m=point(0, .05))
    c = model.add_body("piston", position_m=point(x, 0))
    j = model.revolute("spin", model.ground, a, origin_m=origin, axis=rot[:, 2])
    model.revolute("pin", a, b, origin_m=point(0, .05), axis=rot[:, 2])
    model.revolute("pin2", b, c, origin_m=point(x, 0), axis=rot[:, 2])
    model.prismatic("slide", model.ground, c, origin_m=point(x, 0), axis=rot[:, 0])
    s = KinematicsStudy(model).time(end_s=1., output_step_s=.05, max_step_s=.02)
    s.drive(j, rz=60)
    r = s.solve()
    reference = CASES[3].reference(r.time)
    for signal, expected in reference.items():
        values = getattr(r.body(c), signal)
        relative = values - origin if signal == "position" else values
        np.testing.assert_allclose(relative @ rot / scale, expected, atol=1.e-8, rtol=1.e-9)
