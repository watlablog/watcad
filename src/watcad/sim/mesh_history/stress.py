"""Stress provenance at one physical point. No point search or FEM evaluation."""
from dataclasses import dataclass
from math import isfinite


def _check_vector(values, length):
    if not isinstance(values, tuple) or len(values) != length or not all(map(isfinite, values)):
        raise ValueError(f"Expected {length} finite components.")


@dataclass(frozen=True)
class StressSample:
    """One contribution in global axes, ordered xx, yy, zz, xy, yz, zx."""

    element: str
    reference: tuple[float, float, float]
    tensor_mpa: tuple[float, float, float, float, float, float]
    material: str
    side: str  # Local continuity group at this point, not a global component ID.

    def __post_init__(self):
        if not self.element or not self.material or not self.side:
            raise ValueError("A stress sample needs an element, material and side.")
        _check_vector(self.reference, 3)
        _check_vector(self.tensor_mpa, 6)


@dataclass(frozen=True)
class StressEvaluation:
    """Keep expected incidence separate from successful samples.

    incident_tensor_mean records equal weights on all direct element tensors.
    Use a separate record for each material and continuous side of the point.
    """

    position_mm: tuple[float, float, float]
    method: str
    samples: tuple[StressSample, ...]
    expected_elements: tuple[str, ...]
    derived_after_mean: tuple[str, ...] = ()
    rule_version: int = 1

    def __post_init__(self):
        _check_vector(self.position_mm, 3)
        if self.rule_version != 1 or self.method not in (
            "one_sided", "incident_tensor_mean", "integration_point",
            "element_center", "extrapolated", "display_nodal_mean",
        ):
            raise ValueError("Unsupported stress evaluation rule.")
        if not all(isinstance(v, tuple) for v in (self.samples, self.expected_elements, self.derived_after_mean)):
            raise ValueError("Stress records require immutable sequences.")
        expected = set(self.expected_elements)
        if not expected or not all(expected) or len(expected) != len(self.expected_elements):
            raise ValueError("Specify each expected element exactly once.")
        if len(expected) > 1 and self.method not in ("incident_tensor_mean", "display_nodal_mean"):
            raise ValueError("This stress rule records one element at a time.")
        received = {s.element for s in self.samples}
        if not received <= expected or len(received) != len(self.samples):
            raise ValueError("Unexpected or duplicate stress contribution.")
        if len({(s.material, s.side) for s in self.samples}) > 1:
            raise ValueError("Record each material and continuous side separately.")
        if self.derived_after_mean and (
            self.method != "incident_tensor_mean" or self.missing_elements
            or not set(self.derived_after_mean) <= {"principal", "von_mises"}
        ):
            raise ValueError("Derived stresses require a complete incident tensor mean.")

    @property
    def missing_elements(self) -> tuple[str, ...]:
        received = {s.element for s in self.samples}
        return tuple(e for e in self.expected_elements if e not in received)

    @property
    def sigma_xx_range_mpa(self) -> tuple[float, float, float] | None:
        """Minimum, maximum and spread of contributions, if all are available."""
        if self.missing_elements:
            return None
        values = [s.tensor_mpa[0] for s in self.samples]
        low, high = min(values), max(values)
        return low, high, high - low
