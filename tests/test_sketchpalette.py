"""Sketcher icon palettes, single commands and repeat-mode dispatch."""

import os
from pathlib import Path
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, QSize, Qt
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
    opener = palette.opener
    QTest.mouseClick(opener, LEFT, pos=QPoint(4, opener.height() - 4))
    QApplication.processEvents()
    assert palette.isVisible() and QApplication.activePopupWidget() is palette
    assert opener.isChecked()


def assert_current(palette, key):
    selected = palette.buttons[key].defaultAction()
    assert palette.current_button.defaultAction() is selected
    for button in (palette.opener, palette.current_button):
        assert button.toolTip() == button.accessibleName() == selected.text()
        assert button.icon().cacheKey() == selected.icon().cacheKey()


def test_sketch_palettes_layout_icons_and_single_commands(window):
    tools = window.sketch_tools
    assert tuple(tools.palettes) == tuple(GROUPS)
    images = []
    for title, keys in GROUPS.items():
        palette = tools.palettes[title]
        opener = palette.opener
        assert_current(palette, keys[0])
        open_group(palette)
        assert window.panel.tool == "Select" and not opener.property("activeTool")
        assert palette.geometry().left() < opener.mapToGlobal(QPoint()).x()
        assert abs(palette.geometry().right() - opener.mapToGlobal(opener.rect().topRight()).x()) <= 4
        assert opener.screen().availableGeometry().contains(palette.geometry())
        assert tuple(palette.buttons) == keys
        row = palette.layout()
        assert row.count() == len(keys) + 1
        assert row.itemAt(0).widget() is palette.current_button
        assert palette.current_button.isVisible()
        assert [row.itemAt(i).widget().toolTip() for i in range(2)] == ["Line", "Line"]
        for i, button in enumerate(palette.buttons.values(), 1):
            assert row.itemAt(i).widget() is button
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
            assert [row.itemAt(i + 1).widget().defaultAction().data() for i in range(len(keys))] == list(keys)
            QTest.mouseClick(button, LEFT)
            assert not palette.isVisible() and not opener.isChecked()
            assert window.panel.tool == key and not window.panel.repeat
            assert_current(palette, key)
            assert opener.property("activeTool")
            QTest.keyClick(window.viewport, Qt.Key.Key_Escape)
            assert window.panel.tool == "Select" and not opener.property("activeTool")
            assert_current(palette, key)


def test_direct_command_and_duplicate_remember_last_pick_across_sketches(window):
    palette = window.sketch_tools.palettes["Geometry"]
    opener = palette.opener
    QTest.mouseClick(opener, LEFT)
    assert window.panel.tool == "line" and not window.panel.repeat
    assert not palette.isVisible() and opener.property("activeTool")
    open_group(palette)
    assert window.panel.tool == "line"
    QTest.mouseClick(palette.buttons["circle"], LEFT)
    assert window.panel.tool == "circle" and not palette.isVisible()
    assert_current(palette, "circle")
    capture(window, "palette-circle-active")
    open_group(palette)
    assert window.panel.tool == "circle"
    assert palette.layout().itemAt(1).widget() is palette.buttons["line"]
    capture(window, "palette-circle-expanded", palette)
    QTest.keyClick(palette, Qt.Key.Key_Escape)
    assert not palette.isVisible() and window.panel.tool == "circle"
    QTest.keyClick(window.viewport, Qt.Key.Key_Escape)
    assert window.panel.tool == "Select" and not opener.property("activeTool")
    open_group(palette)
    QTest.mouseClick(palette.current_button, LEFT)
    assert window.panel.tool == "circle" and not palette.isVisible()
    window.cancel_command()
    QApplication.processEvents()
    window._open_sketch({"plane": "XY"})
    QApplication.processEvents()
    assert window.panel.tool == "Select" and not opener.property("activeTool")
    assert_current(palette, "circle")
    QTest.mouseClick(opener, LEFT)
    assert window.panel.tool == "circle" and not window.panel.repeat
    assert not palette.isVisible() and opener.property("activeTool")


def test_double_click_repeats_from_fixed_entry_and_current_tool(window):
    palette = window.sketch_tools.palettes["Geometry"]
    # Each fresh window starts from Line even after another window chose
    # Circle in the same QApplication.
    assert_current(palette, "line")
    button = palette.buttons["point"]
    open_group(palette)
    QTest.mouseClick(button, LEFT)
    assert window.panel.tool == "point" and not window.panel.repeat
    assert_current(palette, "point")
    QTest.mouseDClick(button, LEFT)
    QTest.mouseRelease(button, LEFT)
    assert not palette.isVisible() and window.panel.tool == "point"
    assert window.panel.repeat and palette.opener.property("repeat")
    QTest.keyClick(window.viewport, Qt.Key.Key_Escape)
    assert window.panel.tool == "Select" and not palette.opener.property("repeat")
    QTest.mouseDClick(palette.opener, LEFT)
    QTest.mouseRelease(palette.opener, LEFT)
    assert window.panel.tool == "point" and window.panel.repeat
    assert palette.opener.property("repeat") and not palette.isVisible()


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


def test_second_press_on_canvas_beneath_dismissed_popup_enables_repeat_without_drawing(window):
    palette = window.sketch_tools.palettes["Geometry"]
    open_group(palette)
    point = palette.buttons["point"]
    view = window.viewport
    pos = view.mapFromGlobal(point.mapToGlobal(point.rect().center()))
    assert view.rect().contains(pos)
    QTest.mouseClick(point, LEFT)
    assert not palette.isVisible() and window.panel.tool == "point"
    QTest.mouseClick(view, LEFT, pos=pos)
    assert window.panel.repeat and not window.panel.solving
    assert not window.panel.sketch["entities"] and not window.panel.pending
    assert view._left_start is None
    # A deliberate click elsewhere must still place the first point.
    QTest.mouseClick(view, LEFT, pos=view.rect().center() + QPoint(40, 40))
    deadline = time.monotonic() + 15
    while window.panel.solving and time.monotonic() < deadline:
        QTest.qWait(10)
    assert len(window.panel.sketch["entities"]) == 1 and window.panel.repeat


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
