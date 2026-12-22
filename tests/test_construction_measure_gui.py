"""Measurement selections and visibility with a construction-only Part."""
import math

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from test_boolean_gui import install
from test_measure_gui import settle, visibility, window
from test_part_tree import click
from watcad.document import PartDocument


def test_curve_sheet_and_point_measurement_without_solids(window):
    w = window
    doc = PartDocument()
    circle = doc.add_geometry("Circle", plane={"plane": "XY"}, center=[30, 10, 0], radius=5)
    surface = doc.add_geometry("Extrude", profile={"geometry": circle["id"]},
                               direction={"global": "Z"}, length=15)
    point = doc.add_geometry("Point", x=42, y=10, z=0)
    install(w, doc)
    assert w.viewport.data is None
    w.viewport.set_view("top")
    w.viewport.fit()
    group = w.items["group", doc.active_geometry_group_id]
    group.setExpanded(True)
    w.start_measure("item")
    cmd = w.measure_command
    w.viewport.select_at(*w.viewport.qt_position([35., 10., 0.]))
    assert cmd.targets[0]["kind"] == "geometry" and cmd.result["radius"] == pytest.approx(5.)
    assert "Circle.1" in cmd.panel.fields[0].text()
    assert cmd.layer.guides
    visibility(w, ("geometry", circle["id"]), "Hide")
    assert not cmd.layer.guides and cmd.result["length"] == pytest.approx(10*math.pi)
    visibility(w, ("geometry", circle["id"]), "Show")
    assert cmd.layer.guides
    click(w, ("geometry", surface["id"]))
    assert cmd.result["area"] == pytest.approx(150*math.pi)
    assert cmd.result["radius"] == pytest.approx(5.)
    cmd.panel.keep_box.setChecked(True)
    cmd.panel.ok.click()
    assert len(w.history.document.measures) == 1
    assert w.history.document.measures[0]["targets"] == [{"kind": "geometry", "id": surface["id"]}]
    w.part_selection.pick(None)
    w.start_measure("between")
    cmd = w.measure_command
    click(w, ("geometry", surface["id"]))
    w.viewport.select_at(*w.viewport.qt_position([42., 10., 0.]))
    settle(w)
    assert cmd.targets[1]["id"] == point["id"]
    assert cmd.result["distance"] == pytest.approx(12.)
    assert not cmd.result["approx"]
    cmd.close()


def test_plane_and_line_preselection_in_measure_between(window):
    w = window
    doc = PartDocument()
    plane = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=8.)
    line = doc.add_geometry("Line", points=[[5, 4, 2], [25, 4, 2]])
    install(w, doc)
    w.part_selection.pick(("geometry", plane["id"]))
    w.part_selection.pick(("geometry", line["id"]), toggle=True)
    w.start_measure("between")
    cmd = w.measure_command
    assert cmd.result["distance"] == pytest.approx(6.)
    assert cmd.result["angle"] == pytest.approx(0.)
    assert cmd.layer.guides
    cmd.close()
