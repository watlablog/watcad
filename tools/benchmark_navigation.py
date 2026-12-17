"""Measure pointer dispatch and Qt frame swaps in the four-hole workbench."""

from math import cos, sin
from statistics import median
from time import perf_counter

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.ui import ViewerWindow


def measure(window, name):
    view = window.viewport
    view.set_view("iso")
    QTest.qWait(100)
    middle, left, none = Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    buttons = none
    center = QPointF(view.width()/2, view.height()/2)

    def send(kind, point, button=none):
        event = QMouseEvent(kind, point, point, button, buttons, Qt.KeyboardModifier.NoModifier)
        start = perf_counter()
        QApplication.sendEvent(view, event)
        return 1000*(perf_counter()-start)

    if name == "rotate":
        buttons = left
    elif name != "hover":
        buttons = middle
    if buttons:
        send(QEvent.Type.MouseButtonPress, center, buttons)
    if name == "zoom":
        buttons = middle | left
        send(QEvent.Type.MouseButtonPress, center, left)
        buttons = middle
        send(QEvent.Type.MouseButtonRelease, center, left)
    swaps = []

    def frame():
        swaps.append(perf_counter())

    view.frameSwapped.connect(frame)
    try:
        samples = []
        # Trace a small loop, or repeatedly cross the plate boundary when hovering.
        for i in range(170):
            xy = center + QPointF((410 if name == "hover" else 36)*cos(i*.09), 28*sin(i*.09))
            if i == 10:
                swaps.clear()
                start = perf_counter()
            dt = send(QEvent.Type.MouseMove, xy)
            QApplication.processEvents()
            if i >= 10:
                samples.append(dt)
        elapsed = perf_counter()-start
        print(f"{name:7} median {median(samples):.2f} ms   p95 {sorted(samples)[151]:.2f} ms"
              f"   {len(swaps)} swaps in {elapsed:.2f} s   {len(swaps)/elapsed:.1f} swaps/s", flush=True)
        if name != "hover" and view.navigation.mode != name:
            raise RuntimeError("The navigation mode changed during measurement.")
    finally:
        view.frameSwapped.disconnect(frame)
        view.cancel_navigation()


def main():
    app = QApplication.instance() or QApplication(["watcad-navigation-benchmark"])
    window = ViewerWindow()
    window.confirm_discard = lambda: True
    window.show()
    try:
        start = perf_counter()
        while window.busy and perf_counter()-start < 60:
            QTest.qWait(20)
        if window.busy or not window.history:
            raise RuntimeError(window.statusBar().currentMessage())
        print(f"Window {window.width()} × {window.height()}   DPR {window.devicePixelRatioF()}")
        for name in ("hover", "pan", "rotate", "zoom"):
            measure(window, name)
    finally:
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
