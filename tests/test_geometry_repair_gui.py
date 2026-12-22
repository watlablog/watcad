"""Construction references are valid replacements for pasted or isolated inputs."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from test_body_gui import window
from test_boolean_gui import install
from test_file_gui import ready
from test_part_tree import click
from watcad import bodycopy, external, sketch
from watcad.document import PartDocument, evaluate, rectangle
from watcad.references import PLANES


def test_replace_isolated_plane_direction_and_axis(window):
    w = window
    doc = PartDocument()
    plane = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=12)
    guide = doc.add_geometry("Line", points=[[3, 0, 0], [3, 0, 10]])
    axis = doc.add_geometry("Line", points=[[0, 0, 0], [0, 8, 0]])
    profile = doc.add_sketch({"isolated": PLANES["XY"]}, [rectangle(4, 3, 2, 5)])
    doc.add_feature("Pad", profile["id"], direction_ref=dict(kind="isolated", o=[0, 0, 0], d=[0, 0, 1]))
    owner = doc.add_body()["id"]
    sk = doc.add_sketch({"plane": "XY"}, [rectangle(4, 3, 2, 5)], body_id=owner)
    doc.add_feature("Shaft", sk["id"], axis_ref=dict(kind="isolated", o=[0, 0, 0], d=[0, 1, 0]))
    later = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=30)
    install(w, doc)

    def start(slot):
        row = next(row for k, row in w.items.items() if k[0] == "isolated" and k[1][1] == slot)
        w._edit_item(row)
        ready(w)
        dialog = w.body_commands.dialog
        assert dialog.choices.findText(later["name"]) < 0
        assert not dialog.pick_geometry(later["id"])
        return dialog

    dialog = start("support")
    assert dialog.choices.findText(guide["name"]) < 0
    assert not dialog.pick_geometry(guide["id"])
    w.items["group", doc.active_geometry_group_id].setExpanded(True)
    click(w, ("geometry", plane["id"]))
    assert dialog.ok.isEnabled(), dialog.message.text()
    dialog.ok.click()
    ready(w)
    assert w.history.document.sketch(profile["id"])["support"] == {"geometry": plane["id"]}
    assert w.history.snapshot["frames"][profile["id"]]["o"][2] == pytest.approx(12.)
    dialog = start("direction")
    assert dialog.choices.findText(plane["name"]) > 0
    dialog.choices.activated.emit(dialog.choices.findText(guide["name"]))
    dialog.ok.click()
    ready(w)
    assert w.history.document.features[0]["direction_ref"] == {"kind": "geometry", "geometry": guide["id"]}
    dialog = start("axis")
    assert dialog.choices.findText(plane["name"]) < 0
    assert dialog.pick_geometry(axis["id"])
    dialog.ok.click()
    ready(w)
    assert w.history.document.features[1]["axis_ref"] == {"kind": "geometry", "geometry": axis["id"]}


def test_pending_support_and_projected_circle_rebind_to_destination_geometry(window):
    w = window
    source = PartDocument()
    base = source.add_geometry("Plane", plane={"plane": "XY"}, offset=8)
    circle = source.add_geometry("Circle", plane={"plane": "XY"}, center=[0, 0, 0], radius=3)
    profile = sketch.normalize(source.add_sketch({"geometry": base["id"]}, []))
    source.sketches[-1] = profile
    ref = external.external_candidate(evaluate(source), PLANES["XY"], "geometry", circle["id"])
    linked = external.attach(profile, ref)
    ring = sketch.add_circle(profile, [0, 0], 2)
    sketch.add_constraint(profile, "concentric", [ring, linked])
    source.add_feature("Pad", profile["id"], length=2)
    clip = bodycopy.capture(source, evaluate(source), [0])
    dest = PartDocument()
    plane = dest.add_geometry("Plane", plane={"plane": "YZ"}, offset=2)
    tilted = dest.add_geometry("Circle", plane={"plane": "XY"}, center=[0, 0, 0], radius=5)
    valid = dest.add_geometry("Circle", plane={"plane": "YZ"}, center=[0, 32, 20], radius=5)
    draft, _, (body,) = bodycopy.paste(dest, clip, isolate=False)
    install(w, draft)
    assert "pending" in draft.body(body)
    w.body_commands.repair(body)
    dialog = w.body_commands.dialog
    dialog.replace.click()
    assert dialog.pick_geometry(plane["id"])
    dialog.tree.setCurrentItem(dialog.tree.topLevelItem(1))
    dialog.replace.click()
    assert dialog.choices.findText(tilted["name"]) < 0
    assert not dialog.pick_geometry(tilted["id"])
    assert dialog.choices.findText(valid["name"]) > 0
    w.viewport.set_view("right")
    w.viewport.fit()
    dialog.pick(*w.viewport.qt_position([0, 37, 20]))
    assert dialog.ok.isEnabled(), dialog.message.text()
    dialog.ok.click()
    ready(w)
    result = w.history.document
    assert "pending" not in result.body(body)
    assert result.sketches[-1]["external_refs"][linked[1]]["key"] == ("geometry", valid["id"])
    assert w.history.snapshot["bodies"][body]["metrics"]["centroid"] == pytest.approx([3, 32, 20])
