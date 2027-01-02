"""Worker record types must agree with the persisted Phase 0 schema."""
from dataclasses import replace
import json

import pytest

from watcad.sim.mesh_history import codec
from watcad.sim.mesh_history.analysis import case_issues
from watcad.sim.mesh_history.diagnostics import fingerprint
from watcad.sim.mesh_history.state import MeshState

from test_mesh_history_case_review import inspected_tet10, ready_tets
from test_mesh_history_review_0c6494a import _tet10
from test_mesh_history_state import candidate, solved, TEST_SUPPORT


def _reject_and_reopen(state, malformed, valid, code):
    previous = state.snapshot
    assert not state.finish(malformed)
    # A late valid response with the same ticket cannot resurrect the job.
    assert not state.finish(valid)
    restored = codec.loads(codec.dumps(state.snapshot))
    assert restored == state.snapshot
    assert restored.pending and restored.candidate is None
    assert code in {d.code for d in restored.diagnostics}
    assert all(type(t) is str for d in restored.diagnostics for t in d.targets)
    assert restored.committed == previous.committed and restored.results == previous.results
    reopened = MeshState(restored)
    assert reopened.begin_analysis("load", TEST_SUPPORT) is None
    assert reopened.current_result("load") is None


@pytest.mark.parametrize("index,wrong", [(1, True), (0, False), (1, 1.), (0, 0.)])
def test_equal_but_mistyped_exterior_address_is_rejected(index, wrong):
    state = ready_tets()
    mesh = state.snapshot.committed
    faces = list(mesh.topology.faces)
    slot = next(i for i, f in enumerate(faces) if f.local == index)
    faces[slot] = replace(faces[slot], local=wrong)
    top = replace(mesh.topology, faces=tuple(faces))
    quality = replace(mesh.quality, run=state.begin())
    valid = replace(mesh, quality=quality)
    invalid = replace(mesh, topology=top, quality=replace(quality, topology_key=fingerprint(top)))
    _reject_and_reopen(state, invalid, valid, "invalid_face_record")


@pytest.mark.parametrize("field,code", [
    ("element", "invalid_face_record"), ("node", "invalid_face_record"),
    ("inventory", "invalid_inventory_address"), ("pair", "invalid_face_pair"),
])
def test_bad_worker_reference_preserves_previous_result(field, code):
    state = solved()
    valid = candidate(state, state.begin())
    top = valid.topology
    if field == "inventory":
        left, right = top.inventory
        bad = replace(top, inventory=(replace(left, facets=(("e1", 3.),)), right))
    elif field == "pair":
        check, = top.interfaces
        bad = replace(top, interfaces=(replace(check, pairs=((("e1", 3), ("e2", 5.)),)),))
    else:
        face = top.faces[0]
        record = (replace(face, element=1) if field == "element" else
                  replace(face, nodes=(True, *face.nodes[1:])))
        bad = replace(top, faces=(record, *top.faces[1:]))
    invalid = candidate(state, valid.quality.run, bad)
    _reject_and_reopen(state, invalid, valid, code)


@pytest.mark.parametrize("flag", ["false", 1, 0, None])
def test_mistyped_affinity_never_authorizes_either_proof_or_low_order_rule(flag):
    state = _tet10()
    for affine in (True, False):
        valid = inspected_tet10(state, affine)
        check, = valid.quality.elements
        bad = replace(check, affine_confirmed=flag)
        invalid = replace(valid, quality=replace(valid.quality, elements=(bad,)))
        assert bad.issue("TET10").code == "invalid_affine_flag"
        assert [d.code for d in case_issues(invalid, state.snapshot.cases[0])] == ["unsupported_integration"]
        _reject_and_reopen(state, invalid, valid, "invalid_affine_flag")
    assert state.finish(inspected_tet10(state, affine=False))
    state.set_case(replace(state.snapshot.cases[0], integration="tetra order 5"))
    assert state.begin_analysis("load")
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot


def test_reader_still_requires_typed_addresses_and_proof():
    state = _tet10()
    assert state.finish(inspected_tet10(state, affine=True))
    raw = json.loads(codec.dumps(state.snapshot))
    mesh = raw["snapshot"]["committed"]
    for record, name, invalid in (
        (mesh["topology"]["faces"][0], "local", False),
        (mesh["quality"]["elements"][0], "affine_confirmed", "false"),
    ):
        original = record[name]
        record[name] = invalid
        with pytest.raises(ValueError):
            codec.loads(json.dumps(raw))
        record[name] = original


def test_equal_but_mistyped_result_mesh_cannot_replace_saved_evidence():
    state = solved()
    old = state.snapshot
    original, = old.results
    first, *rest = original.mesh.quality.elements
    bad = replace(first, affine_confirmed=0)
    quality = replace(original.mesh.quality, elements=(bad, *rest))
    mesh = replace(original.mesh, quality=quality)
    assert mesh == old.committed  # The implicit False == 0 is insufficient.
    token = state.begin_analysis("load", TEST_SUPPORT)
    assert not state.finish_analysis(token, replace(original, mesh=mesh))
    assert not state.finish_analysis(token, original)
    assert codec.loads(codec.dumps(state.snapshot)) == old
    token = state.begin_analysis("load", TEST_SUPPORT)
    assert state.finish_analysis(token, replace(original, mesh=replace(old.committed)))
    assert codec.loads(codec.dumps(state.snapshot)) == old


def test_matching_job_id_with_wrong_input_consumes_only_that_job():
    state = solved()
    valid = candidate(state, state.begin())
    wrong = replace(valid.quality.run, input_key="wrong")
    invalid = replace(valid, quality=replace(valid.quality, run=wrong))
    _reject_and_reopen(state, invalid, valid, "stale_inspection")


@pytest.mark.parametrize("changes,code", [
    (dict(criteria_version=2.), "stale_inspection"),
    (dict(volume_error=False), "cad_mismatch"),
    (dict(source_digest=1), "invalid_grid_evidence"),
])
def test_unreadable_inspection_fields_do_not_commit(changes, code):
    state = solved()
    valid = candidate(state, state.begin())
    invalid = replace(valid, quality=replace(valid.quality, **changes))
    _reject_and_reopen(state, invalid, valid, code)
