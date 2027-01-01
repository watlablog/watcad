"""Headless SI session and result persistence, independent of the GUI and database."""
from hashlib import sha256
import json

import numpy as np
import pytest

from watcad.sim.mechanism import KinematicsStudy, MechanismModel
from watcad.sim.mechanism.codec import decode, encode, pack_result, remap, unpack_result
from watcad.sim.mechanism.product import Occurrence, ProductSource
from watcad.sim.mechanism.session import MechanismSession
from watcad.verification.mechanism.models import CASES


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_result_round_trip_preserves_all_reference_observables(case):
    study = case.build()
    # The inverse slider becomes singular at the endpoint. Keep the regular
    # portion used by the verification suite for the serialization check.
    end = case.duration * (.75 if case.error else 1.)
    study.time(end_s=end, output_step_s=end / 16, max_step_s=end / 64)
    result = study.solve()
    metadata, arrays = pack_result(result)
    loaded = unpack_result(json.loads(json.dumps(metadata, allow_nan=False)), arrays)
    np.testing.assert_array_equal(loaded.time, result.time)
    assert loaded.diagnostics == result.diagnostics
    observed, expected = case.actual(loaded), case.actual(result)
    assert observed.keys() == expected.keys()
    for name, values in expected.items():
        np.testing.assert_array_equal(observed[name], values, err_msg=name)


def rotor(source=None):
    session = MechanismSession(source)
    model = MechanismModel()
    body = model.add_body("Rotor", instance_id="rotor")
    hinge = model.revolute("Spin", model.ground, body)
    uid = session.add_study(model).id
    with session.edit_study(uid) as case:
        case.time(end_s=.1, output_step_s=.05, max_step_s=.02)
        case.drive(hinge, rz=60)
    return session, uid, hinge


def payload(session):
    metadata, arrays = encode(session)
    assert all(a.flags.c_contiguous and a.dtype == np.float64 and 1 <= a.ndim <= 2
               and a.size for a in arrays.values())
    return json.loads(json.dumps(metadata, sort_keys=True, allow_nan=False)), arrays


def test_round_trip_shared_models_independent_drives_and_immutable_histories(monkeypatch):
    session, a, hinge = rotor()
    b = session.duplicate_study(a)
    session.duplicate_model(b.model)
    with session.edit_study(b) as case:
        case.set_drive(hinge, rz=30)
    session.select(a)
    session.mark_saved()
    assert not session.dirty
    previous = session.solve(a)
    assert session.dirty
    session.solve(b)
    metadata, arrays = payload(session)
    assert len(metadata["mechanisms"]) == 2
    assert not metadata["historical"]
    assert all("mechanism" not in r["solution"]["inputs"] for r in metadata["results"].values())
    # Loading and editing must never solve.
    monkeypatch.setattr(KinematicsStudy, "solve", lambda *_: pytest.fail("Unrequested solve"))
    other = decode(metadata, arrays)
    assert not other.dirty and not other.can_undo and other.active_id == a
    assert other.studies[b.id].model is other.active.model
    assert other.status(a) == other.status(b.id) == "Up to date"
    assert other.active.to_spec() == session.active.to_spec()
    result = other.active.last_result
    assert result.diagnostics == previous.diagnostics and len(result.diagnostics) > len(result.time)
    assert result.provenance == previous.provenance
    np.testing.assert_array_equal(result.marker(hinge.b).rotation, previous.marker(hinge.b).rotation)
    np.testing.assert_array_equal(result.body("Rotor").velocity, previous.body("Rotor").velocity)
    np.testing.assert_array_equal(result.joint(hinge).angle, 2 * other.studies[b.id].last_result.joint(hinge).angle)
    with pytest.raises(ValueError):
        result.body("Rotor").position.setflags(write=True)
    assert payload(other)[0] == metadata
    other.select(b.id)
    assert not other.dirty
    with other.edit_study(a) as case:
        case.set_drive(hinge, rz=50)
    assert other.dirty and other.undo() and not other.dirty


def test_last_success_with_deleted_inputs_failed_rerun_and_pending_work():
    session, uid, hinge = rotor()
    good = session.solve(uid)
    with session.edit_mechanism(uid, mode="fork") as model:
        model.rename("New mechanism")
    assert session.status(uid) == "Update Required"
    with session.edit_study(uid) as case:
        case.set_drive("Spin", enabled=False)
    with pytest.raises(ValueError, match="Under-driven"):
        session.solve(uid)
    pending = session.snapshot(uid)
    other = decode(*payload(session))
    assert other.status(uid) == "Error" and "Under-driven" in other.active.last_error
    assert not other.publish(pending)
    result = other.active.last_result
    assert hinge.id not in other.active.model.joints
    assert result.provenance == good.provenance
    np.testing.assert_array_equal(result.joint(hinge).angle, good.joint(hinge).angle)
    with other.edit_study(uid) as case:
        case.set_drive("Spin", enabled=True)
    assert other.status(uid) == "Update Required"
    fresh = decode(*payload(other))
    assert fresh.status(uid) == "Update Required"
    assert fresh.active.last_error is None and fresh.active.last_result is not None
    assert fresh.solve(uid).provenance["mechanism_id"] == fresh.active.mechanism_id


def test_uncomputed_and_failed_only_cases_share_an_empty_array_store():
    session, uid, hinge = rotor()
    session.duplicate_study(uid)
    with session.edit_study(uid) as study:
        study.set_drive(hinge, enabled=False)
    with pytest.raises(ValueError, match="Under-driven"):
        session.solve(uid)
    metadata, arrays = payload(session)
    assert not arrays
    restored = decode(metadata, arrays)
    assert restored.status(uid) == "Error" and restored.active.status == "Ready"
    assert restored.studies[uid].last_result is restored.active.last_result is None


def test_solved_snapshot_must_match_recorded_revision_before_publication():
    session, uid, _ = rotor()
    solved = session.solve(uid)
    worker = session.snapshot(uid)
    worker.solve()
    worker.model.rename("Changed after completion")
    assert not session.publish(worker)
    assert session.active.last_result is solved


def test_retired_mechanism_revision_written_once_for_multiple_stale_results():
    session, uid, _ = rotor()
    second = session.duplicate_study(uid)
    session.solve(uid)
    session.solve(second)
    with session.edit_model(second.model) as draft:
        draft.add_marker("New", "Rotor")
    metadata, arrays = payload(session)
    assert len(metadata["mechanisms"]) == len(metadata["historical"]) == 1
    restored = decode(metadata, arrays)
    assert restored.status(uid) == restored.status(second) == "Update Required"
    for study in restored.studies.values():
        assert len(study.model.markers) == len(study.last_result.markers) + 1
    metadata["historical"].clear()
    with pytest.raises(ValueError, match="revision"):
        decode(metadata, arrays)


def test_annotation_edits_remain_independent_in_save_draft_and_undo_history():
    session, uid, _ = linked()
    with session._edit() as state:
        state.scripts.add_script(state.scripts.add_folder(("case", uid)), "Run", "raise AssertionError()")
        state.reports.add_document(state.reports.add_folder(("results", uid)), "Summary", "# Results")
    session.mark_saved()
    other = remap(session, product("copy"), {"rotor": "copy"})
    assert other.scripts == session.scripts and other.reports == session.reports
    assert other.undo() and not other.scripts and not other.reports
    assert session.reports and session.scripts and not session.dirty
    other.redo()
    copy = other.duplicate_study(uid)
    for library in (other.scripts, other.reports):
        assert any(item.parent[1] == copy.id for item in library.items.values())
    assert other.undo() and other.scripts == session.scripts and other.reports == session.reports


def test_rigid_and_free_result_arrays_scalar_and_quaternion_shapes():
    session = MechanismSession()
    model = MechanismModel()
    rigid = model.rigid("Fixed", model.ground, model.add_body("Base"))
    free = model.free("Free", model.ground, model.add_body("Object"))
    uid = session.add_study(model).id
    with session.edit_study(uid) as case:
        case.time(end_s=.1, output_step_s=.01)
        case.drive(free, x=1, y=2, z=3, rx=50, ry=40, rz=30)
        case.drive(free, z=3)
    result = session.solve(uid)
    metadata, arrays = pack_result(result)
    other = unpack_result(json.loads(json.dumps(metadata)), arrays)
    assert other.diagnostics == result.diagnostics
    assert "Redundant Drive" in other.diagnostics[0].warnings
    assert other.joint(rigid).q.shape == (len(result.time), 0)
    assert other.joint(free).q.shape == (len(result.time), 7)
    np.testing.assert_array_equal(other.joint(free).a, result.joint(free).a)


def product(uid="rotor", revision="r1", node="component"):
    # A real ProductSource resolver with a datum plane selection on one occurrence.
    source = ProductSource.__new__(ProductSource)
    placement = (0., 0., 0., 0., 0., 0., 1.)
    source.document_id = uid
    source.signature = uid + revision
    source.occurrences = {uid: Occurrence(uid, "Rotor", placement[:3], placement[3:], source.signature,
                                          node, (), "part", revision)}
    source._world = {node: placement}
    source._instances = {(node, ()): uid}
    source._parts = {(node, ()): (None, {}, placement)}
    source._products, source._parents = set(), {node: "root"}
    return source


def linked():
    source = product()
    session, uid, hinge = rotor(source)
    pick = source.pick(dict(node="component", path=[], kind="plane", name="XY"))
    with session.edit_model(session.active.model) as model:
        session.bindings(model)[hinge.b] = pick
    session.solve(uid)
    return session, uid, hinge


def test_missing_product_reattach_and_revision_invalidation():
    session, uid, hinge = linked()
    other = decode(*payload(session))
    assert not other.dirty and other.status(uid) == "Missing Reference"
    assert other.active.last_result.provenance == session.active.last_result.provenance
    with pytest.raises(ValueError, match="Relink"):
        other.snapshot(uid)
    other.refresh(session.source)
    assert not other.dirty and other.status(uid) == "Up to date"
    assert other.bindings(other.active.model)[hinge.b].target["name"] == "XY"
    other.refresh(product(revision="r2"))
    assert other.dirty and other.status(uid) == "Update Required"
    other = decode(*payload(other), source=product(revision="r2"))
    assert not other.dirty and other.status(uid) == "Update Required"
    detached = other.detached()
    detached.refresh(None)
    assert detached.status(uid) == "Missing Reference"
    assert other.status(uid) == "Update Required"
    assert detached.active.last_result is other.active.last_result


def test_save_as_keeps_history_bindings_and_stale_results_but_rejects_substitution():
    session, uid, hinge = linked()
    b = session.duplicate_study(uid)
    previous = session.solve(b)
    with session.edit_study(b) as study:
        study.set_drive(hinge, rz=20)
    new = product("new")
    copied = remap(session, new, {"rotor": "new"})
    assert copied.status(uid) == "Up to date" and copied.status(b) == "Update Required"
    assert copied.undo() and copied.status(b) == "Up to date"
    assert copied.redo() and copied.status(b) == "Update Required"
    other = decode(*payload(copied), source=new)
    assert other.status(uid) == "Up to date" and other.status(b) == "Update Required"
    assert other.active.last_result.provenance["created"] == previous.provenance["created"]
    assert other.bindings(other.active.model)[hinge.b].instance_id == "new"
    assert session.bindings(session.active.model)[hinge.b].instance_id == "rotor"
    assert other.active.last_result.bodies[1].instance_id == "new"
    assert session.active.last_result.bodies[1].instance_id == "rotor"
    for target, mapping in ((product("new", revision="r2"), {"rotor": "new"}),
                            (product("new", node="other"), {"rotor": "new"}),
                            (new, {}), (new, {"rotor": "new", "other": "new"})):
        with pytest.raises(ValueError):
            remap(session, target, mapping)


@pytest.mark.parametrize("corruption", [
    "version", "schema", "model", "active", "duplicate", "binding", "fingerprint", "missing", "extra",
    "bound_body",
    "swapped", "shape", "type", "time", "infinite", "quaternion", "diagnostics", "residuals",
])
def test_reject_damaged_histories_and_references(corruption):
    session, uid, hinge = linked()
    data, arrays = payload(session)
    solution = data["results"][uid]["solution"]
    if corruption == "version":
        solution["provenance"]["case_version"] = session.active.mechanism_id
    elif corruption == "schema":
        data["schema"] = True
    elif corruption == "model":
        data["cases"][0]["mechanism_id"] = uid
    elif corruption == "active":
        data["active_id"] = None
    elif corruption == "duplicate":
        data["mechanisms"].append(data["mechanisms"][0])
    elif corruption == "binding":
        data["bindings"][session.active.mechanism_id][hinge.b]["axis"] = [0., 0., 0.]
    elif corruption == "bound_body":
        data["results"][uid]["key"]["bindings"][hinge.b]["instance_id"] = "other"
    elif corruption == "fingerprint":
        solution["inputs"]["case"]["end_s"] = .2
    elif corruption == "missing":
        arrays.popitem()
    elif corruption == "extra":
        arrays["unexpected"] = np.ones(4)
    elif corruption == "swapped":
        arrays[uid + "_time"] = arrays[uid + "_time"][::-1].copy()
    else:
        field = dict(quaternion="quaternion", diagnostics="steps", residuals="residuals_0").get(corruption, "time")
        key = next(k for k in arrays if k.endswith("_" + field))
        array = arrays[key].copy()
        if corruption == "shape":
            array = array.reshape((-1, 1))
        elif corruption == "type":
            array = array.astype("f4")
        else:
            array.flat[0] = np.inf if corruption == "infinite" else -1.
        arrays[key] = array
        # Exercise semantic checks after a structurally valid manifest.
        solution["digests"][key] = sha256(array).hexdigest()
    with pytest.raises(ValueError):
        decode(data, arrays)
