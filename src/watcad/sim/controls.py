"""Shared Simulation workbench commands. Resolve the active Part tab at invocation."""
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QElapsedTimer, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QToolBar,
)

from ..chrome import ToolPalette, highlight_tool
from .icons import LABELS, sim_icon


class SimulationTools:
    def __init__(self, w):
        self.w = w
        self.actions = {}
        self.palettes = []
        self.toolbar = bar = QToolBar("Simulation", w)
        bar.setMovable(False)
        bar.setIconSize(QSize(26, 26))
        bar.setStyleSheet(w.part_toolbar.styleSheet())
        w.addToolBar(Qt.ToolBarArea.RightToolBarArea, bar)
        for entry in ("material", "mesh", ("restraints", "clamp", "displacement"),
                      ("loads", "force", "pressure", "gravity"), "group", "compute", "results", "compare"):
            if isinstance(entry, tuple):
                name, *tools = entry
                palette = ToolPalette(bar, name.title() + "Palette", LABELS[name])
                self.palettes.append(palette)
                for kind in tools:
                    action = self._action(kind)
                    palette.add_command(action)
                    self._connect(action)
            else:
                action = self._action(entry)
                bar.addAction(action)
                self._connect(action)
            if entry in ("mesh", "group"):
                bar.addSeparator()
        self.insert = [self._action("case"), self.actions["group"]]
        self._connect(self.actions["case"])
        self.io = []
        for kind, label in (("import", "Import Study JSON…"), ("export", "Export Study JSON…"),
                            ("report", "Export Results…")):
            action = self._action(kind, label)
            self._connect(action)
            self.io.append(action)
            w.menus["Tools"].addAction(action)
        self.set_visible(False)

    def _action(self, kind, label=None):
        action = QAction(label or LABELS[kind], self.w)
        if not label:
            action.setIcon(sim_icon(kind))
        action.setData(kind)
        self.actions[kind] = action
        return action

    def _connect(self, action):
        action.triggered.connect(lambda: self.w.active_simulation.command(action.data()))

    def set_visible(self, visible):
        self.toolbar.setVisible(visible)
        for action in self.io:
            action.setVisible(visible)

    def refresh(self):
        w = self.w
        tab = w.active_simulation
        if not tab:
            return
        doc = tab.doc
        editable = w.can_switch() and doc.part is not None
        tool = tab.editor.kind if tab.editor else None
        for kind, action in self.actions.items():
            enabled = editable and (bool(doc.active) or kind in ("case", "group", "import"))
            if kind in ("results", "report"):
                enabled = w.can_switch() and doc.active_id in doc.results
            if kind == "compare":
                enabled = w.can_switch() and sum(doc.status(c) == "Up to date" for c in doc.cases) >= 2
            action.setEnabled(enabled)
            button = self.toolbar.widgetForAction(action)
            if button:
                highlight_tool(button, tool == kind or (kind == "compute" and bool(tab.queue)))
        for palette in self.palettes:
            palette.sync(tool)
            palette.opener.setEnabled(editable and bool(doc.active))
        if tab.missing:
            w.save_action.setEnabled(False)
            w.save_as_action.setEnabled(False)
        w.undo_action.setEnabled(editable and doc.can_undo)
        w.redo_action.setEnabled(editable and doc.can_redo)
        w.delete_action.setEnabled(editable and tab.deletable())
        w.properties_action.setEnabled(w.can_switch())

    def enter(self):
        w = self.w
        if not w.can_switch() or w.active_simulation:
            return
        if not w.history or w.active_product:
            path, _ = QFileDialog.getOpenFileName(w, "Choose a Part or Simulation", "",
                                                   "WATCAD (*.watPart *.watpart *.watSim *.watsim)")
            if path:
                w.files.open_paths([Path(path)], done=lambda ok: self.enter() if ok else None)
            return
        from .workspace import SimulationTab
        ws = w.manager.active
        try:
            if ws.simulation is None:
                ws.simulation = SimulationTab(ws)
            ws.simulation.enter()
        except ValueError as exc:
            w.rebuild_warning.display(str(exc), error=True, reopen=True)


class Progress(QFrame):
    def __init__(self, tab, cases):
        super().__init__(tab.ws.viewport)
        self.cases = cases
        self.setObjectName("ComputeProgress")
        self.setStyleSheet("QFrame#ComputeProgress {background:#eef3f8; border:1px solid #526c88;}"
                           "QLabel {color:#203650;} QProgressBar {min-width:80px;max-width:150px;}")
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 4, 9, 4)
        self.title = QLabel("Preparing…")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.elapsed = QLabel("00:00")
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(tab.queue.stop)
        self.stop.clicked.connect(lambda: self.stop.setEnabled(False))
        row.addWidget(self.title, 2)
        row.addWidget(self.bar, 1)
        row.addWidget(self.elapsed)
        row.addWidget(self.stop)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        tab.queue.progress.connect(self.progress)
        self.show()
        self.place()

    def place(self):
        width = min(680, max(250, self.parent().width() - 30))
        self.setGeometry((self.parent().width() - width)//2, 8, width, self.sizeHint().height())
        self.raise_()

    def tick(self):
        minutes, seconds = divmod(self.clock.elapsed() // 1000, 60)
        self.elapsed.setText(f"{minutes:02d}:{seconds:02d}")

    def progress(self, index, total, stage):
        message = f"{index}/{total}   {self.cases[index - 1]}   ·   {stage}"
        self.title.setToolTip(message)
        self.title.setText(self.title.fontMetrics().elidedText(message, Qt.TextElideMode.ElideRight,
                                                               max(100, self.title.width())))
        self.raise_()
