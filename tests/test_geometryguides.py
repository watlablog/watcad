"""Construction arrows stay tied to accepted geometry and follow the camera."""
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QWidget

from watcad.document import PartDocument, evaluate
from watcad.geometryguides import GeometryGuides
from watcad.geometrypanel import GeometryPanel


class View(QWidget):
    navigation_changed = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.resize(800, 640)
        self.navigating = False
        self.shift = 0
        self.camera = SimpleNamespace(direction=(0., 0., -1.), parallel_scale=100.,
                                      GetMTime=lambda: self.shift)
        self.render_window = SimpleNamespace(GetSize=lambda: (self.width(), self.height()))
        self.geometry_layer = SimpleNamespace(actors={})

    def qt_position(self, xyz):
        x, y, z = xyz
        return (250. + 4*x + self.shift, 310. - 3*y - 3*z)

    def set_tool_cursor(self, cursor):
        self.cursor_type = cursor


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["guide-test"])
    owner = QWidget()
    owner.resize(800, 640)
    owner.viewport = View(owner)
    owner.tree = QWidget(owner)
    owner.tree.hide()
    owner.busy = False
    owner.hint = lambda *_: None
    owner.preselection = SimpleNamespace(clear=lambda: None)
    owner.show()
    yield owner
    owner.close()
    owner.deleteLater()
    app.processEvents()


def show(window, doc, item):
    i = item["id"]
    window.panel = GeometryPanel(item, window)
    window.viewport.geometry_layer.actors = {i: True}
    guides = GeometryGuides(window)
    guides.refresh(doc, evaluate(doc), [i])
    guides.grab()
    return guides


@pytest.mark.parametrize("kind,params,label", [
    ("Plane", dict(plane="XY", method="offset", offset=5.), "5 mm"),
    ("Plane", dict(plane="XY", method="angle", axis="X", angle=30.), "30°"),
    ("Extrude", dict(direction="Y", length=30.), "30 mm"),
    ("Revolve", dict(axis="Z", angle=180.), "180°"),
])
def test_arrow_reverse_and_camera_lifetime(window, kind, params, label):
    doc = PartDocument()
    if kind in ("Extrude", "Revolve"):
        line = doc.add_geometry("Line", points=[[10, 0, 0], [10, 0, 8]])
        params = dict(params, profile=[{"geometry": line["id"]}])
    item = doc.add_geometry(kind, **params)
    guides = show(window, doc, item)
    assert guides.dimension_text == label and guides.dimension_box is not None
    tip = guides.arrow[-1].copy()
    window.viewport.shift = 75
    assert not guides.click(*tip)
    np.testing.assert_allclose(guides.arrow[-1], tip + [75, 0])
    window.viewport.navigating = True
    assert not guides.click(*guides.arrow[-1])
    window.viewport.navigating = False
    assert guides.click(*guides.arrow[-1]) and window.panel.params["reverse"]
    guides.refresh()
    assert guides.isHidden() and not guides.timer.isActive() and not guides.click(*tip)
    guides.close()


def test_point_guide_does_not_block_reference_selection(window):
    doc = PartDocument()
    item = doc.add_geometry("Point", x=1, y=2, z=3)
    guides = show(window, doc, item)
    assert guides.arrow is None and list(guides.point) == [1, 2, 3]
    assert not guides.click(*guides.project(guides.point))
    guides.close()


def test_nested_preview_restores_the_last_accepted_draft(window):
    from watcad.geometryui import GeometryCommand

    w = window
    w.history = SimpleNamespace(document=PartDocument())
    w.history.snapshot = w.visible_snapshot = evaluate(w.history.document)
    layer = w.viewport.geometry_layer

    def show_layer(doc, snapshot, *args, **kwargs):
        layer.actors = {i: v["kind"] for i, v in snapshot.get("geometries", {}).items()}
        layer.excluded = set()

    layer.show = show_layer
    layer.highlight = lambda ids: None
    w.viewport.redraw = lambda: None
    w._prompt = lambda: None
    w._place_panel = lambda panel: panel.show()
    w._set_busy = lambda busy: w.panel.set_busy(busy)
    w._evaluate = lambda draft, callback, *args, **kwargs: callback(evaluate(draft))
    cmd = w.geometry_command = GeometryCommand(w)
    cmd.base, cmd.before, cmd.edit_id = PartDocument(), None, None
    cmd.open("Plane")
    w.panel.pick({"plane": "XY"})
    cmd.evaluate()
    assert list(layer.actors.values()) == ["Plane"] and cmd.guides.isVisible()
    cmd.create("Point")
    assert not layer.actors and cmd.guides.isHidden()
    cmd.back()
    w.panel.method.setCurrentIndex(w.panel.method.findData("parallel"))
    cmd.create("Point")
    cmd.evaluate(True)
    assert list(layer.actors.values()) == ["Point"]
    cmd.evaluate()
    assert list(layer.actors.values()) == ["Point", "Plane"]
    w.panel._set("plane", None)
    assert list(layer.actors.values()) == ["Point"] and cmd.guides.isHidden()
    assert not w.history.document.geometry_features
    cmd.shutdown()
