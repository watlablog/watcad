"""Dress-up panel input, mode conversion, and projected side handles."""

from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from watcad.chrome import tool_icon
from watcad.document import PartDocument
from watcad.dressup import resolve_targets
from watcad.dressuppanel import DressUpOverlay, DressUpPanel


class TestView(QWidget):
    """An orthographic view without an OpenGL dependency."""

    __test__ = False

    def __init__(self, parent):
        super().__init__(parent)
        self.resize(760, 540)
        self.navigating = False
        self.camera = SimpleNamespace(parallel_scale=135, GetMTime=lambda: 1, direction=(0., 0., -1.))
        self.render_window = SimpleNamespace(GetSize=lambda: (self.width(), self.height()))
        self.data = SimpleNamespace(edges=[np.array([[x, 0., 0.], [x, 100., 0.]]) for x in (0., 120.)])
        faces = [(1, i) for i in range(1, 4)]
        pairs = [(faces[0], face) for face in faces[1:]]
        self.snapshot = {
            "topology_keys": {"edge": [("edge", 0, "line", pair) for pair in pairs],
                              "face": [("face", 0, "face", (face,)) for face in faces]},
            "edge_body_ids": [0, 0],
            "dressup_refs": [
                {"faces": list(map(list, pair)), "rays": [[1, 0, 0], [0, 0, 1]],
                 "surfaces": ["plane", "plane"], "origin": [120*i, 50, 0], "chain": [i]}
                for i, pair in enumerate(pairs)],
        }

    def qt_position(self, point):
        x, y, _ = point
        return 200+2*x, 300-2*y

    def set_tool_cursor(self, cursor):
        self.tool_cursor = cursor


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["dress-up-panel"])
    owner = QWidget()
    owner.resize(760, 540)
    owner.viewport = TestView(owner)
    owner.tree = QWidget(owner)
    owner.tree.hide()
    owner.busy = False
    owner.history = SimpleNamespace(document=PartDocument())
    owner.hint = lambda source, message: None
    owner.show()
    yield owner
    owner.close()
    owner.deleteLater()
    app.processEvents()


def start(window, kind):
    snapshot = window.viewport.snapshot
    targets = [{"key": key, "first": None} for key in snapshot["topology_keys"]["edge"]]
    feature = dict(kind=kind, body_id=0, targets=targets, tangent=True)
    if kind == "Chamfer":
        feature.update(mode="angle", angle=45., length1=1., length2=1., reverse=False, flipped=[])
    else:
        feature["radius"] = 1.
    panel = window.panel = DressUpPanel(feature, window)
    overlay = window.overlay = DressUpOverlay(window)

    def refresh():
        try:
            edges = resolve_targets(snapshot, feature)
        except ValueError as error:
            panel.refresh(snapshot, [], str(error))
            overlay.clear()
        else:
            panel.refresh(snapshot, edges)
            overlay.refresh(edges)

    panel.parameters_changed.connect(refresh)
    refresh()
    panel.show()
    QApplication.processEvents()
    return panel, overlay


def test_fillet_targets_remove_clear_preview_and_keyboard(window):
    panel, overlay = start(window, "EdgeFillet")
    assert tool_icon("EdgeFillet").pixmap(24).toImage() != tool_icon("Chamfer").pixmap(24).toImage()
    assert panel.body_label.text() == "PartBody" and panel.targets.count() == 2
    panel.radius.setValue(2.25)
    overlay.grab()
    assert overlay.dimension_text == "R2.25 mm" and not overlay.arrows
    panel.propagation.setCurrentIndex(1)
    assert not panel.feature["tangent"]
    selected = panel.feature["targets"][1]
    panel.targets.setCurrentRow(0)
    panel.radius.setValue(1.5)
    panel.remove.click()
    assert panel.feature["targets"] == [selected]
    calls = []
    panel.evaluate_requested.connect(calls.append)
    panel.cancel_requested.connect(lambda: calls.append("cancel"))
    panel.set_busy(True)
    assert not panel.radius.isEnabled() and not panel.ok.isEnabled() and panel.cancel.isEnabled()
    panel.set_busy(False)
    panel.preview.click()
    panel.set_preview(True)
    assert panel.preview.text() == "Exit Preview" and panel.preview_status.isVisible()
    panel.set_preview(False)
    assert panel.preview.text() == "Preview"
    QTest.keyClick(panel.radius, Qt.Key.Key_Return)
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    assert calls == [False, True, "cancel"]
    panel.clear.click()
    assert not panel.ok.isEnabled() and not panel.preview.isEnabled() and panel.targets.count() == 0
    assert overlay.isHidden()


def test_chamfer_conversion_error_recovery_and_mixed_angles(window):
    panel, overlay = start(window, "Chamfer")
    panel.length1.setValue(2.)
    panel.angle.setValue(30.)
    panel.mode.setCurrentIndex(1)
    assert panel.length2.isVisible() and not panel.angle.isVisible()
    assert panel.length2.value() == pytest.approx(2/np.sqrt(3))
    panel.length2.setValue(2.)
    panel.mode.setCurrentIndex(0)
    assert panel.angle.isVisible() and panel.angle.value() == pytest.approx(45.)
    panel.angle.setValue(95.)
    assert not panel.ok.isEnabled() and panel.error.text() and panel.angle.isEnabled()
    panel.angle.setValue(45.)
    assert panel.ok.isEnabled() and not panel.error.text()
    snapshot = window.viewport.snapshot
    snapshot["dressup_refs"][1]["rays"][1] = [.5, 0, np.sqrt(3)/2]
    panel.mode.setCurrentIndex(1)
    assert panel.hint.isVisible() and panel.length2.value() == pytest.approx(2.)
    overlay.grab()
    assert overlay.dimension_text == "2 mm × 2 mm"


def test_individual_arrow_flips_global_reverse_and_reset(window):
    panel, overlay = start(window, "Chamfer")
    a, b = overlay.arrows
    _, tip = overlay.arrows[a]
    old_other = overlay.arrows[b][1]
    assert not overlay.hover(20, 20)
    assert overlay.hover(*tip) and window.viewport.tool_cursor == Qt.CursorShape.PointingHandCursor
    assert overlay.click(*tip) and panel.feature["flipped"] == [a]
    assert window.viewport.tool_cursor is None
    assert not np.allclose(overlay.arrows[a][1], tip)
    assert np.allclose(overlay.arrows[b][1], old_other)
    assert a in overlay._end_on
    panel.reverse.click()
    assert panel.feature["reverse"] and b in overlay._end_on
    assert np.allclose(overlay.arrows[a][1], tip)
    assert not np.allclose(overlay.arrows[b][1], old_other)
    window.viewport.navigating = True
    assert not overlay.click(*tip)
    window.viewport.navigating = False
    panel.clear.click()
    assert not panel.feature["flipped"] and not overlay.click(*tip)
