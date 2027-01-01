"""Independent KIN solutions in m, rad and s.

The derivatives below are of closed-form trajectories, not differences of
sampled positions. There is no import of a modelling or solver module.
"""
from math import pi, sqrt, tau

import numpy as np


LINEAR = ("position", "velocity", "acceleration")
ANGULAR = ("angle", "angular_velocity", "angular_acceleration")


def _linear(p, v, a, suffix=""):
    return {key+suffix: array for key, array in zip(LINEAR, (p, v, a))}


def _angular(q, v, a):
    return {key: array[:, None] for key, array in zip(ANGULAR, (q, v, a))}


def _xy(z):
    return np.column_stack((z.real, z.imag, np.zeros(len(z))))


def _orbit(t, n):
    # Project onto two orthonormal directions in the rotation plane.
    speed = {2: 3*tau, 3: -2*tau, 13: -tau}[n]
    radius = .12 if n == 3 else .08
    center = (.01, .02, -.03) if n == 3 else (0., 0., 0.)
    travel = np.array([0., 0., .025 if n == 13 else 0.])
    basis = np.array([[1., 0., 0.], [0., .8, -.6] if n == 3 else [0., 1., 0.]])
    c, s = np.cos(speed*t), np.sin(speed*t)
    radial = radius * np.column_stack((c, s)) @ basis
    tangent = radius * speed * np.column_stack((-s, c)) @ basis
    motion = _linear(center + radial + t[:, None]*travel, tangent + travel, -speed**2 * radial)
    motion.update(_angular(speed*t, np.full_like(t, speed), np.zeros_like(t)))
    if n == 13:
        motion.update(_linear(.025*t[:, None], np.full((len(t), 1), .025), np.zeros((len(t), 1)), "2"))
    return motion


def _slider(t):
    r, length = .05, .2
    q = pi/2 + tau*t
    c, s = np.cos(q), np.sin(q)
    root = np.sqrt(length**2 - (r*s)**2)
    dx = -r*s - r**2*s*c/root
    ddx = -r*c - r**2*(c*c-s*s)/root - (r*r*s*c)**2/root**3
    return _linear(_xy(r*c + root), _xy(tau*dx), _xy(tau**2*ddx))


def _inverse_slider(t):
    # Differentiate the cosine rule. The solver must diagnose the dead point,
    # where the specified nonzero translation has no finite crank speed.
    if np.any(t >= 1.):
        raise ValueError("The inverse slider has no regular trajectory at or beyond 1 s.")
    r, length = .05, .2
    d = length**2 - r**2
    speed = length + r - sqrt(d)
    x = sqrt(d) + speed*t
    c = (x-d/x)/(2*r)
    dc = speed*(1+d/x**2)/(2*r)
    ddc = -speed**2*d/(r*x**3)
    s = np.sqrt(1-c*c)
    return _angular(np.arccos(c) - pi/2, -dc/s, -ddc/s - c*dc**2/s**3)


def _intersection(t, d, rod, arm, branch, suffix=""):
    """Four-bar coupler end C from signed intersection of two planar circles.

    B = crank pin, u = |D-B|², C = B + (D-B)(h ± i g). Signed height g
    fixes the assembly branch independently of any preceding solver state.
    """
    r, theta = .04, tau*t
    b = r * np.exp(1j*theta)
    u = d*d + r*r - 2*d*r*np.cos(theta)
    du = 2*d*r*tau*np.sin(theta)
    ddu = 2*d*r*tau**2*np.cos(theta)
    inv = 1/u
    dinv, ddinv = -du/u**2, 2*du**2/u**3 - ddu/u**2
    k = .5*(rod**2 - arm**2)
    h, dh, ddh = .5 + k*inv, k*dinv, k*ddinv
    g = branch * np.sqrt(rod**2*inv - h*h)
    dg = (.5*rod**2*dinv - h*dh)/g
    ddg = (.5*rod**2*ddinv - h*ddh - dh**2 - dg**2)/g
    f, df, ddf = h + 1j*g, dh + 1j*dg, ddh + 1j*ddg
    p = b + (d-b)*f
    v = 1j*tau*b*(1-f) + (d-b)*df
    a = -tau**2*b*(1-f) - 2j*tau*b*df + (d-b)*ddf
    return _linear(_xy(p), _xy(v), _xy(a), suffix)


def _cardan(t):
    # Orthogonality of the two cross pins yields tan(ψ) = tan(θ)/cos(β).
    # Compute the bounded phase difference first, so even sparse samples retain
    # the complete turn count. Never unwrap using the numerical solution.
    c = sqrt(3)/2
    theta = tau*t
    x, y = np.cos(theta), np.sin(theta)
    psi = theta + np.arctan2((1-c)*x*y, c*x*x + y*y)
    d = (c*x)**2 + y*y
    return _angular(psi, tau*c/d, -2*tau**2*c*(1-c*c)*x*y/d**2)


def _arm(t):
    # Expand the serial arm endpoint as independent harmonics. Multiplication
    # by (iω)^k differentiates each term, with no frame/Jacobian recursion.
    yaw, pitch, roll = .7*tau, -.5*tau, .3*tau

    def derivative(k):
        def wave(w):
            return (1j*w)**k * np.exp(1j*w*t)

        def shifted_cos(w):
            return .5 * (wave(yaw+w) + wave(yaw-w))

        # X+iY = exp(i yaw t) [0.2 + .13 cos p + .08 sin p sin r + .08 i cos r]
        xy = (.2*wave(yaw) + .13*shifted_cos(pitch) + .08j*shifted_cos(roll)
              + .04*(shifted_cos(pitch-roll) - shifted_cos(pitch+roll)))
        z = -.13*wave(pitch).imag + .04*(wave(roll+pitch).imag + wave(roll-pitch).imag)
        return np.column_stack((xy.real, xy.imag, z))

    return _linear(*(derivative(k) for k in range(3)))


def _spatial(t, free):
    n = np.array([1., 2., 2.])/3
    travel = np.array([.1, -.04, .03]) if free else np.zeros(3)
    x = t[:, None]
    c, s = np.cos(tau*x), np.sin(tau*x)
    fields = {}
    # Local +X is initially world -Z, and +Y remains world +Y.
    for p, suffix in [([0., 0., -.09], ""), ([0., .06, 0.], "2")]:
        axial = n*(n@p)
        u, v = p-axial, np.cross(n, p)
        radial = c*u + s*v
        fields.update(_linear(x*travel + axial + radial, travel + tau*(c*v - s*u),
                              -tau**2*radial, suffix))
    if free:
        fields.update(_linear(x*travel, np.broadcast_to(travel, (len(t), 3)), np.zeros((len(t), 3)), "3"))
    return fields


def _observer(t):
    # Complex planar coordinates in the rotating basis. Differentiate the
    # relative position for series 1, transform absolute vectors for series 2.
    p = .12 + 1j*(.02 + .06*t)
    dp = .06j
    u = np.exp(-1j*tau*t)
    r = p*u - .03
    v = u*(dp - 1j*tau*p)
    a = u*(-2j*tau*dp - tau**2*p)
    return {**_linear(_xy(r), _xy(v), _xy(a)),
            **_linear(_xy(u*p), _xy(u*dp), np.zeros((len(t), 3)), "2")}


def reference(number, times):
    """Sample the prescribed geometry at arbitrary times in the regular domain."""
    t = np.asarray(times, dtype=float)
    if t.ndim != 1 or not np.isfinite(t).all():
        raise ValueError("Use a one-dimensional array of finite times.")
    if number in (1, 7, 8):
        speed = np.array({1: [.125, 0., 0.], 7: [-.025*tau, 0., 0.], 8: [0., 0., .024]}[number])
        start = (.02, 0., 0.) if number == 1 else (0., 0., 0.)
        p = start + t[:, None]*speed
        return _linear(p, np.broadcast_to(speed, p.shape), np.zeros_like(p))
    if number in (2, 3, 13):
        return _orbit(t, number)
    if number == 4:
        return _slider(t)
    if number in (5, 15):
        data = _intersection(t, .18, .16, .12, 1)
        if number == 15:
            data.update(_intersection(t, -.15, .14, .10, -1, "2"))
        return data
    if number == 6:
        return _angular(-tau*t, np.full_like(t, -tau), np.zeros_like(t))
    if number == 9:
        return _cardan(t)
    if number == 10:
        return _arm(t)
    if number in (11, 12):
        return _spatial(t, number == 12)
    if number == 14:
        return _observer(t)
    if number == 16:
        return _inverse_slider(t)
    raise ValueError("Unknown KIN solution.")
