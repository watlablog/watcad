"""Synthetic incidence and shared DOF records, without a mesh generator."""
from dataclasses import replace

import pytest

from watcad.sim.mesh_history.definition import FaceSide, SharedFace
from watcad.sim.mesh_history.topology import (
    Element, ElementGroup, InterfaceCheck, MeshTopology, OrientedFace, SideInventory,
)


def beam_topology():
    # Two unit cubes, sharing exactly four nodes at x = 1.
    a = Element("e1", "A", "steel", tuple(range(8)))
    b = Element("e2", "B", "steel", (1, 8, 9, 2, 5, 10, 11, 6))
    points = ((0., 0., 0.), (1., 0., 0.), (1., 1., 0.), (0., 1., 0.),
              (0., 0., 1.), (1., 0., 1.), (1., 1., 1.), (0., 1., 1.),
              (2., 0., 0.), (2., 1., 0.), (2., 0., 1.), (2., 1., 1.))
    left = OrientedFace(a.id, 3, (1, 2, 6, 5), virtual="a")
    right = OrientedFace(b.id, 5, (2, 1, 5, 6), virtual="b")
    clamp = OrientedFace(a.id, 5, (3, 0, 4, 7), cad="fixed")
    load = OrientedFace(b.id, 3, (8, 9, 11, 10), cad="loaded")
    free = tuple(OrientedFace(e.id, local, tuple(e.nodes[i] for i in slots), cad="outer")
                 for e in (a, b) for local, slots in (
                     (0, (0, 3, 2, 1)), (1, (4, 5, 6, 7)),
                     (2, (0, 1, 5, 4)), (4, (2, 3, 7, 6))))
    inventory = (SideInventory("i", "split", "A", "a", (("e1", 3),)),
                 SideInventory("i", "split", "B", "b", (("e2", 5),)))
    check = InterfaceCheck("i", True, ((left.key, right.key),), 0., 0.)
    return MeshTopology(points, (ElementGroup("HEX8", (a, b)),),
                        (left, right, clamp, load, *free), (check,), inventory)


def test_shared_equations_and_one_component():
    mesh = beam_topology()
    interface = SharedFace("i", "split", FaceSide("A", ("a",)), FaceSide("B", ("b",)))
    assert mesh.issues((interface,)) == ()
    a, b = mesh.groups[0].elements
    assert a.block != b.block and a.region == b.region
    assert mesh.components() == (("e1", "e2"),)
    assert mesh.dof_count == 36
    assert set(a.dofs) | set(b.dofs) == set(range(36))
    assert set(a.dofs) & set(b.dofs) == {3*i+j for i in (1, 2, 5, 6) for j in range(3)}
    assert mesh.representatives("i") == tuple((i, mesh.points[i]) for i in (1, 2, 5, 6))


def test_shared_face_requires_every_declared_side_and_reciprocal_pair():
    mesh = beam_topology()
    check, = mesh.interfaces
    spec = SharedFace("i", "split", FaceSide("A", ("a",)), FaceSide("B", ("b",)))
    for bad, reason in (
        (replace(mesh, interfaces=()), "missing_interface"),
        (replace(mesh, interfaces=(replace(check, compatible=False),)), "incompatible_interface"),
        (replace(mesh, interfaces=(replace(check, max_movement_mm=None),)), "incompatible_interface"),
        (replace(mesh, interfaces=(replace(check, max_movement_mm=1.),)), "incompatible_interface"),
        (replace(mesh, interfaces=(replace(check, pairs=check.pairs * 2),)), "invalid_face_pair"),
        (replace(mesh, faces=mesh.faces[1:]), "invalid_face_pair"),
        (replace(mesh, faces=(replace(mesh.faces[0], local=1), *mesh.faces[1:])), "invalid_face_record"),
    ):
        assert reason in {d.code for d in bad.issues((spec,))}
    missing = replace(spec, right=FaceSide("B", ("b", "extra")))
    assert "interface_coverage" in {d.code for d in mesh.issues((missing,))}


def test_hex20_shared_face_checks_the_corresponding_edge_for_each_midside():
    # Connectivity only. No geometric or numerical quality claim is made.
    a = Element("a", "body", "steel", tuple(range(20)))
    b = Element("b", "body", "steel", (1, 20, 21, 2, 5, 22, 23, 6, 24, 25, 26, 9,
                                      27, 28, 29, 13, 17, 30, 31, 18))
    mesh = MeshTopology(((0., 0., 0.),) * 32, (ElementGroup("HEX20", (a, b)),))
    assert mesh.issues((), complete=False) == ()
    assert sum(d.code == "missing_boundary_face" for d in mesh.issues(())) == 10
    assert mesh.components() == (("a", "b"),)
    swapped = replace(b, nodes=tuple(13 if i == 9 else 9 if i == 13 else i for i in b.nodes))
    wrong = replace(mesh, groups=(ElementGroup("HEX20", (a, swapped)),))
    assert "incompatible_face" in {d.code for d in wrong.issues(())}


@pytest.mark.parametrize("share", [0, 1, 2])
def test_neither_coordinate_coincidence_nor_a_point_or_edge_is_a_join(share):
    mesh = beam_topology()
    a, b = mesh.groups[0].elements
    points = list(mesh.points)
    nodes = list(b.nodes)
    for i in (0, 3, 4, 7)[share:]:
        points.append(points[nodes[i]])
        nodes[i] = len(points)-1
    group = ElementGroup("HEX8", (a, replace(b, nodes=tuple(nodes))))
    separate = MeshTopology(tuple(points), (group,))
    assert separate.components() == (("e1",), ("e2",))
    assert [d.code for d in separate.issues((), complete=False)] == (["unsupported_contact"] if share else [])


def test_unrecorded_split_and_incompatible_records_do_not_connect():
    mesh = beam_topology()
    check, = mesh.interfaces
    for checks in ((), (replace(check, compatible=False),), (replace(check, max_movement_mm=None),)):
        candidate = replace(mesh, interfaces=checks)
        assert candidate.components() == (("e1",), ("e2",))
        assert "missing_face_pair" in {d.code for d in candidate.issues(())}


def test_ordinary_internal_faces_use_compatible_shape_functions_and_orientation():
    a = Element("a", "body", "steel", (0, 1, 2, 3))
    b = Element("b", "body", "alloy", (0, 2, 1, 4))
    points = ((0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.), (0., 0., -1.))
    mesh = MeshTopology(points, (ElementGroup("TET4", (a, b)),))
    assert mesh.components() == (("a", "b"),)
    assert mesh.issues((), complete=False) == ()
    inverted = replace(b, nodes=(0, 1, 2, 4))
    wrong = replace(mesh, groups=(ElementGroup("TET4", (a, inverted)),))
    assert "incompatible_face" in {d.code for d in wrong.issues(())}
    quadratic = replace(b, nodes=b.nodes + tuple(range(5, 11)))
    mixed = MeshTopology(points + points + (points[0],),
                         (ElementGroup("TET4", (a,)), ElementGroup("TET10", (quadratic,))))
    assert "incompatible_face" in {d.code for d in mixed.issues(())}


def test_unsupported_group_and_duplicate_volume():
    mesh = beam_topology()
    group, = mesh.groups
    unsupported = replace(mesh, groups=(replace(group, element_type="WEDGE6"),))
    assert "unsupported_element" in {d.code for d in unsupported.issues(())}
    copy = replace(group.elements[0], id="clone")
    duplicate = replace(mesh, groups=(replace(group, elements=group.elements + (copy,)),))
    assert "duplicate_element" in {d.code for d in duplicate.issues(())}
