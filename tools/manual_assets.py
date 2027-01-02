"""Export the active Qt icons and replay the four-hole tutorial on a Mac desktop."""

import argparse
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QLocale, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from watcad.assemblyicons import icon as assembly_icon
from watcad.chrome import STANDARD_VIEWS, tool_icon
from watcad.document import BOOLEAN_KINDS
from watcad.geometryicons import geometry_icon
from watcad.geometrypanel import GeometryPanel
from watcad.geometryui import edit_group
from watcad.materialui import material_icon
from watcad.mdi import _layout_icon
from watcad.measurepanel import TITLES as MEASURE_TITLES, measure_icon
from watcad.product import CONSTRAINTS
from watcad.sketch import materialize
from watcad.sketchtools import GEOMETRY, SETTINGS
from watcad.ui import ViewerWindow
from watcad.video.tree import icon as video_icon
from watcad.viewdata import Selection, VIEW_MODES

ROOT = Path(__file__).resolve().parents[1]


def icons(folder, *, operations_only=False):
    folder.mkdir(parents=True, exist_ok=True)
    names = (
        "Body", "Sketch", "Pad", "Pocket", "Shaft", "Groove", "EdgeFillet", "Chamfer", "CircularPattern", *BOOLEAN_KINDS,
        "Select", *(key.title() for key in GEOMETRY), "Dimension", "Constraints", "Trim",
        "Construction", "Numeric", "Exit", "Cancel", "Fit All", "Normal View",
        *STANDARD_VIEWS.values(), *VIEW_MODES.values(), *(label for label, _ in SETTINGS),
    )
    output = {key.lower().replace(" ", "-"): tool_icon(key) for key in names}
    for kind in ("ShapeSet", "Plane", "Spline", "Extrude", "Revolve", "Fill"):
        output[kind.lower().replace(" ", "-")] = geometry_icon(kind)
    for kind in MEASURE_TITLES:
        output[f"measure-{kind}"] = measure_icon(kind)
    output["apply-material"] = material_icon()
    output["record_video"] = video_icon()
    for layout in ("tile", "horizontal", "vertical"):
        output[layout] = _layout_icon(layout)
    for kind in ("Product", *CONSTRAINTS, "Manipulation", "Update"):
        output["assembly-" + kind.lower().replace(" ", "-")] = assembly_icon(kind)
    if operations_only:
        output.clear()
    for kind in ("Projection", "Intersection", "Boundary", "Extract", "Join", "Split", "Trim"):
        output["trim3d" if kind == "Trim" else kind.lower()] = geometry_icon(kind)
    for key, icon in output.items():
        size = max(icon.availableSizes(), key=QSize.width)
        if not icon.pixmap(size, 1.0).save(str(folder / f"{key}.png")):
            raise OSError(f"Unable to export {key}")
    print(f"{len(output)} icons in {folder}")


def capture(window, path, popup=None):
    # QDialogs and palettes have their own native window. Capture the same
    # widgets at their actual screen positions without including the desktop.
    QTest.qWait(150)
    image = window.grab()
    if popup is not None:
        assert popup.isVisible()
        with QPainter(image) as painter:
            painter.drawPixmap(window.mapFromGlobal(popup.mapToGlobal(QPoint())), popup.grab())
    path.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(path), quality=94 if path.suffix == ".jpg" else -1):
        raise OSError(path)
    print(path.name, flush=True)


def geometry_panels(folder):
    """Capture real selection/parameter controls without a desktop or VTK scene."""
    for kind, params in (
        ("Plane", dict(method="offset", plane={"plane": "XY"}, offset=5.)),
        ("Spline", dict(points=[[0., 0., 0.], [20., 15., 10.], [40., 0., 25.], [60., 15., 0.]])),
        ("Extrude", dict(length=30.)),
    ):
        panel = GeometryPanel(dict(kind=kind, params=params))
        if kind == "Extrude":
            panel.pick({"geometry": 2}, "Circle", "Circle.1")
            panel.pick({"global": "Z"})
        panel.show()
        assert panel.ok.isEnabled()
        capture(panel, folder / f"geometry-{kind.lower()}.png")
        panel.hide()
        panel.deleteLater()


def shapeset_tree(w, folder):
    """Capture the nested tree in the manual's ShapeSet example."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_file_gui import ready

    w.new_part()
    ready(w)
    keys = []
    for name in ("穴の中心", "取付面"):
        edit_group(w, "new", ("body", 0))
        key = ("group", w.history.active_geometry_group_id)
        with patch("watcad.geometryui.QInputDialog.getText", return_value=(name, True)):
            edit_group(w, "rename", key)
        keys.append(key)
    edit_group(w, "wrap", keys=keys)
    parent = ("group", w.history.active_geometry_group_id)
    with patch("watcad.geometryui.QInputDialog.getText", return_value=("取付基準", True)):
        edit_group(w, "rename", parent)
    assert w.items[parent].parent() == w.items["body", 0]
    assert all(w.items[key].parent() == w.items[parent] for key in keys)
    QTest.qWait(150)
    last = w.tree.visualItemRect(w.items[keys[-1]])
    assert last.isValid()
    rect = QRect(w.tree.mapTo(w, QPoint()), QSize(w.tree.width(), last.bottom() + 10))
    folder.mkdir(parents=True, exist_ok=True)
    assert w.grab(rect).save(str(folder / "shapeset-tree.png"))


def shape_operations(w, folder):
    """Replay the GUI test examples using the native modeling kernel and VTK."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_boolean_gui import install
    from test_geometry_workbench import commit
    from test_shape_operations_gui import line, preview
    from watcad.document import PartDocument, sample_document

    planes = [("plane", plane) for plane in ("XY", "YZ", "ZX")]

    def shot(name, center, position, scale):
        view, panel = w.viewport, w.panel
        panel.adjustSize()
        offset = QPoint(view.width() - panel.width() - 16, max(12, (view.height() - panel.height()) // 2))
        panel.move(view.mapToGlobal(offset))
        panel.activateWindow()
        view.camera.position = position
        view.camera.focal_point = center
        view.camera.up = (0, 1, 0) if name == "section" else (0, 0, 1)
        view.camera.parallel_scale = scale
        view.pan(-130, 0)
        capture(w, folder / f"shape-{name}.png", panel)

    doc = sample_document()
    plane = doc.add_geometry("Plane", plane="XY", method="offset", offset=5)
    install(w, doc)
    w.part_tree.set_visibility([*planes, ("geometry", plane["id"])], False)
    w.geometry_actions["Intersection"].trigger()
    w.geometry_command.pick(("body", 0))
    w.geometry_command.pick(("geometry", plane["id"]))
    assert len(preview(w)["components"]) == 5
    shot("section", (50, 30, 5), (50, 30, 205), 63)
    w.escape()

    doc = PartDocument()
    rim = doc.add_geometry("Circle", method="center_radius", center=[0, 0, 0], plane="XY", radius=10)
    cylinder = doc.add_geometry("Extrude", profile=[{"geometry": rim["id"]}], direction="Z", length=20)
    pts = [[-3, -20, 5], [3, -20, 5], [3, -20, 15], [-3, -20, 15]]
    rectangle = [line(doc, a, b)["geometry"] for a, b in zip(pts, pts[1:] + pts[:1])]
    install(w, doc)
    w.part_tree.set_visibility([*planes, ("geometry", rim["id"])], False)
    for index in rectangle:
        w.part_selection.pick(("geometry", index), toggle=True)
    w.geometry_actions["Join"].trigger()
    joined = commit(w)
    w.geometry_actions["Projection"].trigger()
    w.panel.method.setCurrentIndex(w.panel.method.findData("direction"))
    w.geometry_command.pick(("geometry", joined))
    w.geometry_command.pick(("geometry", cylinder["id"]))
    w.panel.pick({"global": "Y"})
    assert len(preview(w)["components"]) == 2
    shot("projection", (0, -5, 10), (90, -75, 58), 19)
    w.panel.fields["nearest"].setChecked(True)
    assert len(preview(w)["components"]) == 1
    projected = commit(w)
    w.part_tree.set_visibility([("geometry", joined)], False)
    w.geometry_actions["Split"].trigger()
    w.geometry_command.pick(("geometry", cylinder["id"]))
    w.geometry_command.pick(("geometry", projected))
    split = preview(w)
    assert len(split["regions"]) == 2
    if split["area"] < 1000:
        w.panel.fields["other"].toggle()
        assert preview(w)["area"] > 1000
    shot("split", (0, 0, 10), (40, -103, 50), 17)
    w.escape()

    doc = PartDocument()
    profiles = [line(doc, [-5, 0, 0], [5, 0, 0]), line(doc, [0, -4, 0], [0, 4, 0])]
    surfaces = [doc.add_geometry("Extrude", profile=[c], direction="Z", length=20) for c in profiles]
    install(w, doc)
    w.part_tree.set_visibility([*planes, *(("geometry", p["geometry"]) for p in profiles)], False)
    w.geometry_actions["Trim"].trigger()
    for sheet in surfaces:
        w.geometry_command.pick(("geometry", sheet["id"]))
    assert len(preview(w)["regions"]) == 4
    shot("trim", (0, 0, 10), (70, -90, 80), 14)
    w.escape()


def check_plate(w, thickness):
    model = w.history.document
    assert [f["kind"] for f in model.features] == ["Pad", "Pocket"]
    assert model.features[1]["through_all"]
    holes = materialize(model.sketches[1])
    expected = ((10, 10), (10, 50), (90, 10), (90, 50))
    for hole, center in zip(holes, expected, strict=True):
        assert hole["kind"] == "circle" and abs(hole["radius"] - 3) < 1e-5
        assert math.dist(hole["center"], center) < 1e-5
    snapshot = w.history.snapshot
    metrics = snapshot["metrics"]
    assert math.dist(metrics["bounds"][0], (0, 0, 0)) < 1e-5
    assert math.dist(metrics["bounds"][1], (100, 60, thickness)) < 1e-5
    assert math.isclose(metrics["volume"], (6000 - 36 * math.pi) * thickness, rel_tol=1e-6)
    assert math.dist(metrics["centroid"], (50, 30, thickness / 2)) < 1e-5
    assert math.dist(snapshot["frames"][model.sketches[1]["id"]]["o"], (0, 0, thickness)) < 1e-5
    print(f'{thickness} mm: {metrics["volume"]:.6f} mm³, centroid {metrics["centroid"]}')


def tutorial(w, folder, part):
    # Use the GUI suite's waits for the sketch solver, SMLib and file workers.
    from PySide6.QtCore import QSignalBlocker

    sys.path.insert(0, str(ROOT / "tests"))
    from test_workbench import click_sketch, expand_palette, wait_sketch
    from test_file_gui import ready

    def shot(name, popup=None):
        capture(w, folder / "tutorials" / f"{name}.jpg", popup)

    def frame_sketch():
        # Leave space for dimension labels above, below and beside the plate.
        view = w.viewport
        view.camera.parallel_scale = 55
        view.redraw()
        x, y = w.panel.screen([50, 30])
        view.pan(view.width() / 2 - x, view.height() / 2 - y)
        QApplication.processEvents()

    def dimension(witness, label, kind, value, name=None):
        # Place an ordinary driving dimension, then edit its displayed value.
        editor = w.panel
        w.sketch_tools.select.click()
        w.sketch_tools.dimension.click()
        click_sketch(w, witness)
        editor.pointer("hover", *label, False)
        preview = editor.dimensions.preview
        assert preview and preview["kind"] == kind and not preview.get("reference"), preview
        assert editor.dimensions.candidate is None
        if name:
            shot(name)
        click_sketch(w, label)
        added = editor.sketch["constraints"][-1]
        assert added["kind"] == kind and not added.get("reference")
        editor.annotations.repaint()
        position = next(rect.center().toPoint() for rect, key in editor.label_hits if key == added["id"])
        QTest.mouseDClick(w.viewport, Qt.MouseButton.LeftButton, pos=position)
        assert editor.input and "Value (mm)" in editor.input.fields
        editor.input.fields["Value (mm)"].setValue(value)
        if name:
            shot(name + "-edit")
        editor.input.accept()
        wait_sketch(w)
        assert math.isclose(editor.sketch["constraints"][-1]["value"], value)

    def finish():
        w.finish_sketch()
        ready(w)
        assert w.panel is None, w.statusBar().currentMessage()
        w.viewport.fit()

    def preview(name):
        w.panel.preview.click()
        ready(w)
        assert w.preview_active, w.panel.error.text()
        w.viewport.fit()
        w.viewport.zoom(-.25)
        w.viewport.pan(-145, 0)
        shot(name, w.panel)
        w.panel.ok.click()
        ready(w)
        assert w.panel is None, w.statusBar().currentMessage()
        w.viewport.fit()

    w.new_action.trigger()
    ready(w)
    shot("01-part")
    w.tree.setCurrentItem(w.items["plane", "XY"])
    shot("02-xy")
    w.sketch_action.trigger()
    shot("03-sketch")
    palette = w.sketch_tools.palettes["Geometry"]
    expand_palette(palette)
    shot("04-geometry", palette)
    palette.buttons["rectangle"].click()
    frame_sketch()
    w.panel.pointer("hover", 0, 0, False)
    assert w.panel.pick.kind == "origin"
    shot("05-origin")
    click_sketch(w, (0, 0))
    click_sketch(w, (82, 46))
    assert w.panel.session.result.dof == 2
    w.sketch_tools.select.click()
    shot("05-free")
    dimension((41, 0), (50, -9), "length", 100, "05-size")
    assert w.panel.session.result.dof == 1
    dimension((0, 23), (-9, 30), "length", 60)
    assert w.panel.session.result.dof == 0
    shot("05-rectangle")
    finish()
    shot("06-exit")
    w.feature_palette.opener.click()
    assert w.panel.sketch.currentText() == "Sketch.1"
    w.panel.length.setValue(10)
    preview("07-pad")
    assert math.isclose(w.history.snapshot["metrics"]["volume"], 60000)
    top = next(f for f in w.history.snapshot["faces"] if f["planar"] and f["role"] == 2)
    w.viewport.select(Selection(w.viewport.generation, "face", top["index"]))
    shot("08-face")
    w.sketch_action.trigger()
    frame_sketch()
    expand_palette(palette)
    palette.buttons["circle"].click()
    # The normal radius checkbox persists across launches. Do not overwrite
    # the user's preference when reproducing the diameter-based lesson.
    radius = w.sketch_tools.radius
    prior = radius.isChecked()
    # Keep the two copies of each X and Y dimension on separate lanes.
    holes = (
        # center     rough center   diameter  X label    Y label
        ((10, 10), (12, 11), (21, 20), (5, -7), (-8, 5)),
        ((10, 50), (12, 48), (21, 40), (5, 67), (-16, 25)),
        ((90, 10), (87, 11), (79, 20), (45, -15), (108, 5)),
        ((90, 50), (87, 48), (79, 40), (45, 75), (116, 25)),
    )
    with QSignalBlocker(radius):
        radius.setChecked(False)
        w.panel.dimensions.set_radius(False)
        for i, ((x, y), (x0, y0), diameter_label, x_label, y_label) in enumerate(holes):
            if i:
                palette.opener.click()
            click_sketch(w, (x0, y0))
            click_sketch(w, (x0 + 4, y0))
            assert w.panel.session.result.dof == 3
            dimension((x0 + 4, y0), diameter_label, "diameter", 6, None if i else "09-diameter")
            dimension((x0, y0), x_label, "dx", x, None if i else "09-center")
            dimension((x, y0), y_label, "dy", y, None if i else "09-height")
            assert w.panel.session.result.dof == 0
        radius.setChecked(prior)
    assert not w.panel.sketch.get("external_refs")
    shot("09-circles")
    finish()
    expand_palette(w.feature_palette)
    shot("10-features", w.feature_palette)
    w.feature_palette.buttons["Pocket"].click()
    assert w.panel.sketch.currentText() == "Sketch.2"
    w.panel.first.type.setCurrentText("Through All")
    preview("10-pocket")
    check_plate(w, 10)
    for feature in w.history.document.features:
        w.items["feature", feature["id"]].setExpanded(True)
    shot("11-plate")
    w.properties_action.trigger()
    dialog = next(d for d in w.findChildren(QDialog) if d.windowTitle() == "Part Properties")
    capture(dialog, folder / "tutorials" / "11-properties.jpg")
    dialog.close()
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(part), "")):
        w.save_as_action.trigger()
        ready(w)
    assert part.is_file() and not w.history.dirty
    shot("12-saved")
    w.close_action.trigger()
    ready(w)
    assert not w.documents
    shot("13-blank")
    w.files.open_paths([part])
    ready(w)
    assert w.history.session.path == part and not w.history.undo_stack
    check_plate(w, 10)
    shot("13-reopened")
    w._edit_item(w.items["feature", w.history.document.features[0]["id"]], 0)
    w.panel.length.setValue(12)
    preview("14-edit")
    check_plate(w, 12)
    shot("14-thicker")
    w.undo_action.trigger()
    check_plate(w, 10)
    assert not w.history.dirty
    w.close_action.trigger()
    ready(w)
    w.files.open_paths([ROOT / "docs/m24/Plate R1.watPart"])
    ready(w)
    assert len(w.history.document.features) == 6
    w.rebuild_warning.dismiss.click()
    w.viewport.set_view("iso")
    capture(w, folder / "screenshots" / "plate.png")


def materials(w, folder):
    """Capture actual Part properties and both density sources for the manual."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_file_gui import ready

    ready(w)
    w.open_sample()
    ready(w)
    w.start_measure("inertia")
    assert QTest.qWaitForWindowExposed(w.panel)
    assert "provisional" in w.panel.message.text()
    w.panel.results.expandAll()
    capture(w.panel, folder / "measure-inertia.png")
    w.panel.cancel.click()
    QTest.qWait(100)
    w.material_action.trigger()
    dialog = w.material_dialog
    assert QTest.qWaitForWindowExposed(dialog)
    assert dialog.material.name == "SS400"
    capture(dialog, folder / "apply-material.png")
    dialog.ok.click()
    QTest.qWait(100)
    w.start_measure("inertia")
    assert QTest.qWaitForWindowExposed(w.panel)
    assert math.isclose(w.measure_command.result["mass"], .46212185916, rel_tol=1e-6)
    w.panel.keep_box.setChecked(True)
    w.panel.results.expandAll()
    capture(w.panel, folder / "material-inertia.png")
    w.panel.ok.click()
    QTest.qWait(100)
    record, = w.history.document.measures
    last = w.tree.visualItemRect(w.items["measure", record["id"]])
    assert last.isValid()
    rect = QRect(w.tree.mapTo(w, QPoint()), QSize(w.tree.width(), last.bottom() + 10))
    assert w.grab(rect).save(str(folder / "material-tree.png"))


def measures(w, folder, part):
    """Capture the same Part, picks and measurements described in the manual."""
    sys.path.insert(0, str(ROOT / "tests"))
    from test_file_gui import ready

    ready(w)
    w.open_sample()
    ready(w)
    w.viewport.set_view("top")
    w.viewport.fit()
    output = folder / "screenshots"

    def panel(name):
        QTest.qWait(120)
        assert w.panel.ok.isEnabled(), w.panel.message.text()
        assert not w.panel.results.horizontalScrollBar().isVisible(), name
        assert w.panel.grab().save(str(output / f"measure-{name}.png"))

    def pick(x, y):
        w.viewport.select_at(*w.viewport.qt_position([x, y, 10.]))

    def start(command):
        # Let macOS complete the previous panel's window transaction before
        # opening the next native tool window.
        QTest.qWait(80)
        w.start_measure(command)
        assert QTest.qWaitForWindowExposed(w.panel)

    output.mkdir(parents=True, exist_ok=True)
    start("between")
    pick(13, 10)
    pick(13, 50)
    assert math.isclose(w.measure_command.result["distance"], 40)
    w.panel.results.expandAll()
    panel("centers")
    for combo in w.panel.mode_boxes:
        combo.setCurrentIndex(combo.findData("edge"))
    assert math.isclose(w.measure_command.result["distance"], 34)
    panel("edges")
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    start("item")
    pick(93, 10)
    assert math.isclose(w.measure_command.result["radius"], 3)
    panel("radius")
    w.panel.keep_box.setChecked(True)
    w.panel.apply.click()
    w.panel.keep_box.setChecked(False)
    combo = w.panel.mode_boxes[0]
    combo.setCurrentIndex(combo.findData("surface"))
    pick(50, 30)
    assert math.isclose(w.measure_command.result["area"], 6000 - 36*math.pi, rel_tol=1e-6)
    panel("area")
    w.panel.cancel.click()
    start("inertia")
    assert math.isclose(w.measure_command.result["mass"], .058869026645, rel_tol=1e-6)
    w.panel.results.expandAll()
    panel("inertia")
    w.panel.keep_box.setChecked(True)
    w.panel.ok.click()
    saved = w.history.document.measures
    assert len(saved) == 3 and all(not m["fixed"] and not m["error"] for m in saved)
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(part), "")):
        w.save_as_action.trigger()
        ready(w)
    assert part.is_file() and not w.history.dirty
    w.close_action.trigger()
    ready(w)
    w.files.open_paths([part])
    ready(w)
    assert w.history.document.measures == saved and not w.history.undo_stack
    capture(w, output / "measure-kept.png")
    # Preserve any existing Part in the output directory.
    if not (folder / part.name).exists():
        (folder / part.name).write_bytes(part.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".local/manual")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--icons-only", action="store_true")
    mode.add_argument("--measures-only", action="store_true")
    mode.add_argument("--materials-only", action="store_true")
    mode.add_argument("--geometry-only", action="store_true")
    mode.add_argument("--shapeset-only", action="store_true")
    mode.add_argument("--operations-only", action="store_true")
    args = parser.parse_args()
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QApplication(["WATCAD"])
    app.setApplicationName("WATCAD")
    icons(args.output / "icons", operations_only=args.operations_only)
    if args.icons_only:
        return
    if not args.measures_only and not args.materials_only and not args.shapeset_only and not args.operations_only:
        geometry_panels(args.output / "screenshots")
    if args.geometry_only:
        return
    with TemporaryDirectory() as tmp:
        window = ViewerWindow()
        window.resize(1160, 750)
        window.show()
        try:
            if args.materials_only:
                materials(window, args.output / "screenshots")
                return
            if args.operations_only:
                shape_operations(window, args.output / "screenshots")
                return
            if args.shapeset_only:
                shapeset_tree(window, args.output / "screenshots")
                return
            if not args.measures_only:
                tutorial(window, args.output, Path(tmp) / "Plate.watPart")
                window.close_action.trigger()
            measures(window, args.output, Path(tmp) / "Measures.watPart")
            if not args.measures_only:
                shapeset_tree(window, args.output / "screenshots")
                shape_operations(window, args.output / "screenshots")
                materials(window, args.output / "screenshots")
        finally:
            window.confirm_discard = lambda: True
            window.files.confirm_modified = lambda keys: []
            window.files._discard_draft = lambda: True
            window.close()
            app.processEvents()


if __name__ == "__main__":
    main()
