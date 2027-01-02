"""Indexed volume connectivity and evidence of shared faces, independent of CAD.

Node indices are zero-based offsets into the common coordinate table. Face
adjacency is topological: this module never searches by distance or certifies
physical coverage, Jacobians, alignment of normals, or the CAD boundary.
"""
from collections import defaultdict
from dataclasses import dataclass
from math import isfinite

from .definition import SharedFace
from .diagnostics import Diagnostic, require_tuples


@dataclass(frozen=True)
class Element:
    id: str
    block: str
    region: str
    nodes: tuple[int, ...]

    def __post_init__(self):
        require_tuples(self.nodes)

    @property
    def dofs(self) -> tuple[int, ...]:
        """Local displacement components in global XYZ equation order."""
        return tuple(3 * node + axis for node in self.nodes for axis in range(3))


@dataclass(frozen=True)
class ElementGroup:
    element_type: str
    elements: tuple[Element, ...]

    def __post_init__(self):
        require_tuples(self.elements)


@dataclass(frozen=True)
class OrientedFace:
    element: str
    local: int
    nodes: tuple[int, ...]
    cad: str | None = None
    virtual: str | None = None

    def __post_init__(self):
        require_tuples(self.nodes)

    @property
    def key(self):
        return self.element, self.local


@dataclass(frozen=True)
class InterfaceCheck:
    interface: str
    compatible: bool
    # Each entry is (left, right), addressed by (parent element, local face).
    pairs: tuple[tuple[tuple[str, int], tuple[str, int]], ...] = ()
    max_movement_mm: float | None = None

    def __post_init__(self):
        require_tuples(self.pairs)
        for pair in self.pairs:
            require_tuples(pair, *pair)
            if len(pair) != 2 or any(len(key) != 2 for key in pair):
                raise ValueError("Expected a pair of (element, local face) addresses.")


# TET corner faces follow sim.facets.boundary. Quadratic slots follow the
# VTK edge order, with midsides listed after all corners on each face.
_TET = ((1, 2, 3), (0, 3, 2), (0, 1, 3), (0, 2, 1))
_HEX = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
_TET_EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))
_HEX_EDGES = ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
              (0, 4), (1, 5), (2, 6), (3, 7))


def _quadratic(faces, edges, first):
    midsides = {frozenset(pair): i for i, pair in enumerate(edges, first)}
    return tuple(face + tuple(midsides[frozenset((a, b))]
                              for a, b in zip(face, face[1:] + face[:1])) for face in faces)


_LAYOUTS = {
    "TET4": (4, _TET), "TET10": (10, _quadratic(_TET, _TET_EDGES, 4)),
    "HEX8": (8, _HEX), "HEX20": (20, _quadratic(_HEX, _HEX_EDGES, 8)),
}


def _opposed(a, b):
    """Check cyclic orientation, including the midside on every edge."""
    if len(a) != len(b):
        return False
    n = len(a) if len(a) <= 4 else len(a) // 2
    j = b[:n].index(a[0])
    return (all(a[i] == b[(j - i) % n] for i in range(n))
            and all(a[i + n] == b[(j - i - 1) % n + n] for i in range(len(a) - n)))


def _components(neighbors):
    remaining = set(neighbors)
    result = []
    while remaining:
        stack = [remaining.pop()]
        members = []
        while stack:
            cell = stack.pop()
            members.append(cell)
            connected = neighbors[cell] & remaining
            stack.extend(connected)
            remaining.difference_update(connected)
        result.append(tuple(sorted(members)))
    return tuple(sorted(result))


@dataclass(frozen=True)
class MeshTopology:
    points: tuple[tuple[float, float, float], ...]
    groups: tuple[ElementGroup, ...]
    faces: tuple[OrientedFace, ...] = ()
    interfaces: tuple[InterfaceCheck, ...] = ()

    def __post_init__(self):
        require_tuples(self.points, self.groups, self.faces, self.interfaces)
        if not all(isinstance(p, tuple) for p in self.points):
            raise ValueError("Mesh coordinates must be immutable.")

    @property
    def dof_count(self) -> int:
        return 3 * len(self.points)

    def same_analysis_input(self, other: "MeshTopology") -> bool:
        """Only compare inspected meshes. Motion to the representative is audit metadata."""
        def pairs(topology):
            return {check.interface: check.pairs for check in topology.interfaces}
        return (self.points == other.points and self.groups == other.groups and self.faces == other.faces
                and pairs(self) == pairs(other))

    def representatives(self, interface: str) -> tuple[tuple[int, tuple[float, float, float]], ...]:
        """Read final coordinates from the common table, never pre-sharing data."""
        check = next(item for item in self.interfaces if item.interface == interface)
        faces = {face.key: face for face in self.faces}
        nodes = {n for left, _ in check.pairs for n in faces[left].nodes}
        return tuple((n, self.points[n]) for n in sorted(nodes))

    def components(self) -> tuple[tuple[str, ...], ...]:
        return self._inspect(None)[0]

    def issues(self, interfaces: tuple[SharedFace, ...]) -> tuple[Diagnostic, ...]:
        return self._inspect(interfaces)[1]

    def _incidence(self, reject):
        if not self.groups or not self.points:
            reject("empty_mesh", "mesh")
        if any(len(p) != 3 or not all(map(isfinite, p)) for p in self.points):
            reject("invalid_coordinates", "mesh")

        cells = {}
        oriented = {}
        owners = defaultdict(list)
        used = set()
        volumes = set()
        for group in self.groups:
            layout = _LAYOUTS.get(group.element_type)
            if layout is None:
                reject("unsupported_element", group.element_type)
                continue
            width, local_faces = layout
            corners_per_cell, corners_per_face = (4, 3) if len(local_faces) == 4 else (8, 4)
            if not group.elements:
                reject("empty_group", group.element_type)
            for cell in group.elements:
                if (not cell.id or cell.id in cells or not cell.block or not cell.region
                        or len(cell.nodes) != width or len(set(cell.nodes)) != width
                        or any(type(n) is not int or not 0 <= n < len(self.points) for n in cell.nodes)):
                    reject("invalid_element_record", cell.id)
                    continue
                cells[cell.id] = cell
                used.update(cell.nodes)
                volume = frozenset(cell.nodes[:corners_per_cell])
                if volume in volumes:
                    reject("duplicate_element", cell.id)
                volumes.add(volume)
                for i, slots in enumerate(local_faces):
                    key = (cell.id, i)
                    nodes = tuple(cell.nodes[j] for j in slots)
                    oriented[key] = nodes
                    corners = nodes[:corners_per_face]
                    owners[frozenset(corners)].append(key)
        if len(used) != len(self.points):
            reject("unreferenced_nodes", "mesh")

        faces = {}
        for face in self.faces:
            if (face.key in faces or oriented.get(face.key) != face.nodes
                    or bool(face.cad) == bool(face.virtual)):
                reject("invalid_face_record", face.element, str(face.local))
                continue
            faces[face.key] = face

        return cells, oriented, owners, faces

    def _mates(self, interfaces, cells, faces, reject):
        expected = {face.id: face for face in interfaces or ()}
        checked = set()
        mates = {}
        for check in self.interfaces:
            name = check.interface
            if name in checked or (interfaces is not None and name not in expected):
                reject("unexpected_interface", name)
                continue
            checked.add(name)
            movement = check.max_movement_mm
            if (check.compatible is not True or not check.pairs or movement is None
                    or not isfinite(movement) or movement < 0
                    or (name in expected and movement > expected[name].absolute_mm)):
                reject("incompatible_interface", name)
                continue
            for left, right in check.pairs:
                if (left in mates or right in mates or left == right
                        or any(k not in faces or not faces[k].virtual for k in (left, right))):
                    reject("invalid_face_pair", name)
                    continue
                mates[left], mates[right] = right, left
            if name in expected:
                spec = expected[name]
                for i, side in enumerate((spec.left, spec.right)):
                    actual = {(cells[p[i][0]].block, faces[p[i]].virtual)
                              for p in check.pairs if p[i] in faces}
                    if actual != {(side.block, face) for face in side.faces}:
                        reject("interface_coverage", name, side.block)
        for name in sorted(expected.keys() - checked):
            reject("missing_interface", name)
        return mates

    def _inspect(self, interfaces):
        errors = []

        def reject(code, *targets):
            errors.append(Diagnostic(code, "topology", targets))

        cells, oriented, owners, faces = self._incidence(reject)
        mates = self._mates(interfaces, cells, faces, reject)
        neighbors = {key: set() for key in cells}
        for keys in owners.values():
            if len(keys) == 1:
                key, = keys
                if key in faces and faces[key].virtual:
                    reject("open_internal_face", key[0])
                continue
            if len(keys) != 2:
                reject("non_manifold_face", *(key[0] for key in keys))
                continue
            a, b = keys
            x, y = a[0], b[0]
            if not _opposed(oriented[a], oriented[b]):
                reject("incompatible_face", x, y)
            elif any(k in faces and faces[k].cad for k in keys):
                reject("internal_cad_face", x, y)
            elif (cells[x].block != cells[y].block or a in faces or b in faces) and mates.get(a) != b:
                reject("missing_face_pair", x, y)
            else:
                neighbors[x].add(y)
                neighbors[y].add(x)
        components = _components(neighbors)
        claimed = set()
        for component in components:
            nodes = {n for key in component for n in cells[key].nodes}
            if claimed & nodes:
                reject("unsupported_contact", component[0])
            claimed.update(nodes)
        return components, tuple(errors)
