"""Local node and edge connectivity, independent of global components."""
from collections import defaultdict
from itertools import product

import pytest

from watcad.sim.mesh_history import local_incidence
from watcad.sim.mesh_history.topology import (
    Element, ElementGroup, MeshTopology, OrientedFace, _LAYOUTS,
)


def _bricks(origins, kind="HEX8"):
    corners = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
               (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))
    slots = corners
    if kind == "HEX20":
        slots += tuple(tuple((a + b) / 2 for a, b in zip(corners[i], corners[j]))
                       for i, j in local_incidence.HEX_EDGES)
    points = {}
    cells = []
    owners = defaultdict(list)
    for i, (x, y, z) in enumerate(origins):
        nodes = tuple(points.setdefault((x + u, y + v, z + w), len(points))
                      for u, v, w in slots)
        cell = Element(str(i), "body", "steel", nodes)
        cells.append(cell)
        for local, face in enumerate(_LAYOUTS[kind][1]):
            indices = tuple(nodes[j] for j in face)
            owners[frozenset(indices)].append(OrientedFace(cell.id, local, indices, cad="outer"))
    exterior = tuple(entries[0] for entries in owners.values() if len(entries) == 1)
    return MeshTopology(tuple(points), (ElementGroup(kind, tuple(cells)),), exterior)


@pytest.mark.parametrize("kind", ["HEX8", "HEX20"])
@pytest.mark.parametrize("contact", ["edge", "node"])
def test_global_detour_cannot_authorize_local_contact(kind, contact):
    # The first and last cubes meet at x=y=1. Their connecting path loops
    # around an empty cube and does not share any face at that location.
    path = [(0, 0, 0), (-1, 0, 0), (-1, 1, 0), (-1, 2, 0), (0, 2, 0), (1, 2, 0)]
    path += [(1, 1, 0)] if contact == "edge" else [(1, 2, 1), (1, 1, 1)]
    mesh = _bricks(path, kind)
    assert len(mesh.components()) == 1
    issue, = mesh.issues(())
    assert issue.code == "unsupported_contact"
    assert issue.targets[:3] == ("0", str(len(path) - 1), contact)


def test_edge_requires_its_own_connected_fan_even_with_both_endpoints_connected():
    # Each complete layer joins all cells around its centre vertex. Between
    # the layers the two diagonally opposed cells share an isolated edge.
    mesh = _bricks([(0, 0, 0), (1, 1, 0), *product(range(2), range(2), (-1, 1))])
    assert len(mesh.components()) == 1
    issue, = mesh.issues(())
    assert issue.code == "unsupported_contact"
    assert issue.targets[:3] == ("0", "1", "edge")


@pytest.mark.parametrize("kind", ["HEX8", "HEX20"])
def test_eight_cells_can_share_a_vertex_and_four_an_edge(kind):
    mesh = _bricks(product(range(2), repeat=3), kind)
    assert len(mesh.faces) == 24
    assert mesh.issues(()) == ()


def _local_errors(kind, cells, links):
    errors = []
    local_incidence.check(cells, dict.fromkeys(cells, kind), links,
                          lambda *args: errors.append(args))
    return errors


def test_many_blocks_can_meet_along_one_edge_with_validated_face_links():
    cells = {}
    links = []
    for i in range(7):
        nxt = (i + 1) % 7
        cells[str(i)] = Element(str(i), f"block{i}", "steel", (0, 1, 2 + i, 2 + nxt))
        links.append((str(i), str(nxt), (0, 1, 2 + nxt)))
    assert _local_errors("TET4", cells, links) == []


def test_unrelated_midside_cannot_be_shared_across_a_valid_quadratic_face():
    # TET10 cells meet along (0, 1, 2). Midside 7 belongs to two different
    # edges at corner 0 outside the shared face.
    cells = {"a": Element("a", "A", "steel", tuple(range(10))),
             "b": Element("b", "B", "steel", (0, 2, 1, 10, 6, 5, 4, 7, 11, 12))}
    links = [("a", "b", (0, 2, 1, 6, 5, 4))]
    assert _local_errors("TET10", cells, links) == [("unsupported_contact", "a", "b", "node", "7")]
