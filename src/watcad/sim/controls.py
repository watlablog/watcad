"""Shared Simulation workbench commands. Resolve the active Part tab at invocation."""
from pathlib import Path
from weakref import WeakSet

from PySide6.QtCore import Qt, QSize, QElapsedTimer, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QToolBar,
)

from ..chrome import ToolPalette, highlight_tool, single_activation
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
        for entry in ("material", "mesh", ("restraints", "clamp", "displacement", "vertex_displacement"),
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
                if entry != "results":
                    single_activation(bar.widgetForAction(action))
                if entry in ("mesh", "group"):
                    bar.addSeparator()
        new_mesh = self._action("new_mesh", "Mesh…")
        new_mesh.setIcon(sim_icon("mesh"))
        self._connect(new_mesh)
        self.insert = [self._action("case"), new_mesh, self.actions["group"]]
        self._connect(self.actions["case"])
        self._scenes = WeakSet()
        section = self._action("section")
        section.setCheckable(True)
        section.triggered.connect(lambda: w.active_simulation.scene.section.toggle())
        w.view_toolbar.insertAction(w.material_action, section)
        w.menus["View"].addAction(section)
        button = w.view_toolbar.widgetForAction(section)
        single_activation(button)
        button.setAccessibleName(section.text())
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.io = []
        for kind, label in (("import", "Import Study JSON…"), ("export", "Export Study JSON…"),
                            ("report", "Export Results…")):
            action = self._action(kind, label)
            self._connect(action)
            self.io.append(action)
            w.menus["Tools"].addAction(action)
        from ..verification.gui import install
        self.verification = install(w)
        self.set_visible(False)

    def _action(self, kind, label=None):
        action = QAction(label or LABELS[kind], self.w)
        if not label:
            action.setIcon(sim_icon(kind))
        action.setData(kind)
        self.actions[kind] = action
        return action

    def _connect(self, action):
        action.triggered.connect(lambda: self.w.active_simulation.trigger_tool(action.data()))

    def set_visible(self, visible):
        self.toolbar.setVisible(visible)
        self.verification.menuAction().setVisible(visible)
        self.verification.setEnabled(visible and self.w.can_switch())
        self.actions["section"].setVisible(visible)
        for action in self.io:
            action.setVisible(visible)

    def _sync_section(self):
        tab = self.w.active_simulation
        if not tab or not tab.scene:
            return
        scene = tab.scene
        if scene not in self._scenes:
            self._scenes.add(scene)
            scene.section.changed.connect(self._sync_section)
            scene.mode_changed.connect(self._sync_section)
        action = self.actions["section"]
        action.setEnabled(self.w.can_switch() and (
            scene.data is not None or scene.current_mesh is not None or scene.plot is not None))
        action.setChecked(scene.section.active)
        highlight_tool(self.w.view_toolbar.widgetForAction(action), scene.section.active)

    def refresh(self):
        w = self.w
        tab = w.active_simulation
        if not tab:
            return
        self.verification.setEnabled(w.can_switch())
        doc = tab.doc
        editable = w.can_switch() and doc.part is not None
        tool = tab.editor.kind if tab.editor else None
        cancellable = tool if not w.busy and not tab.queue else None
        self._sync_section()
        for kind, action in self.actions.items():
            if kind == "section":
                continue
            enabled = editable and (bool(doc.active) or kind in ("case", "mesh", "new_mesh", "group", "import"))
            if kind in ("results", "report"):
                enabled = w.can_switch() and doc.active_id in doc.results
            if kind == "compare":
                enabled = w.can_switch() and sum(doc.status(c) == "Up to date" for c in doc.cases) >= 2
            action.setEnabled(enabled or kind == cancellable)
            button = self.toolbar.widgetForAction(action)
            if button:
                highlight_tool(button, tool == kind or (kind == "compute" and bool(tab.queue)))
        for palette in self.palettes:
            palette.sync(tool)
            palette.opener.setEnabled((editable and bool(doc.active)) or cancellable in palette.buttons)
        if tab.missing:
            w.save_action.setEnabled(False)
            w.save_as_action.setEnabled(False)
        annotations = w.can_switch() and not tab.missing and doc.empty_body
        w.undo_action.setEnabled((editable and doc.can_undo) or (annotations and doc.scripts_only_step()))
        w.redo_action.setEnabled((editable and doc.can_redo) or (annotations and doc.scripts_only_step(True)))
        w.delete_action.setEnabled(editable and tab.deletable())
        w.properties_action.setEnabled(w.can_switch())
        if vars(w).get("scripts"):
            w.body_commands.refresh()

    def enter(self):
        w = self.w
        if not w.can_switch() or w.active_simulation:
            return
        if w.active_product:
            w.active_product.enter_motion()
            return
        if not w.history:
            path, _ = QFileDialog.getOpenFileName(w, "Choose a Part, Product or Simulation", "",
                    "WATCAD (*.watPart *.watpart *.watProduct *.watproduct *.watSim *.watsim)")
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
    def __init__(self, tab, cases, *, samples=False):
        super().__init__(tab.ws.viewport)
        self.cases = cases
        self.samples = samples
        self.setObjectName("ComputeProgress")
        self.setStyleSheet("QFrame#ComputeProgress {background:#eef3f8; border:1px solid #526c88;}"
                           "QLabel {color:#203650;} QProgressBar {min-width:30px;max-width:150px;}")
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 4, 9, 4)
        self.title = QLabel("Preparing…")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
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
        view = self.parent()
        right = view.sim_scene.controls.x() - 8 if view.sim_scene else view.width() - 8
        # On small viewports use the space below the orientation triad.
        triad = int(min(140, .2 * min(view.width(), view.height())))
        available, top = right - triad, 8
        if available < 250:
            available, top = right, triad + 20
        width = min(680, max(1, available - 12))
        self.elapsed.setVisible(width >= 245)
        self.title.setVisible(width >= 210)
        self.setGeometry(max(0, (available - width)//2), top, width, self.sizeHint().height())
        self.raise_()

    def tick(self):
        minutes, seconds = divmod(self.clock.elapsed() // 1000, 60)
        self.elapsed.setText(f"{minutes:02d}:{seconds:02d}")

    def progress(self, index, total, stage):
        if self.samples:
            self.bar.setRange(0, total)
            self.bar.setValue(index)
            message = stage
        elif self.cases is None:
            self.bar.setRange(0, total)
            self.bar.setValue(index - 1)
            message = f"{index-1}/{total} done  ·  Case {index}  ·  {stage}"
        else:
            message = f"{index}/{total}   {self.cases[index - 1]}   ·   {stage}"
        self.title.setToolTip(message)
        self.title.setText(self.title.fontMetrics().elidedText(message, Qt.TextElideMode.ElideRight,
                                                               max(100, self.title.width())))
        self.raise_()
