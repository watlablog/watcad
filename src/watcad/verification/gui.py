"""Verification jobs are separate CLI runs. They never receive the user's model."""
from datetime import datetime
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QObject, QProcess, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSpinBox, QVBoxLayout,
)

from ..panels import panel_button

_MODELS = {"cantilever": "Cantilever Beam", "kirsch": "Kirsch Plate", "all": "Run All Benchmarks"}


class Settings(QDialog):
    def __init__(self, window, name):
        super().__init__(window)
        self.setWindowTitle("Structural Verification")
        self.setMinimumWidth(465)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(form)
        self.bench = QComboBox()
        for key, label in _MODELS.items():
            self.bench.addItem(label, key)
        self.bench.setCurrentIndex(self.bench.findData(name))
        form.addRow("Benchmark", self.bench)
        self.mode = QComboBox()
        self.mode.addItems(["Quick", "Full"])
        form.addRow("Run", self.mode)
        self.orders = {}
        row = QHBoxLayout()
        for order, label in ((1, "TET4"), (2, "TET10")):
            box = self.orders[order] = QCheckBox(label)
            box.setChecked(True)
            row.addWidget(box)
        form.addRow("Element order", row)
        self.levels = QSpinBox()
        self.levels.setRange(1, 10)
        self.divisions = QLineEdit()
        form.addRow("Beam mesh levels", self.levels)
        form.addRow("Full circle divisions", self.divisions)
        from ..sim.solver import MAX_DOFS
        self.max_dofs = QSpinBox()
        self.max_dofs.setRange(1, MAX_DOFS)
        self.max_dofs.setValue(self.max_dofs.maximum())
        form.addRow("Maximum DOFs", self.max_dofs)
        form.addRow(QLabel("Convergence tolerances · two successive refinements"))
        self.tolerances = {}
        for metric, value in (("Displacement", 1.), ("Stress", 2.)):
            spin = self.tolerances[metric] = QDoubleSpinBox()
            spin.setDecimals(3)
            spin.setRange(.001, 100.)
            spin.setSuffix(" %")
            spin.setValue(value)
            form.addRow(metric, spin)
        self.directory = QLineEdit(str(Path(".local/verification").absolute()))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.choose_folder)
        row = QHBoxLayout()
        row.addWidget(self.directory)
        row.addWidget(browse)
        form.addRow("Output directory", row)
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#bd3524")
        layout.addWidget(self.error)
        row = QHBoxLayout()
        panel_button(row, "Run", self.accept, primary=True)
        panel_button(row, "Cancel", self.reject)
        layout.addLayout(row)
        self.mode.currentIndexChanged.connect(self.defaults)
        self.bench.currentIndexChanged.connect(self.fields)
        self.defaults()
        self.fields()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Verification Output", self.directory.text())
        if folder:
            self.directory.setText(folder)

    def fields(self):
        name = self.bench.currentData()
        self.levels.setEnabled(name != "kirsch")
        self.divisions.setEnabled(name != "cantilever")

    def defaults(self):
        full = self.mode.currentIndex() == 1
        self.levels.setValue(4 if full else 2)
        self.divisions.setText("8, 16, 32, 48, 64, 96, 128" if full else "16, 32")
        note = ("Full evaluates accuracy on the prescribed TET10 levels." if full else
                "Quick checks execution only. Run Full for accuracy and convergence.")
        self.info.setText("Uses independent standard models. " + note)

    def arguments(self):
        name = self.bench.currentData()
        orders = [str(order) for order, box in self.orders.items() if box.isChecked()]
        if not orders:
            raise ValueError("Select at least one element order.")
        args = [name, "--" + self.mode.currentText().lower(), "--orders", *orders,
                "--max-dofs", str(self.max_dofs.value())]
        for label, spin in self.tolerances.items():
            args += ["--" + label.lower() + "-tolerance", str(spin.value()/100)]
        if self.levels.isEnabled():
            args += ["--levels", str(self.levels.value())]
        if self.divisions.isEnabled():
            values = re.split(r"[,\s]+", self.divisions.text().strip())
            if not all(v.isdecimal() and len(v) <= 6 for v in values):
                raise ValueError("Enter a comma-separated list of circle divisions.")
            counts = [int(v) for v in values]
            if counts != sorted(set(counts)) or any(v < 8 or v % 4 for v in counts):
                raise ValueError("Use increasing multiples of four, starting at eight or more.")
            args += ["--divisions", *map(str, counts)]
        raw = self.directory.text().strip()
        if not raw:
            raise ValueError("Choose an output directory.")
        destination = Path(raw).expanduser().resolve()
        if destination.exists() and not destination.is_dir():
            raise ValueError("Choose a directory for the reports.")
        return args, destination

    def accept(self):
        try:
            self.arguments()
        except (ValueError, OSError, RuntimeError) as exc:
            self.error.setText(str(exc))
            return
        super().accept()


class VerificationJob(QObject):
    """Keep Qt responsive while the command runs one isolated trial at a time."""
    progress = Signal(int, int, str)
    finished = Signal(int, object, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.errorOccurred.connect(self._error)
        self.process.finished.connect(self._done)
        self.temp = None
        self.report = None
        self.last = ""

    def start(self, args, directory):
        self.temp = TemporaryDirectory(prefix="watcad-verification-")
        self.cancel = Path(self.temp.name) / "cancel"
        self.output = directory / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.process.start(sys.executable, ["-u", "-m", "watcad.cli", "verify", *args,
                                             "--output", str(self.output), "--cancel-file", str(self.cancel)])

    def stop(self):
        if self.temp:
            try:
                self.cancel.touch()
            except OSError as exc:
                self.last = str(exc)
                self.process.terminate()

    def read(self):
        while self.process.canReadLine():
            line = bytes(self.process.readLine()).decode("utf-8", errors="replace").strip()
            if not line:
                continue
            self.last = line
            match = re.fullmatch(r"Case (\d+)/(\d+)\s+·\s+(.+)", line)
            if match:
                self.progress.emit(int(match[1]), int(match[2]), match[3])
            elif line.startswith("Report: "):
                path = Path(line[8:]).resolve()
                if path.is_relative_to(self.output) and path.is_file() and path.suffix.lower() == ".html":
                    self.report = path

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.last = self.process.errorString()
            self._done(1)

    def _done(self, code, status=QProcess.ExitStatus.NormalExit):
        self.read()
        if self.temp:
            self.temp.cleanup()
            self.temp = None
        self.finished.emit(code if status == QProcess.ExitStatus.NormalExit else 1, self.report, self.last)


class VerificationMenu(QMenu):
    def __init__(self, window):
        super().__init__("Verification", window)
        self.window = window
        self.latest = None
        for name, label in _MODELS.items():
            self.addAction(label + "…", lambda checked=False, key=name: self.configure(key))
        self.addSeparator()
        self.open_action = self.addAction("Open Verification Report…", self.open_report)

    def configure(self, name):
        tab = self.window.active_simulation
        if tab and self.window.can_switch():
            dialog = Settings(self.window, name)
            if dialog.exec():
                self.run(tab, *dialog.arguments())
            dialog.deleteLater()

    def run(self, tab, args, directory):
        from ..sim.controls import Progress
        if tab is not self.window.active_simulation or not self.window.can_switch():
            return
        tab.queue = VerificationJob(tab.ws.viewport)
        tab.queue.finished.connect(lambda *outcome: self.complete(tab, *outcome))
        tab.scene.set_busy(True)
        tab.tree.setEnabled(False)
        self.window._set_busy(True)
        tab.progress = Progress(tab, None)
        tab.progress.stop.setText("Cancel")
        tab.progress.stop.clicked.connect(lambda: tab.progress.title.setText("Cancelling…") if tab.progress else None)
        try:
            tab.queue.start(args, directory)
        except (OSError, RuntimeError) as exc:
            self.complete(tab, 1, None, str(exc))

    def complete(self, tab, code, path, last):
        tab.progress.hide()
        tab.progress.deleteLater()
        tab.queue.deleteLater()
        tab.progress = tab.queue = None
        tab.scene.set_busy(False)
        tab.tree.setEnabled(True)
        self.window._set_busy(False)
        if path:
            self.latest = path
            self.open_action.setToolTip(str(path))
        message = ("Verification cancelled." if code == 130 else
                   "Verification completed." if code == 0 and path else "Verification failed or incomplete.")
        if path:
            message += "  Tools > Verification > Open Verification Report…"
        elif code != 130:
            message += "  " + last
        if code in (0, 130) and (path or code == 130):
            self.window.statusBar().showMessage(message, 15000)
        else:
            tab.warning(message, error=True)

    def open_report(self):
        path, _ = QFileDialog.getOpenFileName(self.window, "Open Verification Report",
                                               str(self.latest or Path(".local/verification").absolute()),
                                               "HTML report (*.html)")
        if path and not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self.window.active_simulation.warning("Unable to open the selected report.", error=True)


def install(window):
    menu = VerificationMenu(window)
    window.menus["Tools"].addMenu(menu)
    return menu
