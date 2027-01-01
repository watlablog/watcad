"""Diagnostics use velocity-space rank (not the number of quaternion components)."""
from dataclasses import dataclass

import numpy as np

POS_TOL = 1.e-8  # m
ANGLE_TOL = 1.e-6  # rad


@dataclass(frozen=True)
class Diagnostic:
    status: str
    time: float
    message: str = ""
    targets: tuple[str, ...] = ()
    step_s: float = 0.
    iterations: int = 0
    rank: int = 0
    mechanism_rank: int = 0
    condition: float = 1.
    position_residual_m: float = 0.
    angle_residual_rad: float = 0.
    mechanism_dof: int = 0
    remaining_dof: int = 0
    warnings: tuple[str, ...] = ()
    history: tuple[float, ...] = ()

    @property
    def ready(self):
        return self.status == "Ready"


class MechanismError(ValueError):
    def __init__(self, diagnostics, history=()):
        self.diagnostics = diagnostics
        self.history = tuple(history)
        super().__init__(f"{diagnostics.status} at {diagnostics.time:g} s. {diagnostics.message}")


class Factor:
    """SVD of a dimensionless constraint matrix, with equilibrated rows."""
    def __init__(self, jacobian):
        norm = np.linalg.norm(jacobian, axis=1)
        # A row that vanishes at a singularity must remain small.
        self.weights = 1 / np.maximum(norm, 1.)
        self.u, self.s, self.vh = np.linalg.svd(
            self.weights[:, None] * jacobian, full_matrices=False)
        self.tol = max(jacobian.shape, default=1) * np.finfo(float).eps * 32
        if self.s.size:
            self.tol = max(self.tol, 1.e-10) * max(1., self.s[0])
        self.rank = int(np.sum(self.s > self.tol))
        self.condition = float(self.s[0] / self.s[self.rank-1]) if self.rank else 1.

    def solve(self, rhs):
        r = self.rank
        return self.vh[:r].T @ ((self.u[:, :r].T @ (self.weights * rhs)) / self.s[:r])

    def nullspace(self, matrix):
        if matrix.shape[0] >= matrix.shape[1]:
            return self.vh[self.rank:]
        # Only a wide matrix needs additional right singular vectors.
        return np.linalg.svd(self.weights[:, None] * matrix, full_matrices=True)[2][self.rank:]
