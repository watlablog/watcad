"""Rigid Product constraints, signatures and retained poses without a Qt session."""

from copy import deepcopy
import json
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from watcad.assembly import (AssemblyError, IDENTITY, capture_lock, compose, inverse, matrix,
                             owner, solve_product, validate_constraint, world_poses)
from watcad.assemblyrefs import make_target, resolve_target, target_index
from watcad.document import PartDocument, circle, evaluate, sample_document
from watcad.product import ProductDocument


def pose(x=0, y=0, z=0, axis="z", angle=0):
    return [float(x), float(y), float(z), *Rotation.from_euler(axis, angle, degrees=True).as_quat().tolist()]


def node(doc, position=None, parent="root", kind="Part"):
    return doc.add_node(kind, parent, pose=position)["id"]


def partdoc(part):
    return part, evaluate(part), IDENTITY


def target(parts, ident, kind, index, mode="auto", path=()):
    return make_target(ident, path, parts[ident, path][1], kind, index, mode=mode)


def fixed(doc, component, parent="root"):
    return doc.add_constraint("Fix", [dict(node=component)], parent=parent)


def pin_document():
    doc = PartDocument()
    shaft = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 5.7)])
    doc.add_feature("Pad", shaft["id"], length=20)
    shoulder = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 10)])
    doc.add_feature("Pad", shoulder["id"], length=4)
    return doc


@pytest.fixture(scope="module")
def models():
    return partdoc(sample_document()), partdoc(pin_document())


def test_plate_and_bolt_dofs_angle_and_part_update(models):
    plate, pin = models
    doc = ProductDocument()
    wall = node(doc)
    fastener = node(doc, pose(40, 0, 17))
    parts = {(wall, ()): plate, (fastener, ()): pin}
    fixed(doc, wall)
    doc.add_constraint("Coincidence", [target(parts, wall, "face", 6), target(parts, fastener, "face", 0)])
    current, warnings, dof = solve_product(doc, parts)
    assert not warnings and dof == {wall: 0, fastener: 2}
    assert current.node(fastener)["pose"][:3] == pytest.approx([10, 10, 17])
    assert doc.pending and not doc.applied
    current.add_constraint("Contact", [target(parts, wall, "face", 5), target(parts, fastener, "face", 4)])
    current, warnings, dof = solve_product(current, parts)
    assert not warnings and dof[fastener] == 1
    result = matrix(current.node(fastener)["pose"])
    assert result[:3, 2] == pytest.approx([0, 0, -1], abs=1.e-6)
    assert result[:3, 3] == pytest.approx([10, 10, 14], abs=1.e-5)
    current.add_constraint("Angle", [target(parts, wall, "plane", "YZ"),
                                     target(parts, fastener, "plane", "YZ")], value=30.)
    current, warnings, dof = solve_product(current, parts)
    assert not warnings and dof[fastener] == 0
    assert matrix(current.node(fastener)["pose"])[0, 0] == pytest.approx(math.cos(math.radians(30)))
    assert not current.pending and current.constraints == current.applied
    assert json.loads(json.dumps(current.constraints)) == current.constraints
    current.validate()

    edited = plate[0].clone()
    edited.features[0]["length"] = 15
    parts[wall, ()] = partdoc(edited)
    updated, warnings, dof = solve_product(current, parts)
    assert not warnings and dof[fastener] == 0
    assert updated.node(fastener)["pose"][:3] == pytest.approx([10, 10, 19], abs=1.e-5)
    assert current.node(fastener)["pose"][2] == pytest.approx(14.)


def test_four_occurrences_share_a_part_but_follow_independent_holes(models):
    plate, pin = models
    doc = ProductDocument()
    wall = node(doc)
    fixed(doc, wall)
    parts = {(wall, ()): plate}
    bolts = []
    for index in range(6, 10):
        bolt = node(doc, pose(axis="x", angle=180))
        bolts.append(bolt)
        parts[bolt, ()] = pin
        doc.add_constraint("Coincidence", [target(parts, wall, "face", index), target(parts, bolt, "face", 0)])
        doc.add_constraint("Contact", [target(parts, wall, "face", 5), target(parts, bolt, "face", 4)])
    current, warnings, dof = solve_product(doc, parts)
    assert not warnings
    for i, (x, y) in zip(bolts, [(10, 10), (10, 50), (90, 10), (90, 50)], strict=True):
        assert current.node(i)["pose"][:3] == pytest.approx([x, y, 14])
        assert dof[i] == 1
    assert current == solve_product(current, parts)[0]


def test_target_capture_and_resolve(models):
    doc = ProductDocument()
    child = node(doc, kind="Product")
    key = child, ("sub", "inner")
    parts = {key: (*models[0][:2], pose(5, 2, 3, angle=90))}
    ref = target(parts, child, "edge", 17, path=key[1])
    g = resolve_target(ref, parts)
    assert g["kind"] == "line"
    assert abs(g["direction"][2]) == pytest.approx(1)
    assert g["origin"] == pytest.approx([-45, 12, 13])
    assert resolve_target(dict(ref, mode="center"), parts)["kind"] == "point"
    assert target_index(parts[key][1], ref) == 17
    snapshot = deepcopy(parts[key][1])
    keys = list(snapshot["topology_keys"]["edge"])
    keys[17] = None
    snapshot["topology_keys"]["edge"] = keys
    with pytest.raises(ValueError, match="unique persistent"):
        make_target(child, [], snapshot, "edge", 17)
    with pytest.raises(ValueError):
        target_index(snapshot, ref)


@pytest.mark.parametrize("first,second,remaining", [
    (("point", 0), ("point", 2), 3),
    (("point", 0), ("edge", 8), 4),
    (("point", 0), ("plane", "XY"), 5),
    (("edge", 0), ("edge", 8), 2),
    (("edge", 0), ("plane", "XY"), 4),
    (("face", 5), ("face", 0), 3),
])
def test_coincidence_combinations(models, first, second, remaining):
    d = ProductDocument()
    a, b = node(d), node(d, pose(30, 12, 47))
    parts = {(i, ()): models[0] for i in (a, b)}
    fixed(d, a)
    d.add_constraint("Coincidence", [target(parts, a, *first), target(parts, b, *second)])
    out, messages, dof = solve_product(d, parts)
    assert out.node(a) == d.node(a)
    assert dof[b] == remaining and not messages


def test_nested_owner_rigid_transform_and_reversed_selection(models):
    doc = ProductDocument()
    branch = node(doc, pose(50, 12, 5, angle=90), kind="Internal")
    a = node(doc, pose(10, 0, 0), parent=branch)
    b = node(doc)
    assert owner(doc, a) == branch and owner(doc, a, branch) == a
    parts = {(i, ()): models[0] for i in (a, b)}
    first = target(parts, a, "point", 0)
    second = target(parts, b, "point", 0)
    doc.add_constraint("Coincidence", [first, second])
    out, _, degrees = solve_product(doc, parts)
    assert out.node(branch) == doc.node(branch)
    assert out.node(a) == doc.node(a)
    world = world_poses(out)
    p = np.array([*resolve_target(first, parts)["origin"], 1.])
    assert matrix(world[a]) @ p == pytest.approx(matrix(world[b]) @ p)
    assert degrees[branch] == degrees[b] == 6
    assert matrix(compose(world[a], inverse(world[a]))) == pytest.approx(np.eye(4))
    with pytest.raises(AssemblyError):
        validate_constraint(doc, dict(kind="Coincidence", targets=[first, first]), parts)


def test_fix_together_and_pending_manipulation():
    d = ProductDocument()
    a, b = node(d), node(d, pose(10, 4, 0))
    lock = d.add_constraint("Fix Together", [dict(node=i) for i in (a, b)])
    capture_lock(d, lock)
    out, messages, dof = solve_product(d, {})
    assert not messages and dof[a] == dof[b] == 6
    fixed(out, a)
    changed, _, _ = solve_product(out, {}, applied=True, moved={a: pose(2, -1, 0, angle=90)})
    assert changed.pending and len(changed.applied) == 1
    assert changed.node(b)["pose"][:3] == pytest.approx([-2, 9, 0])
    fixed_doc, _, dof = solve_product(changed, {})
    assert dof[a] == dof[b] == 0
    moved, _, _ = solve_product(fixed_doc, {}, applied=True, moved={b: pose()})
    assert moved == fixed_doc


def test_signed_offset_conflict_redundancy_and_missing_target(models):
    d = ProductDocument()
    a, b = node(d), node(d, pose(0, 5, 12))
    parts = {(key, ()): models[0] for key in (a, b)}
    fixed(d, a)
    targets = [target(parts, i, "plane", "XY") for i in (a, b)]
    c = d.add_constraint("Offset", targets, value=-12.)
    good, _, dof = solve_product(d, parts)
    assert dof[b] == 3 and good.node(b)["pose"][2] == pytest.approx(-12)
    duplicate = good.add_constraint("Offset", targets, value=-12.)
    updated, warnings, _ = solve_product(good, parts)
    assert duplicate["id"] in warnings
    updated.constraint(duplicate["id"])["value"] = 23
    before = updated.clone()
    with pytest.raises(AssemblyError) as failure:
        solve_product(updated, parts)
    assert set(failure.value.problems) <= {c["id"], duplicate["id"]}
    assert updated == before
    del parts[b, ()]
    with pytest.raises(AssemblyError, match="missing"):
        solve_product(good, parts)


def test_trimmed_faces_do_not_imply_infinite_contact(models):
    d = ProductDocument()
    a, b = node(d), node(d, pose(150, 0, 100))
    parts = {(key, ()): models[0] for key in (a, b)}
    fixed(d, a)
    contact = d.add_constraint("Contact", [target(parts, a, "face", 5), target(parts, b, "face", 4)])
    out, warnings, dof = solve_product(d, parts)
    assert contact["id"] in warnings and "overlap" in warnings[contact["id"]]
    assert dof[b] == 3 and out.node(b)["pose"][:3] == pytest.approx([150, 0, 10])



@pytest.mark.parametrize("mode,index,distance,remaining", [
    ("internal", 0, 0., 2), ("internal", 3, 2.15, 3),
    ("external", 0, 5.7, 3), ("external", 3, 7.85, 3),
])
def test_cylindrical_contacts(models, mode, index, distance, remaining):
    d = ProductDocument()
    a, b = node(d), node(d, pose(12, 0, 6))
    parts = {(key, ()): models[1] for key in (a, b)}
    fixed(d, a)
    d.add_constraint("Contact", [target(parts, a, "face", 0), target(parts, b, "face", index)], mode=mode)
    out, warnings, dof = solve_product(d, parts)
    assert not warnings and dof[b] == remaining
    assert out.node(b)["pose"][:3] == pytest.approx([distance, 0., 6.])


def test_plane_cylinder_contact_and_constrained_manipulation(models):
    d = ProductDocument()
    a, b = node(d), node(d, pose(-20, 30, -7))
    parts = {(a, ()): models[0], (b, ()): models[1]}
    fixed(d, a)
    c = d.add_constraint("Contact", [target(parts, b, "face", 0), target(parts, a, "face", 3)])
    out, warnings, dof = solve_product(d, parts)
    assert not warnings and dof[b] == 4
    assert out.node(b)["pose"][:3] == pytest.approx([-2.85, 30., -7.])
    moved, warnings, dof = solve_product(out, parts, applied=True, moved={b: pose(-10, 35, 14)})
    assert moved.node(b)["pose"][:3] == pytest.approx([-2.85, 35., 14.])
    assert "overlap" in warnings[c["id"]]


def sphere(radius):
    points = np.concatenate((np.eye(3), -np.eye(3))) * radius
    triangles = [[i, j, k] for i in (0, 3) for j in (1, 4) for k in (2, 5)]
    mesh = dict(points=points, triangles=triangles)
    face = dict(kind="sphere", radius=radius, center=[0., 0., 0.])
    value = dict(kind="Revolve", faces=[face], mesh=mesh, area=4*math.pi*radius**2)
    return None, dict(geometries={1: value}), IDENTITY


def test_sphere_surface_tangency(models):
    d = ProductDocument()
    a, b, c = node(d), node(d, pose(35, 12, 20)), node(d, pose(60, 12, 15))
    parts = {(a, ()): models[0], (b, ()): sphere(5), (c, ()): sphere(3)}
    fixed(d, a)
    d.add_constraint("Contact", [target(parts, b, "geometry", 1), target(parts, a, "face", 5)])
    d.add_constraint("Contact", [target(parts, b, "geometry", 1), target(parts, c, "geometry", 1)])
    out, warnings, dof = solve_product(d, parts)
    assert not warnings and dof[b] == 5 and dof[c] == 6
    assert out.node(b)["pose"][:3] == pytest.approx([35, 12, 15])
    assert out.node(c)["pose"][:3] == pytest.approx([43, 12, 15])


@pytest.mark.parametrize("first,second,remaining", [
    (("point", 0), ("point", 2), 5),
    (("point", 0), ("edge", 8), 5),
    (("point", 0), ("plane", "XY"), 5),
    (("edge", 0), ("edge", 8), 3),
    (("edge", 0), ("plane", "XY"), 4),
    (("face", 5), ("face", 0), 3),
])
def test_offset_combinations(models, first, second, remaining):
    d = ProductDocument()
    a, b = node(d), node(d, pose(30, 12, 47))
    parts = {(i, ()): models[0] for i in (a, b)}
    fixed(d, a)
    d.add_constraint("Offset", [target(parts, a, *first), target(parts, b, *second)], value=13.)
    out, messages, dof = solve_product(d, parts)
    assert out.node(a) == d.node(a)
    assert dof[b] == remaining and not messages


@pytest.mark.parametrize("mode,sector,dot,remaining", [
    ("parallel", 1, 0., 5), ("perpendicular", 1, 1., 4),
    ("angle", 1, .5, 5), ("angle", 2, -.5, 5), ("angle", 3, .5, 5), ("angle", 4, -.5, 5),
])
def test_line_plane_angle(models, mode, sector, dot, remaining):
    d = ProductDocument()
    a, b = node(d), node(d)
    parts = {(i, ()): models[0] for i in (a, b)}
    fixed(d, a)
    d.add_constraint("Angle", [target(parts, a, "plane", "XY"), target(parts, b, "edge", 0)],
                     mode=mode, value=30., sector=sector)
    out, messages, dof = solve_product(d, parts)
    assert matrix(out.node(b)["pose"])[2, 2] == pytest.approx(dot, abs=1.e-8)
    assert dof[b] == remaining and not messages


def test_surface_type_changes_and_reference_modes_are_checked(models):
    part = models[0]
    parts = {("plate", ()): part}
    ref = target(parts, "plate", "face", 6)
    assert ref["surface_type"] == "cylinder"
    assert resolve_target(dict(ref, mode="axis"), parts)["kind"] == "line"
    with pytest.raises(ValueError, match="surface type"):
        resolve_target(dict(ref, surface_type="plane"), parts)
    with pytest.raises(ValueError, match="center"):
        resolve_target(target(parts, "plate", "point", 0, "center"), parts)


def test_nested_solve_uses_new_child_transform_for_parent_mate(models):
    d = ProductDocument()
    carrier = node(d, pose(0, 0, 7), kind="Internal")
    stationary = node(d, parent=carrier)
    slider = node(d, parent=carrier)
    follower = node(d)
    parts = {(i, ()): models[0] for i in (stationary, slider, follower)}
    fixed(d, carrier)
    fixed(d, stationary, parent=carrier)
    d.add_constraint("Coincidence", [target(parts, i, "plane", "XY") for i in (slider, follower)])
    d.add_constraint("Offset", [target(parts, i, "plane", "XY") for i in (stationary, slider)],
                     parent=carrier, value=12.)
    out, warnings, dof = solve_product(d, parts)
    assert not warnings and dof[stationary] == 0 and dof[slider] == dof[follower] == 3
    assert out.node(slider)["pose"][2] == pytest.approx(12.)
    assert out.node(follower)["pose"][2] == pytest.approx(19.)
    out.validate()


def test_switch_angle_sector_and_keep_branch_on_repeated_update(models):
    d = ProductDocument()
    a, b = node(d), node(d, pose(angle=40.))
    parts = {(i, ()): models[0] for i in (a, b)}
    fixed(d, a)
    c = d.add_constraint("Angle", [target(parts, i, "plane", "YZ") for i in (a, b)], value=30.)
    for sector, expected in ((1, 30.), (3, -30.), (4, -150.), (2, 150.)):
        d.constraint(c["id"])["sector"] = sector
        d, _, _ = solve_product(d, parts)
        actual = matrix(d.node(b)["pose"])
        assert actual == pytest.approx(matrix(pose(angle=expected)))
        assert solve_product(d, parts)[0] == d


def test_pin_end_inside_hole_has_no_contact_patch(models):
    doc = ProductDocument()
    plate = node(doc)
    pin = node(doc, pose(10., 10., 30., axis="x", angle=180.))
    fixed(doc, plate)
    parts = {(plate, ()): models[0], (pin, ()): models[1]}
    contact = doc.add_constraint("Contact", [target(parts, plate, "face", 5), target(parts, pin, "face", 1)])
    _, warnings, _ = solve_product(doc, parts)
    assert "overlap" in warnings[contact["id"]]


def test_constraint_aware_drag_cannot_flip_pin_or_switch_angle_branch(models):
    d = ProductDocument()
    plate, pin = node(d), node(d)
    parts = {(plate, ()): models[0], (pin, ()): models[1]}
    fixed(d, plate)
    d.add_constraint("Coincidence", [target(parts, plate, "face", 6), target(parts, pin, "face", 0)])
    d, _, _ = solve_product(d, parts)
    # A large tilt can be satisfied at 180°, but cannot be reached along
    # the continuous motions allowed by alignment with the hole axis.
    d, _, _ = solve_product(d, parts, applied=True, moved={pin: pose(6, 9, 23, axis="x", angle=130)})
    assert matrix(d.node(pin)["pose"]) == pytest.approx(matrix(pose(10, 10, 23)), abs=1.e-8)
    d.add_constraint("Contact", [target(parts, plate, "face", 5), target(parts, pin, "face", 4)])
    d, _, _ = solve_product(d, parts)
    base = d.node(pin)["pose"]
    turn = compose(pose(angle=45), base)
    turn[:3] = base[:3]
    moved, _, _ = solve_product(d, parts, applied=True, moved={pin: turn})
    assert matrix(moved.node(pin)["pose"]) == pytest.approx(matrix(turn), abs=1.e-8)
    d.add_constraint("Angle", [target(parts, i, "plane", "YZ") for i in (plate, pin)], value=30.)
    d, _, dof = solve_product(d, parts)
    assert dof[pin] == 0
    for sign in (-1, 1):
        turn = compose(pose(angle=sign * 45), d.node(pin)["pose"])
        turn[:3] = d.node(pin)["pose"][:3]
        locked, _, _ = solve_product(d, parts, applied=True, moved={pin: turn})
        assert locked == d
