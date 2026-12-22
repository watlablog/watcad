"""Construction history, including an empty part, body consumers and file replay."""
from copy import deepcopy
import math

import pytest

from watcad import bodycopy, external, sketch
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import History, PartDocument, evaluate, rectangle, sample_document
from watcad.measurement import solid_target
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import save_candidate, load_history

from test_bodyfile import VIEW


def make(doc, kind, **params):
    return {"geometry": doc.add_geometry(kind, **params)["id"]}


def test_terminal_line_reuses_solid_and_rebinds_after_edit(tmp_path, monkeypatch):
    from watcad import document
    from watcad.geohistory import appended_line
    from watcad.measurecache import MeasureCache

    doc = sample_document()
    initial = MeasureCache().evaluate(doc)
    history = History(doc, initial)
    draft = history.draft()
    picks = [solid_target(initial, "point", i) for i in (0, 1)]
    line = draft.add_geometry("Line", method="two_points", points=picks)
    key = line["id"]
    builds = []
    original = document._evaluate_native

    def build(*args, **kwargs):
        builds.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(document, "_evaluate_native", build)
    result = appended_line(draft, initial, line)
    assert not builds and result["ranks"] == draft.ranks()
    assert "_measure_token" in initial and "_measure_token" not in result
    assert key not in initial.get("geometries", {})
    history.commit(draft, result)
    path = tmp_path / "Point-Point.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert len(builds) == 1
    assert opened.snapshot["geometries"] == result["geometries"]
    changed = opened.draft()
    changed.features[0]["length"] = 17
    assert appended_line(changed, opened.snapshot, changed.geometry(key)) is None
    assert all(p[2] == pytest.approx(17.) for p in evaluate(changed)["geometries"][key]["points"])
    assert len(builds) == 2


def test_point_point_duplicate_and_lost_vertices_cannot_publish():
    from watcad.geohistory import appended_line
    doc = sample_document()
    snapshot = evaluate(doc)
    a = solid_target(snapshot, "point", 0)
    line = doc.add_geometry("Line", method="two_points", points=[a, a])
    with pytest.raises(ValueError, match="distinct points"):
        appended_line(doc, snapshot, line)
    line["params"]["points"][1] = dict(a, body=1234)
    with pytest.raises(ValueError, match="Line.1"):
        appended_line(doc, snapshot, line)
    assert not snapshot.get("geometries")


def test_points_plane_pad_isolate_and_group_move(tmp_path):
    doc = PartDocument()
    pts = [make(doc, "Point", x=x, y=y, z=13) for x, y in [(0, 0), (15, 0), (0, 30)]]
    plane = make(doc, "Plane", method="three_points", points=pts)
    sk = doc.add_sketch(plane, [rectangle(0, 0, 5, 3)])
    doc.add_feature("Pad", sk["id"], length=8)
    snap = evaluate(doc)
    assert snap["metrics"]["volume"] == pytest.approx(120)
    assert snap["frames"][sk["id"]]["o"][2] == pytest.approx(13)
    group = doc.add_group("Child", parent_id=doc.active_geometry_group_id)
    doc.geometry(plane["geometry"])["group_id"] = group["id"]
    doc.appearance["group", group["id"]] = {"transparency": 66}
    doc.appearance["geometry", plane["geometry"]] = {"color": "#feb877"}
    history = History(doc, evaluate(doc))
    out = tmp_path/"Linked.watPart"
    data, _ = save_candidate(history, out, VIEW, None)
    assert data["metadata"]["schema_version"] == 6
    opened, _ = load_history(out)
    assert opened.document.geometry_features == doc.geometry_features
    assert opened.document.appearance == doc.appearance
    assert opened.document.active_geometry_group_id == group["id"]
    key = "group", group["id"]
    graph = DependencyGraph(doc)
    assert graph.parents(key)[0].source == ("geometry", pts[0]["geometry"])
    plan = Deletion(doc, snap, [key])
    assert plan.issues[0].can_isolate
    plan.isolate(("sketch", sk["id"]))
    draft = plan.draft()
    assert "isolated" in draft.sketches[0]["support"]
    opened.commit(draft, evaluate(draft))
    assert len(opened.document.geometry_features) == 3
    assert opened.undo() and opened.document.geometry_features == doc.geometry_features
    assert opened.redo() and opened.snapshot["metrics"]["volume"] == pytest.approx(120)


def test_solid_offset_follows_and_copy_repairs(tmp_path):
    doc = sample_document()
    initial = evaluate(doc)
    face = next(f["index"] for f in initial["faces"] if f["role"] == 2 and f["feature"] == doc.features[0]["id"])
    ref = solid_target(initial, "face", face)
    plane = make(doc, "Plane", plane=ref, offset=5.)
    extracted = make(doc, "Extract", surface=ref)
    body = doc.add_body()["id"]
    profile = doc.add_sketch(plane, [rectangle(0, 0, 4, 5)], body_id=body)
    doc.add_feature("Pad", profile["id"], length=2)
    snap = evaluate(doc)
    assert snap["geometries"][extracted["geometry"]]["area"] == pytest.approx(6000-36*math.pi)
    assert snap["frames"][profile["id"]]["o"][2] == pytest.approx(15.)
    doc.features[0]["length"] = 15
    snap = evaluate(doc)
    assert snap["frames"][profile["id"]]["o"][2] == pytest.approx(20.)
    clip = bodycopy.capture(doc, snap, [body])
    assert clip.issues
    pasted, result, ids = bodycopy.paste(PartDocument(), clip, isolate=True)
    assert "isolated" in pasted.sketches[0]["support"]
    assert result["bodies"][ids[0]]["metrics"]["volume"] == pytest.approx(40.)
    missing, snapshot, ids = bodycopy.paste(PartDocument(), clip, isolate=False)
    assert "pending" in missing.body(ids[0])
    save_candidate(History(missing, snapshot), tmp_path/"Incomplete.watPart", VIEW, None)


def test_custom_projection_and_direction_no_preceding_body(tmp_path):
    doc = PartDocument()
    ref = make(doc, "Point", x=3, y=6, z=8)
    axis = make(doc, "Line", points=[[0,0,0], [0,0,10]])
    snap = evaluate(doc)
    candidate = external.external_candidate(snap, {"o":[0,0,0], "u":[1,0,0], "v":[0,1,0]},
                                            "geometry", ref["geometry"])
    item = sketch.normalize(doc.add_sketch({"plane":"XY"}, []))
    doc.sketches[0] = item
    sketch.add_rectangle(item, [3, 6], [7, 8])
    source = external.attach(item, candidate)
    sketch.add_constraint(item, "coincident", [source, ("p", item["entities"][0]["p1"])])
    doc.add_feature("Pad", item["id"], direction_ref={"kind":"geometry", **axis})
    snap = evaluate(doc)
    assert snap["metrics"]["volume"] == pytest.approx(80)
    assert snap["resolved_refs"][doc.features[0]["id"]]["d"] == pytest.approx([0,0,1])
    out = tmp_path/"Construction.watPart"
    save_candidate(History(doc, snap), out, VIEW, None)
    history, _ = load_history(out)
    draft = history.draft()
    draft.geometry(ref["geometry"])["params"]["x"] = 4.
    result = evaluate(draft)
    assert result["resolved_sketches"][item["id"]]["points"][item["entities"][0]["p1"]][0] == pytest.approx(4)
    plan = Deletion(doc, snap, [("geometry", axis["geometry"]), ("geometry", ref["geometry"])])
    for issue in list(plan.issues):
        plan.isolate(issue.key)
    evaluate(plan.draft())


def test_no_solid_sheet_kept_measure_and_corrupt_reference(tmp_path):
    doc = PartDocument()
    c = make(doc, "Circle", center=[0,0,0], plane={"plane":"XY"}, radius=10)
    sheet = make(doc, "Extrude", profile=c, direction={"global":"Z"}, length=30)
    doc.add_measure("item", [{"kind":"geometry", "id":sheet["geometry"]}], {})
    history = History(doc, evaluate(doc))
    assert history.snapshot["metrics"] is None
    assert history.document.measures[0]["result"]["area"] == pytest.approx(600*math.pi)
    path = tmp_path/"Surface.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.measures == history.document.measures
    model, appearance = encode_document(history.document)
    broken = deepcopy(model)
    broken["geometry_groups"][0]["parent_id"] = doc.active_geometry_group_id
    with pytest.raises(ValueError):
        decode_document("Part", broken, appearance)
    model["geometry_features"][0]["params"]["center"] = sheet
    with pytest.raises(ValueError, match="cycle"):
        decode_document("Part", model, appearance)


@pytest.mark.parametrize("kind", ["Extrude", "Revolve", "Fill"])
def test_isolate_surface_after_profile_deletion(kind, tmp_path):
    doc = PartDocument()
    rim = make(doc, "Circle", center=[8, 0, 0], radius=2, plane={"plane": "XY"})
    params = {"Extrude": dict(direction={"global": "Z"}, length=12),
              "Revolve": dict(axis={"global": "Y"}, angle=270, reverse=True), "Fill": {}}[kind]
    sid = make(doc, kind, profile=[rim], **params)["geometry"]
    snapshot = evaluate(doc)
    plan = Deletion(doc, snapshot, [("geometry", rim["geometry"])])
    assert plan.issues[0].can_isolate
    plan.isolate(("geometry", sid))
    result = plan.draft()
    assert not DependencyGraph(result).parents(("geometry", sid))
    path = tmp_path / f"Independent-{kind}.watPart"
    view = dict(VIEW, hidden_geometry=[sid])
    save_candidate(History(result, evaluate(result)), path, view, None)
    restored, _ = load_history(path)
    assert restored.hidden_geometry == {sid}
    assert restored.snapshot["geometries"][sid]["area"] == pytest.approx(snapshot["geometries"][sid]["area"])


def test_isolate_plane_preserves_its_sketch_origin():
    doc = PartDocument()
    p = make(doc, "Point", x=10, y=20, z=30)
    plane = make(doc, "Plane", method="three_points", points=[p, [14, 22, 30], [10, 20, 34]])
    profile = doc.add_sketch(plane, [rectangle(0, 0, 5, 4)])
    doc.add_feature("Pad", profile["id"], length=5)
    snap = evaluate(doc)
    deletion = Deletion(doc, snap, [("geometry", p["geometry"])])
    deletion.isolate(("geometry", plane["geometry"]))
    updated = evaluate(deletion.draft())
    for axis in ("o", "u", "v"):
        assert updated["frames"][profile["id"]][axis] == pytest.approx(snap["frames"][profile["id"]][axis])


def test_picked_points_remain_local_after_surface_and_plane_changes(tmp_path):
    doc = PartDocument()
    circle = make(doc, "Circle", center=[0,0,0], plane={"plane":"XY"}, radius=5)
    cylinder = make(doc, "Extrude", profile=circle, direction={"global":"Z"}, length=20)
    point = make(doc, "Point", method="on_surface", surface=cylinder, picked_xyz=[6, 0, 12])
    plane = make(doc, "Plane", method="offset", plane={"plane": "XY"}, offset=10)
    spline = make(doc, "Spline", points=[
        {"plane": plane, "picked_xyz": [0, 2, 10]}, [9, 9, 21],
        {"surface": cylinder, "picked_xyz": [0, 6, 8]}])
    h = History(doc, evaluate(doc))
    assert "picked_xyz" in doc.geometry(point["geometry"])["params"]
    assert "picked_xyz" not in str(h.document.geometry_features)
    path = tmp_path/"Associative.watPart"
    save_candidate(h, path, VIEW, None)
    opened, _ = load_history(path)
    draft = opened.draft()
    draft.geometry(cylinder["geometry"])["params"]["length"] = 40
    draft.geometry(plane["geometry"])["params"]["offset"] = 15
    values = evaluate(draft)["geometries"]
    assert values[point["geometry"]]["point"] == pytest.approx([5, 0, 24], abs=1.e-6)
    ends = values[spline["geometry"]]["interpolation"]["points"]
    assert ends[0] == pytest.approx([0, 2, 15])
    assert ends[-1] == pytest.approx([0, 5, 16], abs=1.e-6)
