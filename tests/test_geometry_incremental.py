"""Reuse confirmed solids for ShapeSet operations, including linked measurements."""
import math
import pickle

import pytest

from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.geohistory import appended_line
from watcad.measurecache import MeasureCache
from watcad.measurement import solid_target
from watcad.partfile import load_history, save_candidate

from test_bodyfile import VIEW
from test_measure_cache import thickness
from test_shape_operations import add, line


def reject_rebuild(*a, **kw):
    pytest.fail("Unchanged history should not be rebuilt.")


def test_draw_four_local_lines_then_join_fill_and_reopen(tmp_path, monkeypatch):
    cache = MeasureCache()
    doc = sample_document()
    start = cache.evaluate(doc)
    history = History(doc, start)
    token = start["_measure_token"]
    cache.retain([token])
    corners = [[0, 0, 14], [100, 0, 14], [100, 60, 14], [0, 60, 14]]
    lines = []
    with monkeypatch.context() as guard:
        guard.setattr("watcad.document._evaluate_native", reject_rebuild)
        for a, b in zip(corners, corners[1:] + corners[:1]):
            draft = history.draft()
            ref = line(draft, a, b)
            lines.append(ref)
            result = appended_line(draft, history.snapshot, draft.geometry(ref["geometry"]))
            assert "_measure_token" not in result and result["_solid_token"] == token
            history.commit(draft, result)

        draft = history.draft()
        joined = add(draft, "Join", elements=lines)
        wire = cache.extend_geometry(draft, token)
        assert wire["geometries"][joined["geometry"]]["length"] == pytest.approx(320)
        history.commit(draft, wire)
        cache.retain([wire["_measure_token"]])

        draft = history.draft()
        face = add(draft, "Fill", profile=[joined])
        filled = cache.extend_geometry(draft, wire["_measure_token"])
        history.commit(draft, filled)
        assert start["bodies"] is wire["bodies"] is filled["bodies"]
        assert "_solid_token" not in filled
        assert face["geometry"] not in wire["geometries"]
        assert not start.get("geometries")
        assert filled["geometries"][face["geometry"]]["area"] == pytest.approx(6000)
        for snap in (wire, filled):
            result = cache.measure(snap["_measure_token"], thickness(snap))
            assert result["distance"] == pytest.approx(10.) and not result["approx"]

    out = tmp_path / "Fill.watPart"
    save_candidate(history, out, VIEW, None)
    opened, _ = load_history(out)
    assert opened.snapshot["geometries"] == filled["geometries"]


def test_solid_faces_join_on_demand_and_keep_measurement_indices(monkeypatch):
    cache = MeasureCache()
    doc = sample_document()
    initial = cache.evaluate(doc)
    token = initial["_measure_token"]
    cache.retain([token])
    draft = doc.clone()
    faces = [solid_target(initial, "face", i) for i in (0, 5)]
    joined = add(draft, "Join", elements=faces)
    ident = joined["geometry"]
    expected = evaluate(draft)["geometries"][ident]
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    for _ in range(2):
        snapshot = cache.extend_geometry(draft, token)
        assert "spec" not in snapshot["geometries"][ident]
        assert not snapshot.get("exports")
        assert snapshot["geometries"][ident]["area"] == pytest.approx(expected["area"])
        assert cache.measure(token, thickness(initial))["distance"] == pytest.approx(10.)
        pickle.dumps(snapshot)


def test_join_trimmed_sheets_keeps_exact_definition_out_of_undo(monkeypatch):
    doc = PartDocument()
    lines = [line(doc, [-5, 0, 0], [5, 0, 0]), line(doc, [0, -4, 0], [0, 4, 0])]
    a, b = [add(doc, "Extrude", profile=[c], direction="Z", length=20) for c in lines]
    trim = add(doc, "Trim", target=a, cutter=b, remove=[[1, 0, 5], [0, -2, 5]])
    cache = MeasureCache()
    initial = cache.evaluate(doc)
    draft = History(doc, initial).draft()
    joined = add(draft, "Join", elements=[dict(trim, face=i) for i in (0, 1)])
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    result = cache.extend_geometry(draft, initial["_measure_token"])
    assert result["geometries"][joined["geometry"]]["area"] == pytest.approx(180)
    assert not any("spec" in g for g in result["geometries"].values())
    pickle.dumps(result)


def test_changed_inputs_and_eviction_force_full_rebuild():
    cache = MeasureCache()
    doc = sample_document()
    ring = add(doc, "Circle", method="center_radius", plane="XY", center=[0, 0, 0], radius=4)
    snapshot = cache.evaluate(doc)
    token = snapshot["_measure_token"]
    cache.retain([token])
    draft = doc.clone()
    fill = add(draft, "Fill", profile=[ring])
    changed = draft.clone()
    changed.features[0]["length"] = 12.
    updated = cache.extend_geometry(changed, token)
    assert updated["mesh"] is not snapshot["mesh"]
    assert cache.measure(updated["_measure_token"], thickness(updated))["distance"] == pytest.approx(12.)
    changed = draft.clone()
    changed.geometry(ring["geometry"])["params"]["radius"] = 6
    updated = cache.extend_geometry(changed, token)
    assert updated["geometries"][fill["geometry"]]["area"] == pytest.approx(36*math.pi)
    cache.retain([])
    recovered = cache.extend_geometry(draft, token)
    assert recovered["mesh"] is not snapshot["mesh"]
    assert recovered["geometries"][fill["geometry"]]["area"] == pytest.approx(16*math.pi)


def test_failed_preview_then_edit_last_join_is_transactional(monkeypatch):
    cache = MeasureCache()
    doc = PartDocument()
    a = line(doc, [0, 0, 0], [1, 0, 0])
    b = line(doc, [1, 0, 0], [1, 1, 0])
    c = line(doc, [1, 1, 0], [1, 3, 0])
    key = add(doc, "Join", elements=[a, b])["geometry"]
    initial = cache.evaluate(doc)
    before = pickle.dumps(initial)
    token = initial["_measure_token"]
    cache.retain([token])
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    draft = doc.clone()
    draft.geometry(key)["params"]["elements"] = [a, c]
    with pytest.raises(ValueError, match="disconnected"):
        cache.extend_geometry(draft, token)
    assert list(cache.entries) == [token]
    draft.geometry(key)["params"]["elements"] = [a, b, c]
    updated = cache.extend_geometry(draft, token)
    assert updated["geometries"][key]["length"] == 4
    assert pickle.dumps(initial) == before


@pytest.mark.parametrize("source", ["sketch", "edges"])
def test_direct_fill_uses_confirmed_sketch_or_solid_edges(monkeypatch, source):
    cache = MeasureCache()
    doc = sample_document()
    initial = cache.evaluate(doc)
    draft = doc.clone()
    if source == "sketch":
        profile = [{"sketch": doc.sketches[0]["id"]}]
    else:
        profile = [solid_target(initial, "edge", i) for i in (6, 7, 8, 9)]
    fill = add(draft, "Fill", profile=profile)
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    result = cache.extend_geometry(draft, initial["_measure_token"])
    assert result["geometries"][fill["geometry"]]["area"] == pytest.approx(6000)
    assert not result.get("exports")


def test_edit_regenerates_only_dependent_shapes_and_updates_kept_measure(monkeypatch):
    doc = sample_document()
    rim = add(doc, "Circle", center=[0, 0, 0], plane="XY", radius=4)
    other = add(doc, "Point", x=12, y=8, z=3)["geometry"]
    wall = add(doc, "Extrude", profile=[rim], direction="Z", length=8)["geometry"]
    measure = doc.add_measure("item", [dict(kind="geometry", id=wall)], {})
    cache = MeasureCache()
    start = cache.evaluate(doc)
    history = History(doc, start)
    draft = history.draft()
    draft.geometry(rim["geometry"])["params"]["radius"] = 6
    expected = evaluate(draft)
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    result = cache.extend_geometry(draft, start["_measure_token"])
    assert result["geometries"][other] is start["geometries"][other]
    assert result["geometries"][wall]["area"] == pytest.approx(96 * math.pi)
    assert result["measure_results"] == expected["measure_results"]
    history.commit(draft, result)
    assert history.document.measure(measure["id"])["result"]["area"] == pytest.approx(96 * math.pi)
    history.undo()
    assert history.document.measure(measure["id"])["result"]["area"] == pytest.approx(64 * math.pi)


def test_worker_sends_local_coordinates_and_clears_them_on_replacement(monkeypatch):
    from watcad.worker import _GeometryJob, _GeometryUpdate

    doc = sample_document()
    cache = MeasureCache()
    initial = cache.evaluate(doc)
    top = solid_target(initial, "face", 5)
    draft = doc.clone()
    point = add(draft, "Point", method="on_surface", surface=top, picked_xyz=[30, 20, 10])
    key = point["geometry"]
    spline = add(draft, "Spline", points=[point, [42, 23, 13],
                 dict(surface=top, picked_xyz=[70, 32, 10])])["geometry"]
    expected = evaluate(draft)
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    delta = _GeometryJob(draft, initial["_measure_token"]).run(cache)
    assert isinstance(delta, _GeometryUpdate)
    result = pickle.loads(pickle.dumps(delta)).apply(initial)
    assert result["located_inputs"] == expected["located_inputs"]
    assert "picked_xyz" in draft.geometry(key)["params"]
    history = History(draft, result)
    assert "picked_xyz" not in str(history.document.geometry_features)
    edited = history.draft()
    edited.geometry(key)["params"] = dict(method="coordinates", x=18, y=24, z=4)
    delta = _GeometryJob(edited, result["_measure_token"]).run(cache)
    assert isinstance(delta, _GeometryUpdate)
    updated = delta.apply(result)
    assert key not in updated["located_inputs"] and key in result["located_inputs"]
    assert updated["geometries"][spline]["interpolation"]["points"][0] == [18, 24, 4]
    history.commit(edited, updated)
    assert history.document.geometry(key)["params"]["method"] == "coordinates"


def test_edit_before_solid_consumer_uses_full_history():
    from watcad.document import rectangle
    doc = PartDocument()
    plane = add(doc, "Plane", method="offset", plane="XY", offset=2)
    sketch = doc.add_sketch(plane, [rectangle(0, 0, 5, 4)])
    doc.add_feature("Pad", sketch["id"], length=8)
    add(doc, "Point", x=4, y=3, z=10)
    cache = MeasureCache()
    initial = cache.evaluate(doc)
    draft = doc.clone()
    draft.geometry(plane["geometry"])["params"]["offset"] = 9
    result = cache.extend_geometry(draft, initial["_measure_token"])
    assert initial["mesh"] is not result["mesh"]
    assert initial["frames"][sketch["id"]]["o"][2] == pytest.approx(2)
    assert result["frames"][sketch["id"]]["o"][2] == pytest.approx(9)
    assert result["metrics"]["bounds"][1][2] == pytest.approx(17)


def test_full_replay_builds_solid_once_with_linked_sheet_and_exact_measures(monkeypatch):
    from watcad import document

    doc = sample_document()
    initial = evaluate(doc)
    query = thickness(initial)
    surface = add(doc, "Extract", elements=query["targets"][:1])["geometry"]
    area = doc.add_measure("item", [dict(kind="geometry", id=surface)], {})
    distance = doc.add_measure("between", query["targets"], {}, modes=query["modes"], exact=True)
    builds = []
    native = document._evaluate_native

    def counted(*args, **kwargs):
        builds.append(args[0].step_ids())
        return native(*args, **kwargs)

    monkeypatch.setattr(document, "_evaluate_native", counted)
    result = evaluate(doc, export_bodies=[0])
    assert builds == [doc.step_ids()]
    assert set(result["exports"]) == {0}
    linked = result["measure_results"]
    assert linked[area["id"]]["area"] == pytest.approx(6000 - 36 * math.pi)
    assert linked[distance["id"]]["distance"] == pytest.approx(10.)
    assert not linked[distance["id"]]["approx"]


@pytest.mark.parametrize("target", ["s1", "top"])
def test_script_extract_boundary_uses_active_solid(monkeypatch, target):
    from watcad.worker import _ScriptJob

    doc = sample_document()
    cache = MeasureCache()
    initial = cache.evaluate(doc)
    selection = [(initial["topology_keys"]["face"][5], None, None)]
    options = dict(body_id=0, new=False, selection=selection, generation=initial["_measure_token"], intent=None)
    code = f'skin = extract("{target}")\nrim = boundary(skin, mode="outer")'
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    draft, result, _, report, _ = _ScriptJob(doc, code, options).run(cache)
    assert result["bodies"] is initial["bodies"]
    assert len(draft.geometry_features) == 2
    assert result["geometries"][report["aliases"]["skin"][1]]["area"] == pytest.approx(6000 - 36 * math.pi)
    assert result["geometries"][report["aliases"]["rim"][1]]["length"] == pytest.approx(320.)


def test_local_line_then_measure_and_script_share_unchanged_solid(monkeypatch):
    from watcad.measurecache import RestoreGeometry
    from watcad.worker import _ScriptJob

    doc = sample_document()
    cache = MeasureCache()
    initial = cache.evaluate(doc)
    cache.retain([initial["_measure_token"]])
    draft = doc.clone()
    ident = line(draft, [0, 0, 12], [20, 0, 12])["geometry"]
    local = appended_line(draft, initial, draft.geometry(ident))
    monkeypatch.setattr("watcad.document._evaluate_native", reject_rebuild)
    restored = RestoreGeometry.capture(draft, local)
    assert cache.measure("line", thickness(local), restored)["distance"] == pytest.approx(10.)
    assert cache.entries["line"].snapshot["bodies"] is initial["bodies"]

    options = dict(body_id=0, new=False, selection=[], generation=local["_solid_token"], intent=None)
    job = _ScriptJob(draft, f'measure_item("g{ident}")', options)
    _, snap, _, report, _ = job.run(cache)
    assert snap["bodies"] is initial["bodies"]
    assert report["measurements"][0][2]["length"] == pytest.approx(20)
