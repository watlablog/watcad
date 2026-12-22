"""Endpoint ordering and gap reporting for long Join contours."""
from random import Random

import pytest

from watcad.construction import _line
from watcad.shapeops import _chains, _closest_gap


def test_shuffled_reversed_segments_extend_both_ends_of_seed():
    edges = [_line([i+1, 0, 0], [i, 0, 0]) if i % 2 else _line([i, 0, 0], [i+1, 0, 0])
             for i in range(500)]
    seed = edges.pop(250)
    Random(31).shuffle(edges)
    wire, = _chains([seed, *edges], manifold=True)
    assert [e["points"] for e in wire["parts"]] == [
        [[i, 0, 0], [i+1, 0, 0]] for i in range(500)]


@pytest.mark.parametrize("count", [1, 80])
def test_branch_respects_selection_order_and_tangent_filter(count):
    start = _line([-1, 0, 0], [0, 0, 0])
    turn = _line([.001, 1, 0], [.001, 0, 0])
    straight = _line([0, 0, 0], [1, 0, 0])
    others = [_line([i, 4, 0], [i+1, 4, 0]) for i in range(count)]
    edges = [start, *others, turn, straight]
    # The first eligible segment wins even when a closer one exists.
    assert _chains(edges, .001)[0]["parts"][1]["points"] == turn["points"][::-1]
    assert _chains(edges, .001, tangent=True)[0]["parts"] == [start, straight]
    with pytest.raises(ValueError, match="More than two"):
        _chains(edges, .001, manifold=True)


@pytest.mark.parametrize("count", [1, 100])
def test_gap_excludes_same_wire_endpoints_and_checks_both_tips(count):
    closed, = _chains([_line([0, 0, 0], [0, 1, 0]), _line([0, 1, 0], [0, 0, 0])])
    wires = [closed, _line([5, 0, 0], [2, 0, 0])]
    wires.extend(_line([0, 10*i, 0], [1, 10*i, 0]) for i in range(1, count+1))
    assert _closest_gap(wires) == 2
