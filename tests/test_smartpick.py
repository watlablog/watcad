"""Interaction geometry independent of VTK and the native solid kernel."""

import math

import pytest

from watcad import sketch as sk
from watcad.smartpick import SmartPick, apply_pick


@pytest.fixture
def draft():
    return sk.normalize({"entities": []})


def test_snap_hysteresis_scale_and_bypass(draft):
    picker = SmartPick()
    assert picker.pick(draft, [.7, 0], .1, "rectangle", []).kind == "origin"
    assert picker.pick(draft, [1.1, 0], .1, "rectangle", []).kind == "origin"
    assert not picker.pick(draft, [1.3, 0], .1, "rectangle", []).kind
    assert not picker.pick(draft, [1.1, 0], .1, "rectangle", []).kind
    assert picker.pick(draft, [1.1, 0], .2, "rectangle", []).kind == "origin"
    free = picker.pick(draft, [.3, .7], .2, "rectangle", [], bypass=True)
    assert free.xy == [.3, .7] and not free.kind
    assert not picker.pick(draft, [1.1, 0], .1, "rectangle", []).kind
    grid = picker.pick(draft, [.3, .7], .2, "rectangle", [], auto=False)
    assert grid.xy == [0, 1] and not grid.kind


def test_point_center_endpoint_arc_and_draft_change(draft):
    picker = SmartPick()
    p = sk.point(draft, [7, 2])
    circle = sk.add_circle(draft, [40, 0], 3)
    arc = sk.add_arc(draft, [20, 0], 10, 0, math.pi)
    for kind, ref in (("point", p), ("center", sk.endpoints(draft, circle)[0]),
                      ("endpoint", ("start", arc[1])), ("endpoint", ("end", arc[1]))):
        hit = picker.pick(draft, sk.position(draft, ref), .05, "line", [])
        assert hit.kind == kind and hit.refs == (ref,) and hit.label
    assert picker.pick(draft, [20.1, 10], .05, "line", []).kind == "midpoint"
    draft["points"][p[1]] = [12, 2]
    assert not picker.pick(draft, [7, 2], .05, "line", []).kind
    assert picker.pick(draft, [12, 2], .05, "line", []).refs == (p,)


def test_midpoint_is_preserved_by_a_driving_edit(draft):
    base = sk.add_line(draft, [10, 10], [30, 10], auto=False)
    a, b = sk.endpoints(draft, base)
    sk.add_constraint(draft, "fix", [a])
    sk.add_constraint(draft, "horizontal", [base])
    hit = SmartPick().pick(draft, [20.1, 9.8], .1, "circle", [])
    assert hit.kind == "midpoint"
    circle = sk.add_circle(draft, hit.xy, 2)
    center, = sk.endpoints(draft, circle)
    apply_pick(draft, hit, center)
    result = sk.solve(draft, drag=(b, [40, 10]))
    assert result.success
    assert sk.position(result.sketch, center) == pytest.approx([25, 10])


def test_finite_intersection_builds_two_coincidences(draft):
    a = sk.add_line(draft, [5, 10], [15, 10], auto=False)
    b = sk.add_line(draft, [10, 5], [10, 15], auto=False)
    picker = SmartPick()
    pick = picker.pick(draft, [10.2, 10.1], .1, "point", [])
    assert pick.kind == "intersection" and pick.xy == pytest.approx([10, 10])
    point = sk.point(draft, pick.xy)
    apply_pick(draft, pick, point)
    assert [c["refs"] for c in draft["constraints"]] == [[point, a], [point, b]]
    assert sk.solve(draft).success
    sk.add_line(draft, [18, 5], [18, 8], auto=False)
    assert not picker.pick(draft, [18, 10], .1, "point", []).kind


@pytest.mark.parametrize("kind,xy", [
    ("horizontal", [12, .2]), ("vertical", [.3, 12]),
    ("parallel", [10.1, 9.8]), ("perpendicular", [-10, 10.2]),
])
def test_directional_guides_become_constraints(draft, kind, xy):
    sk.add_line(draft, [40, 10], [60, 30], auto=False)
    hit = SmartPick().pick(draft, xy, .1, "profile", [[0, 0]])
    assert hit.kind == kind and hit.guides
    segment = sk.add_line(draft, [0, 0], hit.xy, auto=False)
    apply_pick(draft, hit, sk.endpoints(draft, segment)[1], segment)
    assert [c["kind"] for c in draft["constraints"]] == [kind]
    assert sk.solve(draft).success


def test_tangent_line_and_circle(draft):
    circle = sk.add_circle(draft, [5, 0], 3)
    hit = SmartPick().pick(draft, [8, 6.1], .1, "line", [[0, 0]], grid=None)
    assert hit.kind == "tangent" and hit.refs == (circle,)
    segment = sk.add_line(draft, [0, 0], hit.xy, auto=False)
    apply_pick(draft, hit, sk.endpoints(draft, segment)[1], segment)
    hit = SmartPick().pick(draft, [8, .1], .1, "circle", [[12, 0]])
    assert hit.kind == "tangent" and hit.refs == (circle,)
    second = sk.add_circle(draft, [12, 0], math.dist([12, 0], hit.xy))
    apply_pick(draft, hit, None, second)
    assert [c["kind"] for c in draft["constraints"]] == ["tangent", "tangent"]
    assert sk.solve(draft).success


def test_arc_last_point_keeps_radius_and_rejects_unsupported_snap(draft):
    sk.point(draft, [0, 10.3])
    pending = [[0, 0], [10, 0]]
    picker = SmartPick()
    hit = picker.pick(draft, [0, 11], .1, "arc", pending)
    assert not hit.kind and hit.xy == pytest.approx([0, 10])
    line = sk.add_line(draft, [-4, 10], [8, 10], auto=False)
    hit = picker.pick(draft, [0, 11], .1, "arc", pending)
    assert hit.kind == "coincident" and hit.refs == (line,)


def test_rectangle_has_one_origin_link_no_duplicate_or_stale_pick(draft):
    hit = SmartPick().pick(draft, [.1, .1], .1, "rectangle", [])
    rectangle = sk.add_rectangle(draft, hit.xy, [10, 20], dimensions=True, auto=False)
    assert sk.solve(draft).dof == 2
    a, b = sk.endpoints(draft, rectangle[0])
    apply_pick(draft, hit, a)
    apply_pick(draft, hit, a)
    apply_pick(draft, hit, b)
    assert [c["refs"] for c in draft["constraints"] if sk.ORIGIN in c["refs"]] == [[a, sk.ORIGIN]]
    assert sk.solve(draft).dof == 0


def test_rectangle_origin_link_is_independent_of_its_corner_links(draft):
    sk.add_rectangle(draft, [0, 0], [10, 20])
    assert len([c for c in draft["constraints"] if sk.ORIGIN in c["refs"]]) == 1
    draft["constraints"] = [c for c in draft["constraints"] if sk.ORIGIN not in c["refs"]]
    assert sk.solve(draft).dof == 4


def test_drag_ignores_own_corner_and_its_incident_lines(draft):
    edges = sk.add_rectangle(draft, [10, 10], [20, 20], auto=False)
    anchor, _ = sk.endpoints(draft, edges[0])
    picker = SmartPick()
    hit = picker.pick(draft, [10.1, 10.2], .1, "point", [], grid=None, exclude=anchor)
    assert not hit.kind and hit.xy == [10.1, 10.2]
    assert picker.pick(draft, [10.1, 10.2], .1, "point", []).kind == "endpoint"


def test_circle_tangent_at_line_midpoint_takes_precedence(draft):
    ref = sk.add_line(draft, [10, 5], [30, 5], auto=False)
    center = [20, 15]
    hit = SmartPick().pick(draft, [20.1, 5.1], .1, "circle", [center])
    assert hit.kind == "tangent" and hit.refs == (ref,)
    circle = sk.add_circle(draft, center, math.dist(center, hit.xy))
    apply_pick(draft, hit, None, circle)
    assert draft["constraints"][0]["kind"] == "tangent"
    assert sk.solve(draft).success


def test_nearby_pair_filter_and_cache_on_hundred_lines(draft, monkeypatch):
    for i in range(100):
        sk.add_line(draft, [i*5, 0], [i*5, 50], auto=False)
    sk.add_line(draft, [130, 30], [170, 30], auto=False)
    calls = []
    original = sk.intersections

    def count(a, b):
        calls.append((a["id"], b["id"]))
        return original(a, b)

    monkeypatch.setattr(sk, "intersections", count)
    picker = SmartPick()
    for i in range(5):
        hit = picker.pick(draft, [150+i*.1, 30], .1, "line", [])
        assert hit.kind == "intersection"
    assert len(calls) == 1


def test_trim_attaches_new_ends_to_cutters_and_follows_edit(draft):
    source = sk.add_line(draft, [0, 10], [30, 10], auto=False)
    sk.add_constraint(draft, "horizontal", [source])
    cutter = sk.add_line(draft, [10, 0], [10, 20], auto=False)
    sk.add_constraint(draft, "vertical", [cutter])
    tip = sk.add_line(draft, [20, 10], [20, 20], auto=False)
    assert sk.trim_intersections(draft, source) == [[10, 10], [20, 10]]
    candidate, _, _ = sk.trim(draft, source, [15, 10])
    refs = [c["refs"] for c in candidate["constraints"] if c["kind"] == "coincident"]
    assert len(refs) == 2
    assert refs[0][1] == cutter and refs[1][1] == sk.endpoints(draft, tip)[0]
    result = sk.solve(candidate, drag=(sk.endpoints(draft, cutter)[0], [8, 0]))
    assert result.success
    assert sk.position(result.sketch, refs[0][0])[0] == pytest.approx(8)


def test_trim_circle_uses_both_contacts_including_angle_zero(draft):
    circle = sk.add_circle(draft, [0, 0], 10)
    line = sk.add_line(draft, [-20, 0], [20, 0], auto=False)
    assert sk.trim_intersections(draft, circle)[0] == pytest.approx([10, 0])
    candidate, _, _ = sk.trim(draft, circle, [0, 10])
    assert [c["refs"] for c in candidate["constraints"]] == [
        [("start", circle[1]), line], [("end", circle[1]), line]]
    assert sk.solve(candidate).success


def test_trimming_both_sides_keeps_one_endpoint_constraint(draft):
    horizontal = sk.add_line(draft, [-10, 0], [10, 0], auto=False)
    vertical = sk.add_line(draft, [0, -10], [0, 10], auto=False)
    first, _, _ = sk.trim(draft, horizontal, [5, 0])
    second, _, removed = sk.trim(first, vertical, [0, 5])
    assert not removed
    link, = second["constraints"]
    assert link["id"] == first["constraints"][0]["id"]
    assert set(link["refs"]) == {sk.endpoints(second, ref)[1] for ref in (horizontal, vertical)}
    assert sk.solve(second).success


def test_trim_keeps_tangency_only_on_piece_containing_contact(draft):
    arc = sk.add_arc(draft, [0, 0], 10, 0, math.pi)
    tangent = sk.add_line(draft, [-10, -1], [-10, 12], auto=False)
    constraint = sk.add_constraint(draft, "tangent", [arc, tangent])
    for x in (-5, 5):
        sk.add_line(draft, [x, -10], [x, 10], auto=False)
    candidate, _, removed = sk.trim(draft, arc, [0, 10])
    assert not removed
    retained, = [c for c in candidate["constraints"] if c["kind"] == "tangent"]
    assert retained["id"] == constraint["id"] and retained["refs"][0] != arc
    assert sk.solve(candidate).success
