"""Common setup and rendering checks for desktop modeling tests."""

import time

from PySide6.QtGui import qGray
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.ui import ViewerWindow


def sample_window():
    # These tests may create additional parts and leave a command running.
    # File tests use real confirmation paths and do not use this helper.
    w = ViewerWindow(sample=True)
    w.confirm_discard = lambda: True
    w.files._discard_draft = lambda: True
    w.files.confirm_modified = lambda keys: []
    return w


def activate_window(widget, focus):
    # A newly shown tool can still receive a pending native activation on macOS.
    assert QTest.qWaitForWindowExposed(widget)
    focus.setFocus()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        widget.activateWindow()
        QTest.qWait(50)
        if QApplication.activeWindow() is widget:
            return
    raise AssertionError(f"Could not activate {widget!r}, active window: {QApplication.activeWindow()!r}")


def assert_ok_visible(panel):
    button = panel.ok
    assert button.isEnabled() and button.isDefault() and button.text() == "OK"
    assert_button_label_visible(button)


def assert_button_label_visible(button):
    assert button.isVisible()
    # Sample the lettering and its background, excluding the bezel.
    image = button.grab().toImage()
    w, h = image.width(), image.height()
    light = [qGray(image.pixel(x, y)) for y in range(h // 3, 2 * h // 3)
             for x in range(w // 3, 2 * w // 3)]
    assert max(light) - min(light) > 80, f"Unreadable button label: {button.text()}"
