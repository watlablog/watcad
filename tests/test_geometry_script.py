"""Construction commands use the same replay, IDs and validation as the GUI."""
import json
from math import pi

import pytest

from watcad import scriptactions, scriptmodel
from watcad.cadscript import execute, parse
from watcad.cadscript_api import reference
from watcad.codehistory import sources
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partfile import load_history, save_candidate
from watcad.scriptgeometry import EXAMPLE
from test_bodyfile import VIEW


def test_geometry_example_saved_as_shared_source_and_rebuilt(tmp_path):
    doc = PartDocument()
    history = History(doc, evaluate(doc))
    draft, snapshot, bindings, report = execute(doc, EXAMPLE)
    assert not doc.geometry_groups and not doc.geometry_features
    assert not draft.features and snapshot["metrics"] is None
    assert report["aliases"]["group"] == ("group", 1)
    assert report["aliases"]["support"] == ("geometry", 5)
    assert snapshot["geometries"][7]["area"] > 0
    scriptmodel.verify(doc, draft, snapshot, bindings, report, dict(body_id=0, selection=[]),
                       dict(prompt="3D 曲線と押し出し面を作成", selection=[], requirements=[]))
    assert "Extrude.1" in report["affected"] and report["unverified"]
    history.commit(draft, snapshot, source=dict(origin="ai", bindings=bindings, code=EXAMPLE))
    assert not sources(history, ("body", 0))
    for key in (("group", 1), ("geometry", 5), ("geometry", 7)):
        source, = sources(history, key)
        assert source["api_version"] == 3 and source["code"] == EXAMPLE and source["status"] == "Original"
    path = tmp_path / "Construction.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.geometry_features == draft.geometry_features
    edited = opened.draft()
    edited.geometry(3)["params"]["x"] = 120.
    opened.commit(edited, evaluate(edited))
    source, = sources(opened)
    assert source["status"] == "Manually Modified"
    code = EXAMPLE.replace("length=30", "length=50")
    new, snap, bindings, report = execute(opened.draft(), code, rebuild=source)
    assert new.geometry(3)["params"]["x"] == 120.
    assert new.geometry(7)["params"]["length"] == 50.
    opened.commit(new, snap, source=dict(source, code=code, bindings=bindings, changed=report["changed"]))
    assert sources(opened)[0]["status"] == "Mixed"
    assert opened.undo() and opened.document.geometry(7)["params"]["length"] == 30.


def test_replay_surface_measurements_and_appearance():
    code = """outer = new_group("Custom 基準面")
nested = new_group(parent=outer)
rim = circle3d(center=(0,0,0), radius=10)
sheet = extrude_surface(rim, direction="Z", length=30)
measure_item(sheet, keep=True)
appearance(sheet, color='00aabb', transparency=60)
use_group(outer)
base = plane(plane='XY',offset=5)
p = point3d(method="on_surface",surface=sheet,u=0.25,v=0.5)
n = line3d(method="normal",point=p,surface=sheet,end=10)
t = plane(method='tangent',surface=sheet,point=p)"""
    doc, snap, bindings, report = execute(PartDocument(), code)
    assert doc.group(1)["name"] == "Custom 基準面"
    assert doc.active_geometry_group_id == 1 and doc.geometry(3)["group_id"] == 2
    assert doc.appearance["geometry", 4]["transparency"] == 60
    assert report["measurements"][0][2]["area"] == pytest.approx(600*pi)
    assert doc.measures[0]["targets"] == [dict(kind="geometry", id=4)]
    modified, snap, _, _ = execute(doc, "set_geometry('g3','radius',15)")
    assert snap["measure_results"][doc.measures[0]["id"]]["area"] == pytest.approx(900*pi)
    assert modified.geometry(3)["params"]["radius"] == 15
    doc.geometry(3)["params"]["private_label"] = 50
    context = scriptmodel.summary(doc, snap, 0, [(("geometry", 3), None, None)])
    assert context["selection"][0]["ref"] == "g3" and context["work_group"] == "t1"
    safe = json.dumps(context)
    assert "Custom" not in safe and "mesh" not in safe and "triangles" not in safe and "private_label" not in safe


def test_ai_geometry_panel_and_tree_actions():
    doc, snap, _, report = execute(PartDocument(), EXAMPLE)
    actions = scriptactions.validate(["visibility('group',True)", "select(['p1','p2','p3'])", "panel('Plane')"],
                                     with_code=True)
    scriptactions.resolve(actions, doc, 0, report["aliases"], [], snap)
    assert actions[0].args["keys"] == [("group", 1)]
    assert actions[1].args["keys"] == [("geometry", i) for i in (2, 3, 4)]
    changes = scriptactions.validate(["panel('Edit','g7')"])
    scriptactions.resolve(changes, doc, 0, {}, [], snap)
    assert changes[0].args["key"] == ("geometry", 7)


def test_shapeset_body_and_nested_parents_survive_scripting_and_reopen(tmp_path):
    code = """new_body('cover')
base = new_group("取付基準", parent="b0")
centers = new_group("穴の中心", parent=base)
point3d(10, 10, 0)
outer = new_group(parent='cover')
use_group(base)
plane(plane="XY", offset=5)"""
    original = PartDocument()
    doc, snap, bindings, report = execute(original, code)
    owner = report["aliases"]["cover"][1]
    assert report["owner"] == owner
    assert doc.group(2)["body_id"] == 0
    assert doc.group(3)["parent_id"] == 2
    assert doc.group(5)["body_id"] == owner
    assert doc.group(5)["name"] == "ShapeSet.1"
    assert doc.geometry(4)["group_id"] == 3 and doc.geometry(6)["group_id"] == 2
    context = scriptmodel.summary(doc, snap, owner, [])
    assert context["group_parents"] == {"t2": "b0", "t3": "t2", "t5": f"b{owner}"}
    assert "取付基準" not in json.dumps(context, ensure_ascii=False)
    assert "new_group(" in reference("ShapeSetを作成")
    history = History(original, evaluate(original))
    history.commit(doc, snap, source=dict(origin="python", bindings=bindings, code=code))
    path = tmp_path / "Groups.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.geometry_groups == doc.geometry_groups
    assert opened.active_geometry_group_id == 2
    assert sources(opened, ("group", 5))[0]["status"] == "Original"
    moved = opened.draft()
    moved.move_groups([5], body_id=0)
    opened.commit(moved, opened.snapshot)
    assert sources(opened, ("group", 5))[0]["status"] == "Manually Modified"


def test_shapeset_rejects_non_container_parent_and_body_as_work_group():
    with pytest.raises(ValueError, match="ShapeSet"):
        execute(PartDocument(), 'p = point3d(0,0,0)\nnew_group(parent=p)')
    with pytest.raises(ValueError, match="ShapeSet"):
        execute(PartDocument(), "use_group('b0')")


def test_solid_to_surface_to_solid_uses_associative_support():
    code = """plate(100,60,10)
surface = extract_surface('top')
base = plane(plane=surface, offset=5)
along = line3d(method='point_direction', point=(0,0,0), direction='Z')
new_body()
sketch(base)
rectangle(0,0,10,20)
pad(2,direction=along)"""
    doc, snap, _, _ = execute(PartDocument(), code)
    assert doc.features[-1]["direction_ref"]["kind"] == "geometry"
    assert doc.sketches[-1]["support"] == {"geometry": doc.geometry_features[1]["id"]}
    assert snap["frames"][doc.sketches[-1]["id"]]["o"][2] == pytest.approx(15.)
    doc.features[0]["length"] = 15.
    assert evaluate(doc)["frames"][doc.sketches[-1]["id"]]["o"][2] == pytest.approx(20.)


def test_selected_hole_center_and_projected_reference():
    src = sample_document()
    snap = evaluate(src)
    i = next(i for i, ref in enumerate(snap["topology_keys"]["edge"]) if ref and ref[2] == "circle")
    edge = snap["topology_keys"]["edge"][i]
    code = """center = point3d(method='center',curve='s1')
origin = plane(method='parallel',plane='XY',point=center)
sketch(origin)
circle(0,0,5)
coincident('e1.center',center)"""
    result, snap, _, _ = execute(src, code, selection=[(edge, None, None)])
    point, plane = result.geometry_features
    assert snap["geometries"][plane["id"]]["frame"]["o"] == snap["geometries"][point["id"]]["point"]
    assert next(iter(result.sketches[-1]["external_refs"].values()))["key"] == ("geometry", point["id"])


def test_open_sketch_as_surface_profile():
    code = """sketch()
rectangle(0,0,20,20)
circle(10,10,8)
patch = fill_surface()
generator = line3d(points=[(10,0,0),(10,0,30)])
cyl = revolve_surface(generator,axis="Z")
quarter = arc3d(center=(0,0,0),radius=3,start=0,end=90)"""
    doc, snap, _, report = execute(PartDocument(), code)

    def lookup(name):
        return snap["geometries"][report["aliases"][name][1]]

    assert lookup("patch")["area"] == pytest.approx(400-16*pi)
    assert lookup("cyl")["area"] == pytest.approx(600*pi)
    assert lookup("quarter")["length"] == pytest.approx(1.5*pi)
    assert len(doc.sketches) == 1
    assert "spline3d(" in reference("3D曲線の押し出し面を作る")


@pytest.mark.parametrize("bad", [
    "a = point3d(0,0,0)\na = point3d(1,0,0)", "a = plate(1,2,3)",
    "a = point3d(1,2,3)\nb = point3d(a.x,0,0)", "a = line3d(points=[b,c])",
    "a = point3d(0,1,2)\na.__class__()", "point3d(1,2,3,method='center')",
    "line3d(points=[])", "p = point3d(x=2+1)", "s1 = point3d(0,1,2)",
    "a=b=point3d(0,0,0)", "set_geometry('g2','kind',5)",
])
def test_handles_do_not_enable_arbitrary_python(bad):
    with pytest.raises(ValueError, match="Line"):
        parse(bad)
