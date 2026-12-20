"""Time Measure Between from the second face pick to painting the result."""

from pathlib import Path
from statistics import median
import sys
from time import perf_counter

from PySide6.QtCore import QObject, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.ui import ViewerWindow


class ResultPaint(QObject):
    def __init__(self, command):
        super().__init__()
        self.command = command
        self.painted = False

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Paint and self.command.result and self.command.panel.ok.isEnabled():
            self.painted = True
        return False


def wait_until(condition, timeout=60):
    end = perf_counter() + timeout
    while not condition():
        if perf_counter() >= end:
            raise TimeoutError("Timed out waiting for the workbench.")
        QTest.qWait(2)


def measure(window, name):
    view = window.viewport
    window.start_measure("between")
    command = window.measure_command
    probe = ResultPaint(command)
    results = command.panel.results.viewport()
    results.installEventFilter(probe)
    samples = []
    try:
        QTest.qWait(150)
        for _ in range(10):
            command.reset()
            view.set_view("top")
            QTest.qWait(30)
            view.select_at(*view.qt_position([50, 30, 10]))
            view.set_view("bottom")
            QTest.qWait(30)
            position = view.qt_position([50, 30, 0])
            count = window.kernel.counter
            probe.painted = False
            start = perf_counter()
            view.select_at(*position)
            wait_until(lambda: not command.waiting)
            r = command.result
            if (not r or r["approx"] or abs(r["distance"] - 10.) > 1.e-6
                    or any(t["kind"] != "face" for t in command.targets)):
                raise RuntimeError(f"Expected the two faces of a 10 mm plate, got {r}")
            wait_until(lambda: probe.painted, 5)
            samples.append(1000 * (perf_counter() - start))
            if window.kernel.counter != count + 1:
                raise RuntimeError("Expected one query using the existing geometry.")
        command.panel.supplement_box.click()
        if window.kernel.counter != count + 1:
            raise RuntimeError("Changing the angle triggered a new query.")
        print(f"{name}  median {median(samples):.2f} ms   "
              f"range {min(samples):.2f}–{max(samples):.2f} ms   n={len(samples)}", flush=True)
    finally:
        results.removeEventFilter(probe)
        command.close()


def main():
    app = QApplication(["watcad-measure-benchmark"])
    window = ViewerWindow(sample=True)
    window.show()
    try:
        wait_until(lambda: not window.busy and not window.files.active)
        measure(window, "Four-hole sample")
        for path in [Path(__file__).resolve().parents[1] / "docs/m24/Plate R1.watPart",
                     *map(Path, sys.argv[1:])]:
            path = path.resolve(strict=True)
            window.files.open_paths([path])
            wait_until(lambda: not window.busy and not window.files.active)
            if window.history.session.path != path:
                raise RuntimeError(window.statusBar().currentMessage())
            measure(window, path.name)
    finally:
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
