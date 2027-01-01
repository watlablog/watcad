"""Check the documented GUI experiments against the shipped geometry and SI histories."""
from math import tau

import numpy as np
import pytest

from watcad.assembly import solve_product
from watcad.measurecache import MeasureCache
from watcad.productlinks import Catalog, ReadComponents
from watcad.samples import INCLINED_FAN, MECHANISMS
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.pair import open_sim
from watcad.verification.mechanism import analytical
from watcad.verification.mechanism.checks import compare, convergence


def verify(result, fan, rate):
    end = 1. if fan else 1. / rate
    t = result.time
    np.testing.assert_allclose(t, np.linspace(0., end, round(end * 100) + 1), atol=1e-12, rtol=0.)
    assert convergence(result.diagnostics, end, .005)["converged"]
    spin = result.joint("Spin")
    speed = (-2 if fan else 1) * tau * rate
    np.testing.assert_allclose(spin.angle, speed*t, atol=1e-8, rtol=0.)
    np.testing.assert_allclose(spin.angular_velocity, speed, atol=1e-8, rtol=0.)
    np.testing.assert_allclose(spin.angular_acceleration, 0., atol=1e-7, rtol=0.)
    if fan:
        # The real impeller has a 30 mm evaluation radius, not KIN-003's 120 mm.
        frame = result.marker("Tip")
        radial = .030 * np.column_stack((np.cos(speed*t), .8*np.sin(speed*t), -.6*np.sin(speed*t)))
        axis = np.array([0., .6, .8])
        expected = dict(position=radial + [.01, .02, -.03],
                        velocity=np.cross(speed*axis, radial), acceleration=-speed**2*radial)
    else:
        frame = result.body("Piston.1")
        expected = analytical.reference(4, rate*t)
        expected["velocity"] *= rate
        expected["acceleration"] *= rate**2
        x = frame.position[:, 0]
        np.testing.assert_allclose([x.min(), x.max()], [.15, .25], atol=1e-8, rtol=0.)
        np.testing.assert_allclose(result.joint("Slide").displacement, x-x[0], atol=1e-8, rtol=0.)
    actual = {field: getattr(frame, field) for field in analytical.LINEAR}
    metrics = compare(expected, actual, t)
    assert all(m["passed"] for m in metrics.values()), metrics


@pytest.mark.parametrize("sample", MECHANISMS, ids=lambda s: s.title)
def test_shipped_assembly_and_half_speed_lesson(sample):
    fan = sample == INCLINED_FAN
    doc, product = open_sim(sample.path)
    assert product == sample.path.with_suffix(".watProduct")
    loaded, failed = ReadComponents([product]).run(MeasureCache())
    assert not failed
    history = loaded.pop(str(product)).history
    assert len(loaded) == 4
    for part in loaded.values():
        metrics = part.history.snapshot["metrics"]
        assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
        assert part.history.document.sketches
        assert all(f["kind"] != "Result" for f in part.history.document.features)
    catalog = Catalog()
    catalog.accept(loaded, failed)
    h = history.session
    resolved = catalog.resolve(history.document, h.document_id)
    solved, warnings, dof = solve_product(history.document, resolved.parts)
    assert not warnings and not solved.pending
    movable = {"Impeller.1"} if fan else {"Crank.1", "Rod.1", "Piston.1"}
    assert {n["name"] for n in solved.nodes if dof[n["id"]]} == movable
    assert all(d in (0, 1) for d in dof.values())
    doc.bind(ProductSource(history.document, resolved, h.document_id))
    session = doc.session
    a, = session.studies.values()
    assert a.name == "Kinematics.1" and session.status(a) == "Up to date"
    assert len(session.bindings(a.model)) == (1 if fan else 3)
    assert {b.name for b in a.model.bodies.values()} == movable | {"Ground"}
    drive, = a.drives.values()
    assert drive.name == "Drive.1" and a.model.joints[drive.joint_id].name == "Spin"
    check = session.diagnose(a)
    assert check.status == "Ready" and check.mechanism_dof == 1 and check.remaining_dof == 0
    original = a.last_result
    verify(original, fan, 1.)
    b = session.duplicate_study(a)
    assert b.name == "Kinematics.2" and b.mechanism_id == a.mechanism_id
    with session.edit_study(b) as draft:
        draft.set_drive("Spin", rz=-60 if fan else 30)
        draft.time(end_s=1. if fan else 2., output_step_s=.01, max_step_s=.005)
    verify(session.solve(b), fan, .5)
    assert session.status(a) == "Up to date" and session.studies[a.id].last_result is original
    assert not history.dirty
