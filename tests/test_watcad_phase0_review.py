"""Phase 0 review reproductions from synthetic mesh and inspection records."""
from dataclasses import replace
import json

import pytest

from watcad.sim.mesh_history import codec
from watcad.sim.mesh_history.diagnostics import fingerprint
from watcad.sim.mesh_history.quality import InterfaceMeasurement
from watcad.sim.mesh_history.state import MeshState
from watcad.sim.mesh_history.topology import (
    Element, ElementGroup, InterfaceCheck, MeshTopology, OrientedFace, SideInventory,
)

from test_mesh_history_case_review import ready_tets
from test_mesh_history_state import TEST_SUPPORT, candidate, solved
from test_mesh_history_topology import beam_topology


@pytest.mark.parametrize("missing", [("b", 3), ("b", 2), ("a", 1)])
def test_boundary_inventory_cannot_lose_a_loaded_free_or_fixed_triangle(missing):
    state = ready_tets()
    old = state.snapshot.committed
    top = old.topology
    damaged = replace(top, faces=tuple(face for face in top.faces if face.key != missing))
    quality = replace(old.quality, run=state.begin(), topology_key=fingerprint(damaged), max_face_error=.01)
    assert not state.finish(replace(old, topology=damaged, quality=quality))
    assert state.begin_analysis("load") is None
    assert state.snapshot.committed is old
    assert any(d.code == "missing_boundary_face" and d.targets == (missing[0], str(missing[1]))
               for d in state.snapshot.diagnostics)


def test_malformed_candidate_does_not_prevent_recovery_of_previous_mesh_and_result():
    state = solved()
    old = state.snapshot
    top = old.committed.topology
    bad = replace(top, points=((0., 0.), *top.points[1:]))
    assert not state.finish(candidate(state, state.begin(), bad))
    restored = codec.loads(codec.dumps(state.snapshot))
    assert restored.pending and restored.candidate is None
    assert restored.diagnostics[0].code == "invalid_coordinates"
    assert restored.committed == old.committed and restored.results == old.results
    assert MeshState(restored).current_result("load") is None
    # The reader must still reject a malformed payload.
    raw = json.loads(codec.dumps(restored))
    raw["snapshot"]["committed"]["topology"]["points"][0].pop()
    with pytest.raises(ValueError):
        codec.loads(json.dumps(raw))


def four_bricks(partial=False):
    # Two columns, each with two cells along y. Only y=2 on the right
    # gets new node IDs in the partial model, opening half the interface.
    points = {}
    cells, faces = [], []
    slots = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
    for x, block in enumerate(("A", "B")):
        for y in (0, 1):
            nodes = []
            for z in (0, 1):
                for u, v in ((x, y), (x+1, y), (x+1, y+1), (x, y+1)):
                    split = partial and x == 1 and u == 1 and v == 2
                    nodes.append(points.setdefault((u, v, z, split), len(points)))
            element = f"{block}{y}"
            cells.append(Element(element, block, "steel", tuple(nodes)))
            for local, indices in enumerate(slots):
                if local == (4 if y == 0 else 2):
                    continue
                corners = tuple(nodes[i] for i in indices)
                if local == (3 if x == 0 else 5):
                    if not partial or y == 0:
                        faces.append(OrientedFace(element, local, corners, virtual=block.lower()))
                else:
                    cad = {5: "fixed", 3: "loaded"}.get(local, "outer")
                    faces.append(OrientedFace(element, local, corners, cad=cad))
    pairs = ((("A0", 3), ("B0", 5)), (("A1", 3), ("B1", 5)))
    inventory = (SideInventory("i", "split", "A", "a", (("A0", 3), ("A1", 3))),
                 SideInventory("i", "split", "B", "b", (("B0", 5), ("B1", 5))))
    check = InterfaceCheck("i", True, pairs[:1] if partial else pairs, 0., 0.)
    return MeshTopology(tuple(key[:3] for key in points), (ElementGroup("HEX8", tuple(cells)),),
                        tuple(faces), (check,), inventory)


def test_same_face_names_and_a_global_path_do_not_prove_complete_sharing():
    state = solved()
    full = four_bricks()
    assert full.dof_count == 54
    assert state.finish(candidate(state, state.begin(), full))
    assert state.decision("load", TEST_SUPPORT).eligible
    partial = four_bricks(partial=True)
    assert partial.dof_count == 60
    assert partial.components() == full.components()
    assert sum(bool(f.cad) for f in partial.faces) == 16
    assert not state.finish(candidate(state, state.begin(), partial))
    assert state.begin_analysis("load", TEST_SUPPORT) is None
    assert state.snapshot.committed.topology == full
    targets = {d.targets for d in state.snapshot.diagnostics if d.code == "interface_coverage"}
    assert targets == {("i", "A", "A1", "3"), ("i", "B", "B1", "5")}
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot


def test_final_movement_is_bounded_relative_to_local_edge():
    state = solved()
    mesh = beam_topology()
    check = replace(mesh.interfaces[0], max_movement_mm=8e-8, max_movement_over_local_edge=8e-6)
    moved = replace(mesh, interfaces=(check,))
    original = (InterfaceMeasurement("i", 8e-9, 8e-7),)
    assert not state.finish(candidate(state, state.begin(), moved, measurements=original))
    assert "incompatible_interface" in {d.code for d in state.snapshot.diagnostics}
    assert state.current_result("load") is None


@pytest.mark.parametrize("index", [0, 1])
def test_inventory_on_each_side_is_independent_of_matching(index):
    state = solved()
    mesh = four_bricks()
    side = mesh.inventory[index]
    for changed in (replace(side, facets=side.facets[:1]),
                    replace(side, facets=side.facets + side.facets[:1]),
                    replace(side, source="different"),
                    replace(side, bounds=(0., .5, 0., 1.))):
        inventory = list(mesh.inventory)
        inventory[index] = changed
        invalid = replace(mesh, inventory=tuple(inventory))
        assert not state.finish(candidate(state, state.begin(), invalid))
        assert {d.code for d in state.snapshot.diagnostics} == {"interface_coverage"}
        assert state.begin_analysis("load", TEST_SUPPORT) is None
    missing = replace(mesh, faces=tuple(f for f in mesh.faces if f.key != side.facets[1]))
    assert not state.finish(candidate(state, state.begin(), missing))
    addresses = [d.targets for d in state.snapshot.diagnostics if d.code == "interface_coverage"]
    assert addresses == [("i", side.block, side.facets[1][0], str(side.facets[1][1]))]


def test_mislabelled_open_interface_cannot_pass_as_two_cad_faces():
    state = solved()
    mesh = four_bricks(partial=True)
    # Every exposed facet now has a CAD label. Only the independent generator
    # inventory identifies the missing pair.
    nodes = {cell.id: cell.nodes for cell in mesh.groups[0].elements}
    left = OrientedFace("A1", 3, tuple(nodes["A1"][i] for i in (1, 2, 6, 5)), cad="outer")
    right = OrientedFace("B1", 5, tuple(nodes["B1"][i] for i in (3, 0, 4, 7)), cad="outer")
    damaged = replace(mesh, faces=(*mesh.faces, left, right))
    assert not state.finish(candidate(state, state.begin(), damaged))
    assert {d.code for d in state.snapshot.diagnostics} == {"interface_coverage"}


def test_partition_patch_range_and_origin_must_be_preserved():
    state = solved()
    d = state.snapshot.definition
    spec, = d.interfaces
    extent = (.25, .75, 0., 1.)
    spec = replace(spec, left=replace(spec.left, ranges=(extent,)))
    state.edit(replace(d, interfaces=(spec,)))
    top = beam_topology()
    assert not state.finish(candidate(state, state.begin(), top))
    assert state.snapshot.diagnostics[0].code == "interface_coverage"
    a, b = top.inventory
    top = replace(top, inventory=(replace(a, bounds=extent), b))
    assert state.finish(candidate(state, state.begin(), top))
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot


def test_recheck_keeps_original_measurements_but_reassesses_representative_motion():
    from test_mesh_history_definition import source_data

    state = solved()
    base = state.snapshot
    cache = source_data(base.definition)
    top = base.committed.topology
    spec, = base.definition.interfaces
    state.edit(replace(base.definition, interfaces=(replace(spec, relative_limit=5e-7),)))
    for ratio, valid in ((None, False), (8e-7, False), (5e-7, True)):
        run = state.begin(cache)
        assert run.action == "recheck"
        check = replace(top.interfaces[0], max_movement_mm=5e-8, max_movement_over_local_edge=ratio)
        changed = replace(top, interfaces=(check,))
        assert state.finish(candidate(state, run, changed)) is valid
        restored = codec.loads(codec.dumps(state.snapshot))
        record = restored.committed if valid else restored.candidate
        assert record.quality.measurements == base.committed.quality.measurements
        assert record.topology.interfaces[0].max_movement_over_local_edge == ratio
        assert (MeshState(restored).current_result("load") is not None) is valid
        assert restored.results == base.results


def test_unmeasured_motion_is_not_zero_and_old_checks_are_not_current():
    state = solved()
    top = beam_topology()
    check, = top.interfaces
    missing = replace(top, interfaces=(replace(check, max_movement_over_local_edge=None),))
    assert not state.finish(candidate(state, state.begin(), missing))
    assert not state.finish(candidate(state, state.begin(), top, criteria_version=1))
    assert state.snapshot.diagnostics[0].code == "stale_inspection"
    assert state.finish(candidate(state, state.begin(), top))
    assert state.current_result("load")
    raw = json.loads(codec.dumps(state.snapshot))
    del raw["snapshot"]["committed"]["topology"]["interfaces"][0]["max_movement_over_local_edge"]
    with pytest.raises(ValueError, match="Invalid fields"):
        codec.loads(json.dumps(raw))


def test_invalid_duplicate_id_cannot_change_the_original_cell_type():
    state = ready_tets()
    top = state.snapshot.committed.topology
    duplicate = Element("a", "block", "A", tuple(range(8)))
    changed = replace(top, groups=(*top.groups, ElementGroup("HEX8", (duplicate,))))
    assert "invalid_element_record" in {issue.code for issue in changed.issues(())}
