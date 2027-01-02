"""Immutable meshing intent and dependencies, independent of generated node IDs."""
from collections import defaultdict
from dataclasses import dataclass, replace
from graphlib import CycleError, TopologicalSorter
from math import isfinite

from .diagnostics import Diagnostic, fingerprint

_ABSOLUTE_MM = 1e-7
_RELATIVE_LIMIT = 1e-6


def _ids(values):
    return isinstance(values, tuple) and all(isinstance(v, str) and v for v in values)


@dataclass(frozen=True)
class Operation:
    """Inputs name external references, earlier operations or their products.

    The partition owns the inventory of internal boundaries even when the
    corresponding interface definition is missing or cannot be resolved.
    """

    id: str
    kind: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    required_interfaces: tuple[str, ...] = ()
    revision: int = 1
    parameters: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        if not self.id or not self.kind or self.revision < 0:
            raise ValueError("Invalid mesh operation.")
        if not all(_ids(ids) for ids in (self.inputs, self.outputs, self.required_interfaces)):
            raise ValueError("Use immutable operation references.")
        if (not isinstance(self.parameters, tuple)
                or not all(_ids(pair) and len(pair) == 2 for pair in self.parameters)
                or len(dict(self.parameters)) != len(self.parameters)):
            raise ValueError("Use unique parameter names and canonical string values.")


@dataclass(frozen=True)
class FaceSide:
    block: str
    faces: tuple[str, ...]
    # One (u_min, u_max, v_min, v_max) per face in its local coordinates.
    # Empty denotes the full domain of each face.
    ranges: tuple[tuple[float, float, float, float], ...] = ()

    def __post_init__(self):
        if (not self.block or not self.faces or not _ids(self.faces)
                or len(set(self.faces)) != len(self.faces)):
            raise ValueError("Specify the block and persistent faces.")
        if not isinstance(self.ranges, tuple) or (self.ranges and len(self.ranges) != len(self.faces)):
            raise ValueError("Provide one range per face.")
        for r in self.ranges:
            if (not isinstance(r, tuple) or len(r) != 4 or not all(map(isfinite, r))
                    or r[0] >= r[1] or r[2] >= r[3]):
                raise ValueError("Specify finite increasing face ranges.")


@dataclass(frozen=True)
class SharedFace:
    id: str
    source: str
    left: FaceSide
    right: FaceSide
    mode: str = "auto_match"
    reference: str = "left"
    absolute_mm: float = _ABSOLUTE_MM
    relative_limit: float = _RELATIVE_LIMIT
    uv_axes: tuple[int, int] = (1, 2)  # signed permutation of U and V

    def __post_init__(self):
        if not self.id or not self.source or self.left.block == self.right.block:
            raise ValueError("An interface needs an origin and two different blocks.")
        if self.mode not in ("auto_match", "check_only") or self.reference not in ("left", "right"):
            raise ValueError("Unknown interface mode or reference side.")
        if (not isinstance(self.uv_axes, tuple) or not all(type(i) is int for i in self.uv_axes)
                or sorted(map(abs, self.uv_axes)) != [1, 2]):
            raise ValueError("Use each local axis once.")
        if not all(isfinite(t) and t > 0 for t in (self.absolute_mm, self.relative_limit)):
            raise ValueError("Use positive finite interface tolerances.")

    def limit_mm(self, min_edge_mm: float) -> float:
        if not isfinite(min_edge_mm) or min_edge_mm <= 0:
            raise ValueError("Missing local edge length.")
        return min(self.absolute_mm, self.relative_limit * min_edge_mm)


@dataclass(frozen=True)
class MeshDefinition:
    id: str
    revision: int
    shape_key: str
    element_type: str
    size_mm: float
    operations: tuple[Operation, ...] = ()
    interfaces: tuple[SharedFace, ...] = ()
    references: tuple[str, ...] = ()

    def __post_init__(self):
        if (not self.id or not self.shape_key or self.revision < 0 or not self.element_type
                or not isfinite(self.size_mm) or self.size_mm <= 0):
            raise ValueError("Invalid mesh specification.")
        if not isinstance(self.operations, tuple) or not isinstance(self.interfaces, tuple) or not _ids(self.references):
            raise ValueError("Use immutable mesh history records.")

    @property
    def order(self) -> int | None:
        return {"HEX8": 1, "HEX20": 2, "TET4": 1, "TET10": 2}.get(self.element_type)

    @property
    def required_interfaces(self) -> tuple[str, ...]:
        return tuple(uid for op in self.operations for uid in op.required_interfaces)

    @property
    def key(self) -> str:
        return fingerprint(self)

    @property
    def grid_key(self) -> str:
        """Identity before applying tolerances. Keep every operation revision."""
        faces = tuple(replace(f, absolute_mm=_ABSOLUTE_MM, relative_limit=_RELATIVE_LIMIT)
                      for f in self.interfaces)
        return fingerprint(replace(self, revision=0, interfaces=faces))

    def issues(self) -> tuple[Diagnostic, ...]:
        diagnostics = []

        def report(code, *ids):
            diagnostics.append(Diagnostic(code, "settings", ids))

        # The producer map gives a directed graph. Face-to-face adjacency
        # (e.g. a ring of blocks) deliberately introduces no ordering edges.
        owners = {}
        products = set()
        required = {}
        for op in self.operations:
            if op.kind in ("Partition", "Multi-Block", "O-Grid") and not op.required_interfaces:
                report("missing_interface_inventory", op.id)
            for uid in (op.id, *op.outputs, *op.required_interfaces):
                if uid in owners or uid in self.references:
                    report("duplicate_id", op.id, uid)
                owners[uid] = op.id
            products.update(op.outputs)
            required.update(dict.fromkeys(op.required_interfaces, op.id))

        graph = TopologicalSorter()
        for op in self.operations:
            graph.add(op.id)
            for uid in op.inputs:
                if uid in owners:
                    graph.add(op.id, uid if uid in required else owners[uid])
                elif uid not in self.references:
                    report("unresolved_reference", op.id, uid)

        seen = set()
        for face in self.interfaces:
            if face.id in seen:
                report("duplicate_id", face.id)
            seen.add(face.id)
            if required.get(face.id) != face.source:
                report("invalid_interface_source", face.id, face.source)
                continue
            graph.add(face.id, face.source)
            for side in (face.left, face.right):
                for uid in (side.block, *side.faces):
                    if uid not in products:
                        report("unresolved_reference", face.id, uid)
                    else:
                        graph.add(face.id, owners[uid])
        for uid, source in required.items():
            if uid not in seen:
                report("missing_interface", source, uid)
        try:
            graph.prepare()
        except CycleError as exc:
            report("generation_cycle", *exc.args[1])
        return tuple(diagnostics)

    def affected(self, *changed_ids: str) -> tuple[str, ...]:
        """Return affected operation IDs in display order, including changed operations."""
        if self.id in changed_ids or self.shape_key in changed_ids:
            return tuple(op.id for op in self.operations)
        consumers = defaultdict(set)
        for op in self.operations:
            consumers[op.id].update((*op.outputs, *op.required_interfaces))
            for uid in op.inputs:
                consumers[uid].add(op.id)
        for face in self.interfaces:
            for side in (face.left, face.right):
                # Both directions matter for invalidation, never for scheduling.
                for uid in (side.block, *side.faces):
                    consumers[uid].add(face.id)
                    consumers[face.id].add(uid)
        affected = set(changed_ids)
        pending = list(affected)
        while pending:
            new = consumers[pending.pop()] - affected
            pending.extend(new)
            affected.update(new)
        return tuple(op.id for op in self.operations if op.id in affected)


@dataclass(frozen=True)
class OriginalGrid:
    """One face of a block after projection, before sharing. Indices are local."""
    block: str
    face: str
    points_mm: tuple[tuple[float, float, float], ...]
    roles: tuple[str, ...]
    min_edge_mm: tuple[float, ...]
    facets: tuple[tuple[int, ...], ...]
    orientation: int

    def complete(self, order: int) -> bool:
        n = len(self.points_mm)
        if (not all(isinstance(seq, tuple)
                    for seq in (self.points_mm, self.roles, self.min_edge_mm, self.facets))
                or not all(isinstance(p, tuple) for p in self.points_mm)
                or not all(isinstance(f, tuple) and all(type(i) is int for i in f) for f in self.facets)):
            return False
        return (
            self.orientation in (-1, 1) and n > 0
            and len(self.roles) == len(self.min_edge_mm) == n
            and all(len(p) == 3 and all(map(isfinite, p)) for p in self.points_mm)
            and all(isfinite(h) and h > 0 for h in self.min_edge_mm)
            and {i for facet in self.facets for i in facet} == set(range(n))
            and all(len(f) == len(set(f)) == 4 * order
                    and all(self.roles[i] == ("corner" if j < 4 else "midside")
                            for j, i in enumerate(f)) for f in self.facets)
        )


@dataclass(frozen=True)
class PreShareCache:
    """Optional transient input for rechecking, distinct from a committed mesh."""
    grid_key: str
    grids: tuple[OriginalGrid, ...]

    def recoverable(self, definition: MeshDefinition) -> bool:
        if (self.grid_key != definition.grid_key or definition.element_type not in ("HEX8", "HEX20")
                or not isinstance(self.grids, tuple) or not all(isinstance(g, OriginalGrid) for g in self.grids)):
            return False
        expected = {(side.block, uid) for face in definition.interfaces
                    for side in (face.left, face.right) for uid in side.faces}
        return (len(expected) == len(self.grids)
                and expected == {(g.block, g.face) for g in self.grids}
                and all(g.complete(definition.order) for g in self.grids))


def update_action(previous: MeshDefinition | None, current: MeshDefinition,
                  cache: PreShareCache | None = None) -> str:
    """Choose work from a successful previous definition. Never certifies a mesh."""
    if previous is None or previous.issues() or current.issues() or previous.grid_key != current.grid_key:
        return "regenerate"
    if previous == current:
        return "reuse"
    if (previous.interfaces != current.interfaces and isinstance(cache, PreShareCache)
            and cache.recoverable(current)):
        return "recheck"
    return "regenerate"
