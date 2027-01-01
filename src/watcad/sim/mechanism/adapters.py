"""Solver boundary. Capability checks are mandatory before compilation."""
from dataclasses import dataclass
from typing import Protocol

from .cases import KinematicsStudy
from .diagnostics import Diagnostic
from .results import KinematicsResult


@dataclass(frozen=True)
class Capabilities:
    analysis: str
    joints: frozenset[str]
    couplings: frozenset[str]
    laws: frozenset[type]

    def require(self, case):
        if not isinstance(case, KinematicsStudy) or self.analysis != "kinematics":
            raise ValueError("This adapter requires a KinematicsStudy.")
        for j in case.model.joints.values():
            if j.kind not in self.joints:
                raise ValueError(f"Unsupported joint {j.name} ({j.kind}).")
        for c in case.model.couplings.values():
            if c.kind not in self.couplings:
                raise ValueError(f"Unsupported coupling {c.name} ({c.kind}).")
        for d in case.drives.values():
            if type(d.law) not in self.laws:
                raise ValueError(f"Unsupported motion law for {d.name}.")


class SolverAdapter(Protocol):
    """Backends must return the same SI histories and keep CAD data untouched."""
    capabilities: Capabilities
    version: str

    def diagnose(self, case: KinematicsStudy) -> Diagnostic: ...
    def solve(self, case: KinematicsStudy, *, cancelled=None, progress=None) -> KinematicsResult: ...
