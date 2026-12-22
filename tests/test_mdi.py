"""Qt-only checks for document windows, including native frame behavior."""

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton, QSizePolicy, QToolButton

from watcad.mdi import MdiWorkspace


@pytest.fixture
def mdi():
    app = QApplication.instance() or QApplication(["watcad-test"])
    shell = QMainWindow()
    shell.setAttribute(Qt.WA_DeleteOnClose)
    shell.resize(990, 670)
    shell.setStyleSheet("QToolButton { padding: 3px; border: 1px solid transparent; }")
    workspace = MdiWorkspace(shell, shell.menuBar().addMenu("Window"))
    shell.setCentralWidget(workspace)
    shell.show()
    app.processEvents()
    yield workspace
    shell.close()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def add(mdi, count=3):
    for key in range(count):
        button = QPushButton(f"Object {key}")
        button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        mdi.add_document(key, button, f"Bracket {key}.watPart", f"/parts/{key}")
        mdi.activate(key)
    QApplication.processEvents()


def test_workspace_logo_centering_opacity_and_document_lifetime(mdi):
    view = mdi.area.viewport()

    def pixels():
        image = view.grab().toImage().convertToFormat(QImage.Format_RGBA8888)
        rgba = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4)
        return rgba[:, :, :3].copy()

    def check_blank():
        rgb = pixels()
        assert np.array_equal(rgb[..., 0], rgb[..., 1])
        assert np.array_equal(rgb[..., 0], rgb[..., 2])
        values = rgb[..., 0]
        height, width = values.shape
        assert 205 < values.min() < 220  # 18% ink over white, including layer overlaps.
        y, x = np.nonzero(values < 250)
        scale = view.devicePixelRatioF()
        assert (x.min() + x.max()) / 2 == pytest.approx(width / 2, abs=2 * scale)
        assert (y.min() + y.max()) / 2 == pytest.approx(height / 2, abs=2 * scale)
        assert x.max() - x.min() + 1 == pytest.approx(min(.60 * width, 960 * scale), abs=3 * scale)
        # The cube sits on the left, taller than the lettering and separated by white space.
        columns = np.unique(x)
        gap = np.argmax(np.diff(columns))
        assert .14 < (columns[gap] - x.min()) / (x.max() - x.min()) < .19
        assert np.ptp(y[x <= columns[gap]]) > np.ptp(y[x > columns[gap]])
        assert view.childAt(view.rect().center()) is None

    check_blank()
    mdi.window().resize(480, 320)
    QApplication.processEvents()
    check_blank()
    mdi.window().resize(1750, 540)
    QApplication.processEvents()
    check_blank()
    mdi.set_windowed(True)
    add(mdi, 1)
    mdi.windows[0].showMinimized()
    QApplication.processEvents()
    values = pixels()
    h = values.shape[0]
    assert values[h // 3:2 * h // 3].min() == 255
    mdi.remove_document(0)
    QApplication.processEvents()
    check_blank()


def test_tabs_switch_titles_scroll_and_close_requests(mdi):
    activated = QSignalSpy(mdi.activated)
    closed = QSignalSpy(mdi.close_requested)
    assert mdi.tabs.isHidden()
    add(mdi, 12)
    assert activated.count() == 0
    assert mdi.tabs.currentIndex() == 11
    assert mdi.tabs.tabRect(11).right() <= mdi.tabs.width()
    assert mdi.tabs.usesScrollButtons()
    assert len([b for b in mdi.tabs.findChildren(QToolButton) if b.isVisible()]) == 2
    mdi.documents[0].trigger()
    assert mdi.tabs.currentIndex() == 0
    assert mdi.tabs.tabRect(0).left() >= 0
    assert mdi.documents[0].isChecked()
    mdi.set_title(0, "Gusset.watPart *", "/models/Gusset.watPart")
    assert mdi.documents[0].text().endswith("Gusset.watPart *")
    assert mdi.tabs.tabToolTip(0) == "/models/Gusset.watPart"
    QTest.mouseClick(mdi.tabs, Qt.LeftButton, pos=mdi.tabs.tabRect(1).center())
    assert mdi.current == 1 and activated.count() == 2
    assert mdi.windows[1].isVisible() and mdi.windows[0].isHidden()
    assert mdi.windows[1].geometry() == mdi.area.viewport().rect()
    mdi.tabs.tabCloseRequested.emit(0)
    assert closed.at(0) == [0] and 0 in mdi.windows
    mdi.remove_document(0)
    assert mdi.current == 1 and mdi.documents[1].text().startswith("1 ")
    assert mdi.tabs.tabData(mdi.tabs.currentIndex()) == 1
    for key in list(mdi.windows):
        mdi.remove_document(key)
    assert mdi.tabs.isHidden() and not mdi.area.subWindowList()
    assert activated.count() == 2


def test_locked_editor_prevents_activation_and_mouse_input(mdi):
    add(mdi)
    blocked = QSignalSpy(mdi.blocked)
    pressed = []
    back = mdi.windows[0].widget()
    back.pressed.connect(lambda: pressed.append(mdi.current))
    mdi.set_locked(True)
    mdi.tabs.setCurrentIndex(0)
    assert mdi.tabs.currentIndex() == mdi.current == 2
    mdi.modes[True].trigger()
    assert not mdi.windowed
    mdi.set_locked(False)
    mdi.modes[True].trigger()
    assert mdi.windowed and mdi.tabs.isHidden()
    mdi.layouts["horizontal"].trigger()
    mdi.set_locked(True)
    mdi.windows[1].close()
    mdi.documents[1].trigger()
    QTest.mouseClick(back, Qt.LeftButton)
    assert not pressed and blocked.count() >= 4 and mdi.current == 2
    mdi.set_locked(False)
    QTest.mouseClick(back, Qt.LeftButton)
    assert pressed == [0]
    assert mdi.area.activeSubWindow() is mdi.windows[0]
    closed = QSignalSpy(mdi.close_requested)
    mdi.windows[0].close()
    assert closed.at(0) == [0] and mdi.windows[0].isVisible()


def test_native_frames_restore_across_modes_and_activation(mdi):
    add(mdi)
    mdi.set_windowed(True)
    mdi.arrange("tile")
    app = QApplication.instance()
    app.processEvents()
    a, b, c = mdi.windows.values()
    a.setGeometry(QRect(30, 20, 510, 290))
    original = [w.geometry() for w in (a, b, c)]
    b.showMinimized()
    c.showMaximized()
    app.processEvents()
    assert b.isMinimized() and c.isMaximized()
    assert c.widget().geometry().top() > 0  # Restore control stays inside the main window.
    assert mdi.window().menuBar().cornerWidget() is None
    for _ in range(3):
        mdi.set_windowed(False)
        app.processEvents()
        assert c.widget().geometry() == mdi.area.viewport().rect()
        mdi.set_windowed(True)
        app.processEvents()
        assert b.isMinimized() and c.isMaximized()
        assert a.geometry() == original[0]
    c.showNormal()
    mdi.documents[1].trigger()
    app.processEvents()
    assert not b.isMinimized() and mdi.current == 1
    assert [w.geometry() for w in (a, b, c)] == original
    b.showMinimized()
    app.processEvents()
    assert mdi.current != 1 and b.isMinimized()
    mdi.set_locked(True)
    current = mdi.windows[mdi.current]
    current.showMinimized()
    app.processEvents()
    assert not current.isMinimized()


def test_layouts_restore_all_and_preserve_selection(mdi):
    add(mdi, 4)
    assert all(not action.isEnabled() for action in mdi.layouts.values())
    mdi.set_windowed(True)
    a, b, c, d = mdi.windows.values()
    a.showMinimized()
    d.showMaximized()
    mdi.activate(1)
    for layout in ("horizontal", "vertical", "tile"):
        mdi.layouts[layout].trigger()
        QApplication.processEvents()
        assert mdi.current == 1
        bounds = mdi.area.viewport().rect()
        objects = [w.geometry() for w in (a, b, c, d)]
        for i, rect in enumerate(objects):
            assert bounds.contains(rect)
            assert all(not rect.intersects(o) for o in objects[:i])
        assert sum(r.width() * r.height() for r in objects) == bounds.width() * bounds.height()
        assert a.pos() == QPoint(0, 0)
        if layout == "horizontal":
            assert all(w.y() == 0 for w in (a, b, c, d))
        elif layout == "vertical":
            assert all(w.x() == 0 for w in (a, b, c, d))
        else:
            assert a.y() == b.y() and a.x() == c.x() and b.x() == d.x()


def test_window_menu_reveals_frames_in_large_layouts(mdi):
    add(mdi, 12)
    mdi.set_windowed(True)
    mdi.arrange("horizontal")
    QApplication.processEvents()
    for key in (0, 11):
        mdi.documents[key].trigger()
        QApplication.processEvents()
        assert mdi.area.viewport().rect().intersects(mdi.windows[key].geometry())
    original = [w.geometry() for w in mdi.windows.values()]
    mdi.set_windowed(False)
    mdi.set_windowed(True)
    QApplication.processEvents()
    assert [w.geometry() for w in mdi.windows.values()] == original


def test_opengl_context_and_first_pick_survive_mode_changes(mdi):
    if QApplication.platformName() in ("offscreen", "minimal"):
        pytest.skip("Requires a desktop OpenGL context.")
    pytest.importorskip("pyvistaqt")
    from watcad.viewdata import prepare_cases
    from watcad.viewport import Viewport

    display = prepare_cases()[4]["display"]
    views = [Viewport(mdi.area.viewport()) for _ in range(2)]
    try:
        for key, view in enumerate(views):
            mdi.add_document(key, view, f"Plate {key}", "")
            mdi.activate(key)
            view.set_data(display)
            view.set_view("top")
            QTest.qWait(80)
        contexts = [view.context() for view in views]
        for _ in range(2):
            mdi.set_windowed(True)
            mdi.arrange("horizontal")
            QTest.qWait(50)
            for view, context in zip(views, contexts):
                assert view.isValid() and view.context() is context
                assert not view.grabFramebuffer().isNull()
            mdi.set_windowed(False)
            QTest.qWait(50)
        mdi.set_windowed(True)
        mdi.arrange("horizontal")
        QTest.qWait(50)
        x, y = views[0].qt_position((50, 30, 10))
        QTest.mouseClick(views[0].interactor, Qt.LeftButton, pos=QPoint(round(x), round(y)))
        assert mdi.current == 0 and views[0].selection.kind == "face"
        assert views[1].selection is None
    finally:
        for key, view in enumerate(views):
            if key in mdi.windows:
                mdi.remove_document(key)
            view.dispose()
            view.deleteLater()
