"""Independent reference solutions. Inputs in mm, N, MPa. No mesh dependency."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Cantilever:
    length: float = 200.
    width: float = 20.
    height: float = 10.
    modulus: float = 205000.
    force: float = 100.  # magnitude, towards -Z

    @property
    def inertia(self):
        return self.width * self.height**3 / 12

    def displacement(self, x):
        x = np.asarray(x)
        return -self.force * x**2 * (3*self.length-x) / (6*self.modulus*self.inertia)

    def stress(self, x, z):
        return self.force * (self.length-np.asarray(x)) * (np.asarray(z)-self.height/2) / self.inertia

    @property
    def energy(self):
        return self.force**2 * self.length**3 / (6*self.modulus*self.inertia)


@dataclass(frozen=True)
class Kirsch:
    length: float = 200.
    width: float = 100.
    thickness: float = 1.
    radius: float = 5.
    modulus: float = 210000.
    nominal: float = 10.

    def polar(self, radius, angle):
        """Plane stress. Angle in radians, counterclockwise from the tensile axis."""
        r, t = np.broadcast_arrays(radius, angle)
        if not np.all(np.isfinite(r) & np.isfinite(t) & (r >= self.radius)):
            raise ValueError("Kirsch solution is defined outside the open hole only.")
        q = (self.radius/r)**2
        a, b = np.cos(2*t), np.sin(2*t)
        s = self.nominal / 2
        rr = s * (1-q + (1-4*q+3*q*q)*a)
        tt = s * (1+q - (1+3*q*q)*a)
        rt = -s * (1+2*q-3*q*q)*b
        return rr, tt, rt

    def stress(self, x, y):
        x, y = np.broadcast_arrays(x, y)
        theta = np.arctan2(y, x)
        rr, tt, rt = self.polar(np.hypot(x, y), theta)
        c, s = np.cos(theta), np.sin(theta)
        tensor = np.zeros(x.shape + (3, 3))
        tensor[..., 0, 0] = rr*c*c + tt*s*s - 2*rt*c*s
        tensor[..., 1, 1] = rr*s*s + tt*c*c + 2*rt*c*s
        tensor[..., 0, 1] = tensor[..., 1, 0] = (rr-tt)*c*s + rt*(c*c-s*s)
        return tensor

    def traction(self):
        """Exterior loads only. Cartesian Kirsch solution dotted with outward normal."""
        # cos(2θ), sin(2θ), cos(4θ), sin(4θ) in rational form, for the
        # general expression evaluator. No sample-specific solver callback.
        r2 = "(x*x+y*y)"
        q = f"({self.radius**2}/{r2})"
        c = f"((x*x-y*y)/{r2})"
        s = f"(2*x*y/{r2})"
        c4, s4 = f"(2*{c}**2-1)", f"(2*{s}*{c})"
        k = f"({q}*(1.5*{q}-1))"
        xx = f"(1-1.5*{q}*{c}+{k}*{c4})"
        yy = f"(-0.5*{q}*{c}-{k}*{c4})"
        xy = f"(-0.5*{q}*{s}+{k}*{s4})"
        return [f"{self.nominal}*({xx}*nx+{xy}*ny)", f"{self.nominal}*({xy}*nx+{yy}*ny)", 0.]


def von_mises(tensor):
    dev = tensor - np.eye(3)*np.trace(tensor, axis1=-2, axis2=-1)[..., None, None]/3
    return np.sqrt(1.5*np.sum(dev**2, axis=(-2, -1)))
