"""Check the connected set of volume cells incident on each edge and node."""
from collections import defaultdict
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .topology import Element


# VTK corner pairs in the order of the midsides in quadratic connectivity.
TET_EDGES = ((0, 1), (1, 2), (2, 0), (0, 3), (1, 3), (2, 3))
HEX_EDGES = ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4),
             (0, 4), (1, 5), (2, 6), (3, 7))
_EDGES = {"TET4": TET_EDGES, "TET10": TET_EDGES, "HEX8": HEX_EDGES, "HEX20": HEX_EDGES}


def _disconnected(entity, members, neighbors):
    remaining = set(members)
    first = min(remaining)
    for start in sorted(remaining):
        if start not in remaining:
            continue
        if start != first:
            yield first, start
        remaining.remove(start)
        stack = [start]
        while stack:
            for other, face in neighbors[stack.pop()]:
                if other in remaining and all(n in face for n in entity):
                    remaining.remove(other)
                    stack.append(other)


def check(cells: dict[str, "Element"], kinds: dict[str, str],
          links: list[tuple[str, str, tuple[int, ...]]], reject: Callable[..., None]) -> None:
    """Only traverse compatible face links that contain the entity under test.

    For an incident cell, a face containing both endpoints of its edge
    necessarily contains that edge. The caller has already checked cyclic
    order and matching midsides on both faces. Check all nodes separately
    to catch isolated use of a midside or a corner as well.
    """
    neighbors = defaultdict(list)
    for left, right, face in links:
        neighbors[left].append((right, face))
        neighbors[right].append((left, face))

    # Report an isolated edge once rather than again for each of its nodes.
    reported = set()
    for kind in ("edge", "node"):
        owners = defaultdict(list)
        for key, cell in cells.items():
            if kind == "edge":
                for i, j in _EDGES[kinds[key]]:
                    a, b = cell.nodes[i], cell.nodes[j]
                    owners[(a, b) if a < b else (b, a)].append(key)
            else:
                for node in cell.nodes:
                    owners[(node,)].append(key)

        for entity, members in owners.items():
            if len(members) == 1:
                continue
            for pair in _disconnected(entity, members, neighbors):
                if pair not in reported:
                    reject("unsupported_contact", *pair, kind, *map(str, entity))
                    reported.add(pair)
