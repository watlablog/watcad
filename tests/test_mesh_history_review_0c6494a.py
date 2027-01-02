"""Additional checks for watlablog/watcad, commit 0c6494a.

Run from a development checkout after placing this file in tests/:
    python -B -m pytest -q tests/test_mesh_history_review_0c6494a.py

Uses the project's own test helpers from that commit. All inspection data is
synthetic. No real CAD inspection, HEX solve, GUI or .watSim file is used.

The two controls should pass. The four negative tests specify safe behaviour.
Recheck must preserve the pre-match inventory even if the output provides a
self-consistent but incomplete replacement. Bad worker records must never
make the previous snapshot unreadable or authorize an unsupported rule.
"""
from dataclasses import replace

from watcad.sim.mesh_history import codec
from watcad.sim.mesh_history.definition import MeshDefinition, OriginalGrid, PreShareCache
from watcad.sim.mesh_history.diagnostics import fingerprint
from watcad.sim.mesh_history.quality import InterfaceMeasurement
from watcad.sim.mesh_history.state import MeshState, Snapshot
from watcad.sim.mesh_history.topology import OrientedFace

from test_mesh_history_case_review import STEEL, TET4_CASE, inspected_tet10, ready_tets
from test_mesh_history_definition import beam
from test_mesh_history_state import CASE, TEST_SUPPORT, candidate, solved
from test_watcad_phase0_review import four_bricks


def _grid(block):
    # Same two x=1 quads on both sides, before matching.
    points = tuple((1., float(y), float(z)) for y in range(3) for z in range(2))
    return OriginalGrid(block, block.lower(), points, ("corner",)*6, (1.,)*6,
                        ((0, 2, 3, 1), (2, 4, 5, 3)), 1 if block == "A" else -1)


def _recheck():
    definition = beam()
    state = MeshState(Snapshot(definition, (CASE,)))
    cache = PreShareCache(definition.grid_key, (_grid("A"), _grid("B")))
    assert cache.recoverable(definition)
    evidence = dict(source_digest=fingerprint(cache), volume_error=0., max_face_error=0.,
                    measurements=(InterfaceMeasurement("i", 0., 0.),))
    initial = candidate(state, state.begin(), four_bricks(), **evidence)
    assert state.finish(initial)
    assert initial.topology.dof_count == 54
    assert tuple(len(s.facets) for s in initial.topology.inventory) == (2, 2)
    spec, = definition.interfaces
    state.edit(replace(definition, interfaces=(replace(spec, absolute_mm=5e-8),)))
    run = state.begin(cache)
    assert run.action == "recheck" and run.cache_key == fingerprint(cache)
    return state, run, evidence, initial


def test_control_permutation_keeps_the_same_inventory():
    state, run, evidence, old = _recheck()
    top = old.topology
    # A different order of identical records must remain legal.
    permuted = tuple(replace(r, facets=r.facets[::-1]) for r in top.inventory[::-1])
    assert state.finish(candidate(state, run, replace(top, inventory=permuted), **evidence))
    assert state.decision("load", TEST_SUPPORT).eligible
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot


def test_recheck_may_not_shrink_the_original_inventory():
    state, run, evidence, old = _recheck()
    top = four_bricks(partial=True)
    nodes = {e.id: e.nodes for e in top.groups[0].elements}
    # Simulate a matcher incorrectly rebuilding both inventories from its
    # successful pairs and classifying the unpaired half as exterior.
    left = OrientedFace("A1", 3, tuple(nodes["A1"][j] for j in (1, 2, 6, 5)), cad="outer")
    right = OrientedFace("B1", 5, tuple(nodes["B1"][j] for j in (3, 0, 4, 7)), cad="outer")
    reduced = tuple(replace(r, facets=r.facets[:1]) for r in top.inventory)
    bad = replace(top, faces=(*top.faces, left, right), inventory=reduced)
    assert bad.dof_count == 60 and len(bad.components()) == 1
    assert tuple(len(s.facets) for s in bad.inventory) == (1, 1)
    proposed = candidate(state, run, bad, **evidence)
    assert proposed.quality.source_digest == old.quality.source_digest
    assert not state.finish(proposed), "Same original grids lost half the shared interface"
    assert state.snapshot.pending and state.snapshot.diagnostics
    assert state.snapshot.committed == old
    assert state.begin_analysis("load", TEST_SUPPORT) is None
    assert codec.loads(codec.dumps(state.snapshot)).committed == old


def test_diagnostic_cannot_poison_last_success():
    state = solved()
    old = state.snapshot
    top = old.committed.topology
    # A foreign integer ID is invalid here. The diagnostic must remain serializable.
    try:
        bad = replace(top, faces=(replace(top.faces[0], element=1), *top.faces[1:]))
    except (TypeError, ValueError):  # Refusal at record construction is also safe.
        assert codec.loads(codec.dumps(state.snapshot)) == old
        return
    assert not state.finish(candidate(state, state.begin(), bad))
    assert state.snapshot.pending and state.snapshot.diagnostics
    restored = codec.loads(codec.dumps(state.snapshot))
    assert restored.committed == old.committed and restored.results == old.results
    assert restored.diagnostics and all(type(t) is str for d in restored.diagnostics for t in d.targets)
    assert MeshState(restored).current_result("load") is None


def test_float_face_index_must_not_produce_an_unreadable_commit():
    state = ready_tets()
    mesh = state.snapshot.committed
    top = mesh.topology
    assert top.faces[0].local == 1
    # 1.0 and 1 compare equal as Python dict keys, but the schema expects int.
    try:
        bad = replace(top, faces=(replace(top.faces[0], local=1.), *top.faces[1:]))
    except (TypeError, ValueError):
        assert codec.loads(codec.dumps(state.snapshot)).committed == mesh
        return
    quality = replace(mesh.quality, run=state.begin(), topology_key=fingerprint(bad))
    accepted = state.finish(replace(mesh, topology=bad, quality=quality))
    restored = codec.loads(codec.dumps(state.snapshot))
    if accepted:  # Explicit, lossless normalization at input is also acceptable.
        assert type(restored.committed.topology.faces[0].local) is int
    else:
        assert restored.pending and restored.committed == mesh and restored.diagnostics


def _tet10():
    case = replace(TET4_CASE, materials=(("A", STEEL),))
    return MeshState(Snapshot(MeshDefinition("mesh", 1, "shape", "TET10", 1.), (case,)))


def test_control_nonaffine_tet10_requires_a_higher_rule():
    state = _tet10()
    assert state.finish(inspected_tet10(state, affine=False))
    assert "unsupported_integration" in {e.code for e in state.decision("load").case}
    assert state.begin_analysis("load") is None
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot


def test_string_false_cannot_certify_an_affine_tet10():
    state = _tet10()
    # Inject a wrong type in a worker record only, keeping all other fields unchanged.
    valid = inspected_tet10(state, affine=True)
    check, = valid.quality.elements
    try:
        bad = replace(check, affine_confirmed="false")
        bad_quality = replace(valid.quality, elements=(bad,))
        invalid = replace(valid, quality=bad_quality)
    except (TypeError, ValueError):
        assert state.begin_analysis("load") is None
        assert codec.loads(codec.dumps(state.snapshot)).pending
        return
    assert not state.finish(invalid), "A string is not proof of affinity"
    assert state.begin_analysis("load") is None
    assert state.snapshot.diagnostics and codec.loads(codec.dumps(state.snapshot)).pending
