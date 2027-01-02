"""Diagnostics and deterministic identities for immutable simulation inputs."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from sys import float_info


def digest(value):
    """Keep the exact JSON encoding used by existing .watSim cache keys."""
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def finite_number(value) -> bool:
    """Numbers accepted by the snapshot reader, excluding bool and unbounded integers."""
    return type(value) in (float, int) and -float_info.max <= value <= float_info.max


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
        # A malformed worker ID must not make the failure report unreadable.
        # Use a label only for reporting, never coerce an ID for lookup.
        if any(type(target) is not str for target in self.targets):
            labels = tuple(target if type(target) is str else f"<invalid {type(target).__name__}>"
                           for target in self.targets)
            object.__setattr__(self, "targets", labels)
        if self.count is not None and (type(self.count) is not int or self.count < 0):
            raise ValueError("A measured count must be a nonnegative integer.")
        if self.distance_mm is not None and not (finite_number(self.distance_mm) and self.distance_mm >= 0):
            raise ValueError("Invalid measured distance.")


def fingerprint(record):
    return digest(asdict(record))


def require_tuples(*sequences):
    if not all(isinstance(s, tuple) for s in sequences):
        raise ValueError("Mesh records require immutable sequences.")
