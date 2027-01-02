"""Diagnostics and deterministic identities for immutable simulation inputs."""
from dataclasses import asdict, dataclass
from math import isfinite

from ..document import _digest


@dataclass(frozen=True)
class Diagnostic:
    code: str
    stage: str
    targets: tuple[str, ...]
    count: int | None = None
    distance_mm: float | None = None
    suggestion: str = ""

    def __post_init__(self):
        if not self.code or not self.stage or not isinstance(self.targets, tuple) or not self.targets:
            raise ValueError("A diagnostic needs a cause, stage and target.")
        if self.count is not None and self.count < 0:
            raise ValueError("A measured count cannot be negative.")
        if self.distance_mm is not None and not (isfinite(self.distance_mm) and self.distance_mm >= 0):
            raise ValueError("Invalid measured distance.")


def fingerprint(record):
    return _digest(asdict(record))


def require_tuples(*sequences):
    if not all(isinstance(s, tuple) for s in sequences):
        raise ValueError("Mesh records require immutable sequences.")
