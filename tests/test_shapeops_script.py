"""ShapeSet construction from the shared Python Console and Model vocabulary."""
from math import pi

import pytest

from watcad import scriptactions, scriptmodel
from watcad.cadscript import execute, parse
from watcad.cadscript_api import reference
from watcad.codehistory import sources
from watcad.document import History, PartDocument, evaluate
from watcad.partfile import load_history, save_candidate

from test_bodyfile import VIEW


SECTION = """plate(100, 60, 10)
corner_holes(d=6, offset=10)
section_plane = plane3d(plane="XY", offset=5)
section = intersection("b0", section_plane)
rim = boundary(section, mode="outer")
wall = extrude_surface(rim, direction="Z", length=30)
limit = plane(plane="XY", offset=20)
piece = split(wall, limit, keep=(50, 0, 10))"""


def test_section_to_sheet_with_individual_hole_reference_and_code_round_trip(tmp_path):
    src = PartDocument()
    history = History(src, evaluate(src))
    doc, snap, bindings, report = execute(src, SECTION)
    section, wall, limit, piece = [report["aliases"][n][1] for n in ("section", "wall", "limit", "piece")]
    assert len(snap["geometries"][section]["components"]) == 5
    assert snap["geometries"][wall]["area"] == pytest.approx(9600)
    assert snap["geometries"][piece]["area"] == pytest.approx(4800)
    assert doc.geometry(section)["params"]["first"] == {"solid": 0}
    history.commit(doc, snap, source=dict(origin="python", code=SECTION, bindings=bindings))
    assert history.hidden_geometry == {wall} and limit not in history.hidden_geometry
    assert history.undo() and not history.hidden_geometry
    assert history.redo() and history.hidden_geometry == {wall}

    hole = next(c for c in snap["geometries"][section]["components"] if c["kind"] == "Circle")
    selection = [(("geometry", section), ("component", hole["key"]), None)]
    context = scriptmodel.summary(doc, snap, 0, selection)
    assert context["selection"][0]["radius"] == pytest.approx(3)
    assert context["selection"][0]["subpart"] == dict(component=hole["key"])
    code = 'pipe = extrude_surface("s1", direction="Z", length=2)\nmeasure_item("s1", keep=True)'
    draft, snap, bindings, report = execute(history.draft(), code, selection=selection)
    pipe = report["aliases"]["pipe"][1]
    assert snap["geometries"][pipe]["area"] == pytest.approx(12*pi)
    assert draft.geometry(pipe)["params"]["profile"] == [{"geometry": section, "component": hole["key"]}]
    assert draft.measures[0]["targets"] == [dict(kind="geometry", id=section, component=hole["key"])]
    history.commit(draft, snap, source=dict(origin="ai", code=code, bindings=bindings))
    path = tmp_path / "Section.watPart"
    record, _ = save_candidate(history, path, dict(VIEW, hidden_geometry=sorted(history.hidden_geometry)), None)
    assert record["metadata"]["schema_version"] == 7
    opened, _ = load_history(path)
    assert opened.hidden_geometry == {wall}
    assert opened.document.geometry_features == draft.geometry_features
    source, = sources(opened, ("geometry", piece))
    assert source["code"] == SECTION
    _, snap, _, _ = execute(opened.draft(), SECTION.replace("offset=20", "offset=18"), rebuild=source)
    assert snap["geometries"][piece]["area"] == pytest.approx(320*13)


def test_project_joined_curves_onto_cylinder_then_split():
    code = """rim = circle3d(center=(0,0,0), radius=10)
cyl = extrude_surface(rim, direction='Z', length=20)
a = line3d(points=[(-3,-20,5),(3,-20,5)])
b = line3d(points=[(3,-20,5),(3,-20,15)])
c = line3d(points=[(3,-20,15),(-3,-20,15)])
d = line3d(points=[(-3,-20,15),(-3,-20,5)])
wire = join([a,b,c,d], tolerance=0.001, keep_inputs=True)
solutions = projection(wire, cyl, direction='Y')
q = projection(wire, cyl, direction='Y', nearest=True)
piece = split(cyl, q)"""
    src = PartDocument()
    draft, snap, _, report = execute(src, code)
    ids = {k: v[1] for k, v in report["aliases"].items()}
    shapes = snap["geometries"]
    assert len(shapes[ids["solutions"]]["components"]) == 2
    nearest, = shapes[ids["q"]]["components"]
    assert 0 < shapes[ids["piece"]]["area"] < shapes[ids["cyl"]]["area"]
    h = History(src, evaluate(src))
    h.commit(draft, snap)
    assert h.hidden_geometry == {ids["cyl"]}
    _, new, _, report = execute(draft,
        f"""chosen = projection("g{ids['wire']}", "g{ids['cyl']}", direction="Y", selected={[nearest['key']]!r})""")
    chosen = new["geometries"][report["aliases"]["chosen"][1]]
    assert chosen["length"] == pytest.approx(nearest["length"])


def test_mutual_trim_and_selected_sheet_edge_point_and_patch():
    code = """a = line3d(points=[(-5, 0, 0), (5, 0, 0)])
b = line3d(points=[(0, -4, 0), (0, 4, 0)])
corner = trim3d(a, b, keep=[(3, 0, 0), (0, 2, 0)])
u = extrude_surface(a, direction="Z", length=20)
v = extrude_surface(b, direction="Z", length=20)
sheet = trim3d(u, v, other2=True)
section = intersection(u, v)"""
    draft, snap, _, report = execute(PartDocument(), code)
    ids = {k: v[1] for k, v in report["aliases"].items()}
    sheet = ids["sheet"]
    assert snap["geometries"][ids["corner"]]["length"] == pytest.approx(9)
    assert snap["geometries"][ids["section"]]["length"] == pytest.approx(20)
    assert snap["geometries"][sheet]["area"] == pytest.approx(180)
    selection = [(("geometry", sheet), token, None)
                 for token in [("edge", 0), ("edge", 0, "start"), ("face", 1)]]
    context = scriptmodel.summary(draft, snap, 0, selection)
    assert [s["shape"] for s in context["selection"]] == ["line", "point", "plane"]
    code = """edge = extract('s1', propagation='none')
pt = point3d(method='between', points=['s2',(3,4,5)])
patch = extract(['s3'])
measure_item('s1', keep=True)
measure_item('s3', keep=True)"""
    doc, snap, _, report = execute(draft, code, selection=selection)
    edge, point, patch = [doc.geometry(report["aliases"][k][1]) for k in ("edge", "pt", "patch")]
    assert edge["params"]["elements"] == [dict(geometry=sheet, edge=0)]
    assert point["params"]["points"][0] == dict(geometry=sheet, edge=0, role="start")
    assert patch["params"]["elements"] == [dict(geometry=sheet, face=1)]
    assert snap["geometries"][patch["id"]]["area"] == pytest.approx(snap["geometries"][sheet]["faces"][1]["area"])
    assert doc.measures[0]["targets"] == [dict(kind="geometry", id=sheet, edge=0)]
    assert doc.measures[1]["targets"] == [dict(kind="geometry", id=sheet, face=1)]
    assert doc.measures[1]["result"]["area"] == pytest.approx(snap["geometries"][patch["id"]]["area"])


def test_model_reference_and_panel_commands():
    for command, prompt in (("projection", "投影"), ("intersection", "断面線"), ("boundary", "境界"),
                            ("extract", "抽出"), ("join", "結合"), ("split", "分割"), ("trim3d", "トリム")):
        assert command + "(" in reference(prompt)
        panel = "Trim" if command == "trim3d" else command.title()
        assert scriptactions.validate([f"panel('{panel}')"])


@pytest.mark.parametrize("command", [
    "projection('s1','s2',nearest=True,selected=['Line'])", "intersection('b0',None)",
    "join(['s1','s2'], tolerance=-1)", "join(['s1','s2'],tangency=1)", "extract('s1',propagation='xyz')",
    "boundary('s1',mode='invalid')", "split('s1','s2',both=True,remove=(0,0,0))",
    "trim3d('s1','s2',keep=[(0,1)])", "projection('s1','s2',selected=['bad/path'])",
    "intersection('b0','XY',selected=['Line','Line'])",
])
def test_invalid_arguments_rejected_before_evaluation(command):
    with pytest.raises(ValueError, match="Line"):
        parse(command)
