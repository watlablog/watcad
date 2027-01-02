"""Indexed volume connectivity and evidence of shared faces, independent of CAD.

Node indices are zero-based offsets into the common coordinate table. Face
adjacency is topological: this module never searches by distance or certifies
physical coverage, Jacobians, alignment of normals, or the CAD boundary.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass

from . import local_incidence
from .definition import SharedFace
from .diagnostics import Diagnostic, finite_number, require_tuples


def _valid_face_key(key):
    # Python treats 1, 1.0 and True as equal keys. Only the first is an index.
    element, local = key
    return type(element) is str and bool(element) and type(local) is int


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
class SideInventory:
    """Generator output for one virtual patch, recorded before matching."""
    interface: str
    source: str
    block: str
    virtual: str
    facets: tuple[tuple[str, int], ...]
    # Full face when omitted, otherwise the partition's local UV extent.
    bounds: tuple[float, float, float, float] | None = None

    def __post_init__(self):
        require_tuples(self.facets, *self.facets)
        if self.bounds is not None:
            require_tuples(self.bounds)
        if any(len(key) != 2 for key in self.facets):
            raise ValueError("Expected (element, local face) addresses.")


@dataclass(frozen=True)
class InterfaceCheck:
    """Post-match motion extrema, independent of the gap between original grids."""
    interface: str
    compatible: bool
    # Each entry is (left, right), addressed by (parent element, local face).
    pairs: tuple[tuple[tuple[str, int], tuple[str, int]], ...] = ()
    max_movement_mm: float | None = None
    max_movement_over_local_edge: float | None = None

    def __post_init__(self):
        require_tuples(self.pairs)
        for pair in self.pairs:
            require_tuples(pair, *pair)
            if len(pair) != 2 or any(len(key) != 2 for key in pair):
                raise ValueError("Expected a pair of (element, local face) addresses.")

    def movement_valid(self, spec: SharedFace | None) -> bool:
        absolute, ratio = self.max_movement_mm, self.max_movement_over_local_edge
        if any(not finite_number(v) or v < 0 for v in (absolute, ratio)):
            return False
        if (absolute == 0) != (ratio == 0):
            return False
        return spec is None or (absolute <= spec.absolute_mm and ratio <= spec.relative_limit)


# TET corner faces follow sim.facets.boundary. Quadratic slots follow the
# VTK edge order, with midsides listed after all corners on each face.
_TET = ((1, 2, 3), (0, 3, 2), (0, 1, 3), (0, 2, 1))
_HEX = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
        (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))


def _quadratic(faces, edges, first):
    midsides = {frozenset(pair): i for i, pair in enumerate(edges, first)}
    return tuple(face + tuple(midsides[frozenset((a, b))]
                              for a, b in zip(face, face[1:] + face[:1])) for face in faces)


_LAYOUTS = {
    "TET4": (4, _TET), "TET10": (10, _quadratic(_TET, local_incidence.TET_EDGES, 4)),
    "HEX8": (8, _HEX), "HEX20": (20, _quadratic(_HEX, local_incidence.HEX_EDGES, 8)),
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
    inventory: tuple[SideInventory, ...] = ()

    def __post_init__(self):
        require_tuples(self.points, self.groups, self.faces, self.interfaces, self.inventory)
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

    def recheck_inventory_issues(self, previous: "MeshTopology") -> tuple[Diagnostic, ...]:
        """Compare the two validated generator inventories, independent of matched pairs."""
        def addresses(inventory):
            for side in inventory:
                patch = side.interface, side.source, side.block, side.virtual, side.bounds
                for element, local in side.facets:
                    yield patch, element, local

        delta = Counter(addresses(self.inventory))
        delta.subtract(addresses(previous.inventory))
        errors = []
        for ((interface, source, block, virtual, _), element, local), change in delta.items():
            if change:
                direction = "added" if change > 0 else "removed"
                targets = (interface, block, element, str(local), direction, virtual, source)
                errors.append(Diagnostic("original_inventory_changed", "interface", targets, abs(change)))
        return tuple(errors)

    def representatives(self, interface: str) -> tuple[tuple[int, tuple[float, float, float]], ...]:
        """Read final coordinates from the common table, never pre-sharing data."""
        check = next(item for item in self.interfaces if item.interface == interface)
        faces = {face.key: face for face in self.faces}
        nodes = {n for left, _ in check.pairs for n in faces[left].nodes}
        return tuple((n, self.points[n]) for n in sorted(nodes))

    def components(self) -> tuple[tuple[str, ...], ...]:
        return self._inspect(None)[0]

    def issues(self, interfaces: tuple[SharedFace, ...], *, complete=True) -> tuple[Diagnostic, ...]:
        """Require every exterior face unless inspecting connectivity during construction."""
        return self._inspect(interfaces, complete)[1]

    def _incidence(self, reject):
        if not self.groups or not self.points:
            reject("empty_mesh", "mesh")
        if any(len(p) != 3 or not all(map(finite_number, p)) for p in self.points):
            reject("invalid_coordinates", "mesh")

        cells, kinds = {}, {}
        oriented = {}
        owners = defaultdict(list)
        used = set()
        volumes = set()
        for group in self.groups:
            layout = _LAYOUTS.get(group.element_type) if type(group.element_type) is str else None
            if layout is None:
                reject("unsupported_element", group.element_type)
                continue
            width, local_faces = layout
            corners_per_cell, corners_per_face = (4, 3) if len(local_faces) == 4 else (8, 4)
            if not group.elements:
                reject("empty_group", group.element_type)
            for cell in group.elements:
                if (not all(type(uid) is str and uid for uid in (cell.id, cell.block, cell.region))
                        or cell.id in cells or len(cell.nodes) != width
                        or any(type(n) is not int or not 0 <= n < len(self.points) for n in cell.nodes)
                        or len(set(cell.nodes)) != width):
                    reject("invalid_element_record", cell.id)
                    continue
                cells[cell.id] = cell
                kinds[cell.id] = group.element_type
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
            if (not _valid_face_key(face.key) or any(type(n) is not int for n in face.nodes)
                    or any(type(uid) is not str for uid in (face.cad, face.virtual) if uid is not None)
                    or face.key in faces or oriented.get(face.key) != face.nodes
                    or bool(face.cad) == bool(face.virtual)):
                local = str(face.local) if type(face.local) is int else face.local
                reject("invalid_face_record", face.element, local)
                continue
            faces[face.key] = face

        return cells, kinds, oriented, owners, faces

    def _coverage(self, interfaces, cells, faces, reject):
        """Compare partition intent, pre-match inventories and actual pairs separately."""
        patches = {}
        for spec in interfaces:
            for side in (spec.left, spec.right):
                for index, virtual in enumerate(side.faces):
                    bounds = side.ranges[index] if side.ranges else None
                    patches[spec.id, side.block, virtual] = (spec.source, bounds)

        expected = defaultdict(set)
        claimed = set()
        mismatches = set()
        for record in self.inventory:
            patch = record.interface, record.block, record.virtual
            if patches.pop(patch, None) != (record.source, record.bounds) or not record.facets:
                reject("interface_coverage", *patch)
            for key in record.facets:
                face = faces.get(key)
                if (key in claimed or face is None or face.virtual != record.virtual
                        or cells[key[0]].block != record.block):
                    mismatches.add((record.interface, record.block, *key))
                claimed.add(key)
                expected[record.interface, record.block].add(key)
        for patch in patches:
            reject("interface_coverage", *patch)

        checks = {check.interface: check for check in self.interfaces}
        for spec in interfaces:
            check = checks.get(spec.id)
            if check is None:
                continue  # Reported as missing_interface by _mates.
            for index, side in enumerate((spec.left, spec.right)):
                matched = {pair[index] for pair in check.pairs}
                for element, local in sorted(expected[spec.id, side.block] ^ matched):
                    mismatches.add((spec.id, side.block, element, local))
        for name, block, element, local in sorted(mismatches):
            reject("interface_coverage", name, block, element, str(local))

    def _mates(self, interfaces, faces, reject):
        expected = {face.id: face for face in interfaces or ()}
        checked = set()
        mates = {}
        for check in self.interfaces:
            name = check.interface
            if name in checked or (interfaces is not None and name not in expected):
                reject("unexpected_interface", name)
                continue
            checked.add(name)
            if check.compatible is not True or not check.pairs or not check.movement_valid(expected.get(name)):
                reject("incompatible_interface", name)
                continue
            for left, right in check.pairs:
                if (left in mates or right in mates or left == right
                        or any(k not in faces or not faces[k].virtual for k in (left, right))):
                    reject("invalid_face_pair", name)
                    continue
                mates[left], mates[right] = right, left
        for name in sorted(expected.keys() - checked):
            reject("missing_interface", name)
        return mates

    def _inspect(self, interfaces, complete=False):
        errors = []

        def reject(code, *targets):
            errors.append(Diagnostic(code, "topology", targets))

        # Both matching and coverage index these records by the same addresses.
        for side in self.inventory:
            if (not all(type(uid) is str for uid in (side.interface, side.source, side.block, side.virtual))
                    or (side.bounds is not None and not all(map(finite_number, side.bounds)))
                    or not all(map(_valid_face_key, side.facets))):
                reject("invalid_inventory_address", side.interface, side.block)
        for check in self.interfaces:
            if (type(check.interface) is not str
                    or any(not _valid_face_key(key) for pair in check.pairs for key in pair)):
                reject("invalid_face_pair", check.interface)
        if errors:
            return (), tuple(errors)

        cells, kinds, oriented, owners, faces = self._incidence(reject)
        mates = self._mates(interfaces, faces, reject)
        if interfaces is not None:
            self._coverage(interfaces, cells, faces, reject)
        neighbors = {key: set() for key in cells}
        links = []
        for keys in owners.values():
            if len(keys) == 1:
                key, = keys
                if key not in faces:
                    if complete:
                        reject("missing_boundary_face", key[0], str(key[1]))
                elif faces[key].virtual:
                    reject("open_internal_face", key[0], str(key[1]))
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
                if interfaces is not None:
                    links.append((x, y, oriented[a]))
        if interfaces is not None:
            local_incidence.check(cells, kinds, links, reject)
        return _components(neighbors), tuple(errors)
