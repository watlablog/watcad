"""Large, read-only results for one script. Opening a result never executes code."""

from dataclasses import dataclass
from datetime import datetime
import json

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QSizePolicy, QSplitter,
    QStackedWidget, QTabBar, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from .output import Output
from .plots import PlotViewer
from .records import SavedResult


@dataclass
class _Result:
    images: list
    values: tuple
    output: str
    time: str
    saved: SavedResult | None = None
    previous: bool = False

    @classmethod
    def restore(cls, saved):
        # Retain the bytes with the result. QPainter only reads them, so the
        # gallery doesn't need a second pixel buffer per opened document.
        images = [QImage(p, w, h, w * 4, QImage.Format_RGBA8888) for w, h, p in saved.plots]
        try:
            stamp = datetime.fromisoformat(json.loads(saved.metadata)["time"]).astimezone()
        except (TypeError, ValueError, KeyError, OverflowError, OSError):
            time = ""
        else:
            time = stamp.strftime("%Y-%m-%d %H:%M:%S")
        return cls(images, saved.values, saved.output, time, saved)


class OutputView(QWidget):
    """Keep full and selection results independent of the bounded live console."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = self._temporary = None
        self._freshness = ""
        self._selected = False
        self._previous = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        header = QHBoxLayout()
        layout.addLayout(header)
        self.choice = QComboBox()
        self.choice.addItems(["Full Run", "Temporary Result"])
        self.choice.setAccessibleName("Result to display")
        header.addWidget(self.choice)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.stamp = QLabel()
        header.addWidget(self.status)
        header.addStretch()
        header.addWidget(self.stamp)

        self.split = QSplitter(Qt.Vertical)
        layout.addWidget(self.split, 1)
        self.plots = PlotViewer()
        self.split.addWidget(self.plots)
        self.panel = QWidget()
        self.split.addWidget(self.panel)
        self.split.setChildrenCollapsible(False)
        self._expanded_sizes = [600, 200]
        self.split.setSizes(self._expanded_sizes)

        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        bar = QHBoxLayout()
        panel_layout.addLayout(bar)
        self.tabs = QTabBar()
        self.tabs.setDocumentMode(True)
        self.tabs.setExpanding(False)
        self.tabs.addTab("Console")
        self.tabs.addTab("Values")
        bar.addWidget(self.tabs, 1)
        self.truncated = QLabel("Earlier output omitted")
        bar.addWidget(self.truncated)
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setChecked(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        bar.addWidget(self.toggle)

        self.pages = QStackedWidget()
        panel_layout.addWidget(self.pages)
        self._consoles = QStackedWidget()
        self._log = Output()
        self._result_log = Output()
        for log in (self._log, self._result_log):
            log.setPlaceholderText("No text output.")
            self._consoles.addWidget(log)
        self.pages.addWidget(self._consoles)
        self.values = QTableWidget(0, 3)
        self.values.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.values.setHorizontalHeaderLabels(["Name", "Value", "Unit"])
        self.values.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.values.setColumnWidth(1, 180)
        self.pages.addWidget(self.values)
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        self.toggle.toggled.connect(self._fold)
        self.choice.currentIndexChanged.connect(self._display)
        self.display_saved(None)

    @property
    def console(self):
        return self._consoles.currentWidget()

    def _fold(self):
        collapsed = bool(self.plots.images) and not self.toggle.isChecked()
        self.toggle.setText("Show" if collapsed else "Collapse")
        self.toggle.setToolTip(self.toggle.text() + " Console and Values")
        self.toggle.setArrowType(Qt.UpArrow if collapsed else Qt.DownArrow)
        if self.pages.isHidden() == collapsed:
            return
        if collapsed:
            sizes = self.split.sizes()
            if all(sizes):
                self._expanded_sizes = sizes
        self.pages.setHidden(collapsed)
        self.panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed if collapsed else QSizePolicy.Preferred)
        if not collapsed:
            self.split.setSizes(self._expanded_sizes)

    def _select(self, index):
        with QSignalBlocker(self.choice):
            for i, present in enumerate((self._full is not None, self._temporary is not None)):
                self.choice.model().item(i).setEnabled(present)
            self.choice.setCurrentIndex(index)
        self._display()

    def display_saved(self, saved):
        self._full = _Result.restore(saved) if saved is not None else None
        self._temporary = None
        self._previous = []
        self._log.clear()
        self._freshness = ""
        with QSignalBlocker(self.choice):
            self.choice.removeItem(2)
        self._select(0)

    def show_full(self, saved=None):
        if saved is not None and (self._full is None or self._full.saved is not saved):
            self._full = _Result.restore(saved)
        if self._full is not None:
            self._select(0)

    def set_freshness(self, text):
        self._freshness = text
        self._status()

    def _status(self):
        index = self.choice.currentIndex()
        text = self._freshness if self._full else "Not Executed"
        if index == 1:
            text = "Selection only"
        elif index == 2:
            text = self.choice.currentText()
        self.status.setText(text)
        self.status.setStyleSheet(
            "color:#be4132; font-weight:bold" if text in ("Broken Reference", "Failed", "Crashed") else
            "color:#b26a00; font-weight:bold" if text and text not in
            ("Up to date", "Not Executed", "Selection only", "Running") else "")

    def _display(self):
        index = self.choice.currentIndex()
        result = self._temporary if index == 1 else self._full
        live = index == 2
        images = self._previous if live else result.images if result else []
        if images is not self.plots.images:
            if images:
                self.plots.set_result(images)
            else:
                self.plots.clear()
        self.plots.previous_run.setVisible(bool(images) and (live or result.previous))
        self.plots.setVisible(bool(self.plots.images))
        self.toggle.setVisible(bool(self.plots.images))
        self._fold()
        self.stamp.setText(result.time if result and not live else "")
        self._status()
        self._consoles.setCurrentWidget(self._log if live else self._result_log)
        self._result_log.clear()
        if result and not live:
            for start in range(0, len(result.output), 8192):
                self.console.write(result.output[start:start + 8192])
        self.truncated.setVisible(self.console.truncated)
        rows = result.values if result and not live else ()
        self.values.setRowCount(len(rows))
        for i, (name, value, unit) in enumerate(rows):
            for j, text in enumerate((name, f"{value:.12g}", unit)):
                self.values.setItem(i, j, QTableWidgetItem(text))
        self.tabs.setTabEnabled(1, bool(rows))
        self.tabs.setCurrentIndex(1 if rows else 0)

    def begin(self, selected):
        target = self._temporary if selected else self._full
        if target:
            self._previous = target.images
        elif not self._full and not self._temporary and selected == self._selected:
            self._previous = self.plots.images
        else:
            self._previous = []
        self._selected = selected
        self._log.clear()
        with QSignalBlocker(self.choice):
            self.choice.removeItem(2)
            self.choice.addItem("Running")
        self._select(2)

    def write(self, text, error=False):
        self._log.write(text, error)
        if self.choice.currentIndex() == 2:
            self.truncated.setVisible(self.console.truncated)

    def finish(self, status, images, values, saved=None):
        if status != "Completed":
            self.choice.setItemText(2, status)
            self._select(2)
            self.toggle.setChecked(True)
            return
        result = (_Result.restore(saved) if saved else
                  _Result(images, values, self._log.toPlainText(), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        if not result.images and self._previous:
            result.images = self._previous
            result.previous = True
        if self._selected:
            self._temporary = result
        else:
            self._full = result
        with QSignalBlocker(self.choice):
            self.choice.removeItem(2)
        self._previous = []
        self._log.clear()
        self._select(int(self._selected))
