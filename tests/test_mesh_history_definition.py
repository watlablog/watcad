"""Phase 0: the update decision does not prove compatibility or generate grids."""
from dataclasses import replace

import pytest

from watcad.sim.mesh_history.definition import (
    FaceSide, MeshDefinition, Operation, OriginalGrid, PreShareCache, SharedFace, update_action,
)


def beam():
    split = Operation("split", "Partition", ("end", "root"), ("A", "B", "a", "b"),
                      ("i",), parameters=(("ratio", "0.5"),))
    distribution = Operation("density", "Distribution", ("a",), ("pattern",))
    mapped = Operation("map", "Mapped Mesh", ("A", "pattern"), ("start",))
    left = Operation("first", "Sweep", ("i", "start"), ("end_grid",))
    right = Operation("next", "Sweep", ("i", "B", "end_grid"))
    extra = Operation("other", "Distribution", ("end",))
    face = SharedFace("i", "split", FaceSide("A", ("a",)), FaceSide("B", ("b",)),
                      uv_axes=(2, -1))
    return MeshDefinition("beam", 3, "shape", "HEX8", 5., (split, distribution, mapped, left, right, extra),
                          (face,), ("end", "root"))


def source_data(definition):
    # Unshared local coordinates. No geometrical match algorithm runs here.
    def grid(block, face, x):
        return OriginalGrid(block, face, ((x, 0., 0.), (x, 1., 0.), (x, 1., 1.), (x, 0., 1.)),
                            ("corner",) * 4, (1.,) * 4, ((0, 1, 2, 3),), 1)
    return PreShareCache(definition.grid_key, (grid("A", "a", 0.), grid("B", "b", 8e-8)))


def test_generation_dependencies_and_changes():
    d = beam()
    assert d.order == 1 and replace(d, element_type="HEX20").order == 2
    assert not d.issues()
    assert d.affected("root") == ("split", "density", "map", "first", "next")
    assert d.affected("density") == ("density", "map", "first", "next")
    assert d.affected("i") == ("density", "map", "first", "next")
    assert d.affected("end_grid") == ("next",)
    assert d.affected(d.id) == d.affected(d.shape_key) == tuple(op.id for op in d.operations)
    assert update_action(None, d) == "regenerate"
    assert update_action(d, d) == "reuse"


def test_dependency_diagnostics_are_attributed():
    d = beam()
    cycle = replace(d.operations[0], inputs=("end_grid",))
    bad = replace(d, operations=(cycle, *d.operations[1:]))
    issue, = bad.issues()
    assert issue.code == "generation_cycle" and {"split", "first"} <= set(issue.targets)
    from_future = replace(d.interfaces[0], left=FaceSide("A", ("end_grid",)))
    cycle_via_face, = replace(d, interfaces=(from_future,)).issues()
    assert cycle_via_face.code == "generation_cycle" and {"i", "first"} <= set(cycle_via_face.targets)
    issue, = replace(d, references=("end",)).issues()
    assert (issue.code, issue.targets) == ("unresolved_reference", ("split", "root"))
    # Isolate the ID collision from a partition's required interface inventory.
    duplicate = Operation("duplicate", "Mapped Mesh", outputs=("A",))
    issue, = replace(d, operations=(*d.operations, duplicate)).issues()
    assert (issue.code, issue.targets) == ("duplicate_id", ("duplicate", "A"))
    issue, = replace(d, interfaces=()).issues()
    assert (issue.code, issue.targets) == ("missing_interface", ("split", "i"))
    for invalid, reason in (
        (replace(d.interfaces[0], left=FaceSide("A", ("lost",))), "unresolved_reference"),
        (replace(d.interfaces[0], source="first"), "invalid_interface_source"),
    ):
        issue, = replace(d, interfaces=(invalid,)).issues()
        assert issue.code == reason and "i" in issue.targets


def test_closed_o_grid_adjacency_is_not_a_dependency_cycle():
    blocks = ("a", "b", "c", "d")
    sides = tuple(face for b in blocks for face in (b + "-in", b + "-out"))
    faces = tuple(SharedFace(f"i{i}", "ring", FaceSide(a, (a + "-out",)),
                             FaceSide(b, (b + "-in",)))
                  for i, (a, b) in enumerate(zip(blocks, blocks[1:] + blocks[:1])))
    ring = Operation("ring", "O-Grid", outputs=blocks + sides,
                     required_interfaces=tuple(f.id for f in faces))
    sweeps = tuple(Operation("sweep-" + b, "Sweep", (b,)) for b in blocks)
    d = replace(beam(), operations=(ring, *sweeps), interfaces=faces)
    assert d.issues() == ()
    assert d.affected("i3") == tuple(op.id for op in sweeps)


@pytest.mark.parametrize("change", [
    dict(mode="check_only"), dict(reference="right"), dict(uv_axes=(-2, -1)),
    dict(left=FaceSide("A", ("a",), ((0., .5, 0., 1.),))),
])
def test_affecting_grid_requires_regeneration(change):
    d = beam()
    target = replace(d, revision=4, interfaces=(replace(d.interfaces[0], **change),))
    assert d.grid_key != target.grid_key
    assert update_action(d, target, source_data(d)) == "regenerate"
    assert update_action(d, target, source_data(target)) == "regenerate"


def test_tighter_tolerance_uses_old_distance_only_before_sharing():
    d = beam()
    face, = d.interfaces
    strict = replace(face, absolute_mm=5e-8)
    target = replace(d, revision=4, interfaces=(strict,))
    cache = source_data(d)
    assert d.key != target.key and d.grid_key == target.grid_key
    assert strict.limit_mm(1.) < 8e-8 <= face.limit_mm(1.)
    assert face.limit_mm(.01) == pytest.approx(1e-8)
    assert update_action(d, target, cache) == "recheck"
    assert update_action(d, target) == "regenerate"
    relative = replace(d, interfaces=(replace(face, relative_limit=1e-8),))
    assert update_action(d, relative, cache) == "recheck"
    assert update_action(d, replace(target, shape_key="longer"), cache) == "regenerate"
    split = replace(d.operations[0], revision=2)
    assert update_action(d, replace(target, operations=(split, *d.operations[1:])), cache) == "regenerate"


def test_recheck_rejects_missing_stale_or_incomplete_original_grids():
    d = beam()
    target = replace(d, interfaces=(replace(d.interfaces[0], absolute_mm=5e-8),))
    cache = source_data(d)
    a, b = cache.grids
    # A list of final representative coordinates contains neither side's source data.
    assert update_action(d, target, a.points_mm) == "regenerate"
    for missing in (
        replace(cache, grid_key="old"), replace(cache, grids=(a,)), replace(cache, grids=(a, a)),
        replace(cache, grids=(a, replace(b, points_mm=()))),
        replace(cache, grids=(a, replace(b, orientation=0))),
        replace(cache, grids=(a, replace(b, roles=("midside",) * 4))),
        replace(cache, grids=(a, replace(b, min_edge_mm=(0.,) * 4))),
        replace(cache, grids=(a, replace(b, facets=((0, 2, 3, 4),)))),
    ):
        assert update_action(d, target, missing) == "regenerate"


@pytest.mark.parametrize("bad", [
    dict(relative_limit=-1.), dict(absolute_mm=float("nan")), dict(uv_axes=(1, -1)),
    dict(mode="disabled"), dict(reference="missing"),
])
def test_invalid_interface_parameters(bad):
    with pytest.raises(ValueError):
        replace(beam().interfaces[0], **bad)
