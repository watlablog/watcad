"""Changing a generated face address requires regeneration, even at equal counts."""
from dataclasses import replace

from watcad.sim.mesh_history import codec
from watcad.sim.mesh_history.state import MeshState

from test_mesh_history_definition import source_data
from test_mesh_history_state import TEST_SUPPORT, candidate, solved


def _rotate_left_cell(top):
    # A cyclic local renumbering moves the shared face from slot 3 to slot 2.
    # All physical points and the number of facets stay the same.
    group, = top.groups
    a, b = group.elements
    a = replace(a, nodes=(1, 2, 3, 0, 5, 6, 7, 4))
    new_local = (0, 1, 5, 2, 3, 4)
    caps = {0: (1, 0, 3, 2), 1: (5, 6, 7, 4)}
    faces = tuple(replace(f, local=new_local[f.local], nodes=caps.get(f.local, f.nodes))
                  if f.element == a.id else f for f in top.faces)
    left, right = top.inventory
    left = replace(left, facets=(("e1", 2),))
    check = replace(top.interfaces[0], pairs=((("e1", 2), ("e2", 5)),))
    return replace(top, groups=(replace(group, elements=(a, b)),), faces=faces,
                   inventory=(left, right), interfaces=(check,))


def test_same_count_replacement_fails_recheck_and_preserves_previous_result():
    state = solved()
    old = state.snapshot
    cache = source_data(old.definition)
    spec, = old.definition.interfaces
    state.edit(replace(old.definition, interfaces=(replace(spec, absolute_mm=9e-8),)))
    run = state.begin(cache)
    assert run.action == "recheck"
    proposal = candidate(state, run, _rotate_left_cell(old.committed.topology))
    assert proposal.issues() == ()
    assert not state.finish(proposal)
    assert {d.targets[:4] for d in state.snapshot.diagnostics if d.code == "original_inventory_changed"} == {
        ("i", "A", "e1", "3"), ("i", "A", "e1", "2")}
    restored = codec.loads(codec.dumps(state.snapshot))
    assert restored == state.snapshot
    assert restored.pending and restored.committed == old.committed and restored.results == old.results
    reopened = MeshState(restored)
    assert reopened.current_result("load") is None
    assert reopened.begin_analysis("load", TEST_SUPPORT) is None

    retry = reopened.begin(cache)
    assert retry.action == "recheck"
    assert reopened.finish(candidate(reopened, retry, old.committed.topology))
    assert reopened.current_result("load") == old.results[0]
    assert codec.loads(codec.dumps(reopened.snapshot)) == reopened.snapshot


def test_regeneration_can_replace_the_same_number_of_faces():
    state = solved()
    old = state.snapshot
    top = _rotate_left_cell(old.committed.topology)
    run = state.begin()
    assert run.action == "regenerate"
    assert state.finish(candidate(state, run, top))
    assert state.snapshot.committed.topology == top
    assert state.decision("load", TEST_SUPPORT).eligible
    assert state.current_result("load") is None and state.snapshot.results == old.results
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot
