"""Artificial inspection and analysis records. No HEX generation or numerical solve."""
from dataclasses import replace
import json

import pytest

from watcad.materials import preset
from watcad.sim.mesh_history import codec
from watcad.sim.mesh_history.analysis import AnalysisResult, Case, Condition, SolverSupport
from watcad.sim.mesh_history.diagnostics import Diagnostic, fingerprint
from watcad.sim.mesh_history.quality import ElementCheck, GeneratedMesh, InterfaceMeasurement, Quality
from watcad.sim.mesh_history.state import MeshState, Snapshot
from watcad.sim.mesh_history.stress import StressEvaluation, StressSample

from test_mesh_history_definition import beam, source_data
from test_mesh_history_topology import beam_topology


# Test a hypothetical solver's eligibility only. Production has no such capability.
TEST_SUPPORT = SolverSupport(("HEX8",), multi_block=True)
FIX = Condition("c", "clamp", ("fixed",))
FORCE = Condition("f", "force", ("loaded",), (0., 0., -100.))
CASE = Case("load", (("steel", preset("SS400")),), (FIX, FORCE), "displacement", "Gauss 2x2x2")


def candidate(state, run, topology=None, **changes):
    definition = state.snapshot.definition
    topology = topology or beam_topology()
    checks = tuple(ElementCheck(e.id, "tensor_bernstein", "proven", lower_bound=1.)
                   for g in topology.groups for e in g.elements)
    quality = Quality(run, fingerprint(topology), checks, True, .01, .02, definition.grid_key,
                      fingerprint(source_data(definition)), (InterfaceMeasurement("i", 8e-8, 8e-8),))
    return GeneratedMesh(definition, topology, replace(quality, **changes))


def ready():
    state = MeshState(Snapshot(beam(), (CASE,)))
    assert not state.decision("load", TEST_SUPPORT).eligible
    assert state.finish(candidate(state, state.begin()))
    assert state.decision("load", TEST_SUPPORT).eligible
    return state


def solved():
    state = ready()
    token = state.begin_analysis("load", TEST_SUPPORT)
    rows = ((0., 0., 0.),) * 12
    a = StressSample("e1", (1., 0., 1.), (15., 0., 0., 0., 0., 0.), "steel", "continuous")
    b = replace(a, element="e2", reference=(0., 0., 1.), tensor_mpa=(13., 0., 0., 0., 0., 0.))
    side = StressEvaluation((1., 0., 1.), "one_sided", (a,), ("e1",))
    mean = StressEvaluation(side.position_mm, "incident_tensor_mean", (a, b), ("e1", "e2"),
                            derived_after_mean=("von_mises",))
    result = AnalysisResult(state.snapshot.committed, CASE, "synthetic", "1", rows, rows, (side, mean))
    assert state.finish_analysis(token, result)
    assert state.current_result("load") == result
    return state


def test_no_registered_hex_solver_and_limits_are_independent_of_geometry():
    state = ready()
    d = state.decision("load")
    assert not d.eligible and not d.mesh and not d.case and not d.resources
    assert {issue.code for issue in d.support} == {"unsupported_element", "multi_block_unavailable"}
    assert state.begin_analysis("load") is None
    limited = state.decision("load", replace(TEST_SUPPORT, max_dofs=35))
    assert not limited.eligible and limited.resources[0].count == 36
    assert not limited.mesh and state.decision("load", replace(TEST_SUPPORT, max_dofs=36)).eligible


@pytest.mark.parametrize("changes, code", [
    (dict(materials=()), "missing_material"),
    (dict(integration=""), "missing_formulation_or_rule"),
    (dict(conditions=(FORCE,)), "insufficient_restraints"),
    (dict(conditions=(FIX, replace(FORCE, faces=("a",)))), "unresolved_boundary"),
    (dict(conditions=(FIX, Condition("other", "displacement", ("fixed",), (1., None, None)))),
     "conflicting_restraint"),
])
def test_case_problems_do_not_invalidate_geometry_or_another_case(changes, code):
    state = ready()
    state.set_case(replace(CASE, id="other", **changes))
    d = state.decision("other", TEST_SUPPORT)
    assert not d.eligible and not d.mesh and code in {e.code for e in d.case}
    assert state.decision("load", TEST_SUPPORT).eligible


@pytest.mark.parametrize("changes, code", [
    (dict(coverage_complete=None), "coverage_unverified"),
    (dict(coverage_complete=False), "incomplete_coverage"),
    (dict(volume_error=.010001), "cad_mismatch"),
    (dict(max_face_error=.020001), "cad_mismatch"),
    (dict(max_face_error=None), "cad_unchecked"),
    (dict(elements=()), "quality_unchecked"),
    (dict(elements=(ElementCheck("e1", "tensor_bernstein", "invalid"),)), "invalid_element"),
    (dict(elements=(ElementCheck("e1", "tensor_bernstein", "unverified"),)), "quality_unverified"),
    (dict(criteria_version=0), "stale_inspection"),
    (dict(topology_key="other"), "stale_inspection"),
    (dict(measurements=()), "incomplete_measurements"),
    (dict(measurements=(InterfaceMeasurement("i", 1e-9, 2e-6),)), "interface_tolerance"),
    (dict(source_digest=None), "missing_original_grid_evidence"),
])
def test_failed_candidate_retains_previous_without_falling_back(changes, code):
    state = solved()
    previous = state.snapshot
    failed = candidate(state, state.begin(), **changes)
    assert not state.finish(failed)
    assert state.snapshot.candidate == failed
    assert state.snapshot.committed is previous.committed and state.snapshot.results == previous.results
    assert not state.current_result("load") and not state.decision("load", TEST_SUPPORT).eligible
    assert code in {issue.code for issue in state.snapshot.diagnostics}


def test_reject_incompatible_absent_or_unsupported_even_if_individual_checks_say_pass():
    state = ready()
    top = beam_topology()
    for bad, code in [
        (replace(top, interfaces=()), "missing_interface"),
        (replace(top, interfaces=(replace(top.interfaces[0], compatible=False),)), "incompatible_interface"),
        (replace(top, groups=(replace(top.groups[0], element_type="PYRAMID5"),)), "unsupported_element"),
    ]:
        failed = candidate(state, state.begin(), bad)
        assert not state.finish(failed)
        assert code in {error.code for error in state.decision("load", TEST_SUPPORT).mesh}
        assert codec.loads(codec.dumps(state.snapshot)).candidate == failed
    state.edit(replace(beam(), interfaces=()))
    assert state.begin() is None and state.snapshot.committed is not None
    assert "missing_interface" in {error.code for error in state.decision("load").mesh}


@pytest.mark.parametrize("kind, method, affine", [
    ("TET4", "constant", False), ("TET10", "constant", True),
    ("TET10", "simplex_bernstein", False), ("HEX8", "tensor_bernstein", False),
    ("HEX20", "tensor_bernstein", False),
])
def test_proof_records_are_specific_to_element_and_domain(kind, method, affine):
    check = ElementCheck("e", method, "proven", affine, 1.)
    assert check.issue(kind) is None
    assert replace(check, method="sampled").issue(kind).code == "quality_unverified"
    assert replace(check, lower_bound=-1.).issue(kind).code == "quality_unverified"
    assert replace(check, lower_bound=float("nan")).issue(kind).code == "invalid_element"
    assert replace(check, status="unchecked").issue(kind).code == "quality_unchecked"
    if affine:
        assert replace(check, affine_confirmed=False).issue(kind).code == "quality_unverified"


def test_recheck_requires_both_original_grids_and_detects_tightened_limit():
    state = solved()
    base = state.snapshot
    cache = source_data(base.definition)
    stricter = replace(beam(), revision=4, interfaces=(replace(beam().interfaces[0], absolute_mm=5e-8),))
    state.edit(stricter)
    assert state.begin().action == "regenerate"
    a, b = cache.grids
    changed = replace(cache, grids=(a, replace(b, points_mm=a.points_mm)))
    assert state.begin(changed).action == "regenerate"
    run = state.begin(cache)
    assert run.action == "recheck"
    assert not state.finish(base.committed)
    assert not state.finish(candidate(state, run))
    assert state.snapshot.diagnostics[0].code == "interface_tolerance"
    assert state.snapshot.committed == base.committed and not state.current_result("load")
    state.edit(replace(stricter, interfaces=(replace(stricter.interfaces[0], absolute_mm=9e-8),)))
    retry = state.begin(cache)
    assert retry.action == "recheck"
    assert not state.finish(candidate(state, retry, source_digest="unrelated"))
    assert not state.current_result("load")
    assert state.finish(candidate(state, state.begin(cache)))
    assert state.current_result("load") == base.results[0]


def test_cancel_edit_and_restarted_runs_ignore_stale_completions():
    state = ready()
    previous = state.snapshot.committed
    old = candidate(state, state.begin())
    state.cancel()
    assert not state.finish(old)
    delayed = candidate(state, state.begin())
    new = state.begin()
    assert not state.finish(delayed)
    assert not state.fail(delayed.quality.run, Diagnostic("failed", "cad", ("mesh",)))
    edited = replace(beam(), shape_key="edit")
    state.edit(edited)
    assert not state.finish(candidate(state, new))
    assert state.snapshot.committed == previous
    assert not state.decision("load").eligible
    assert state.finish(candidate(state, state.begin()))


def test_result_identity_tracks_case_and_physical_changes_after_reinspection():
    state = solved()
    result = state.current_result("load")
    for change in [dict(materials=(("steel", preset("SUS304")),)), dict(integration="Gauss 3x3x3"),
                   dict(formulation="other"), dict(conditions=(FIX, replace(FORCE, values=(0., 0., -50.))))]:
        token = state.begin_analysis("load", TEST_SUPPORT)
        state.set_case(replace(CASE, **change))
        assert not state.snapshot.pending and not state.current_result("load")
        state.set_case(CASE)
        assert not state.finish_analysis(token, result)
        assert state.current_result("load") == result
    token = state.begin_analysis("load", TEST_SUPPORT)
    state.cancel()
    assert not state.finish_analysis(token, result)
    changed = replace(beam_topology(), points=((.01, 0., 0.), *beam_topology().points[1:]))
    run = state.begin()
    assert not state.finish(replace(candidate(state, run), topology=changed))
    assert state.finish(candidate(state, state.begin(), changed))
    assert not state.current_result("load")


def test_versioned_round_trip_preserves_provenance_and_failure():
    state = solved()
    run = state.begin()
    failed = candidate(state, run, elements=(ElementCheck("e1", "tensor_bernstein", "unverified",
                                                         reason="subdivision limit"),))
    assert not state.finish(failed)
    restored = codec.loads(codec.dumps(state.snapshot))
    assert restored == state.snapshot
    assert restored.candidate.quality.run.input_key == beam().key
    assert restored.candidate.quality.elements[0].status == "unverified"
    one, mean = restored.results[0].stress
    assert one.method == "one_sided" and mean.method == "incident_tensor_mean"
    assert mean.sigma_xx_range_mpa == (13., 15., 2.)
    assert not MeshState(restored).finish(failed)
    reason = Diagnostic("unmatched", "interface", ("i",), count=0)
    assert state.fail(state.begin(), reason)
    stored, = codec.loads(codec.dumps(state.snapshot)).diagnostics
    assert stored.count == 0 and stored.distance_mm is None


def test_archive_rejects_unknown_schema_and_invalid_evidence():
    data = json.loads(codec.dumps(ready().snapshot))
    assert data["schema"] == 2
    for unsupported in (1, 3):
        with pytest.raises(ValueError, match="schema"):
            codec.loads(json.dumps(dict(data, schema=unsupported)))
    data["snapshot"]["committed"]["quality"]["elements"] = []
    with pytest.raises(ValueError, match="evidence"):
        codec.loads(json.dumps(data))


def test_zero_gap_from_shared_coordinates_cannot_replace_previous_measurement():
    state = ready()
    previous = state.snapshot.committed
    d = beam()
    state.edit(replace(d, interfaces=(replace(d.interfaces[0], absolute_mm=5e-8),)))
    run = state.begin(source_data(d))
    assert run.action == "recheck"
    fake = candidate(state, run, measurements=(InterfaceMeasurement("i", 0., 0.),))
    assert not state.finish(fake)
    assert state.snapshot.diagnostics[0].code == "original_measurements_changed"
    assert state.snapshot.committed is previous


def test_same_geometry_can_reuse_result_after_audit_metadata_change():
    state = solved()
    result = state.current_result("load")
    mesh = beam_topology()
    updated = replace(mesh, interfaces=(replace(mesh.interfaces[0], max_movement_mm=8e-8,
                                                max_movement_over_local_edge=8e-8),))
    assert state.finish(candidate(state, state.begin(), updated))
    assert state.current_result("load") == result


def test_restore_rejects_invalid_calculation_inputs_and_mislabelled_stress():
    payload = json.loads(codec.dumps(solved().snapshot))
    stored = payload["snapshot"]["results"][0]
    stored["case"]["materials"] = []
    with pytest.raises(ValueError, match="case evidence"):
        codec.loads(json.dumps(payload))
    stored["stress"][0]["samples"][0]["material"] = "copper"
    with pytest.raises(ValueError, match="material region"):
        codec.loads(json.dumps(payload))


def test_partition_must_retain_the_inventory_even_if_a_definition_is_deleted():
    d = beam()
    op = replace(d.operations[0], required_interfaces=())
    stripped = replace(d, operations=(op,), interfaces=())
    state = MeshState(Snapshot(stripped))
    assert state.begin() is None
    assert state.snapshot.diagnostics[0].code == "missing_interface_inventory"


@pytest.mark.parametrize("changes, reason", [
    (dict(formulation="unknown"), "unsupported_formulation"),
    (dict(integration="Gauss 1x1x1"), "unsupported_integration"),
])
def test_unsupported_formulation_or_integration_never_enables_analysis(changes, reason):
    state = ready()
    state.set_case(replace(CASE, **changes))
    assert state.begin_analysis("load", TEST_SUPPORT) is None
    assert state.decision("load", TEST_SUPPORT).case[0].code == reason


def test_disconnected_tetrahedra_require_restraints_on_each_component():
    from watcad.sim.mesh_history.topology import Element, ElementGroup, MeshTopology, OrientedFace

    a = Element("a", "one", "steel", (0, 1, 2, 3))
    b = Element("b", "one", "steel", (4, 5, 6, 7))
    points = ((0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.))
    free = tuple(OrientedFace(e.id, local, tuple(e.nodes[i] for i in slots), cad="outer")
                 for e in (a, b) for local, slots in enumerate(((1, 2, 3), (0, 3, 2), (0, 1, 3))))
    topology = MeshTopology(points + tuple((x+3, y, z) for x, y, z in points),
                            (ElementGroup("TET4", (a, b)),),
                            (OrientedFace("a", 3, (0, 2, 1), cad="fixed"),
                             OrientedFace("b", 3, (4, 6, 5), cad="second"), *free))
    definition = replace(beam(), element_type="TET4", operations=(), interfaces=())
    case = replace(CASE, conditions=(FIX,), integration="tetra order 2")
    state = MeshState(Snapshot(definition, (case,)))
    checks = tuple(ElementCheck(e.id, "constant", "proven", lower_bound=1.) for e in (a, b))
    record = Quality(state.begin(), fingerprint(topology), checks, True, 0., 0.)
    assert state.finish(GeneratedMesh(definition, topology, record))
    issue, = state.decision("load").case
    assert issue.code == "insufficient_restraints" and issue.targets == ("load", "b")
    state.set_case(replace(case, conditions=(replace(FIX, faces=("fixed", "second")),)))
    assert state.decision("load").eligible
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot


def test_reopening_during_a_run_never_resumes_the_ticket_or_reuses_the_old_success():
    state = solved()
    run = state.begin()
    pending = codec.loads(codec.dumps(state.snapshot))
    restored = MeshState(pending)
    assert not restored.finish(candidate(state, run))
    assert not restored.current_result("load")
    assert not restored.decision("load", TEST_SUPPORT).eligible
    assert restored.snapshot.committed == state.snapshot.committed
    new = restored.begin()
    assert new.id != run.id and restored.finish(candidate(restored, new))
    assert restored.current_result("load") == pending.results[0]


def test_invalid_point_is_diagnosed_before_computing_a_topology_digest():
    state = ready()
    mesh = candidate(state, state.begin())
    points = ((float("nan"), 0., 0.), *mesh.topology.points[1:])
    assert not state.finish(replace(mesh, topology=replace(mesh.topology, points=points)))
    assert state.snapshot.diagnostics[0].code == "invalid_coordinates"
    assert state.snapshot.candidate is None
    assert codec.loads(codec.dumps(state.snapshot)) == state.snapshot
