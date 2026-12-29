"""Exact BRep end conditions, independent of UI or stored document defaults."""

import math

import pytest

from watcad import _watcad_native as native
from watcad.document import circle, rectangle


def plane(z, slope=0.):
    scale = math.hypot(1., slope)
    return dict(isolated=dict(o=[0., 0., z], u=[1./scale, 0., slope/scale], v=[0., 1., 0.]))


def limit(length=5., **options):
    return dict(length=length, through_all=False) | options


def sweep(feature_id=2, profile=None, *, body=0, support=None, kind="Pad", **options):
    entities = profile or [rectangle(0, 0, 20, 10)]
    sketch = dict(id=feature_id - 1, body_id=body, support=support or {"plane": "XY"},
                  entities=[dict(e, id=i) for i, e in enumerate(entities, start=1)])
    return dict(id=feature_id, kind=kind, body_id=body, sketch=sketch,
                reverse=False, length=10., through_all=False) | options


def replay(*steps):
    return native.evaluate_document(list(steps), [f["sketch"] for f in steps if "sketch" in f])


@pytest.mark.parametrize("reverse, low, high", [(False, -5., 10.), (True, -10., 5.)])
def test_both_lengths_keep_one_wall_per_edge_and_both_cap_roles(reverse, low, high):
    feature = sweep(reverse=reverse, second_limit=limit())
    result = replay(feature)
    body = result["bodies"][0]
    assert result["resolved_limits"] == {}
    assert body["metrics"]["volume"] == pytest.approx(3000.)
    assert body["metrics"]["face_count"] == 6
    caps = {f["role"]: f["frame"]["o"][2] for f in body["faces"] if f["role"] in (1, 2)}
    assert caps == pytest.approx({1: high if reverse else low, 2: low if reverse else high})


@pytest.mark.parametrize("profile, area", [([rectangle(0, 0, 20, 10)], 200.),
                                           ([circle(10, 5, 8)], 16*math.pi)])
def test_two_tilted_planes_trim_profile_and_preserve_later_support(profile, area):
    # z_top = 10 + x/4, z_bottom = -3 - x/10. Mean height at x = 10.
    feature = sweep(profile=profile, limit_plane=plane(10., .25),
                    second_limit=limit(limit_plane=plane(-3., -.1)))
    result = replay(feature)
    body = result["bodies"][0]
    assert result["resolved_limits"] == {2: {"first": plane(10., .25)["isolated"],
                                             "second": plane(-3., -.1)["isolated"]}}
    assert body["metrics"]["volume"] == pytest.approx(16.5*area)
    assert body["metrics"]["valid"] and body["metrics"]["manifold"]
    assert all(f["role"] and f["feature"] == 2 for f in body["faces"])
    for role, height, slope in [(1, -3., -.1), (2, 10., .25)]:
        profile = sweep(4, body=3, support={"feature": 2, "role": role})
        pos = replay(feature, profile)["frames"][3]["o"]
        assert pos[2] == pytest.approx(height + slope*pos[0])


def test_oblique_direction_to_plane_and_origin_limit():
    pad = sweep(direction_ref=dict(kind="isolated", o=[0, 0, 0], d=[1, 0, 1]),
                support=plane(-4.), limit_plane=plane(6., .2), second_limit=limit(2**.5))
    # z = -4 + t, x = x0 + t. Intersection at t = (10 + .2*x0)/.8.
    metrics = replay(pad)["bodies"][0]["metrics"]
    assert metrics["volume"] == pytest.approx(200*(15 + 1))
    pad["limit_plane"] = {"plane": "XY"}
    metrics = replay(pad)["bodies"][0]["metrics"]
    assert metrics["volume"] == pytest.approx(200*5)
    assert metrics["bounds"][1] == pytest.approx([24., 10., 0.])


def test_reference_follows_another_body_before_subsequent_feature():
    base = sweep()
    target = sweep(4, body=7, limit_plane={"feature": 2, "role": 2})
    slot = sweep(6, [rectangle(8, -2, 4, 14)], kind="Pocket", support={"feature": 2, "role": 2}, length=1.)
    for length in (10., 17.):
        base["length"] = length
        result = replay(base, target, slot)
        assert result["bodies"][7]["metrics"]["volume"] == pytest.approx(200*length)
        assert result["resolved_limits"][4]["first"]["o"][2] == pytest.approx(length)
    # The same face cannot be picked for a new feature after it splits.
    with pytest.raises(RuntimeError, match="First Limit: .*ambiguous"):
        replay(base, slot, sweep(8, body=7, limit_plane=target["limit_plane"]))


@pytest.mark.parametrize("first, second, depth", [
    (limit(through_all=True), limit(through_all=True), 15.),
    (limit(through_all=True), limit(3.), 8.),
    (limit(2.), limit(through_all=True), 12.),
    (limit(limit_plane=plane(-3., .1)), limit(limit_plane=plane(5., .25)), 9.5),
])
def test_pocket_limits_are_independent(first, second, depth):
    stock = sweep(second_limit=limit())
    cut = sweep(4, [circle(10, 5, 4)], kind="Pocket", second_limit=second, **first)
    body = replay(stock, cut)["bodies"][0]
    assert body["metrics"]["volume"] == pytest.approx(3000 - depth*4*math.pi)
    assert body["metrics"]["valid"] and body["metrics"]["manifold"]


def test_pattern_rotates_resolved_limits_about_the_axis():
    seed = sweep(profile=[rectangle(8, -2, 4, 4)], limit_plane=plane(5., .25),
                 second_limit=limit(limit_plane=plane(-3., -.1)))
    pattern = dict(id=3, kind="CircularPattern", seed_id=2, instances=4, angles=[0., 90., 180., 270.],
                   reverse=False, axis_ref={"kind": "global", "axis": "Z"})
    body = replay(seed, pattern)["bodies"][0]
    assert body["metrics"]["volume"] == pytest.approx(4*16*11.5)
    assert body["metrics"]["solid_count"] == 4
    roles = {f["role"] for f in body["faces"] if f["feature"] == 3}
    assert all((role << 9 | index) in roles for index in (1, 2, 3) for role in (1, 2))


@pytest.mark.parametrize("options, message", [
    (dict(limit_plane={"plane": "YZ"}), "First Limit: .*parallel"),
    (dict(limit_plane=plane(-5.)), "First Limit: .*opposite"),
    (dict(limit_plane=plane(0.)), "First Limit: .*touches"),
    (dict(second_limit=limit(limit_plane=plane(4.))), "Second Limit: .*opposite"),
    (dict(second_limit=limit(length=0.)), "Second Limit: .*positive length"),
    (dict(through_all=True), "First Limit: Through All"),
    (dict(second_limit=limit(through_all=True)), "Second Limit: Through All"),
    (dict(kind="Pocket", negative=True, body=7, second_limit=limit(through_all=True)), "Second Limit: Through All"),
    (dict(limit_plane={"feature": 4, "role": 2}), "First Limit: .*missing"),
])
def test_invalid_limit_reports_side(options, message):
    with pytest.raises(RuntimeError, match=message):
        replay(sweep(**options))


@pytest.mark.parametrize("profile", [
    [circle(0, 0, 10)],
    [dict(kind="arc", center=[0., 0.], radius=5., start=math.pi/2, end=3*math.pi/2),
     dict(kind="line", points=[[0., -5.], [0., 5.]])],
])
def test_plane_crossing_between_curve_endpoints_is_rejected(profile):
    with pytest.raises(RuntimeError, match="First Limit: .*crosses"):
        replay(sweep(profile=profile, limit_plane=plane(4., 1.)))
