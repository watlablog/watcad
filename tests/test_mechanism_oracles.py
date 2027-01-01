"""Check closed forms independently of mechanism construction or solution."""
from math import sqrt, tau
from xml.etree import ElementTree

import numpy as np
import pytest

from watcad.verification.mechanism.models import CASES


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_analytical_derivatives_and_schematics(case):
    # A difference check on the theory only. Production verification uses
    # analytic derivatives, including on a nonuniform output time grid.
    t = np.array([.057, .19, .316, .52, .729])
    h = 2e-6
    exact = case.reference(t)
    left, right = case.reference(t-h), case.reference(t+h)
    for field in exact:
        if field.startswith("position"):
            first = field.replace("position", "velocity")
        elif field == "angle":
            first = "angular_velocity"
        else:
            continue
        second = first.replace("velocity", "acceleration")
        for source, target in ((field, first), (first, second)):
            derivative = (right[source] - left[source]) / (2*h)
            if case.number == 14 and field == "position2":
                # Absolute derivative expressed in a rotating basis.
                derivative += np.cross((0., 0., tau), exact[source])
            np.testing.assert_allclose(derivative, exact[target], rtol=2e-8, atol=2e-9)
    svg = ElementTree.fromstring(case.diagram)
    assert svg.tag.endswith("}svg") and svg.attrib["aria-label"] == case.name


def test_coupler_length_closure_and_assembly_branches():
    t = np.linspace(0., 1., 129)
    x, y = .04*np.cos(tau*t), .04*np.sin(tau*t)
    series = CASES[14].reference(t)
    for field, d, length, arm, sign in (
            ("position", .18, .16, .12, 1), ("position2", -.15, .14, .10, -1)):
        cx, cy, _ = series[field].T
        np.testing.assert_allclose(np.hypot(cx-x, cy-y), length, atol=1e-14, rtol=0.)
        np.testing.assert_allclose(np.hypot(cx-d, cy), arm, atol=1e-14, rtol=0.)
        assert (sign * ((d-x)*(cy-y) + y*(cx-x)) > 0).all()


def test_slider_and_inverse_domain():
    crank = CASES[3].reference([.25, .75])
    np.testing.assert_allclose(crank["position"][:, 0], [.15, .25])
    np.testing.assert_allclose(crank["velocity"], 0., atol=1e-15)
    t = np.array([0., .5, .75])
    angle = CASES[15].reference(t)["angle"][:, 0]
    x0 = sqrt(.2**2 - .05**2)
    np.testing.assert_allclose(CASES[3].reference(angle/tau)["position"][:, 0],
                               x0 + (.25-x0)*t, rtol=1e-13)
    with pytest.raises(ValueError, match="no regular trajectory"):
        CASES[15].reference([1.])


def test_cardan_speed_extrema_and_accumulated_turns():
    # Independent of sample spacing, including intervals larger than one turn.
    cardan = CASES[8].reference([0., .25, 3.])
    np.testing.assert_allclose(cardan["angle"][:, 0], [0., tau/4, 3*tau], atol=1e-15)
    np.testing.assert_allclose(cardan["angular_velocity"][:, 0],
                               [tau*2/sqrt(3), tau*sqrt(3)/2, tau*2/sqrt(3)])


def test_frame_components_are_not_relative_derivatives():
    marker = CASES[13].reference([0.])
    np.testing.assert_allclose(marker["velocity"], [[.02*tau, .06-.12*tau, 0.]])
    np.testing.assert_allclose(marker["velocity2"], [[0., .06, 0.]])
    np.testing.assert_allclose(marker["acceleration2"], 0.)


def test_tilted_axis_and_finite_rotations():
    # A quarter turn backwards from +X, in a plane tilted by atan(3/4).
    fan = CASES[2].reference([.125, 1.])
    np.testing.assert_allclose(fan["position"][0], [.01, -.076, .042], atol=1e-14)
    assert fan["angle"][-1, 0] == pytest.approx(-2*tau)
    # At a half turn Rot(n,π) = 2nnᵀ−I. Start with Ry(90°).
    n = np.array([1., 2., 2.])/3
    half = 2*np.outer(n, n) - np.eye(3)
    ball = CASES[10].reference([.5])
    free = CASES[11].reference([.5])
    travel = np.array([.05, -.02, .015])
    for field, initial in [("position", [0., 0., -.09]), ("position2", [0., .06, 0.])]:
        np.testing.assert_allclose(ball[field][0], half @ initial, atol=1e-14)
        np.testing.assert_allclose(free[field][0], half @ initial + travel, atol=1e-14)
    np.testing.assert_allclose(free["position3"][0], travel)


def test_arm_initial_pose_and_velocity():
    tip = CASES[9].reference([0.])
    np.testing.assert_allclose(tip["position"][0], [.33, .08, 0.], atol=1e-14)
    # Three tangential contributions at the initial aligned posture.
    expected = tau * np.array([-.7*.08, .7*.33, .5*.13 + .3*.08])
    np.testing.assert_allclose(tip["velocity"][0], expected, atol=1e-14)
