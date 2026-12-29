"""Part Design command dispatch on real, hidden Qt toolbars without a 3D window."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMainWindow

from watcad import ui


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["part-tool-toggle"])


@pytest.fixture
def window(app):
    # Omit ViewerWindow's renderer, worker and document startup.
    w = ui.ViewerWindow.__new__(ui.ViewerWindow)
    QMainWindow.__init__(w)
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.menuBar().setNativeMenuBar(False)
    w.manager = SimpleNamespace(active=None)
    w.model_bridge, w.files = Mock(), Mock(active=False)
    w.busy, w.state = False, "Idle"
    w.panel = w.geometry_command = w.measure_command = w.material_dialog = None
    w.start_sketch, w.start_geometry, w.start_feature, w.cancel_command = (Mock() for _ in range(4))
    w._make_chrome()
    w._sync_part_tools(True, True)
    yield w
    assert not w.isVisible()
    w.deleteLater()


def second_press(button):
    center = QPointF(button.rect().center())
    left = Qt.MouseButton.LeftButton
    for event_type, buttons in ((QEvent.Type.MouseButtonDblClick, left),
                                (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(button, QMouseEvent(event_type, center, center, left, buttons,
                                                    Qt.KeyboardModifier.NoModifier))


@pytest.mark.parametrize("panel_type,kind", [
    (ui.FeaturePanel, "Pad"), (ui.FeaturePanel, "Shaft"),
    (ui.DressUpPanel, "Chamfer"), (ui.BooleanPanel, "Remove"),
    (ui.GeometryPanel, "Plane"), (ui.GeometryPanel, "Line"), (ui.GeometryPanel, "Spline"),
    (ui.GeometryPanel, "Boundary"), (ui.GeometryPanel, "Fill"), (ui.GeometryPanel, "Trim"),
])
def test_only_active_tool_can_cancel_from_cover_and_popup(window, panel_type, kind):
    w = window
    palettes = [w.feature_palette, w.dressup_palette, w.boolean_palette, *w.geometry_palettes]
    palette, = [p for p in palettes if kind in p.buttons]
    geometry = panel_type is ui.GeometryPanel
    start = w.start_geometry if geometry else w.start_feature
    if geometry:
        w.geometry_command = Mock()
    cancel = w.geometry_command.cancel if geometry else w.cancel_command
    for click in (palette.opener, palette.current_button, palette.buttons[kind]):
        palette.buttons[kind].click()
        start.assert_called_once_with(kind)
        w.panel = Mock(spec=panel_type, kind=kind, feature={"kind": kind})
        w._sync_part_tools(True, False)
        assert palette.opener.property("activeTool") and palette.opener.isEnabled()
        assert [p for p in palettes if p.opener.isEnabled()] == [palette]
        assert [k for p in palettes for k, b in p.buttons.items() if b.isEnabled()] == [kind]
        assert not w.pattern_action.isEnabled() and not w.sketch_action.isEnabled()
        second_press(palette.opener)
        cancel.assert_not_called()
        click.click()
        cancel.assert_called_once_with()
        start.assert_called_once_with(kind)
        if geometry:
            w.cancel_command.assert_not_called()
        w.panel = None
        w._sync_part_tools(True, True)
        assert not palette.opener.property("activeTool")
        assert palette.current_button.defaultAction().data() == kind
        start.reset_mock()
        cancel.reset_mock()


def test_cancel_armed_plane_pick_restores_last_tool_after_tree_edit(window):
    w = window
    palette = w.feature_palette
    palette.buttons["Pocket"].click()
    doc = ui.sample_document()
    w.panel = ui.FeaturePanel(doc, doc.features[0], w)
    w.panel.first.type.setCurrentText("To Plane")
    assert w.panel.target == "first"
    w._sync_part_tools(True, False)
    assert palette.opener.toolTip() == "Pad"
    palette.opener.click()
    w.cancel_command.assert_called_once_with()
    w.panel = None
    w._sync_part_tools(True, True)
    assert palette.opener.toolTip() == "Pocket"


@pytest.mark.parametrize("kind", ["Sketch", "CircularPattern", "Material"])
def test_direct_tool_can_cancel_but_not_while_locked(window, kind):
    w = window
    if kind == "Sketch":
        button = w.part_toolbar.widgetForAction(w.sketch_action)
        w.state = "AwaitSupport"
    elif kind == "CircularPattern":
        button = w.part_toolbar.widgetForAction(w.pattern_action)
        w.panel = Mock(spec=ui.PatternPanel, feature={"kind": kind})
    else:
        button = w.view_toolbar.widgetForAction(w.material_action)
        w.material_dialog = Mock()
    cancel = w.material_dialog.reject if w.material_dialog else w.cancel_command
    w._sync_part_tools(False, False)
    button.click()
    cancel.assert_not_called()
    w._sync_part_tools(True, False)
    assert button.isEnabled() and button.property("activeTool")
    second_press(button)
    cancel.assert_not_called()
    button.click()
    cancel.assert_called_once_with()


@pytest.mark.parametrize("kind", ui.TITLES)
def test_measurement_reclick_keeps_existing_close_path(window, kind):
    w = window
    w.measure_command = Mock(kind=kind)
    w._sync_part_tools(True, False)
    button = w.view_toolbar.widgetForAction(w.measure_actions[kind])
    assert button.isEnabled() and button.property("activeTool")
    second_press(button)
    w.measure_command.close.assert_not_called()
    button.click()
    w.measure_command.close.assert_called_once_with()
    w.cancel_command.assert_not_called()
