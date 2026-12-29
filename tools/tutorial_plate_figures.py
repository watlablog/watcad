"""Render the P01 detail figures with WATCAD's painters, without a desktop or VTK."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from watcad import sketch as sk
from watcad.dimensions import DimensionController, _infer
from watcad.document import PartDocument
from watcad.panels import FeaturePanel
from watcad.sketchcanvas import SketchCanvas
from watcad.sketchprojection import SketchProjection


OUTPUT = Path(__file__).resolve().parents[1] / "docs/assets/tutorials/four-hole-plate"


def image(width, height, color):
    result = QImage(width * 2, height * 2, QImage.Format.Format_ARGB32)
    result.setDevicePixelRatio(2)
    result.fill(QColor(color))
    return result


def save_sketch(sketch, name, expected, *, holes=False, detail=False):
    result = sk.solve(sketch)
    assert result.success and result.dof == expected
    sketch.update(result.sketch)
    scale, origin, size = ((13, (142, 266), (530, 405)) if detail else
                           (5, (125, 410), (750, 520)) if holes else
                           (5, (106, 359), (674, 445)))
    projection = SketchProjection(origin, (scale, 0), (0, -scale))
    view = QWidget()
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    view.resize(*size)
    editor = SimpleNamespace(view=view, drawing=(), session=SimpleNamespace(result=result), drag=None,
                             constraint_panel=SimpleNamespace(preview=None), grid=True, spacing=1.,
                             problem=[], selection=[], preselection=None, projection=projection,
                             screen=projection.screen, unproject=projection.unproject,
                             show_dimensions=True, show_constraints=True)
    canvas = SketchCanvas(editor)
    canvas.refresh(sketch)
    target = image(*size, "#213f5b")
    with QPainter(target) as painter:
        if holes:
            painter.fillRect(origin[0], origin[1]-60*scale, 100*scale, 60*scale, QColor("#577481"))
        canvas.paint_static(painter)
        font = painter.font()
        font.setPixelSize(15)
        painter.setFont(font)
        DimensionController(editor).paint(painter, sketch, reserved=canvas.axis_labels)
    if not target.save(str(OUTPUT / f"{name}.png")):
        raise OSError(f"Could not write {name}.png")


def dimension(sketch, ref, label, value, expected):
    kind, refs = _infer(sketch, [ref], np.array(label, dtype=float))
    assert kind == expected
    sk.add_constraint(sketch, kind, refs, value, label=label)
    result = sk.solve(sketch)
    assert result.success
    sketch.update(result.sketch)


def save_panel(document, feature, name):
    panel = FeaturePanel(document, feature, None)
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    panel.ensurePolished()
    panel.adjustSize()
    target = image(panel.width(), panel.height(), "#ffffff")
    panel.render(target)
    assert not panel.isVisible()
    if not target.save(str(OUTPUT / f"{name}.png")):
        raise OSError(f"Could not write {name}.png")


def main():
    app = QApplication(["plate-figures", "-platform", "offscreen"])
    if app.platformName() != "offscreen":
        raise RuntimeError("These figures require Qt offscreen.")
    app.setStyle("Fusion")
    doc = PartDocument()
    base = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    doc.sketches[-1] = base
    refs = sk.add_rectangle(base, [0, 0], [82, 46])
    save_sketch(base, "rectangle-free", 2)
    dimension(base, refs[0], [50, -9], 100, "length")
    save_sketch(base, "rectangle-width", 1)
    dimension(base, refs[3], [-10, 30], 60, "length")
    save_sketch(base, "rectangle-fixed", 0)
    pad = doc.add_feature("Pad", base["id"])
    save_panel(doc, pad, "pad-length")
    holes = sk.normalize(doc.add_sketch({"feature": pad["id"], "role": 2}, []))
    doc.sketches[-1] = holes
    for i, (x, y) in enumerate(((10, 10), (10, 50), (90, 10), (90, 50))):
        curve = sk.add_circle(holes, [12 if x == 10 else 87, 11 if y == 10 else 48], 4.)
        center = "p", sk.entity(holes, curve)["center"]
        dimension(holes, curve, [21 if x == 10 else 79, 17 if y == 10 else 40], 6., "diameter")
        if not i:
            save_sketch(holes, "diameter", 2, holes=True, detail=True)
        dimension(holes, center, [x/2, (-7 if x == 10 else -15) if y == 10 else
                                  (67 if x == 10 else 75)], x, "dx")
        if not i:
            save_sketch(holes, "center-x", 1, holes=True, detail=True)
        dimension(holes, center, [(-8 if y == 10 else -16) if x == 10 else
                                  (108 if y == 10 else 116), y/2], y, "dy")
        if not i:
            save_sketch(holes, "center-xy", 0, holes=True, detail=True)
    save_sketch(holes, "holes-fixed", 0, holes=True)
    pocket = doc.add_feature("Pocket", holes["id"], through_all=True)
    save_panel(doc, pocket, "pocket-through")
    doc = PartDocument()
    plane = doc.add_geometry("Plane", method="offset", plane={"plane": "XY"}, offset=12.)
    s = doc.add_sketch({"plane": "XY"}, [])
    pad = doc.add_feature("Pad", s["id"], limit_plane={"geometry": plane["id"]},
                          second_limit=dict(through_all=False, length=4.))
    save_panel(doc, pad, "pad-two-limits")


if __name__ == "__main__":
    main()
