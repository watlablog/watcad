"""Measure desktop Sketcher input and Qt paint latency with a real viewport."""

from statistics import median
from time import perf_counter

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.document import PartDocument
from watcad.ui import ViewerWindow


def ready(window):
    start = perf_counter()
    while window.busy and perf_counter() - start < 60:
        QTest.qWait(10)
    if window.busy or not window.history:
        raise RuntimeError(window.statusBar().currentMessage())


def measure(window, count):
    editor = window.panel
    view = window.viewport
    data = sk.normalize(PartDocument().add_sketch({"plane": "XY"}, []))
    for i in range(count):
        row, col = divmod(i, 5)
        x, y = -70 + col*30, -45 + row*20
        sk.add_rectangle(data, [x, y], [x+20, y+10], dimensions=True)
    editor.session.commit(data)
    editor.set_tool("rectangle")
    QTest.qWait(150)

    paints, durations = [], []
    canvas = editor.annotations
    original = canvas.paintEvent

    def record(event):
        original(event)
        paints.append(perf_counter())

    canvas.paintEvent = record
    try:
        xy = QPoint(*map(round, editor.screen([13, 7])))
        start = perf_counter()
        QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=xy)
        while not paints and perf_counter()-start < 1:
            QApplication.processEvents()
        if not paints or not editor.pending:
            raise RuntimeError("First press did not produce a preview.")
        latency = 1000 * (paints[0]-start)
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=xy)
        paints.clear()
        start = perf_counter()
        for i in range(150):
            point = QPointF(*editor.screen([21+i*.24, 11+i*.07]))
            move = QMouseEvent(QEvent.Type.MouseMove, point, point, Qt.MouseButton.NoButton,
                               Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
            before = perf_counter()
            QApplication.sendEvent(view, move)
            durations.append((perf_counter()-before)*1000)
            QApplication.processEvents()
        elapsed = perf_counter()-start
        # The first two moves may populate the active tool's snap cache.
        times = sorted(durations[2:])
        print(f"{4*count:3} lines   press {latency:.2f} ms   move median {median(times):.2f} ms"
              f"   p95 {times[140]:.2f} ms   {len(paints)/elapsed:.1f} Qt paints/s", flush=True)
    finally:
        canvas.paintEvent = original
        editor.escape()


def main():
    app = QApplication.instance() or QApplication(["sketch-benchmark"])
    window = ViewerWindow()
    window.confirm_discard = lambda: True
    window.show()
    try:
        ready(window)
        window.new_part()
        ready(window)
        window._open_sketch({"plane": "XY"})
        print(f"Window {window.width()} × {window.height()}   DPR {window.devicePixelRatioF()}")
        for count in (0, 1, 25):
            measure(window, count)
    finally:
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
