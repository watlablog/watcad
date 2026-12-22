"""Exercise selection, previews and committed geometry through the Qt workbench."""
import math

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from test_boolean_gui import install
from test_geometry_workbench import commit, ready, window
from test_part_tree import click
from watcad.document import PartDocument, sample_document


def preview(w):
    assert w.panel.preview.isEnabled(), w.panel.hint()
    w.panel.preview.click()
    ready(w)
    assert w.geometry_command.preview is not None, w.panel.error.text()
    doc, snapshot, ids = w.geometry_command.preview
    return snapshot["geometries"][ids[-1]]


def line(doc, a, b):
    return {"geometry": doc.add_geometry("Line", method="two_points", points=[a, b])["id"]}


def test_section_contours_select_reuse_and_reedit(window):
    w = window
    doc = sample_document()
    plane = doc.add_geometry("Plane", plane="XY", method="offset", offset=5)["id"]
    install(w, doc)
    w.viewport.set_view("top")
    w.viewport.fit()
    w.geometry_actions["Intersection"].trigger()
    click(w, ("body", 0))
    click(w, ("geometry", plane))
    assert w.panel.params["first"] == {"solid": 0}
    section = preview(w)
    assert len(section["components"]) == w.panel.results.listing.count() == 5
    layer = w.viewport.geometry_layer
    assert len(layer.results) == 5
    xy = w.viewport.qt_position([13, 10, 5])
    picked = w.geometry_command.result_at(*xy)
    assert picked is not None
    w.preselection.click(*xy)
    assert len(w.panel.params["selected"]) == 4
    assert len(preview(w)["components"]) == 4
    w.panel.results.reset()
    assert "selected" not in w.panel.params
    ident = commit(w)
    assert not layer.results
    w.preselection.click(*xy)
    w.preselection.click(*w.viewport.qt_position([93, 10, 5]), toggle=True)
    assert len(w.part_selection.items) == 2
    w.start_measure("between")
    ready(w)
    assert w.measure_command.result["distance"] == pytest.approx(80.)
    assert all("Contour" in field.text() for field in w.panel.fields)
    w.measure_command.close()
    assert len(w.part_selection.items) == 2
    w.start_geometry("Extract")
    assert len({e["component"] for e in w.panel.params["elements"]}) == 2
    w.escape()
    click(w, ("geometry", ident))
    w.start_geometry("Boundary")
    mode = w.panel.fields["mode"]
    mode.setCurrentIndex(mode.findData("outer"))
    assert preview(w)["length"] == pytest.approx(320)
    outer = commit(w)
    click(w, ("geometry", outer))
    w.start_geometry("Extrude")
    w.panel.pick({"global": "Z"})
    w.panel.fields["length"].setValue(30.)
    wall = commit(w)
    assert layer.values[wall]["area"] == pytest.approx(9600.)
    w.start_geometry("Intersection", ident)
    assert len(preview(w)["components"]) == 5
    assert w.panel.results.active
    assert w.geometry_command.result_at(*xy) is not None
    w.escape()


def test_cylinder_projection_join_and_split(window):
    w = window
    doc = PartDocument()
    rim = doc.add_geometry("Circle", method="center_radius", center=[0, 0, 0], plane="XY", radius=10)
    cylinder = doc.add_geometry("Extrude", profile=[{"geometry": rim["id"]}], direction="Z", length=20)["id"]
    pts = [[-3, -20, 5], [3, -20, 5], [3, -20, 15], [-3, -20, 15]]
    rectangle = [line(doc, a, b)["geometry"] for a, b in zip(pts, pts[1:]+pts[:1])]
    install(w, doc)
    for index in rectangle:
        w.part_selection.pick(("geometry", index), toggle=True)
    w.geometry_actions["Join"].trigger()
    joined = commit(w)
    assert w.history.hidden_geometry == set(rectangle)
    w.undo()
    assert not w.history.hidden_geometry
    w.redo()
    assert w.history.hidden_geometry == set(rectangle)
    w.start_geometry("Projection")
    w.panel.method.setCurrentIndex(w.panel.method.findData("direction"))
    w.geometry_command.pick(("geometry", joined))
    w.geometry_command.pick(("geometry", cylinder))
    w.panel.pick({"global": "Y"})
    assert len(preview(w)["components"]) == 2
    w.panel.fields["nearest"].setChecked(True)
    assert len(preview(w)["components"]) == 1
    projected = commit(w)
    w.start_geometry("Split")
    w.geometry_command.pick(("geometry", cylinder))
    w.geometry_command.pick(("geometry", projected))
    g = preview(w)
    assert len(g["regions"]) == 2
    assert all(len(choice["mesh"]["triangles"]) for choice in g["regions"])
    assert w.panel.results.active
    w.panel.fields["other"].toggle()
    other = preview(w)
    assert g["area"] + other["area"] == pytest.approx(400 * math.pi, abs=.01)
    if other["area"] < g["area"]:
        w.panel.fields["other"].toggle()
    split = commit(w)
    assert w.history.snapshot["geometries"][split]["area"] > 1000
    assert w.history.hidden_geometry == {*rectangle, cylinder}
    assert {split, projected}.issubset(w.viewport.geometry_layer.actors)


def test_crossing_sheets_preview_and_trim(window):
    w = window
    doc = PartDocument()
    x = line(doc, [-5, 0, 0], [5, 0, 0])
    y = line(doc, [0, -4, 0], [0, 4, 0])
    a, b = [doc.add_geometry("Extrude", profile=[c], direction="Z", length=20)["id"] for c in (x, y)]
    install(w, doc)
    w.start_geometry("Trim")
    for ident in (a, b):
        w.geometry_command.pick(("geometry", ident))
    result = preview(w)
    choices = w.panel.results
    assert len(result["regions"]) == choices.listing.count() == 4
    assert len(w.viewport.geometry_layer.results) == 4
    assert sum(actor.prop.opacity < .5 for _, actor, *_ in w.viewport.geometry_layer.results) == 2
    w.panel.set_target("target")
    assert not w.viewport.geometry_layer.results
    assert w.viewport.geometry_layer.actors[a][0].visibility
    result = preview(w)
    assert choices.active
    choices.mode.setCurrentIndex(1)
    index = next(i for i, g in enumerate(result["regions"]) if g["source"] == 0 and not g["selected"])
    w.viewport.set_view("front")
    xy = w.viewport.qt_position(result["regions"][index]["point"])
    assert w.geometry_command.result_at(*xy) == index
    w.preselection.click(*xy)
    assert "remove" in w.panel.params
    assert w.viewport.geometry_layer.results[index][1].prop.opacity > .5
    assert not w.geometry_command.timer.isActive()
    assert preview(w)["area"] == pytest.approx(180.)
    w.panel.fields["keep_inputs"].setChecked(True)
    assert "remove" in w.panel.params
    ident = commit(w)
    assert {a, b, ident}.issubset(w.viewport.geometry_layer.actors)
    assert not w.viewport.geometry_layer.results


def test_sheet_endpoint_and_edge_pick(window):
    w = window
    doc = PartDocument()
    x = line(doc, [10, 5, 0], [30, 5, 0])
    sheet = doc.add_geometry("Extrude", profile=[x], direction="Z", length=20)["id"]
    install(w, doc)
    w.viewport.set_view("front")
    w.viewport.fit()
    w.start_geometry("Line")
    for point in ([10, 5, 20], [30, 5, 20]):
        w.preselection.click(*w.viewport.qt_position(point))
    assert all(p["geometry"] == sheet and "role" in p for p in w.panel.params["points"])
    assert preview(w)["length"] == pytest.approx(20.)
    w.escape()
    w.preselection.click(*w.viewport.qt_position([20, 5, 20]))
    w.start_measure("item")
    assert w.measure_command.result["length"] == pytest.approx(20.)
    assert "Edge" in w.panel.fields[0].text()
    w.measure_command.close()
    w.start_geometry("Extract")
    assert "edge" in w.panel.params["elements"][0]
    assert preview(w)["length"] == pytest.approx(20.)
    w.escape()


def test_pick_a_single_sheet_patch_or_measure_the_whole_tree_item(window):
    w = window
    doc = PartDocument()
    x = line(doc, [-6, 0, 0], [6, 0, 0])
    y = line(doc, [6, 0, 0], [6, 5, 0])
    sheet = doc.add_geometry("Extrude", profile=[x, y], direction="Z", length=20)["id"]
    install(w, doc)
    w.viewport.set_view("front")
    w.start_measure("item")
    w.viewport.select_at(*w.viewport.qt_position([2., 0., 10.]))
    assert "face" in w.measure_command.targets[0]
    assert "Face" in w.panel.fields[0].text()
    assert w.measure_command.result["area"] == pytest.approx(240.)
    click(w, ("geometry", sheet))
    assert w.measure_command.targets[0] == {"kind": "geometry", "id": sheet}
    assert w.measure_command.result["area"] == pytest.approx(340.)
    w.measure_command.close()


def test_join_fill_reuse_solid_during_preview_accept_and_undo(window, monkeypatch):
    w = window
    doc = sample_document()
    pts = [[0, 0, 14], [100, 0, 14], [100, 60, 14], [0, 60, 14]]
    lines = [line(doc, a, b)["geometry"] for a, b in zip(pts, pts[1:] + pts[:1])]
    install(w, doc)
    start = w.history.snapshot
    for i in lines:
        w.part_selection.pick(("geometry", i), toggle=True)
    w.start_geometry("Join")
    layer = w.viewport.geometry_layer
    original_actor = layer.actors[lines[0]][0]
    submitted = []
    submit = w.kernel.extend_geometry

    def counted(*args):
        submitted.append(args[0].step_ids()[-1])
        return submit(*args)

    monkeypatch.setattr(w.kernel, "extend_geometry", counted)
    assert preview(w)["length"] == pytest.approx(320)
    assert layer.actors[lines[0]][0] is original_actor
    joined = commit(w)
    wire = w.history.snapshot
    assert wire["bodies"] is start["bodies"]
    assert joined not in start["geometries"]
    assert set(lines) == w.history.hidden_geometry
    w.part_selection.pick(("geometry", joined))
    w.start_geometry("Fill")
    # Accept while the automatic request is still outstanding.
    w.geometry_command.evaluate(automatic=True)
    filled = commit(w)
    assert submitted == [joined, filled]
    result = w.history.snapshot
    assert result["bodies"] is start["bodies"]
    assert result["geometries"][filled]["area"] == pytest.approx(6000)
    assert len({s["_measure_token"] for s in (start, wire, result)}) == 3
    w.undo()
    assert filled not in layer.actors and joined in layer.actors
    w.redo()
    assert filled in layer.actors



def test_extract_reuses_solid_and_unchanged_preview(window):
    w = window
    install(w, sample_document())
    start = w.history.snapshot
    w.part_selection.pick(("face", 5))
    w.start_geometry("Extract")
    area = start["bodies"][0]["measure_items"]["face"][5]["area"]
    assert preview(w)["area"] == pytest.approx(area)
    assert w.geometry_command.preview[1]["bodies"] is start["bodies"]
    requests = w.kernel.counter
    assert preview(w)["area"] == pytest.approx(area)
    extracted = commit(w)
    assert w.kernel.counter == requests
    assert w.history.snapshot["bodies"] is start["bodies"]
    w.undo()
    assert extracted not in w.history.snapshot.get("geometries", {})
    w.redo()
    assert w.history.snapshot["geometries"][extracted]["area"] == pytest.approx(area)
