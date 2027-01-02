"""Validate supplied inspection records, without performing a geometric proof."""
from dataclasses import dataclass

from .definition import MeshDefinition
from .diagnostics import Diagnostic, finite_number, fingerprint, require_tuples
from .topology import MeshTopology


_CRITERIA_VERSION = 2  # Complete face inventories and local sharing evidence.


@dataclass(frozen=True)
class Run:
    id: str
    input_key: str
    action: str
    cache_key: str | None = None


@dataclass(frozen=True)
class InterfaceMeasurement:
    """Extrema from the two original grids, prior to choosing representatives."""
    interface: str
    max_distance_mm: float
    max_distance_over_local_edge: float


@dataclass(frozen=True)
class ElementCheck:
    element: str
    method: str
    status: str
    affine_confirmed: bool = False
    lower_bound: float | None = None
    reason: str = ""

    def issue(self, element_type: str) -> Diagnostic | None:
        if type(self.affine_confirmed) is not bool:
            return Diagnostic("invalid_affine_flag", "jacobian", (self.element,))
        # A sampled or legacy minimum is never a certificate on the closed domain.
        expected = {
            "TET4": "constant",
            "TET10": "constant" if self.affine_confirmed is True else "simplex_bernstein",
            "HEX8": "tensor_bernstein",
            "HEX20": "tensor_bernstein",
        }.get(element_type)
        if self.status == "invalid" or (self.lower_bound is not None and not finite_number(self.lower_bound)):
            code = "invalid_element"
        elif self.status == "unchecked":
            code = "quality_unchecked"
        elif (self.status != "proven" or not expected or self.method != expected or type(self.reason) is not str
              or self.lower_bound is None or self.lower_bound <= 0):
            code = "quality_unverified"
        else:
            return None
        return Diagnostic(code, "jacobian", (self.element,))


@dataclass(frozen=True)
class Quality:
    """One inspection batch, tied to an input revision, job and final coordinates.

    Ratios and distances are maxima over the inspected entities.
    Missing measurements have no numeric default.
    """
    run: Run
    topology_key: str
    elements: tuple[ElementCheck, ...]
    coverage_complete: bool | None
    volume_error: float | None
    max_face_error: float | None
    original_grid_key: str | None = None
    source_digest: str | None = None
    measurements: tuple[InterfaceMeasurement, ...] = ()
    criteria_version: int = _CRITERIA_VERSION

    def __post_init__(self):
        require_tuples(self.elements, self.measurements)

    def issues(self, definition: MeshDefinition, topology: MeshTopology) -> tuple[Diagnostic, ...]:
        errors = []

        def reject(code, stage="quality"):
            errors.append(Diagnostic(code, stage, (definition.id,)))

        issues = topology.issues(definition.interfaces)
        if issues:
            return issues
        if (not self.run.id or self.run.input_key != definition.key
                or self.run.action not in ("regenerate", "recheck")
                or type(self.criteria_version) is not int or self.criteria_version != _CRITERIA_VERSION
                or self.topology_key != fingerprint(topology)):
            reject("stale_inspection")
        if any(type(key) is not str for key in (self.original_grid_key, self.source_digest) if key is not None):
            reject("invalid_grid_evidence", "interface")
        if definition.required_interfaces and (
            self.original_grid_key != definition.grid_key or not self.source_digest
            or (self.run.action == "recheck" and self.run.cache_key != self.source_digest)
        ):
            reject("missing_original_grid_evidence", "interface")
        measured = {item.interface: item for item in self.measurements if type(item.interface) is str}
        if len(measured) != len(self.measurements) or set(measured) != set(definition.required_interfaces):
            reject("incomplete_measurements", "interface")
        for face in definition.interfaces:
            item = measured.get(face.id)
            if item is not None and not (
                finite_number(item.max_distance_mm) and 0 <= item.max_distance_mm <= face.absolute_mm
                and finite_number(item.max_distance_over_local_edge)
                and 0 <= item.max_distance_over_local_edge <= face.relative_limit
            ):
                errors.append(Diagnostic("interface_tolerance", "interface", (face.id,)))
        if self.coverage_complete is not True:
            reject("coverage_unverified" if self.coverage_complete is None else "incomplete_coverage")
        for value, limit in ((self.volume_error, .01), (self.max_face_error, .02)):
            if value is None:
                reject("cad_unchecked", "cad")
            elif not finite_number(value) or not 0 <= value <= limit:
                reject("cad_mismatch", "cad")

        remaining = {e.id: g.element_type for g in topology.groups for e in g.elements}
        for check in self.elements:
            kind = remaining.pop(check.element, None) if type(check.element) is str else None
            if kind is None:
                errors.append(Diagnostic("unexpected_check", "jacobian", (check.element,)))
            elif issue := check.issue(kind):
                errors.append(issue)
        if remaining:
            errors.append(Diagnostic("quality_unchecked", "jacobian", tuple(remaining), len(remaining)))
        return tuple(errors)


@dataclass(frozen=True)
class GeneratedMesh:
    definition: MeshDefinition
    topology: MeshTopology
    quality: Quality

    def issues(self) -> tuple[Diagnostic, ...]:
        errors = list(self.definition.issues())
        if not self.topology.groups or any(
            g.element_type != self.definition.element_type for g in self.topology.groups
        ):
            errors.append(Diagnostic("incompatible_element_groups", "topology", (self.definition.id,)))
        errors.extend(self.quality.issues(self.definition, self.topology))
        return tuple(errors)
