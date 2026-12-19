"""Sketcher icon palettes, single commands and repeat-mode dispatch."""

import os
from pathlib import Path
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.ui import ViewerWindow

LEFT = Qt.MouseButton.LeftButton
GROUPS = {
    "Geometry": ("line", "profile", "rectangle", "circle", "arc", "point", "axis"),
}


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["sketch-palette"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    deadline = time.monotonic() + 60
    while (win.busy or not win.history) and time.monotonic() < deadline:
        QTest.qWait(20)
    assert win.history and not win.busy
    win.tree.setCurrentItem(win.items["plane", "XY"])
    win.start_sketch()
    QTest.qWait(60)
    yield win
    win.close()
    app.processEvents()


def capture(window, name, palette=None):
    if not (directory := os.environ.get("WATCAD_GUI_ARTIFACTS")):
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    image = window.grab()
    if palette:
        with QPainter(image) as painter:
            painter.drawPixmap(window.mapFromGlobal(palette.mapToGlobal(QPoint())), palette.grab())
    assert image.save(str(path / f"{name}.png"))


def open_group(palette):
    QTest.mouseClick(palette.opener, LEFT)
    QApplication.processEvents()
    assert palette.isVisible() and QApplication.activePopupWidget() is palette


def test_sketch_palettes_layout_icons_and_single_commands(window):
    tools = window.sketch_tools
    assert tuple(tools.palettes) == tuple(GROUPS)
    images = []
    for title, keys in GROUPS.items():
        palette = tools.palettes[title]
        opener = palette.opener
        assert opener.toolTip() == title
        group_icon = opener.icon().cacheKey()
        open_group(palette)
        assert palette.geometry().right() < opener.mapToGlobal(QPoint()).x()
        assert opener.screen().availableGeometry().contains(palette.geometry())
        assert tuple(palette.buttons) == keys
        row = palette.layout()
        assert row.count() == len(keys)
        for i, button in enumerate(palette.buttons.values()):
            assert row.itemAt(i).widget() is button
            if i:
                previous = row.itemAt(i - 1).widget()
                assert previous.y() == button.y() and previous.geometry().right() < button.x()
            assert button.isVisible() and button.iconSize() == QSize(26, 26)
            assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
            assert button.accessibleName() and button.toolTip() == button.accessibleName()
            image = button.icon().pixmap(26, 26).toImage()
            assert not image.isNull() and image not in images
            if button is palette.buttons.get("circle"):
                # Check both sides of the ring. Rendering an SVG into a pixmap
                # already scaled for Retina can clip it to one quadrant.
                y = image.height() // 2
                assert all(any(image.pixelColor(x, y).alpha() > 128 for x in span)
                           for span in (range(image.width() // 4),
                                        range(3 * image.width() // 4, image.width())))
            images.append(image)
        capture(window, f"palette-{title.lower()}", palette)
        for key, button in palette.buttons.items():
            if not palette.isVisible():
                open_group(palette)
            QTest.mouseClick(button, LEFT)
            QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))
            assert not palette.isVisible() and not opener.isChecked()
            assert window.panel.tool == key and not window.panel.repeat
            assert opener.icon().cacheKey() == group_icon and opener.property("activeTool")
            QTest.keyClick(window.viewport, Qt.Key.Key_Escape)
            assert window.panel.tool == "Select" and not opener.property("activeTool")


def test_repeat_dispatch_once_and_escape_clears_pending_click(window, monkeypatch):
    calls = []
    monkeypatch.setattr(window, "set_sketch_tool", lambda key, repeat=False: calls.append((key, repeat)))
    palette = window.sketch_tools.palettes["Geometry"]
    button = palette.buttons["point"]
    open_group(palette)
    QTest.mouseClick(button, LEFT)
    assert button.isDown() and not calls
    QTest.mouseDClick(button, LEFT)
    QTest.mouseRelease(button, LEFT)
    assert not palette.isVisible() and calls == [("point", True)]
    open_group(palette)
    QTest.mouseClick(button, LEFT)
    QTest.keyClick(palette, Qt.Key.Key_Escape)
    QTest.qWait(QApplication.doubleClickInterval() + 50)
    assert not palette.isVisible() and calls == [("point", True)]


def test_dimension_and_constraints_are_immediate(window):
    tools = window.sketch_tools
    for button, title in ((tools.dimension, "Dimension"), (tools.constraints, "Constraints")):
        assert button.toolTip() == title and not button.menu()
        QTest.mouseClick(button, LEFT)
        assert QApplication.activePopupWidget() is None
        assert window.panel.tool == title.lower()
        assert button.property("activeTool")
        QTest.keyClick(window.viewport, Qt.Key.Key_Escape)
        assert window.panel.tool == "Select"
    assert tools.trim.toolTip() == "Quick Trim"


def test_view_icons_and_sketch_settings_in_bottom_toolbar(window):
    bar, view, editor = window.view_toolbar, window.viewport, window.panel
    assert window.toolBarArea(bar) == Qt.ToolBarArea.BottomToolBarArea
    actions = {a.text(): a for a in bar.actions() if a.text()}
    views = ("Fit All", "Normal View", "Isometric", "Top", "Front", "Right")
    settings = {"Grid": "grid", "Auto Constraints": "auto", "Show Constraints": "show_constraints",
                "Show Dimensions": "show_dimensions"}
    assert tuple(actions) == (*views, *settings)
    assert not any(a.text() in settings or a.text() == "Sketch Settings"
                   for a in window.sketch_toolbar.actions())
    buttons = {name: bar.widgetForAction(action) for name, action in actions.items()}
    images = []
    for name, button in buttons.items():
        assert button.isVisible() and button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        assert button.accessibleName() == button.toolTip() == name
        image = button.icon().pixmap(bar.iconSize()).toImage()
        assert not image.isNull() and image not in images
        images.append(image)

    def click(name):
        QTest.mouseClick(buttons[name], LEFT)
        QApplication.processEvents()

    view.zoom(.2)
    scale = view.camera.parallel_scale
    click("Fit All")
    assert view.camera.parallel_scale != scale
    for name, axis in (("Top", 2), ("Front", 1), ("Right", 0)):
        click(name)
        assert abs(view.camera.direction[axis]) == pytest.approx(1)
    click("Isometric")
    assert all(0 < abs(x) < 1 for x in view.camera.direction)
    click("Normal View")
    assert view.camera.direction == pytest.approx([0, 0, -1])
    for name, attr in settings.items():
        assert actions[name].isChecked() and getattr(editor, attr)
        click(name)
        assert not actions[name].isChecked() and not getattr(editor, attr)
        if name != "Grid":
            click(name)
    assert not editor.grid and editor.auto and editor.show_dimensions and editor.show_constraints
    assert not editor.session.undo_stack
    assert all(view.rect().contains(QPoint(*map(round, view.qt_position(p)))) for p in view.data.corner_points)
    capture(window, "bottom-sketch")
    window.cancel_command()
    QApplication.processEvents()
    assert not actions["Normal View"].isVisible() and not any(actions[k].isVisible() for k in settings)
    assert all(buttons[k].isVisible() for k in views if k != "Normal View")
    capture(window, "bottom-part")

    window.resize(820, 640)
    window._open_sketch({"plane": "XY"})
    QTest.qWait(40)
    assert not window.panel.grid and not actions["Grid"].isChecked()
    assert all(button.isVisible() for button in buttons.values()) and window.mode_combo.isVisible()
