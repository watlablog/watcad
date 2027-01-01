"""Right-handed SI transforms. T_AB maps coordinates in frame B into A."""
import numpy as np
from scipy.spatial.transform import Rotation


def vector(value, size=3):
    a = np.asarray(value, dtype=float)
    if a.shape != (size,) or not np.all(np.isfinite(a)):
        raise ValueError(f"Expected a finite vector of length {size}.")
    return a


def _unit(value):
    a = vector(value)
    norm = np.linalg.norm(a)
    if not np.isfinite(norm) or norm < 1e-12:
        raise ValueError("Choose a nonzero direction independent of the joint axis.")
    return a / norm


def pose(position_m=(0, 0, 0), quaternion=(0, 0, 0, 1)):
    t = np.eye(4)
    t[:3, 3] = vector(position_m)
    q = vector(quaternion, 4)
    norm = np.linalg.norm(q)
    if not np.isfinite(norm) or norm < 1e-12:
        raise ValueError("A nonzero finite orientation is required.")
    t[:3, :3] = Rotation.from_quat(q / norm).as_matrix()
    return t


def joint_frame(origin_m, axis, x_axis=None):
    """Z is positive travel. Use the least aligned cardinal direction for default X."""
    z = _unit(axis)
    x = np.eye(3)[np.argmin(abs(z))] if x_axis is None else _unit(x_axis)
    y = _unit(np.cross(z, x))
    t = pose(origin_m)
    t[:3, :3] = np.column_stack((np.cross(y, z), y, z))
    return t


def inverse(t):
    result = np.eye(4)
    result[:3, :3] = t[:3, :3].T
    result[:3, 3] = -result[:3, :3] @ t[:3, 3]
    return result


def skew(x):
    a, b, c = x
    return np.array([[0., -c, b], [c, 0., -a], [-b, a, 0.]])


def rotate(q, delta):
    """Left update by a rotation vector in the parent joint frame."""
    updated = (Rotation.from_rotvec(delta) * Rotation.from_quat(q)).as_quat()
    return updated if updated @ q >= 0 else -updated


def difference(q, reference):
    return (Rotation.from_quat(q) * Rotation.from_quat(reference).inv()).as_rotvec()


def log_jacobian(error):
    """Inverse SO(3) left Jacobian, stable near identity and for angles near pi."""
    t = np.linalg.norm(error)
    c = 1 / 12 if t < 1.e-5 else (1 - 0.5 * t / np.tan(t / 2)) / (t * t)
    k = skew(error)
    return np.eye(3) - 0.5 * k + c * k @ k


class FrameMotion:
    """Transform with position/angular Jacobians and convective accelerations.

    All vectors expressed in the parent frame. For generalized velocity v the
    acceleration is J @ v_dot + bias. No time samples enter these derivatives.
    """
    __slots__ = ("r", "p", "linear", "angular", "bias", "spin")

    def __init__(self, r, p, linear, angular, bias, spin):
        self.r, self.p = r, p
        self.linear, self.angular = linear, angular
        self.bias, self.spin = bias, spin

    @classmethod
    def fixed(cls, t, n):
        zeros = np.zeros((3, n))
        return cls(t[:3, :3], t[:3, 3], zeros, zeros, np.zeros(3), np.zeros(3))

    def offset(self, t, v):
        """Body-fixed marker. Also used to move from a joint to its body origin."""
        d = self.r @ t[:3, 3]
        cross = skew(d)
        bias = self.bias - cross @ self.spin
        if v is not None:
            w = skew(self.angular @ v)
            bias = bias + w @ (w @ d)
        return FrameMotion(self.r @ t[:3, :3], self.p + d,
                           self.linear - cross @ self.angular, self.angular, bias, self.spin)

    def compose(self, other, v):
        d = self.r @ other.p
        linear = self.r @ other.linear
        angular = self.r @ other.angular
        cross = skew(d)
        bias = self.bias - cross @ self.spin + self.r @ other.bias
        spin = self.spin + self.r @ other.spin
        if v is not None:
            w = skew(self.angular @ v)
            bias += w @ (w @ d + 2 * (linear @ v))
            spin += w @ (angular @ v)
        return FrameMotion(self.r @ other.r, self.p + d,
                           self.linear - cross @ self.angular + linear,
                           self.angular + angular, bias, spin)

    def reversed(self, v):
        """Reverse traversal without changing the user's joint coordinates."""
        r = self.r.T
        local = skew(self.p) @ self.angular + self.linear
        bias = -self.bias - skew(self.p) @ self.spin
        if v is not None:
            w = skew(self.angular @ v)
            bias += w @ (2 * (self.linear @ v) - w @ self.p)
        return FrameMotion(r, -r @ self.p, -r @ local, -r @ self.angular, r @ bias, -r @ self.spin)
