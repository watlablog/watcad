"""Cross-operation checks on the SMLib worker's actual geometry."""
import math
import pickle
from pathlib import Path

import pytest

from test_bodyfile import VIEW
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import PartDocument, History, evaluate, sample_document
from watcad.measurement import direct, solid_target
from watcad.partfile import save_candidate, load_history


def add(doc, kind, **params):
    return {"geometry": doc.add_geometry(kind, **params)["id"]}


def line(doc, a, b):
    return add(doc, "Line", method="two_points", points=[a, b])


def shape(doc, ref):
    return evaluate(doc)["geometries"][ref["geometry"]]


def round_trip(doc, tmp_path):
    s = evaluate(doc)
    pickle.dumps(s)
    h = History(doc, s)
    path = tmp_path/"Derive.watPart"
    data, _ = save_candidate(h, path, VIEW, None)
    assert data["metadata"]["schema_version"] == 7
    return load_history(path)[0]


def test_section_to_wall_and_kept_hole_measure(tmp_path, monkeypatch):
    from watcad import document
    doc = sample_document()
    base = add(doc, "Plane", method="offset", plane="XY", offset=5)
    section = add(doc, "Intersection", first={"solid": 0}, second=base)
    outside = add(doc, "Boundary", source=section, mode="outer")
    wall = add(doc, "Extrude", profile=[outside], direction="Z", length=30)
    old = document._evaluate_native
    builds = []

    def counted(*a, **k):
        builds.append(1)
        return old(*a, **k)

    monkeypatch.setattr(document, "_evaluate_native", counted)
    s = evaluate(doc)
    assert len(builds) == 1
    assert not s.get("exports")
    results = s["geometries"]
    assert results[wall["geometry"]]["area"] == pytest.approx(9600)
    assert results[section["geometry"]]["length"] == pytest.approx(320+24*math.pi)
    choices = results[section["geometry"]]["components"]
    chosen = next(c for c in choices if c.get("center") == pytest.approx([90, 50, 5]))
    ref = dict(section, component=chosen["key"])
    center = add(doc, "Point", method="center", curve=ref)
    graph = DependencyGraph(doc)
    section_id = ("geometry", section["geometry"])
    assert {link.source for link in graph.parents(section_id)} == {
        ("body", 0), ("geometry", base["geometry"]), ("feature", doc.features[-1]["id"])}
    assert ("geometry", wall["geometry"]) in graph.downstream([("feature", doc.features[0]["id"])])
    measure = doc.add_measure("item", [dict(kind="geometry", id=ref["geometry"], component=ref["component"])], {})
    measure["result"] = direct(doc, s, measure)
    assert measure["result"]["radius"] == pytest.approx(3)
    h = round_trip(doc, tmp_path)
    assert h.document.measures[0]["result"]["center"] == pytest.approx([90,50,5])
    draft = h.draft()
    draft.geometry(base["geometry"])["params"]["offset"] = 7
    assert shape(draft, center)["point"] == pytest.approx([90,50,7])
    draft.geometry(center["geometry"])["params"]["curve"]["component"] = "missing"
    with pytest.raises(ValueError, match="missing|ambiguous"):
        evaluate(draft)


def test_boundary_extract_real_face_and_surface_edges(tmp_path):
    doc = sample_document()
    snapshot = evaluate(doc)
    top = solid_target(snapshot, "face", 5)
    outer = add(doc, "Boundary", source=top, mode="outer")
    holes = add(doc, "Boundary", source=top, mode="inner")
    inner_face = add(doc, "Extract", surface=top)
    from_sheet = add(doc, "Boundary", source=inner_face)
    ring = add(doc, "Fill", profile=[outer, holes])
    corner = add(doc, "Extract", elements=[dict(inner_face,edge=0,role="start")])
    side = add(doc, "Extract", elements=[dict(inner_face,edge=0)])
    s = evaluate(doc)
    g = s["geometries"]
    assert len(g[from_sheet["geometry"]]["components"]) == 5
    assert g[ring["geometry"]]["area"] == pytest.approx(6000-36*math.pi)
    assert g[side["geometry"]]["kind"] == "Line"
    assert g[corner["geometry"]]["point"] == pytest.approx(g[side["geometry"]]["points"][0])
    for target in [dict(kind="geometry",id=inner_face["geometry"],edge=0),
                   dict(kind="geometry",id=outer["geometry"])]:
        rec = doc.add_measure("item", [target], {})
        rec["result"] = direct(doc,s,rec)
    assert doc.measures[-1]["result"]["length"] == pytest.approx(320)
    assert not round_trip(doc, tmp_path).document.measures[0]["error"]


def test_cylinder_replay_projection_selection_and_split(tmp_path):
    d = PartDocument()
    c = add(d, "Circle", method="center_radius", plane="XY", center=[0,0,0], radius=10)
    cylinder = add(d, "Extrude", profile=[c], direction="Z", length=20)
    rims = add(d, "Boundary", source=cylinder)
    assert shape(d, rims)["length"] == pytest.approx(40*math.pi)
    points = [[-3,-20,5],[3,-20,5],[3,-20,15],[-3,-20,15]]
    sides = [line(d, a,b) for a,b in zip(points, points[1:]+points[:1])]
    loop = add(d, "Join", elements=sides)
    projected = add(d, "Projection", projected=[loop], support=cylinder, direction="Y")
    candidates = shape(d, projected)["candidates"]
    assert len(candidates) == 2
    chosen = next(c for c in candidates if c["parts"][0]["points"][0][1] < 0)
    d.geometry(projected["geometry"])["params"]["selected"] = [chosen["key"]]
    split = add(d, "Split", target=cylinder, cutter=projected)
    s = round_trip(d, tmp_path).snapshot["geometries"][split["geometry"]]
    assert s["area"] == pytest.approx(400*math.pi - 200*math.asin(.3), abs=.001)
    assert len(s["regions"]) == 2
    d.geometry(c["geometry"])["params"]["radius"] = 12
    edited = evaluate(d)["geometries"]
    assert edited[projected["geometry"]]["parts"][0]["points"][0][1] < -11
    assert edited[split["geometry"]]["area"] == pytest.approx(
        480*math.pi - 240*math.asin(.25), abs=.001)


def test_planes_point_projection_and_curve_trimming(tmp_path):
    d = PartDocument()
    x = line(d, [-5,0,0],[5,0,0])
    y = line(d, [0,-4,0],[0,4,0])
    cross = add(d, "Intersection", first=x, second=y)
    split = add(d, "Split", target=x, cutter=cross, other=True)
    corner = add(d, "Trim", target=x, cutter=y, keep=[[-2,0,0],[0,2,0]])
    axis = add(d, "Intersection",first="XY",second="YZ")
    yz = add(d, "Projection", projected=[y], support="YZ")
    q = add(d, "Point",method="coordinates",x=1,y=2,z=3)
    shadow = add(d, "Projection", projected=[q], support="XY", direction=[1,0,1])
    g = round_trip(d, tmp_path).snapshot["geometries"]
    assert g[cross["geometry"]]["point"] == pytest.approx([0,0,0])
    assert g[split["geometry"]]["points"][0] == pytest.approx([0,0,0])
    assert g[corner["geometry"]]["length"] == pytest.approx(9)
    assert g[axis["geometry"]]["kind"] == "Line"
    assert g[yz["geometry"]]["length"] == pytest.approx(8)
    assert g[shadow["geometry"]]["point"] == pytest.approx([-2,2,0])


def test_trim_and_surface_join_roundtrip(tmp_path):
    d = PartDocument()
    a = line(d, [-5,0,0],[5,0,0])
    b = line(d, [0,-4,0],[0,4,0])
    x, y = (add(d,"Extrude", profile=[p],direction="Z",length=20) for p in (a,b))
    cross = add(d, "Intersection",first=x,second=y)
    trimmed = add(d,"Trim",target=x,cutter=y,remove=[[1,0,5],[0,-2,5]])
    join = add(d,"Join",elements=[dict(trimmed,face=0),dict(trimmed,face=1)],tolerance=.001)
    loaded = round_trip(d, tmp_path)
    assert loaded.snapshot["geometries"][cross["geometry"]]["length"] == pytest.approx(20)
    assert loaded.snapshot["geometries"][join["geometry"]]["area"] == pytest.approx(180)
    moved = loaded.draft()
    moved.geometry(x["geometry"])["params"]["length"] = 30
    # A shorter, finite cutter leaves one connected face past its end.
    with pytest.raises(ValueError, match="does not divide"):
        evaluate(moved)
    moved.geometry(y["geometry"])["params"]["length"] = 30
    assert shape(moved, trimmed)["area"] == pytest.approx(270)


@pytest.mark.parametrize("end,options,reason", [
    ([0,1,0],{}, "gap"), ([1,1,0],{"tangency":True}, "tangent"),
])
def test_invalid_join_does_not_mutate_inputs(end, options, reason):
    d = PartDocument()
    a = line(d,[0,0,0],[1,0,0])
    b = line(d,[1,0,0] if options else [0,2,0],end)
    h = History(d,evaluate(d))
    draft = h.draft()
    add(draft,"Join",elements=[a,b],**options)
    with pytest.raises(ValueError,match=reason):
        evaluate(draft)
    assert not h.hidden_geometry and len(h.document.geometry_features)==2



def test_joined_wires_split_only_at_crossings_and_use_distance_on_contour():
    d = PartDocument()
    points = [[-5,-3,0], [5,-3,0], [5,3,0], [-5,3,0]]
    rectangle = add(d, "Join", elements=[line(d, a, b)
                    for a, b in zip(points, points[1:] + points[:1])])
    middle = add(d, "Point", method="on_curve", curve=rectangle, distance=13)
    cut = line(d, [0,-8,0], [0,8,0])
    half = add(d, "Split", target=rectangle, cutter=cut, keep=[[5,1,0]])
    result = evaluate(d)["geometries"]
    assert result[middle["geometry"]]["point"] == pytest.approx([5,0,0])
    value = result[half["geometry"]]
    assert value["length"] == pytest.approx(16)
    assert len(value["regions"]) == 2 and len(value["parts"]) == 3
    assert value["parts"][0]["points"][0] == pytest.approx([0,-3,0])


def test_split_at_existing_join_and_across_circle_seam():
    d = PartDocument()
    a = line(d, [0,0,0], [6,0,0])
    b = line(d, [6,0,0], [6,8,0])
    wire = add(d, "Join", elements=[a,b])
    corner = add(d, "Point", method="coordinates", x=6, y=0, z=0)
    after = add(d, "Split", target=wire, cutter=corner, other=True)
    circle = add(d, "Circle", method="center_radius", plane="XY", center=[0,0,0], radius=4)
    axis = line(d, [0,-8,0], [0,8,0])
    arc = add(d, "Split", target=circle, cutter=axis)
    result = evaluate(d)["geometries"]
    assert result[after["geometry"]]["length"] == pytest.approx(8)
    assert result[arc["geometry"]]["length"] == pytest.approx(4*math.pi)
    assert len(result[arc["geometry"]]["regions"]) == 2


def test_boundary_propagation_of_solid_side_and_hole():
    d = sample_document()
    s = evaluate(d)
    top = next(i for i, e in enumerate(s["mesh"]["edges"])
               if all(abs(p[2]-10) < 1e-6 for p in e) and math.dist(e[0], e[-1]) > 90)
    rim = next(i for i, k in enumerate(s["topology_keys"]["edge"]) if k and k[2] == "circle")
    refs = [add(d, "Boundary", source=solid_target(s, "edge", index), mode=mode)
            for index, mode in ((top, "none"), (top, "complete"), (top, "tangent"), (rim, "complete"))]
    g = evaluate(d)["geometries"]
    assert [g[r["geometry"]]["length"] for r in refs] == pytest.approx([100,320,100,6*math.pi])


def test_lost_sheet_edge_is_not_reassigned_to_another_patch(tmp_path):
    d = PartDocument()
    a = line(d, [-5,0,0], [5,0,0])
    b = line(d, [5,0,0], [5,8,0])
    shell = add(d, "Extrude", profile=[a, b], direction="Z", length=10)
    edge = add(d, "Extract", elements=[dict(shell, edge=0)])
    history = round_trip(d, tmp_path)
    edited = history.draft()
    edited.geometry(shell["geometry"])["params"]["length"] = 15
    assert shape(edited, edge)["kind"] == "Line"
    edited.geometry(shell["geometry"])["params"]["profile"] = [b]
    with pytest.raises(ValueError, match="surface topology changed"):
        evaluate(edited)
    assert len(history.snapshot["geometries"][shell["geometry"]]["faces"]) == 2


def test_section_rebuilds_on_prior_solid_and_detects_last_solid_deletion():
    d = sample_document()
    base = add(d, "Plane", method="offset", plane="XY", offset=5)
    cut = add(d, "Intersection", first={"solid": 0}, second=base)
    pocket = ("feature", d.features[-1]["id"])
    plan = Deletion(d, evaluate(d), [pocket])
    assert not plan.issues
    edited = plan.draft()
    assert shape(edited, cut)["length"] == pytest.approx(320)
    plan = Deletion(edited, evaluate(edited), [("feature", edited.features[0]["id"])])
    assert any(issue.key == ("geometry", cut["geometry"]) for issue in plan.issues)


def test_nearest_projection_keeps_each_independent_input():
    d = PartDocument()
    p = add(d, "Point", method="coordinates", x=0, y=-15, z=5)
    q = add(d, "Point", method="coordinates", x=0, y=20, z=10)
    c = add(d, "Circle", method="center_radius", plane="XY", center=[0,0,0], radius=10)
    cylinder = add(d, "Extrude", profile=[c], direction="Z", length=20)
    projected = add(d, "Projection", projected=[p,q], support=cylinder, direction="Y", nearest=True)
    value = shape(d, projected)
    assert len(value["candidates"]) == 4
    assert len(value["components"]) == 2
    assert value["components"][0]["point"] == pytest.approx([0,-10,5])
    assert value["components"][1]["point"] == pytest.approx([0,10,10])


def test_concentric_boundaries_are_selectable_and_follow_radius_changes(tmp_path):
    d = PartDocument()
    curves = [add(d, "Circle", method="center_radius", center=[0,0,0], radius=r, plane="XY")
              for r in (10,5)]
    ring = add(d, "Fill", profile=curves)
    loops = add(d, "Boundary", source=ring)
    components = shape(d, loops)["components"]
    assert len({c["key"] for c in components}) == 2
    inner = next(c["key"] for c in components if c["radius"] < 6)
    wall = add(d, "Extrude", profile=[dict(loops, component=inner)], direction="Z", length=20)
    history = round_trip(d, tmp_path)
    assert history.snapshot["geometries"][wall["geometry"]]["area"] == pytest.approx(200*math.pi)
    edited = history.draft()
    edited.geometry(curves[1]["geometry"])["params"]["radius"] = 6
    assert shape(edited, wall)["area"] == pytest.approx(240*math.pi)



def test_manual_cylinder_example_can_rebuild_from_saved_code():
    from watcad.cadscript import execute
    from watcad.codehistory import sources
    path = Path(__file__).resolve().parents[1]/"docs"/"assets"/"parts"/"Cylinder Window.watPart"
    history, _ = load_history(path)
    shell = history.document.geometry_features[-1]
    assert shell["kind"] == "Split"
    source, = sources(history, ("geometry", shell["id"]))
    assert history.snapshot["geometries"][shell["id"]]["area"] == pytest.approx(1195.699, abs=.001)
    code = source["code"].replace("radius=10", "radius=12")
    _, snap, _, _ = execute(history.draft(), code, rebuild=source)
    assert snap["geometries"][shell["id"]]["area"] == pytest.approx(1447.321, abs=.001)
