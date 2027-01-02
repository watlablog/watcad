"""Case-specific eligibility and immutable inputs, independent of mesh creation."""
from dataclasses import dataclass
from math import isfinite

import numpy as np

from ...materials import Material
from ..solver import MAX_DOFS, _check_restraints
from .diagnostics import Diagnostic, require_tuples
from .quality import GeneratedMesh
from .stress import StressEvaluation
from .topology import MeshTopology


# Distinguish the integration order of the tetrahedral rule from the actual
# number of Gauss points on each reference axis of a hexahedron.
_RULES = {
    "TET4": {"tetra order 2"},
    "TET10": {"tetra order 2", "tetra order 5"},
    "HEX8": {"Gauss 2x2x2"},
    "HEX20": {"Gauss 3x3x3"},
}
_WIDTH = {"clamp": 0, "displacement": 3, "pressure": 1, "force": 3, "gravity": 3}


@dataclass(frozen=True)
class Condition:
    """Resolved exterior CAD targets. Each ID includes all its exterior children."""
    id: str
    kind: str
    faces: tuple[str, ...]
    values: tuple[float | None, ...] = ()  # XYZ in mm, N, m/s² or one pressure in MPa

    def __post_init__(self):
        require_tuples(self.faces, self.values)


@dataclass(frozen=True)
class Case:
    id: str
    materials: tuple[tuple[str, Material], ...]
    conditions: tuple[Condition, ...]
    formulation: str
    integration: str

    def __post_init__(self):
        require_tuples(self.conditions, self.materials, *self.materials)
        if not self.id:
            raise ValueError("Specify a case ID.")

    def issues(self, mesh: MeshTopology) -> tuple[Diagnostic, ...]:
        errors = []

        def reject(code, *targets):
            errors.append(Diagnostic(code, "case", (self.id, *targets)))

        regions = {e.region for group in mesh.groups for e in group.elements}
        assigned = dict(self.materials)
        if len(assigned) != len(self.materials) or assigned.keys() - regions:
            reject("ambiguous_material")
        for region in sorted(regions):
            if not isinstance(assigned.get(region), Material):
                reject("missing_material", region)
        if not self.formulation or not self.integration:
            reject("missing_formulation_or_rule")
        elif self.formulation != "displacement":
            reject("unsupported_formulation")
        elif any(self.integration not in _RULES.get(g.element_type, ()) for g in mesh.groups):
            reject("unsupported_integration")

        exterior = {}
        for face in mesh.faces:
            if face.cad:
                exterior.setdefault(face.cad, set()).update(face.nodes)
        prescribed = {}
        seen = set()
        for item in self.conditions:
            if not item.id or item.id in seen:
                reject("ambiguous_condition", item.id)
            seen.add(item.id)
            needs_faces = item.kind != "gravity"
            if (bool(item.faces) != needs_faces
                    or len(set(item.faces)) != len(item.faces) or set(item.faces) - exterior.keys()):
                reject("unresolved_boundary", item.id)
                continue
            supplied = [v for v in item.values if v is not None]
            required = 1 if item.kind == "displacement" else len(item.values)
            if (len(item.values) != _WIDTH.get(item.kind) or len(supplied) < required
                    or not all(map(isfinite, supplied))):
                reject("invalid_condition", item.id)
                continue
            if item.kind in ("clamp", "displacement"):
                values = (0., 0., 0.) if item.kind == "clamp" else item.values
                for face in item.faces:
                    for node in exterior[face]:
                        for axis, value in enumerate(values):
                            if value is not None and prescribed.setdefault((node, axis), value) != value:
                                reject("conflicting_restraint", item.id, face)
                                break

        # Use the existing six-mode restraint check on each *connected* set,
        # never on material regions or individual partition blocks.
        points = np.asarray(mesh.points)
        fixed = np.zeros(points.shape, dtype=bool)
        for index in prescribed:
            fixed[index] = True
        by_id = {cell.id: cell.nodes for group in mesh.groups for cell in group.elements}
        for component in mesh.components():
            nodes = np.unique([n for eid in component for n in by_id[eid]])
            if not np.ptp(points[nodes], axis=0).max():
                reject("degenerate_component", *component)
                continue
            try:
                _check_restraints(points, nodes[None, :], np.array([0]), fixed)
            except (ValueError, np.linalg.LinAlgError):
                reject("insufficient_restraints", *component)
        return tuple(errors)


@dataclass(frozen=True)
class SolverSupport:
    """Capabilities supplied by the caller. No HEX solver is registered here."""
    element_types: tuple[str, ...] = ("TET4", "TET10")
    multi_block: bool = False
    max_dofs: int = MAX_DOFS
    multi_material: bool = False


@dataclass(frozen=True)
class Decision:
    mesh: tuple[Diagnostic, ...]
    resources: tuple[Diagnostic, ...]
    case: tuple[Diagnostic, ...]
    support: tuple[Diagnostic, ...]

    @property
    def eligible(self) -> bool:
        return not (self.mesh or self.resources or self.case or self.support)


def assess(mesh: GeneratedMesh, case: Case, support: SolverSupport = SolverSupport()) -> Decision:
    """Assess a candidate in isolation. Only the state owner knows if it is current."""
    topology = mesh.topology
    quality = mesh.issues()
    resources = ()
    if topology.dof_count > min(MAX_DOFS, support.max_dofs):
        resources = (Diagnostic("dof_limit", "resource", (case.id,), count=topology.dof_count),)
    missing = []
    for group in topology.groups:
        if group.element_type not in support.element_types:
            missing.append(Diagnostic("unsupported_element", "solver", (group.element_type,)))
    if not support.multi_block and len({e.block for g in topology.groups for e in g.elements}) > 1:
        missing.append(Diagnostic("multi_block_unavailable", "solver", (mesh.definition.id,)))
    conditions = ((Diagnostic("case_not_evaluated", "case", (case.id,)),)
                  if any(error.stage == "topology" for error in quality) else case_issues(mesh, case))
    if not support.multi_material and not conditions:
        # solve_mesh uses one pair of Lamé constants and, for gravity, one
        # density. Distinct regions or catalogue names alone are harmless.
        gravity = any(item.kind == "gravity" for item in case.conditions)
        properties = {(m.young_modulus_gpa, m.poisson_ratio, m.density if gravity else None)
                      for _, m in case.materials}
        if len(properties) > 1:
            regions = sorted(region for region, _ in case.materials)
            missing.append(Diagnostic("multi_material_unavailable", "solver", (case.id, *regions)))
    return Decision(quality, resources, conditions, tuple(missing))


def case_issues(mesh: GeneratedMesh, case: Case) -> tuple[Diagnostic, ...]:
    issues = case.issues(mesh.topology)
    if (mesh.definition.element_type == "TET10" and case.integration == "tetra order 2"
            and not all(c.affine_confirmed is True for c in mesh.quality.elements)):
        issues += (Diagnostic("unsupported_integration", "case", (case.id,)),)
    return issues


@dataclass(frozen=True)
class AnalysisResult:
    """A result owns the inspected geometry and actual resolved inputs of its run."""
    mesh: GeneratedMesh
    case: Case
    solver: str
    version: str
    displacement_mm: tuple[tuple[float, float, float], ...]
    reaction_n: tuple[tuple[float, float, float], ...]
    stress: tuple[StressEvaluation, ...]

    def __post_init__(self):
        require_tuples(self.displacement_mm, self.reaction_n, self.stress)
        count = len(self.mesh.topology.points)
        if not self.solver or not self.version or any(
            len(rows) != count or any(not isinstance(p, tuple) or len(p) != 3 or not all(map(isfinite, p)) for p in rows)
            for rows in (self.displacement_mm, self.reaction_n)
        ):
            raise ValueError("Invalid solver provenance or nodal result.")
        elements = {e.id: e.region for g in self.mesh.topology.groups for e in g.elements}
        if any(set(row.expected_elements) - elements.keys() for row in self.stress):
            raise ValueError("Stress evaluation references a different mesh.")
        if any(elements[s.element] != s.material for row in self.stress for s in row.samples):
            raise ValueError("Stress contribution references a different material region.")

    def valid_inputs(self) -> bool:
        return not self.mesh.issues() and not case_issues(self.mesh, self.case)
