"""English CAD workbench: transactional documents, Sketcher and Part Design."""

from copy import deepcopy
import os
from pathlib import Path
import sys

os.environ["QT_API"] = "pyside6"

import numpy as np
from PySide6.QtCore import QEvent, QLocale, QPoint, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QLabel, QMainWindow,
    QMessageBox, QSizePolicy, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from .ai.dock import AIChatDock
from .appearance import AppearanceController
from .booleanui import BooleanPanel, LABELS as BOOLEAN_LABELS
from .branding import application_icon
from .cadview import PLANES, to_world
from .chrome import STANDARD_VIEWS, VIEW_MODES, ToolPalette, highlight_tool, single_activation, tool_icon
from .geometryui import GeometryCommand, add_palettes
from .geometrypanel import GeometryPanel
from .document import DRESS_UP_KINDS, History, KINDS, PartDocument, sample_document
from .limits import SIDES, needs_reverse, profile_offsets
from .dressupui import DressUpCommand
from .dressuppanel import DressUpPanel
from .patternui import PatternCommand, PatternPanel
from .panels import FeaturePanel
from .pasteui import BodyCommands
from .repairui import highlight_isolated
from .mdi import MdiWorkspace
from .materialui import apply_material, edit_material, material_icon
from .measurepanel import TITLES, measure_icon
from .measureui import MeasureCommand, commit_measures
from .workspace import DocumentManager, WorkspaceSettings
from .dependencies import Deletion
from .dependencyui import DeleteDialog, ParentsDialog
from .viewdata import assemble_snapshot
from .featureview import FeatureView
from .fileui import PartFiles, _restore_view
from .references import default_axis, prepare_reference, resolve_geometry
from .sketch import materialize
from .sketchui import SketchEditor
from .sketchtools import SketchTools
from .scriptui import ModelBridge
from .worker import ModelingProcess
from .workbenches import Workbenches
from .product import ProductHistory


class _RebuildNotice(QToolBar):
    """Show the result of a rebuild independently of hover hints."""

    def __init__(self, window):
        super().__init__("Rebuild Details", window)
        self.setMovable(False)
        self.toggleViewAction().setVisible(False)
        self.title = QLabel()
        self.title.setStyleSheet("font-weight: bold;")
        self.addWidget(self.title)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.addWidget(self.message)
        self.dismiss = QToolButton()
        self.dismiss.setText("×")
        self.dismiss.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.dismiss.clicked.connect(self.hide)
        self.addWidget(self.dismiss)
        self.diagnostic = None
        self.error = False
        self.hide()

    def display(self, diagnostic, *, error=False, reopen=False):
        # Preserve a dismissal when OK confirms exactly what Preview showed.
        if diagnostic == self.diagnostic and self.error == error and not reopen:
            return
        self.diagnostic = diagnostic
        self.error = error
        if diagnostic is None:
            self.message.clear()
            self.hide()
            return
        if error:
            icon, label = "✖", "Error"
            background, border, ink = "#ffe5e1", "#cf584e", "#8b201a"
        else:
            icon, label = "⚠", "Warning"
            background, border, ink = "#fff1c4", "#d6af56", "#593800"
        self.setStyleSheet(f"QToolBar {{ background: {background}; border: 1px solid {border}; }}"
                           f"QLabel, QToolButton {{ color: {ink}; }}")
        self.title.setText(f"  {icon}  {label}  ")
        self.dismiss.setToolTip(f"Dismiss {label.lower()}")
        self.dismiss.setAccessibleName(self.dismiss.toolTip())
        self.message.setText(diagnostic if isinstance(diagnostic, str) else diagnostic.message)
        self.show()


class ViewerWindow(QMainWindow):
    def __init__(self, *, sample=False):
        super().__init__()
        # Closing also shuts down the modeling worker and VTK context. The
        # window cannot be reused, so release its native widgets as well.
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(1280, 820)
        self.setWindowTitle("WATCAD")
        self.setAcceptDrops(True)
        self.settings = WorkspaceSettings()
        self.manager = DocumentManager(self)
        self.documents = self.manager.documents
        self.delete_dialog = self.parents_dialog = self.material_dialog = None
        self.panel = None
        self.feature_view = None
        self.dressup_command = None
        self.pattern_command = None
        self.boolean_command = None
        self.measure_command = None
        self.geometry_command = None
        self.reference_snapshot = None
        self.state = "Idle"
        self.busy = False
        self.preview_active = False
        self._feature_preview = None
        self._syncing = False
        self._hint = None
        self._saved_mode = None
        self.work_object = QLabel()
        self.work_object.setStyleSheet("color: #234c61; font-weight: bold; padding-right: 8px;")
        self.statusBar().addPermanentWidget(self.work_object)
        self.selection_label = QLabel()
        self.statusBar().addPermanentWidget(self.selection_label)
        self.units = QLabel("  mm | Parallel  ")
        self.statusBar().addPermanentWidget(self.units)
        self.files = PartFiles(self)
        self.model_bridge = ModelBridge(self)
        self.script_editor = None
        self._make_chrome()
        self._command_selection = ()
        self.appearance = AppearanceController(self)
        self.sketch_tools.add_radius_switch(self.appearance.toolbar)
        self.benches = Workbenches(self, self.menus)
        self.kernel = ModelingProcess()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.kernel.poll)
        self.timer.timeout.connect(self.files.poll)
        self.timer.start(20)
        self._set_busy(False)
        self._prompt()
        if sample:
            self.open_sample()

    # Commands and the shared toolbars always resolve the active document at
    # invocation time. No action retains a viewport after its tab is closed.
    @property
    def active_product(self):
        return self.manager.active if isinstance(self.history, ProductHistory) else None

    @property
    def active_motion(self):
        return getattr(self.manager.active, "active_motion", None)

    @property
    def active_simulation(self):
        sim = getattr(self.manager.active, "simulation", None)
        return sim if sim and sim.active else None

    @property
    def active_key(self):
        return self.manager.active.key if self.manager.active else None

    @property
    def history(self):
        return self.manager.active.history if self.manager.active else None

    @property
    def viewport(self):
        return self.manager.active.viewport if self.manager.active else None

    @property
    def tree(self):
        return self.manager.active.tree if self.manager.active else None

    @property
    def items(self):
        return self.manager.active.items if self.manager.active else {}

    @property
    def sketch_display(self):
        return self.manager.active.sketch_display if self.manager.active else None

    @property
    def preselection(self):
        return self.manager.active.preselection if self.manager.active else None

    @property
    def part_tree(self):
        return self.manager.active.part_tree if self.manager.active else None

    @property
    def part_selection(self):
        return self.manager.active.part_selection if self.manager.active else None

    @property
    def selected_key(self):
        return self.manager.active.selected_key if self.manager.active else None

    @selected_key.setter
    def selected_key(self, key):
        self.manager.active.selected_key = key

    @property
    def selected_support(self):
        return self.manager.active.selected_support if self.manager.active else None

    @selected_support.setter
    def selected_support(self, support):
        self.manager.active.selected_support = support

    @property
    def visible_snapshot(self):
        return self.manager.active.visible_snapshot if self.manager.active else None

    def _action(self, title, callback, shortcut=None, icon=None):
        action = QAction(title, self)
        if icon:
            action.setIcon(tool_icon(icon))
        action.setToolTip(title)
        action.triggered.connect(lambda checked=False: callback())
        if shortcut:
            action.setShortcut(shortcut)
        return action

    def _view_palette(self, menu, title, entries, setter):
        """Use the same actions for the upward palette and its View submenu."""
        submenu = menu.addMenu(title)
        palette = ToolPalette(self.view_toolbar, title.replace(" ", "") + "Palette", title, upward=True)
        palette.menu_action = submenu.menuAction()

        def activate(key):
            # Reapplying the current camera may not emit a change signal.
            palette.sync(key)
            setter(key)

        for key, label in entries.items():
            action = QAction(tool_icon(label), label, self)
            action.setToolTip(label)
            action.setData(key)
            action.setCheckable(True)
            palette.add_command(action)
            submenu.addAction(action)
            action.triggered.connect(lambda checked=False, k=key: activate(k))
        return palette

    def _sync_standard_view(self, key):
        # Entering Sketcher or restoring a camera can change the orientation
        # independently of the user's last explicit choice of a standard view.
        palette = self.standard_palette
        palette.sync(key if key == palette.last_action.data() else None)

    def _make_chrome(self):
        self.setStyleSheet("QToolBar { background: #d6dbe2; spacing: 3px; border: 1px solid #a6afbb; }"
                           "QToolButton { padding: 3px; border: 1px solid transparent; border-radius: 1px; }"
                           "QToolButton:hover { background: #edf2f7; border-color: #8b9daf; }"
                           "QToolButton#BooleanPalette:checked, QToolButton#FeaturePalette:checked, QToolButton#DressUpPalette:checked "
                           "{ background: #bcd7ed; border-color: #567c9e; }"
                           'QToolButton#BooleanPalette[activeTool="true"], QToolButton#FeaturePalette[activeTool="true"], QToolButton#DressUpPalette[activeTool="true"] '
                           "{ background: #ffb553; border: 1px solid #965014; }"
                           "QStatusBar { background: #d6dbe2; color: #243448; }")
        self.menus = menus = {name: self.menuBar().addMenu(name) for name in ("File", "Edit", "View", "Insert", "Start", "Tools", "Window", "Help")}
        self.workspace = MdiWorkspace(self, menus["Window"])
        self.setCentralWidget(self.workspace)
        self.workspace.activated.connect(self.activate_document)
        self.workspace.close_requested.connect(self.close_page)
        self.workspace.blocked.connect(self._switch_blocked)
        self.new_action = self._action("New Part", self.new_part, QKeySequence.StandardKey.New)
        self.new_product_action = self._action("New Product", self.new_product)
        self.open_action = self._action("Open…", self.files.open, QKeySequence.StandardKey.Open)
        self.samples_action = self._action("Samples", self.show_samples)
        self.save_action = self._action("Save", self.save_page, QKeySequence.StandardKey.Save)
        self.save_as_action = self._action("Save As…", lambda: self.files.save(save_as=True),
                                           QKeySequence.StandardKey.SaveAs)
        self.save_all_action = self._action("Save All", lambda: self.files.save_all())
        self.save_management_action = self._action("Save Management…", lambda: self.files.manage())
        menus["File"].addActions([self.new_action, self.new_product_action, self.open_action])
        menus["File"].addSeparator()
        self.close_action = self._action("Close", lambda: self.close_page(self.workspace.current),
                                         QKeySequence.StandardKey.Close)
        self.close_all_action = self._action("Close All", self.files.close_all)
        menus["File"].addActions([self.close_action, self.close_all_action])
        self.script_new_action = self._action("New Python Script", self.show_script_editor)
        self.script_import_action = self._action("Import Python File…",
                                                 lambda: self.scripts.active_editor.import_script())
        for action in (self.script_new_action, self.script_import_action):
            action.setVisible(False)
            menus["File"].insertAction(self.new_action, action)
        menus["File"].addSeparator()
        menus["File"].addActions([self.save_action, self.save_as_action,
                                  self.save_all_action, self.save_management_action])
        menus["File"].addSeparator()
        menus["File"].addAction(self._action("Exit", self.close, QKeySequence.StandardKey.Quit))
        self.undo_action = self._action("Undo", self.undo, QKeySequence.StandardKey.Undo)
        self.redo_action = self._action("Redo", self.redo, QKeySequence.StandardKey.Redo)
        menus["Edit"].addActions([self.undo_action, self.redo_action])
        self.body_commands = BodyCommands(self, menus["Edit"])
        self.delete_action = self._action("Delete", self.delete_selected)
        self.delete_action.setEnabled(False)
        menus["Edit"].addAction(self.delete_action)
        self.properties_action = self._action("Properties", self.properties)
        menus["Edit"].addAction(self.properties_action)
        self.tree_action = self._action("Specification Tree", self.toggle_tree, QKeySequence("F3"))
        menus["View"].addAction(self.tree_action)
        self.part_toolbar = QToolBar("Part Design", self)
        self.part_toolbar.setMovable(False)
        self.part_toolbar.setIconSize(QSize(26, 26))
        self.addToolBar(Qt.ToolBarArea.RightToolBarArea, self.part_toolbar)
        self.body_action = self._action("Body", self.insert_body, icon="Body")
        self.body_action.setToolTip("Insert Body")
        menus["Insert"].addAction(self.body_action)
        self.sketch_action = self._action("Sketch", lambda: self._part_tool_clicked("Sketch"), icon="Sketch")
        self.part_toolbar.addAction(self.sketch_action)
        single_activation(self.part_toolbar.widgetForAction(self.sketch_action))
        self.feature_palette = ToolPalette(self.part_toolbar, "FeaturePalette", "Sketch-Based Features")
        self.dressup_palette = ToolPalette(self.part_toolbar, "DressUpPalette", "Dress-Up Features")
        self.pattern_action = self._action("Circular Pattern", lambda: self._part_tool_clicked("CircularPattern"),
                                           icon="CircularPattern")
        self.part_toolbar.addAction(self.pattern_action)
        single_activation(self.part_toolbar.widgetForAction(self.pattern_action))
        self.boolean_palette = ToolPalette(self.part_toolbar, "BooleanPalette", "Boolean Operations")
        self.feature_actions, self.dressup_actions, self.boolean_actions = [], [], []
        for palette, actions, kinds in ((self.feature_palette, self.feature_actions, KINDS),
                                        (self.dressup_palette, self.dressup_actions, DRESS_UP_KINDS),
                                        (self.boolean_palette, self.boolean_actions, BOOLEAN_LABELS)):
            for kind in kinds:
                label = "Edge Fillet" if kind == "EdgeFillet" else BOOLEAN_LABELS.get(kind, kind)
                action = QAction(tool_icon(kind), label, self)
                action.setData(kind)
                palette.add_command(action)
                action.triggered.connect(lambda checked=False, k=kind: self._part_tool_clicked(k))
                actions.append(action)
        add_palettes(self, menus["Insert"])
        self.part_toolbar.setStyleSheet('QToolButton[activeTool="true"] {background: #ffb553; border: 1px solid #965014;}')
        self.sketch_toolbar = QToolBar("Sketcher", self)
        self.sketch_toolbar.setMovable(False)
        self.sketch_toolbar.setIconSize(QSize(26, 26))
        self.addToolBar(Qt.ToolBarArea.RightToolBarArea, self.sketch_toolbar)
        self.sketch_tools = SketchTools(self)
        self.sketch_toolbar.hide()
        self.view_toolbar = view = QToolBar("View", self)
        view.setMovable(False)
        view.setIconSize(QSize(24, 24))
        view.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        view.setStyleSheet("""
            QToolButton:checked { background: #b0d3ef; border-color: #567c9e; }
            QToolButton:checked:hover { background: #d2e8fa; }
            QToolButton:pressed { background: #9bc4e7; }
            QToolButton[activeTool="true"], QToolButton[activeTool="true"]:checked {
                background: #ffb553; border: 1px solid #965014;
            }
        """)
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, view)
        self.normal_action = self._action("Normal View", lambda: self.viewport.normal_view(), icon="Normal View")
        self.fit_action = self._action("Fit All", self._fit_all, icon="Fit All")
        actions = [self.fit_action, self.normal_action]
        menus["View"].addSeparator()
        menus["View"].addActions(actions)
        view.addActions(actions)
        view.addSeparator()
        self.standard_palette = self._view_palette(menus["View"], "Standard Views", STANDARD_VIEWS,
                                                   lambda key: self.viewport.set_view(key))
        self.style_palette = self._view_palette(menus["View"], "View Mode", VIEW_MODES,
                                                self.set_render_style)
        self.ai_dock = AIChatDock(self)
        menus["View"].addSeparator()
        menus["View"].addAction(self.ai_dock.toggleViewAction())
        self.measure_actions = {}
        view.addSeparator()
        for kind, title in TITLES.items():
            action = QAction(measure_icon(kind), title, self)
            action.setData(kind)
            action.setToolTip(title)
            action.triggered.connect(lambda checked=False, k=kind: self.start_measure(k))
            view.addAction(action)
            single_activation(view.widgetForAction(action))
            menus["Tools"].addAction(action)
            self.measure_actions[kind] = action
        self.material_action = self._action("Apply Material", lambda: self._part_tool_clicked("Material"))
        self.material_action.setIcon(material_icon())
        view.addAction(self.material_action)
        single_activation(view.widgetForAction(self.material_action))
        menus["Tools"].addAction(self.material_action)
        menus["Tools"].addSeparator()
        self.sketch_tools.add_settings(view)
        for action in view.actions():
            if action.text():
                button = view.widgetForAction(action)
                button.setAccessibleName(action.text())
                button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        view.addSeparator()
        view.addWidget(QLabel("Selection "))
        self.mode_combo = QComboBox()
        for mode in ("all", "face", "edge", "point"):
            self.mode_combo.addItem(mode.title(), mode)
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        view.addWidget(self.mode_combo)
        self.workbench = QLabel("  Part Design  ")
        view.addWidget(self.workbench)
        self.rebuild_warning = _RebuildNotice(self)
        self.addToolBarBreak(Qt.ToolBarArea.BottomToolBarArea)
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, self.rebuild_warning)
        self.addAction(self._action("Cancel", self.escape, QKeySequence("Esc")))
        menus["Tools"].addAction(self.properties_action)
        self.console_action = self._action("Python Console", self.model_bridge.show_console)
        menus["Tools"].addAction(self.console_action)
        self.script_action = self._action("Python Script Editor", self.show_script_editor)
        menus["Tools"].addAction(self.script_action)
        from .pyscript.controller import ScriptController
        self.scripts = ScriptController(self)
        from .reports.controller import ReportController
        self.reports = ReportController(self)
        from .video.controller import VideoController
        self.video = VideoController(self)
        menus["Help"].addAction(self.samples_action)
        menus["Help"].addAction(self._action("Navigation", lambda: QMessageBox.information(
            self, "Navigation", "Select multiple objects with Ctrl or Command + click. Click again with the same key to remove one.\n"
            "Rotate: left drag, or middle + left/right drag.\n"
            "Pan: middle drag, or two-finger scroll.\nZoom: wheel, pinch, Control + middle drag, or "
            "hold middle, click/release right or left, then drag vertically.\n"
            "Center rotation: middle click.\nF3: show/hide the tree.\n"
            "Click the upper-left arrow on Standard Views and View Mode for more choices.\n"
            "Click the active tool again to cancel the current command.\n"
            "Sketcher: rotate with Option + left drag or middle + left/right.\n"
            "In Select / Edit, drag from empty space to select fully enclosed items.\n"
            "Normal View faces the sketch.\n"
            "File > Save stores the editable part and its change history. "
            "Save As creates an independent part at a new location.")))

    def _layout_tree(self):
        if self.manager.active:
            self.manager.active.layout_tree()

    def _layout_viewport(self):
        # Tool windows do not move automatically when a warning takes space
        # from the bottom of the viewport. Keep its full message accessible.
        if isinstance(self.panel, (DressUpPanel, BooleanPanel)) and self.rebuild_warning.isVisible():
            warning = self.rebuild_warning.geometry().translated(self.mapToGlobal(QPoint()))
            frame = self.panel.frameGeometry()
            if frame.intersects(warning):
                frame.moveBottom(warning.top() - 10)
                self.panel.move(frame.topLeft())

    def eventFilter(self, obj, event):
        if obj is self.viewport and event.type() == QEvent.Type.Resize and self.panel:
            QTimer.singleShot(0, self, self._layout_viewport)
        if (obj is self.viewport and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape
                and self.viewport.navigation.mode):
            self.viewport.cancel_navigation()
            return True
        if (obj is self.viewport and event.type() == QEvent.Type.KeyPress
                and (self.dressup_command or self.pattern_command or self.boolean_command
                     or self.measure_command or self.geometry_command
                     or (self.active_simulation and self.active_simulation.editor))
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            if not self.busy and not event.isAutoRepeat():
                panel = self.active_simulation.editor if self.active_simulation else self.panel
                panel.ok.click()
            return True
        if obj is self.viewport and isinstance(self.panel, SketchEditor):
            if self.busy and event.type() == QEvent.Type.MouseButtonDblClick:
                return True
            if event.type() == QEvent.Type.Resize:
                self.panel.annotations.setGeometry(self.viewport.rect())
                if self.panel.tool == "constraints":
                    self.panel.constraint_panel.place()
            if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and event.key() == Qt.Key.Key_Shift:
                self.panel.shift_changed(event.type() == QEvent.Type.KeyPress)
            if (event.type() == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton
                    and not event.modifiers() & Qt.KeyboardModifier.AltModifier
                    and not self.viewport.pointer.buttons and self.panel.tool == "Select" and not self.panel.solving):
                xy = self.viewport.plane_coordinates(event.position().x(), event.position().y())
                ref = self.panel.hit(xy)
                if ref and ref[0] == "c":
                    self.panel.edit_dimension(ref[1], xy)
                    return True
            if event.type() == QEvent.Type.KeyPress and not self.busy:
                if event.key() == Qt.Key.Key_Escape:
                    self.panel.escape(); return True
                if self.panel.tool == "constraints":
                    if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                        self.panel.constraint_panel.accept()
                    return True
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    self.panel.end_profile(); return True
                if event.key() == Qt.Key.Key_N:
                    self.panel.numeric(); return True
                if event.text() and event.text() in "0123456789.-":
                    self.panel.type_number(event.text())
                    return True
                if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                    self.panel.delete(); return True
        return False

    def can_switch(self, *, playback=False):
        return (self.state == "Idle" and self.panel is None and not self.busy
                and (playback or not (vars(self).get("video") and self.video.locked))
                and not self.files.active and not (self.active_simulation and self.active_simulation.editor)
                and not (getattr(self, "assembly", None) and self.assembly.busy))

    def _switch_blocked(self):
        if not self.busy:
            self.statusBar().showMessage("Finish or cancel the current command before switching documents.")

    @staticmethod
    def _drop_paths(event):
        return [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]

    def dragEnterEvent(self, event):
        if any(path.suffix.lower() in (".watpart", ".watproduct", ".watsim") for path in self._drop_paths(event)):
            if self.can_switch():
                event.setDropAction(Qt.DropAction.CopyAction)
                event.accept()
                return
            self._switch_blocked()
        event.ignore()

    def dropEvent(self, event):
        paths = self._drop_paths(event)
        if self.can_switch() and any(path.suffix.lower() in (".watpart", ".watproduct", ".watsim") for path in paths):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.files.open_paths(paths)
        else:
            event.ignore()

    def _active_part_tool(self):
        if self.state == "AwaitSupport":
            return "Sketch"
        if self.material_dialog is not None:
            return "Material"
        if isinstance(self.panel, (GeometryPanel, BooleanPanel)):
            return self.panel.kind
        if isinstance(self.panel, (FeaturePanel, DressUpPanel, PatternPanel)):
            return self.panel.feature["kind"]
        return None

    def _part_tool_clicked(self, kind):
        """Only explicit toolbar actions toggle. Tree edits and scripts still start commands."""
        if kind == self._active_part_tool():
            if self.material_dialog is not None:
                self.material_dialog.reject()
            elif self.geometry_command:
                # A nested creation returns to the parent definition.
                self.geometry_command.cancel()
            else:
                # Cancel the whole definition even if a reference field is armed.
                self.cancel_command()
        elif self.can_switch():
            if kind == "Sketch":
                self.start_sketch()
            elif kind == "Material":
                edit_material(self)
            elif kind in self.geometry_actions:
                self.start_geometry(kind)
            else:
                self.start_feature(kind)

    def _sync_part_tools(self, available, idle):
        current = self._active_part_tool()
        for kind, action in self.measure_actions.items():
            active = self.measure_command is not None and self.measure_command.kind == kind
            action.setEnabled(available and (idle or active))
            highlight_tool(self.view_toolbar.widgetForAction(action), active)
        for kind, toolbar, action in (("Sketch", self.part_toolbar, self.sketch_action),
                                      ("CircularPattern", self.part_toolbar, self.pattern_action),
                                      ("Material", self.view_toolbar, self.material_action)):
            active = current == kind
            action.setEnabled(available and (idle or active))
            highlight_tool(toolbar.widgetForAction(action), active)
        for palette in (self.feature_palette, self.dressup_palette, self.boolean_palette, *self.geometry_palettes):
            palette.sync(current)
            palette.opener.setEnabled(available and (idle or current in palette.buttons))
            if not (available and idle):
                palette.hide()
            for kind, button in palette.buttons.items():
                button.defaultAction().setEnabled(available and (idle or kind == current))

    def _fit_all(self):
        editor = self.scripts.active_editor
        if editor is not None:
            if editor.in_output:
                editor.plots.fit_figure()
        elif self.viewport is not None:
            self.viewport.fit()

    def _set_busy(self, busy):
        self.busy = busy
        product = self.active_product
        sim = self.active_simulation
        self.benches.set_active()
        if product and not self.active_motion:
            self.assembly.refresh()
        self.console_action.setEnabled(not product and not sim and self.can_switch())
        self.model_bridge.changed.emit()
        self.workspace.set_locked(not self.can_switch())
        has_document = self.history is not None
        if not has_document:
            self.style_palette.sync()
            self.standard_palette.sync()
        self.units.setVisible(has_document)
        for bar in (self.appearance.toolbar, self.part_toolbar):
            bar.setEnabled(has_document)
        self.view_toolbar.setEnabled(has_document or self.scripts.active_editor is not None
                                     or self.reports.active_editor is not None)
        self.appearance.refresh()
        if busy and self.history:
            self.preselection.clear()
            if self.feature_view:
                self.feature_view.clear_hover()
        available = has_document and not busy
        idle = self.panel is None and self.state == "Idle" and not product and not sim
        self._sync_part_tools(available and not product and not sim, idle and self.can_switch())
        if has_document and not product and not sim:
            self.manager.active.measure_layer.refresh()
        self.body_action.setEnabled(available and idle)
        self.group_action.setEnabled(available and idle)
        self.delete_action.setEnabled(available and (product.deletable() if product else idle and self.part_tree.deletable()))
        self.body_commands.refresh()
        for action in (self.new_action, self.new_product_action, self.open_action, self.samples_action):
            action.setEnabled(self.can_switch())
        for action in (self.save_action, self.save_as_action, self.save_all_action, self.save_management_action,
                       self.close_action, self.close_all_action):
            action.setEnabled(has_document and self.can_switch())
        camera_available = (available or bool(sim and sim.queue) or bool(self.active_motion and self.active_motion.queue)
                            or (has_document and self.model_bridge.task is not None))
        self.fit_action.setEnabled(camera_available)
        for action in (self.tree_action, self.properties_action):
            action.setEnabled(available)
        for palette in (self.standard_palette, self.style_palette):
            enabled = camera_available if palette is self.standard_palette else available and not sim
            palette.menu_action.setEnabled(enabled)
            palette.opener.setEnabled(enabled)
            for button in palette.buttons.values():
                button.defaultAction().setEnabled(enabled)
        self.mode_combo.setEnabled(available and (bool(product) or idle or isinstance(
            self.panel, (SketchEditor, DressUpPanel, GeometryPanel, PatternPanel))))
        self._update_point_markers()
        self.sketch_toolbar.setEnabled(available)
        in_sketch = isinstance(self.panel, SketchEditor)
        self.normal_action.setVisible(in_sketch)
        self.normal_action.setEnabled(available)
        self.sketch_tools.settings.setVisible(in_sketch)
        self.sketch_tools.settings.setEnabled(available)
        idle = idle or bool(product and not self.assembly.busy)
        self.undo_action.setEnabled(available and (isinstance(self.panel, SketchEditor) or idle and bool(self.history.undo_stack)))
        self.redo_action.setEnabled(available and (isinstance(self.panel, SketchEditor) or idle and bool(self.history.redo_stack)))
        self.simulation_tools.refresh()
        if scripts := vars(self).get("scripts"):
            scripts.sync_actions()
        if reports := vars(self).get("reports"):
            reports.sync_actions()
        if video := vars(self).get("video"):
            video.sync()
        if self.active_motion:
            self.benches.motion.refresh()
        if isinstance(self.panel, (FeaturePanel, DressUpPanel, PatternPanel, GeometryPanel)):
            self.panel.set_busy(busy)

    def _evaluate(self, document, callback, message="Updating model…", *, on_error=None):
        try:
            # Linked geometry is reprojected and solved in history order by
            # the modeling worker, before validating each resulting profile.
            if not any(s.get("external_refs") for s in document.sketches):
                document.payload()
        except (ValueError, StopIteration) as error:
            reason = str(error) or "A sketch reference is missing."
            if on_error:
                on_error(reason)
            else:
                self._error(reason, getattr(error, "identifiers", ()))
            return
        self._set_busy(True)
        self.statusBar().showMessage(message)
        key = self.active_key

        def completed(snapshot, error):
            if key != self.active_key:
                return
            self._set_busy(False)
            if error:
                (on_error or self._error)(error)
            else:
                callback(snapshot)
        self.kernel.submit(document, completed,
                           recovery_for=self.dressup_command.feature["id"] if self.dressup_command else None)

    def _error(self, message, identifiers=()):
        self._feature_preview = None
        diagnostic = getattr(message, "diagnostic", None)
        if "SmStatus" in message or "SmApi" in message:
            from .runtime_paths import log_modeling_error
            log_modeling_error(message)
            if self.pattern_command:
                # Keep the failed instance number while hiding raw kernel diagnostics.
                _, marker, rest = message.partition("Instance ")
                step = marker + rest.partition(":")[0] + ". " if marker else ""
                message = step + "Cannot repeat the feature. Check the axis, count and angle."
            elif self.dressup_command:
                message = "The selected edges could not be built. Try a smaller size or fewer edges."
            else:
                message = "The profile could not be built. Check its shape, direction and dimensions."
        if self.pattern_command:
            self.pattern_command.show_error(message)
            return
        if self.dressup_command:
            self.dressup_command.show_error(message)
            # A proposal changes the requested design. It cannot count as a
            # successful rebuild until the user selects and validates it.
            self.rebuild_warning.display(diagnostic or str(message), error=True, reopen=True)
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.show_error(message, identifiers)
        elif self.panel:
            self.panel.set_preview(False)
            self.panel.error.setText(message)
        if self.history and not isinstance(self.panel, SketchEditor):
            self.preview_active = False
            target = self.feature_view and self.panel.picking_reference
            if self.feature_view and not self._prefix_ready:
                # A failed input rebuild must not trigger another rebuild
                # through target_changed while unwinding the error.
                with QSignalBlocker(self.panel):
                    self.panel.set_target("")
                if target or (self.panel.reference() or {}).get("kind") in ("edge", "face"):
                    self.panel.set_validation_error(message)
                target = False
            owner = self.panel.feature["body_id"] if self.feature_view else None
            self._show_snapshot(self.reference_snapshot if target else self._work_snapshot(owner))
            self.sketch_display.refresh()
            if self.feature_view:
                self.feature_view.refresh()
                self.panel.error.setText(message)
        if diagnostic or self.rebuild_warning.isVisible():
            self.rebuild_warning.display(diagnostic or str(message), error=True, reopen=True)
        self.statusBar().showMessage(message)

    def _reset(self, document):
        if not self.can_switch():
            return
        if document.name == "Part1":
            document.name = self.manager.next_name()
        self._evaluate(document, lambda snapshot: self.add_document(History(document, snapshot)),
                       f"Preparing {document.name}…")

    def new_product(self):
        if self.can_switch():
            return self.add_document(ProductHistory())

    def add_document(self, history, view=None, catalog=None):
        if isinstance(history, ProductHistory):
            from .productlinks import Catalog
            catalog = catalog or Catalog()
        part = self.manager.add(history, catalog)
        self._hint = None
        self.rebuild_warning.display(None)
        self._selection_mode(self.settings.selection_mode)
        if self.settings.style is None:
            self.settings.style = (view or {}).get("style", "edges")
        self.viewport.set_render_style(self.settings.style)
        self.style_palette.sync(self.settings.style)
        if self.active_product:
            part.refresh()
            view = view.get("camera") if view else None
        else:
            if view:
                self.sketch_display.restore_visibility(view["visible_sketches"])
            self._show_document()
        if view:
            _restore_view(self, view)
        else:
            self.viewport.set_view("iso")
        self._sync_standard_view(self.viewport.standard_view)
        return part.key

    def save_page(self):
        if page := self.reports.active_editor:
            return page.save()
        editor = self.scripts.active_editor
        if editor:
            editor.save()
        else:
            self.files.save()

    def close_page(self, key):
        if key in self.reports.pages:
            return self.reports.close(key)
        if key in self.scripts.pages:
            self.scripts.close_page(key)
        else:
            self.files.close_document(key)

    def activate_document(self, key):
        if key in self.reports.pages:
            return self.reports.activate(key)
        if key in self.scripts.pages:
            return self.scripts.activate_page(key)
        if key not in self.documents:
            return False
        if not self.can_switch() and self.files.action != "Open":
            self._switch_blocked()
            return False
        if key == self.active_key:
            self.workspace.activate(key)
            return True
        part = self.manager.activate(key)
        self._hint = None
        self.selection_label.setText(part.selection_text)
        self._selection_mode("face" if self.active_simulation else self.settings.selection_mode)
        self._sync_standard_view(self.viewport.standard_view)
        if self.active_simulation:
            self.active_simulation.sync_case_label()
        elif not self.active_product:
            self.part_tree.style_bodies()
        diagnostic, error, visible = part.notice
        self.rebuild_warning.display(diagnostic, error=error, reopen=True)
        self.rebuild_warning.setVisible(visible)
        if self.active_product:
            part.activated()
        self.update_title()
        self._set_busy(self.busy)
        self._prompt()
        return True

    def remove_documents(self, keys):
        if self.panel is not None:
            self._end_panel()
        report = self.reports.active_editor
        active_editor = self.scripts.active_editor
        next_key = self.manager.remove(keys)
        self.scripts.sync()
        if report and report in self.reports.pages.values():
            self.reports.activate(report.page_key)
        elif active_editor and active_editor in self.scripts.editors():
            self.scripts.activate_page(active_editor.page_key)
        elif next_key is not None:
            self.activate_document(next_key)
        elif self.reports.pages:
            self.reports.activate(next(reversed(self.reports.pages)))
        elif self.scripts.pages:
            self.scripts.activate_page(next(reversed(self.scripts.pages)))
        else:
            self._hint = None
            self.selection_label.clear()
            self.work_object.clear()
            self.rebuild_warning.display(None)
            self._sync_standard_view("")
            self._set_busy(False)
            self._prompt()
        self.update_title()

    def set_render_style(self, style):
        if style == self.settings.style:
            return
        self.settings.style = style
        self.style_palette.sync(style)
        for part in self.documents.values():
            if not getattr(part.viewport, "sim_scene", None) and part.viewport.render_style != style:
                part.viewport.set_render_style(style)

    @property
    def active_body_id(self):
        return self.history.active_body_id if self.history else 0

    @property
    def hidden_bodies(self):
        return self.history.hidden_bodies if self.history else set()

    def _work_snapshot(self, target=None):
        if target is not None and target != self.active_body_id:
            return self.history.snapshot
        part = self.manager.active
        if part.work_parent:
            source, owner, snapshot = part.work_parent
            if source is self.history.snapshot and owner == self.active_body_id:
                return snapshot
        return self.history.snapshot

    def _display_owner(self):
        # Re-editing a consumed step temporarily reveals its own geometry,
        # independently of the work object for new operations.
        if isinstance(self.panel, (FeaturePanel, DressUpPanel, PatternPanel)):
            return self.panel.feature["body_id"]
        if isinstance(self.panel, SketchEditor):
            return self.panel.sketch.get("body_id", 0)
        return self.active_body_id

    def _display_hidden(self, snapshot):
        doc = self.history.document
        owner = self._display_owner()
        consumer = doc.consumer(owner)
        if consumer:
            visible = {owner} - self.hidden_bodies
            if (self.manager.active.work_parent and owner == self.active_body_id
                    and consumer["id"] not in snapshot.get("consumed", {}).values()):
                visible.add(consumer["body_id"])
            return {b["id"] for b in doc.bodies} - visible
        return self.hidden_bodies | set(snapshot.get("consumed", {}))

    def _render_snapshot(self, snapshot, *, hidden=None, replaced=()):
        """Display a filtered mesh. Split Boolean regions supply their own actors."""
        self.part_selection.forget()
        part = self.manager.active
        part.source_snapshot = snapshot
        part.display_hidden = self._display_hidden(snapshot) if hidden is None else hidden
        skip = part.display_hidden.union(replaced)
        part.visible_snapshot = assemble_snapshot(snapshot, skip) if skip else snapshot
        self.viewport.hidden_planes = self.history.hidden_planes
        self.viewport.geometry_layer.hidden = self.history.hidden_geometry
        self.viewport.geometry_layer.hidden_bodies = part.display_hidden
        self.viewport.show_snapshot(self.visible_snapshot)
        self.viewport.geometry_layer.show(self.history.document, self.visible_snapshot)
        self.appearance.render()

    def _show_snapshot(self, snapshot, *, hidden=None, replaced=()):
        self._render_snapshot(snapshot, hidden=hidden, replaced=replaced)
        diagnostics = snapshot.get("rebuild_diagnostics", {})
        if self.dressup_command:
            # Loading the input of a third round must not report an old
            # recovery as the outcome of the edit currently being previewed.
            fid = self.dressup_command.feature["id"]
            diagnostics = {k: d for k, d in diagnostics.items() if fid in d.related_ids}
        warnings = snapshot.get("boolean_warnings", {})
        if self.boolean_command:
            # The active Boolean displays only the current draft's warnings.
            diagnostics = {}
        notices = dict(diagnostics)
        if warnings and not self.dressup_command and not self.boolean_command:
            notices.update({f["id"]: f'{f["name"]} · {warnings[f["id"]]}'
                            for f in self.history.document.features if f["id"] in warnings})
        if notices:
            fid = max(notices, key=lambda key: snapshot.get("ranks", {}).get(key, key))
            self.rebuild_warning.display(notices[fid])
        else:
            self.rebuild_warning.display(None)

    def _show_document(self):
        self.preview_active = False
        self._syncing = True
        try:
            self._show_snapshot(self._work_snapshot())
            self.selected_support = self.selected_key = None
            self.selection_label.setText("No selection")
            self.part_tree.rebuild()
            self.sketch_display.refresh()
        finally:
            self._syncing = False
        self.update_title()
        self._set_busy(self.files.active)
        self._prompt()
        part = self.manager.active
        if part.work_parent:
            source, owner, _ = part.work_parent
            if owner != self.active_body_id or not self.history.document.consumer(owner):
                part.work_parent = None
            elif source is not self.history.snapshot:
                # A modeling commit invalidates the temporary parent geometry.
                # Preserve the work context without evaluating all prefixes on Open.
                part.work_parent = None

                def refreshed(snapshot):
                    part.work_parent = self.history.snapshot, owner, snapshot
                    picks = self.part_selection.capture()
                    self._show_document()
                    if picks:
                        self.part_selection.restore(picks)
                self._evaluate(self.history.document.work_prefix(owner), refreshed,
                               "Updating the target before the operation…")
        self.manager.retain_geometry()

    def update_title(self):
        self.manager.update_titles()
        self.scripts.sync()

    def show_script_editor(self):
        editor = self.scripts.active_editor
        owner = self.scripts.context(editor) if editor else self.manager.active_document
        return self.scripts.new_temporary(owner)

    def confirm_script_exit(self, *, discard_bound=False):
        return self.scripts.confirm_exit(discard_bound=discard_bound)

    def _prompt(self):
        self.appearance.refresh()
        if self.busy:
            return
        if self.reports.active_editor:
            text = "Markdown"
        elif self.scripts.active_editor:
            text = "Python Script"
        elif not self.history:
            text = "Ready"
        elif self.active_simulation:
            text = self.active_simulation.prompt()
        elif self.active_product:
            text = self.active_product.prompt()
        elif self.geometry_command and isinstance(self.panel, GeometryPanel):
            text = self.panel.hint()
        elif self.measure_command:
            text = self.measure_command.prompt()
        elif self.state == "Deleting":
            text = "Review the affected elements before deleting."
        elif self.state == "Material":
            text = "Choose a material for all bodies in this part. Edit its properties if needed."
        elif self.state == "Dependencies":
            text = "Click a parent or child to highlight it. Double-click to follow the link."
        elif self.state == "Repairing":
            text = self.body_commands.dialog.prompt()
        elif self.state == "AwaitSupport":
            text = "Select a plane or a planar face for the sketch."
        elif isinstance(self.panel, SketchEditor):
            text = self.panel.prompt()
        elif self.boolean_command:
            text = self.boolean_command.prompt()
        elif self.dressup_command:
            text = self.dressup_command.prompt()
        elif self.pattern_command:
            text = self.pattern_command.prompt()
        elif isinstance(self.panel, FeaturePanel):
            kind = self.panel.feature["kind"]
            if self.panel.target in SIDES:
                text = self.panel.target.title() + " Limit — Select an earlier plane or a planar face."
            elif self.panel.target == "direction":
                text = "Select a direction using an axis, straight line or plane. Right-click Reference for options."
            elif self.panel.target == "axis":
                text = "Select a rotation axis or straight line. Right-click Axis Selection for options."
            elif self.panel.target == "profile" or self.panel.sketch.currentData() is None:
                text = f"Select a sketch for {kind}."
            elif not self.panel.reference():
                text = "Choose a direction." if self.panel.linear else "Choose a rotation axis."
            elif self.panel.error.text():
                text = self.panel.error.text()
            elif self.panel.linear and self.panel.first.type.currentText() != "Length":
                text = self.panel.first.type.currentText() + " — Click the arrow to reverse. Choose Preview or OK."
            else:
                text = ("Set the length" if self.panel.linear else "Set the angle") + " or click the arrow to reverse. Choose Preview or OK."
        elif len(self.part_selection.items) > 1:
            text = "Ctrl or ⌘ + click to add or remove. Esc to clear."
        elif not self.part_tree.linked and len(self.part_tree.keys()) > 1:
            text = "Right-click a selected row for shared commands. Ctrl or ⌘ + click to add or remove."
        elif self.selected_key and self.selected_key[0] == "plane":
            text = "Start Sketch on this plane, or press Space in the tree to hide or show it."
        elif self.selected_key and self.selected_key[0] == "sketch":
            if self.history.document.sketch(self.selected_key[1]).get("body_id", 0) == self.active_body_id:
                text = "Click a feature or its corner arrow, double-click to edit, or press Space to hide or show the sketch."
            else:
                text = "To use this profile, right-click its body and choose Define In Work Object."
        elif self.selected_key and (self.selected_key[0] == "pending" or
                self.selected_key[0] == "body" and "pending" in self.history.document.body(self.selected_key[1])):
            text = "Double-click to review missing references and repair this body."
        elif self.selected_key and self.selected_key[0] == "isolated":
            text = "Fixed reference. Double-click to replace it with a live reference."
        elif self.selected_key and self.selected_key[0] == "material":
            text = "Double-click to edit material properties or right-click to remove the material."
        elif self.selected_key and self.selected_key[0] == "body":
            text = "Right-click to define the work object. Press Space to hide or show the body."
        else:
            text = "Select an object or choose a tool."
        self.statusBar().showMessage(text)

    def hint(self, source, text):
        """Only undo our own transient message. A new prompt or error wins."""
        bar = self.statusBar()
        current = bar.currentMessage()
        if self._hint and self._hint[1] != current:
            self._hint = None
        if text:
            previous = self._hint[2] if self._hint else current
            self._hint = (source, text, previous)
            if text != current:
                bar.showMessage(text)
        elif self._hint and self._hint[0] is source:
            _, _, previous = self._hint
            self._hint = None
            bar.showMessage(previous)

    def _navigation_changed(self, active):
        if active:
            self.preselection.clear()
        if isinstance(self.panel, SketchEditor):
            self.panel.navigation_changed(active)

    def _navigation_hint(self, mode):
        messages = {
            "pan": "Pan  ·  Drag to move the view.",
            "rotate": "Rotate  ·  Drag to rotate around the center of the view.",
            "zoom": "Zoom  ·  Move up to zoom in or down to zoom out.",
            "pivot": "Rotation center moved to the center of the view.",
        }
        self.hint(self.viewport, messages.get(mode) if not self.busy else None)

    def _selection_mode(self, mode):
        with QSignalBlocker(self.mode_combo):
            self.mode_combo.setCurrentIndex(self.mode_combo.findData(mode))
        self.viewport.mode = mode

    def _mode_changed(self):
        if not self.history:
            return
        if self.active_motion:
            self.active_motion.playback.close()
        self.viewport.mode = self.mode_combo.currentData()
        if self.state == "Idle":
            self.settings.selection_mode = self.viewport.mode
            for part in self.documents.values():
                if part.viewport is not self.viewport and not getattr(part.viewport, "sim_scene", None):
                    part.viewport.mode = self.viewport.mode
                    part.viewport.set_point_markers(self.viewport.mode == "point")
        self.viewport.cancel_navigation()
        if self.dressup_command:
            self.preselection.clear()
            self._prompt()
            return
        if isinstance(self.panel, SketchEditor):
            self._update_point_markers()
            self.panel.suspend_hover()
            self.panel.feedback()
            self.viewport.setFocus()
            return
        self.preselection.clear()
        self._update_point_markers()
        self._prompt()

    def _update_point_markers(self):
        if self.viewport is not None and not self.active_simulation:
            if self.measure_command:
                self.viewport.set_point_markers(self.measure_command.mode == "point")
                return
            # A batch Open can switch documents while the combo is disabled.
            # Leave the Point markers visible on every background part.
            selecting = self.mode_combo.isEnabled() or self.files.active
            self.viewport.set_point_markers(selecting and self.viewport.mode == "point")

    def point_label(self, index):
        owner = self.visible_snapshot["point_body_ids"][index]
        name = self.history.document.body(owner)["name"]
        x, y, z = self.viewport.data.corner_points[index]
        return f"Point {index + 1} / {name}    X {x:z.3f}    Y {y:z.3f}    Z {z:z.3f} mm"

    def _tree_selected(self, item, previous):
        if (self._syncing or not self.history or not item or self.measure_command
                or isinstance(self.panel, (SketchEditor, BooleanPanel))):
            return
        # Right-clicking a different member of the selection moves Qt's
        # current row without changing the selected rows.
        if self.state == "Idle" and len(self.part_tree.keys()) > 1:
            self.part_tree.refresh_timer.start(0)
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if self.geometry_command or self.pattern_command:
            return  # itemClicked also supports two successive clicks on the same input.
        if self.state == "Repairing":
            if not self.busy and self.body_commands.workflow:
                self.body_commands.workflow.pick_tree(key)
            elif not self.busy and key[0] == "plane":
                self.body_commands.dialog.pick_plane(key[1])
            elif not self.busy and key[0] == "geometry":
                self.body_commands.dialog.pick_geometry(key[1])
            return
        feature = isinstance(self.panel, FeaturePanel)
        selecting = feature and self.panel.picking_reference
        if (self.busy or selecting or self.dressup_command or (self.state == "AwaitSupport" and key[0] not in ("plane", "geometry"))
                or (feature and (key[0] != "sketch" or self.panel.sketch.findData(key[1]) < 0))):
            # Keep the profile selected during a direction pick and don't
            # switch to another tool while waiting for a sketch support.
            with QSignalBlocker(self.tree):
                self.tree.setCurrentItem(previous)
            if selecting and key[0] == "geometry" and not self.busy:
                self.choose_reference({"kind": "geometry", "geometry": key[1]})
            if selecting and key[0] == "plane" and not self.busy:
                self.choose_reference({"kind": "plane", "plane": key[1]})
            return
        self.preselection.clear()
        self.part_selection.forget()
        self.viewport.geometry_layer.highlight([])
        if self.sketch_display.tree_selected(key):
            return
        # Keep QtInteractor's render signal enabled while clearing old colors.
        self._syncing = True
        try:
            self.viewport.select(None)
        finally:
            self._syncing = False
        self.selected_key = key
        self.manager.active.measure_layer.update()
        self.selected_support = None
        if key[0] == "plane":
            self._plane_selected(key[1])
        elif key[0] in ("feature", "body", "group", "geometry"):
            self._highlight_rows([key])
            if key[0] == "geometry":
                from .geohistory import plane_frame
                try:
                    plane_frame(self.viewport.geometry_layer.values, {"geometry": key[1]})
                except ValueError as exc:
                    if self.state == "AwaitSupport":
                        self.statusBar().showMessage(str(exc))
                        return
                else:
                    self.selected_support = {"geometry": key[1]}
                    if self.state == "AwaitSupport":
                        self._open_sketch(self.selected_support)
                        return
        elif key[0] == "isolated":
            highlight_isolated(self, key[1])
        self.selection_label.setText(item.text(0))
        self._prompt()

    def _highlight_rows(self, keys):
        keys = set(keys)
        from .geohistory import descendants
        keys.update(("group", g["id"]) for g in self.history.document.geometry_groups
                    if "body_id" in g and ("body", g["body_id"]) in keys)
        for kind, i in list(keys):
            if kind == "group":
                keys.update(descendants(self.history.document, i))
        self.viewport.geometry_layer.highlight(i for kind, i in keys if kind == "geometry")
        self.sketch_display.select_multiple({i for kind, i in keys if kind == "sketch"})
        for kind, ident in keys:
            if kind == "plane":
                self.highlight_plane(ident)
        if self.viewport.data is None:
            return
        ids = [f["index"] for f in self.visible_snapshot["faces"]
               if ("feature", f["feature"]) in keys or ("body", f["body_id"]) in keys]
        self.viewport.highlight_faces(ids)
        self.viewport.redraw()

    def _plane_selected(self, plane):
        self.selected_support = {"plane": plane}
        self.selected_key = ("plane", plane)
        if self.state == "AwaitSupport":
            self._open_sketch(self.selected_support)
        elif self.history:
            self.viewport.clear_overlays()
            self.highlight_plane(plane)
            if self.tree.currentItem() is not self.items["plane", plane]:
                with QSignalBlocker(self.tree):
                    self.tree.setCurrentItem(self.items["plane", plane])
            self.selection_label.setText(f"{plane} plane")
        self._prompt()

    def highlight_plane(self, plane):
        if not self.viewport.datums[plane].visibility:
            return
        corners = [[-12, -12], [12, -12], [12, 12], [-12, 12], [-12, -12]]
        self.viewport.polyline(to_world(PLANES[plane], corners), "#ffae3c", 3)
        self.viewport.redraw()

    def _selection_changed(self, selection):
        if self.active_simulation or self._syncing or self.boolean_command or self.measure_command or not self.history:
            return
        self.part_selection.from_view()

    def _edit_item(self, item, column=0):
        if self.state != "Idle" or self.busy:
            return
        kind, identifier = item.data(0, Qt.ItemDataRole.UserRole)
        if kind in ("camera_paths", "camera_path"):
            return self.video.edit(identifier)
        if self.reports.edit(kind, identifier):
            return
        if kind == "script_output":
            return self.scripts.open(identifier, "output")
        if kind == "script":
            self.scripts.open(identifier)
        elif kind == "geometry":
            self.start_geometry(self.history.document.geometry(identifier)["kind"], identifier)
        elif kind == "material":
            edit_material(self)
        elif kind == "measure":
            self.start_measure(self.history.document.measure(identifier)["kind"], identifier)
        elif kind == "pending":
            self.body_commands.repair(identifier[0])
        elif kind == "isolated":
            self.body_commands.repair(identifier[0], identifier)
        elif kind == "body" and "pending" in self.history.document.body(identifier):
            self.body_commands.repair(identifier)
        elif kind == "sketch":
            self._open_sketch(None, identifier)
        elif kind == "feature":
            feature = next(f for f in self.history.document.features if f["id"] == identifier)
            if feature["kind"] == "Solid":
                self.properties(feature["body_id"])
            else:
                self.start_feature(feature["kind"], identifier)
        elif kind in ("part", "body"):
            self.properties(identifier)

    def _place_panel(self, panel):
        panel.adjustSize()
        # Leave the orientation marker visible above the definition window.
        height = self.viewport.height()
        top = max(15, min(round(height * .22), height - panel.height() - 40))
        if isinstance(panel, DressUpPanel):
            top = max(15, height - panel.height() - 50)
        point = self.viewport.mapToGlobal(QPoint(self.viewport.width() - panel.width() - 15, top))
        panel.move(point)
        panel.show()
        panel.raise_()

    def start_geometry(self, kind, identifier=None):
        if self.history and self.can_switch():
            self.geometry_command = GeometryCommand(self)
            self.geometry_command.start(kind, identifier)

    def start_measure(self, kind, identifier=None):
        if self.measure_command and kind == self.measure_command.kind:
            self.measure_command.close()
        elif self.history and self.can_switch():
            MeasureCommand(self, kind, identifier).start()

    def start_sketch(self):
        if self.state != "Idle" or self.busy or self.panel or not self.history:
            return
        self.preselection.clear()
        if self.selected_support:
            self._open_sketch(self.selected_support)
        else:
            self._command_selection = self.part_selection.capture()
            self.state = "AwaitSupport"
            self._saved_mode = self.viewport.mode
            self._selection_mode("face")
            self.viewport.select(None)
            self._set_busy(False)
            self._prompt()

    def _open_sketch(self, support, identifier=None):
        if self.panel or self.busy:
            return
        self.draft_document = self.history.draft()
        if identifier is not None:
            sketch = self.draft_document.sketch(identifier)
            frame = self.history.snapshot["frames"][identifier]
        else:
            if "geometry" in support:
                from .geohistory import plane_frame
                try:
                    frame = plane_frame(self.viewport.geometry_layer.values, support)
                except ValueError as exc:
                    self._error(str(exc))
                    return
            elif "plane" in support:
                frame = PLANES[support["plane"]]
            else:
                faces = [f for f in self.visible_snapshot["faces"]
                         if f["feature"] == support["feature"] and f["role"] == support["role"]]
                if len(faces) != 1 or not faces[0]["planar"]:
                    self._error("Sketch support is ambiguous. Select a different face.")
                    return
                frame = faces[0]["frame"]
            sketch = self.draft_document.add_sketch(support, [], body_id=self.active_body_id)
        if self.state == "Idle":
            self._command_selection = self.part_selection.capture()
        self.viewport.select(None)
        self._reveal_target(sketch)
        self._before_sketch_camera = (deepcopy(tuple(self.viewport.camera_position)), self.viewport.camera.parallel_scale)
        self.preselection.clear()
        self.state = "Sketcher"
        self.sketch_display.suspend()
        if self._saved_mode is None:
            self._saved_mode = self.viewport.mode
        with QSignalBlocker(self.mode_combo):
            self.mode_combo.setItemText(1, "Sketch")
            self.mode_combo.setItemData(1, "sketch")
        self._selection_mode("all")
        for palette in self.sketch_tools.palettes.values():
            self.viewport.installEventFilter(palette)
        self.viewport.enter_sketch(frame)
        self.panel = SketchEditor(sketch, self)
        self._prepare_sketch_sources(self.panel)
        self.sketch_tools.restore_settings(self.panel)
        self.part_toolbar.hide(); self.sketch_toolbar.show()
        self.workbench.setText("  Sketcher  ")
        self._set_busy(False)
        self.panel.draw()
        if identifier is not None:
            self.panel.ensure_visible()
        self.viewport.setFocus()

    def _prepare_sketch_sources(self, editor):
        """Show the solid at the creation step of a re-edited sketch."""
        sid = editor.sketch["id"]
        doc = self.draft_document
        earlier = doc.predecessors(editor.sketch)
        if not any(f["id"] in earlier for f in doc.features) or not any(
                f["id"] not in earlier for f in doc.features):
            editor.relations.bind()
            return

        def ready(snapshot, error):
            if editor.closed or editor is not self.panel:
                return
            if error:
                self.statusBar().showMessage("3D references unavailable. " + str(error))
                return
            self._syncing = True
            try:
                self._show_snapshot(snapshot)
                self.sketch_display.refresh()
                self._update_point_markers()
                editor.relations.bind()
            finally:
                self._syncing = False
        self.kernel.submit(doc.before_sketch(sid), ready)

    def set_sketch_tool(self, tool, repeat=False):
        if isinstance(self.panel, SketchEditor):
            self.panel.set_tool(tool, repeat)
            if self.panel.input is None:
                self.viewport.setFocus()

    def _sketch_pointer(self, stage, h, v, dragged):
        if isinstance(self.panel, SketchEditor) and not self.busy:
            self.panel.pointer(stage, h, v, dragged)

    def finish_sketch(self):
        if not isinstance(self.panel, SketchEditor) or self.busy:
            return
        if self.panel.solving:
            self.panel.defer(self.finish_sketch)
            return
        if self.panel.tool == "constraints":
            self._error("Accept the constraints or press Esc before exiting Sketcher.")
            return
        if self.panel.input or self.panel.dimensions.active:
            self._error("Finish the current input or press Esc to cancel it.")
            return
        if self.panel.pending:
            self._error("Finish the current geometry or press Esc before exiting Sketcher.")
            return
        panel = self.panel
        document = self.draft_document.clone()
        sketch = document.sketch(panel.sketch["id"])
        # The editor owns the complete definition, including removals such as
        # the last projected reference or graphic override.
        sketch.clear()
        sketch.update(deepcopy(panel.sketch))
        self.appearance.merge(document, sketch)
        if not sketch["entities"]:
            if self.appearance.changed(document):
                self.appearance.finish_empty(document)
                return
            self.cancel_command()
            return
        if self.appearance.finish_if_graphics_only(document, sketch):
            return
        def committed(snapshot):
            self._end_panel()
            self.history.commit(document, snapshot)
            self._show_document()
            self.sketch_display.after_exit(sketch["id"])
        self._evaluate(document, committed, "Updating sketch and dependent features…")

    def start_feature(self, kind, identifier=None, *, pasted=None, inputs=None):
        if self.state != "Idle" or self.panel or self.busy or not self.history:
            return
        self.preselection.clear()
        self.viewport.cancel_navigation()
        if kind in BOOLEAN_LABELS:
            BooleanPanel(self, kind, identifier, pasted=pasted).start()
            return
        if kind == "CircularPattern":
            self._command_selection = self.part_selection.capture()
            PatternCommand(self).start(identifier, pasted_document=pasted)
            return
        if kind in DRESS_UP_KINDS:
            if identifier is None and not self.history.snapshot["bodies"][self.active_body_id]["mesh"]:
                self.statusBar().showMessage("Create a solid in the work body before selecting edges or faces.")
                return
            self._command_selection = self.part_selection.capture()
            DressUpCommand(self).start(kind, identifier, pasted=pasted)
            return
        self._command_selection = self.part_selection.capture()
        sid = self.part_selection.profile() if identifier is None else None
        self.viewport.select(None)
        document = self.history.document if pasted is None else pasted
        self.draft_document = self.history.draft() if pasted is None else pasted
        if identifier is None:
            feature = self.draft_document.add_feature(kind, sid, body_id=self.active_body_id)
            if kind in ("Shaft", "Groove"):
                feature["axis_ref"] = default_axis(document.sketch(sid)) if sid is not None else None
        else:
            feature = next(f for f in self.draft_document.features if f["id"] == identifier)
        self._reveal_target(feature)
        self.reference_snapshot = inputs if inputs is not None else self._work_snapshot(feature["body_id"])
        self._prefix_ready = identifier is None or inputs is not None
        self._predecessors = document.predecessors(feature)
        self._profile_curves = {}
        self.panel = FeaturePanel(document, feature, self)
        self.panel.validate = self.reference_error
        self.panel.check_plane = self._check_limit_plane
        self.state = "FeatureDefinition"
        self.panel.evaluate_requested.connect(self.evaluate_feature)
        self.panel.cancel_requested.connect(self.cancel_command)
        self.panel.parameters_changed.connect(self._feature_parameters_changed)
        self.panel.target_changed.connect(self._feature_parameters_changed)
        self.panel.sketch.currentIndexChanged.connect(self.sketch_display.feature_selection_changed)
        self.sketch_display.feature_selection_changed()
        self.feature_view = self.viewport.feature_view = FeatureView(self)
        self._place_panel(self.panel)
        self._set_busy(False)
        self._feature_parameters_changed()

    def _resolve_reference(self, ref):
        panel = self.panel
        sid = panel.sketch.currentData()
        if sid is None:
            raise ValueError("Select a profile first.")
        document = panel.document
        if sid not in self._profile_curves:
            sketch = document.sketch(sid)
            self._profile_curves[sid] = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
        key = "direction_ref" if panel.linear else "axis_ref"
        feature = {**panel.feature, "sketch_id": sid, "reverse": panel.reverse.isChecked(), key: ref}
        prepared = prepare_reference(document, feature, self._predecessors)
        return resolve_geometry(self.reference_snapshot, feature, prepared, self._profile_curves[sid])

    def reference_error(self, ref):
        if self.panel.sketch.currentData() is None:
            return ""
        try:
            self._resolve_reference(ref)
        except ValueError as error:
            return str(error)
        return ""

    def feature_geometry(self):
        try:
            return self._resolve_reference(self.panel.reference())
        except ValueError:
            return None

    def _check_limit_plane(self, side, support, *, picking=True):
        """Never reverse on replay, direction changes or a two-sided selection."""
        panel = self.panel
        try:
            if not panel.reference():
                raise ValueError("Choose a direction first.")
            _, direction = self._resolve_reference(panel.reference())
            sid = panel.sketch.currentData()
            offsets = profile_offsets(self.reference_snapshot, support, direction, sid, self._profile_curves[sid])
            return needs_reverse(offsets if side == "first" else -offsets,
                                 allow_reverse=picking and side == "first" and not panel.second_enabled.isChecked())
        except ValueError as error:
            raise ValueError(f"{side.title()} Limit: {error}") from error

    def choose_reference(self, ref):
        if self.busy or not isinstance(self.panel, FeaturePanel):
            return
        if self.panel.target in SIDES:
            if ref["kind"] in ("plane", "face", "geometry"):
                self.panel.select_plane(self.panel.target, {k: v for k, v in ref.items() if k != "kind"})
            return
        error = self.reference_error(ref)
        if error:
            self.statusBar().showMessage(error)
            return
        self.panel.set_reference(ref)

    def _evaluate_solid_feature(self, document, name, commit, show_preview):
        """Commit the exact worker result already shown for this unchanged draft."""
        cached, self._feature_preview = self._feature_preview, None
        preview_input = None if commit else document.clone()

        def completed(snapshot):
            if commit:
                self._end_panel()
                if self.body_commands.workflow:
                    self.body_commands.workflow.edited(document, snapshot)
                    return
                self.history.commit(document, snapshot)
                self._show_document()
            else:
                # Keep a private input copy and the unfiltered result. Hiding
                # a body can replace the viewport mesh while Preview is open.
                self._feature_preview = preview_input, snapshot
                show_preview(snapshot)

        if commit and self.preview_active and cached and cached[0] == document:
            completed(cached[1])
            return
        self._evaluate(document, completed, f"Updating {name}…")

    def evaluate_feature(self, commit):
        if self.pattern_command:
            self.pattern_command.evaluate(commit)
            return
        if self.dressup_command:
            self.dressup_command.evaluate(commit)
            return
        if not isinstance(self.panel, FeaturePanel) or self.busy:
            return
        try:
            document = self.draft_document.clone()
            values = self.panel.values()
            self._resolve_reference(self.panel.reference())
            feature = next(f for f in document.features if f["id"] == values["id"])
            feature.clear()
            feature.update(values)
            if (workflow := self.body_commands.workflow) and workflow.single:
                workflow.plan.prune_inputs(document)
            self.panel.set_target("")

            def show_preview(snapshot):
                self.preview_active = True
                self.panel.set_preview(True)
                self.feature_view.refresh()
                self._show_snapshot(snapshot)
                self.sketch_display.refresh()
                if self.viewport.data is not None:
                    self._highlight_rows([("feature", feature["id"])])
                self.panel.error.clear()
                self.statusBar().showMessage("Preview ready. Choose OK to commit, or Cancel to discard.")

            self._evaluate_solid_feature(document, feature["name"], commit, show_preview)
        except (ValueError, StopIteration) as error:
            self._error(str(error) or "Select a valid sketch.")

    def _feature_parameters_changed(self):
        panel = self.panel
        if self.busy or not isinstance(panel, FeaturePanel):
            return
        self._feature_preview = None
        panel.set_preview(False)
        selecting = panel.picking_reference
        ref = panel.reference()
        # The final body can hide or consume an input edge. Rebuild the input
        # only for re-edits that need it, then reuse it for all subsequent picks.
        to_plane = [(side, fields.support) for side, fields in panel.active_limits()
                    if fields.type.currentText() == "To Plane"]
        if not self._prefix_ready and (selecting or to_plane or ref and ref["kind"] in ("face", "edge")):
            previous = self.history.document.before_feature(panel.feature["id"])

            def prepared(snapshot):
                self._prefix_ready = True
                self.reference_snapshot = snapshot
                self._feature_parameters_changed()

            self._evaluate(previous, prepared, "Preparing selectable geometry…")
            return
        snapshot = (self.reference_snapshot if selecting or self.body_commands.workflow
                    else self._work_snapshot(panel.feature["body_id"]))
        if (self.preview_active or self.manager.active.source_snapshot is not snapshot
                or self.manager.active.display_hidden != self._display_hidden(snapshot)):
            self.preview_active = False
            self._show_snapshot(snapshot)
            self.sketch_display.refresh()
        errors = {axis: self.reference_error({"kind": "global", "axis": axis}) for axis in "XYZ"}
        panel.set_disabled_axes({axis: reason for axis, reason in errors.items() if reason})
        error = self.reference_error(ref) if ref else ""
        if not error and ref and panel.sketch.currentData() is not None:
            for side, support in to_plane:
                if support:
                    try:
                        self._check_limit_plane(side, support, picking=False)
                    except ValueError as problem:
                        error = str(problem)
                        break
        panel.set_validation_error(error)
        self.feature_view.refresh()
        self._prompt()

    def _end_panel(self):
        self._feature_preview = None
        self._command_selection = ()
        self.viewport.cancel_navigation()
        self.viewport.set_tool_cursor(None)
        if self.geometry_command:
            self.geometry_command.shutdown()
            self.geometry_command = None
        if self.boolean_command:
            self.boolean_command.shutdown()
            self.boolean_command = None
        if self.dressup_command:
            self.dressup_command.close()
            self.dressup_command = None
        if self.pattern_command:
            self.pattern_command.close()
            self.pattern_command = None
        if isinstance(self.panel, SketchEditor):
            with QSignalBlocker(self.mode_combo):
                self.mode_combo.setItemText(1, "Face")
                self.mode_combo.setItemData(1, "face")
        if self._saved_mode is not None:
            self._selection_mode(self._saved_mode)
            self._saved_mode = None
        if self.feature_view:
            self.feature_view.close()
            self.feature_view = self.viewport.feature_view = None
            self.reference_snapshot = None
            self._profile_curves.clear()
        # hide() can synchronously dispatch focus and mouse events. Suspend
        # both feature selection and idle picking until teardown is complete.
        self.state = "Closing"
        panel, self.panel = self.panel, None
        if isinstance(panel, SketchEditor):
            panel.shutdown()
            for palette in self.sketch_tools.palettes.values():
                self.viewport.removeEventFilter(palette)
            self.viewport.leave_sketch()
            camera, scale = self._before_sketch_camera
            self.viewport.camera_position = camera
            self.viewport.camera.parallel_scale = scale
            self.viewport.rotation_center = np.array(self.viewport.camera.focal_point)
        if isinstance(panel, (FeaturePanel, DressUpPanel, GeometryPanel, PatternPanel)):
            panel.hide()
        if panel:
            panel.deleteLater()
        self.state = "Idle"
        self.sketch_toolbar.hide(); self.part_toolbar.show()
        self.workbench.setText("  Part Design  ")

    def cancel_command(self):
        if self.measure_command:
            self.measure_command.close()
            return
        original = self._command_selection
        self.kernel.cancel()
        self._end_panel()
        self.busy = False
        if self.body_commands.workflow:
            self.body_commands.workflow.edit_cancelled()
            return
        if self.history:
            self._show_document()
            if original:
                self.part_selection.restore(original)

    def escape(self):
        if ((video := vars(self).get("video")) and video.panel
                and (video.locked or self.can_switch() and video.owner is video.panel.owner
                     and not video.panel.running)):
            video.panel.reject()
            return
        if editor := self.scripts.active_editor:
            return editor._escape()
        if self.model_bridge.task:
            self.model_bridge.request_stop()
            return
        if self.files.active or not self.history:
            return
        if self.active_motion:
            return self.active_motion.escape()
        if self.active_simulation:
            self.active_simulation.escape()
            return
        if self.active_product:
            if self.assembly.busy:
                self.assembly.cancel()
            elif not self.busy:
                self.active_product.set_selection([])
            return
        if self.body_commands.dialog:
            self.body_commands.dialog.reject()
            return
        if self.delete_dialog:
            self.delete_dialog.reject()
            return
        if self.parents_dialog:
            self.parents_dialog.reject()
            return
        if self.material_dialog:
            self.material_dialog.reject()
            return
        was_navigating = self.viewport.navigation.mode
        self.viewport.cancel_navigation()
        if was_navigating:
            return
        if self.measure_command:
            self.measure_command.close()
            return
        if self.busy:
            self.cancel_command()
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.escape()
        elif isinstance(self.panel, (FeaturePanel, DressUpPanel, BooleanPanel, GeometryPanel, PatternPanel)):
            self.panel.reject()
        elif self.state == "AwaitSupport":
            self.cancel_command()
        else:
            self.viewport.select(None)
            self._prompt()

    def undo(self):
        if self.busy or not self.history:
            return
        if self.active_motion:
            return self.active_motion.command("undo")
        if vars(self).get("scripts") and self.scripts.history_step(False):
            return
        if self.active_simulation:
            return self.active_simulation.history_step(False)
        if self.active_product:
            if self.can_switch() and self.history.undo():
                self.active_product.changed(restored=True)
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.undo()
        elif self.state == "Idle":
            features = self.history.document.features
            if self.history.undo():
                self._show_document()
                # Undoing creation brings back the input solid. An edit or
                # a deletion must not select an unrelated earlier boundary.
                if features and features[-1]["id"] >= self.history.document.next_id:
                    targets = features[-1].get("targets", ())
                    if targets:
                        self.part_selection.restore((t["key"], t.get("first")) for t in targets)

    def redo(self):
        if self.busy or not self.history:
            return
        if self.active_motion:
            return self.active_motion.command("redo")
        if vars(self).get("scripts") and self.scripts.history_step(True):
            return
        if self.active_simulation:
            return self.active_simulation.history_step(True)
        if self.active_product:
            if self.can_switch() and self.history.redo():
                self.active_product.changed(restored=True)
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.redo()
        elif self.state == "Idle" and self.history.redo():
            self._show_document()

    def confirm_discard(self):
        return self.files.confirm_discard()

    def new_part(self):
        if self.can_switch():
            self._reset(PartDocument())

    def show_samples(self):
        if self.can_switch():
            from .sampleui import SampleGallery
            SampleGallery(self).open()

    def open_sample(self):
        if self.can_switch():
            self._reset(sample_document())

    def toggle_tree(self):
        if not self.history:
            return
        self.preselection.clear()
        self.settings.tree_visible = not self.settings.tree_visible
        for part in self.documents.values():
            tree = part.display_tree
            tree.setVisible(self.settings.tree_visible)

    def insert_body(self):
        if self.state != "Idle" or self.busy or not self.history:
            return
        self.preselection.clear()
        draft = self.history.draft()
        body = draft.add_body()
        # No geometry changes when adding an empty container.
        snapshot = self.history.snapshot
        bodies = {**snapshot["bodies"], body["id"]: {
            "mesh": None, "metrics": None, "faces": [], "edge_refs": []}}
        self.history.commit(draft, {**snapshot, "bodies": bodies, "metrics": None}, activate=body["id"])
        self._show_document()
        item = self.items["body", body["id"]]
        self.tree.scrollToItem(item)
        self.statusBar().showMessage(f"{body['name']} is the work object. Select a support and start Sketch.")

    def _reveal_target(self, element):
        owner = element.get("body_id", 0)
        if owner in self.hidden_bodies:
            self.hidden_bodies.remove(owner)
            self._show_document()

    def define_group_in_work_object(self, identifier):
        if not self.can_switch() or not self.history or ("group", identifier) not in self.items:
            return
        self.history.define_work_object("group", identifier)
        self.part_tree.style_bodies()
        self.items["group", identifier].setExpanded(True)
        name = self.history.document.group(identifier)["name"]
        self.statusBar().showMessage(f"{name} is now the work object.")

    def define_in_work_object(self, body_id):
        if (self.state != "Idle" or self.busy or not self.history or ("body", body_id) not in self.items
                or "pending" in self.history.document.body(body_id)):
            return
        doc = self.history.document
        changed_context = doc.consumer(self.active_body_id) or doc.consumer(body_id)
        self.history.define_work_object("body", body_id)
        if body_id in self.hidden_bodies or changed_context:
            self.manager.active.work_parent = None
            self.hidden_bodies.discard(body_id)
            self._show_document()
        else:
            self.part_tree.style_bodies()
        self.items["body", body_id].setExpanded(True)
        self.statusBar().showMessage(f"{self.history.document.body(body_id)['name']} is now the work object.")

    def can_toggle_body(self, body_id):
        doc = self.history.document
        if ("body", body_id) not in self.items or "pending" in doc.body(body_id):
            return False
        if self.boolean_command:
            # A consumed tool is visible again on the Boolean's input geometry.
            return (body_id in self.boolean_command.tools or body_id == self.boolean_command.owner
                    or not doc.consumer(body_id))
        owner = self._display_owner()
        consumer = doc.consumer(owner)
        if consumer:
            return body_id == owner or (owner == self.active_body_id and body_id == consumer["body_id"])
        return not doc.consumer(body_id)

    def toggle_body(self, body_id):
        if not self.history or self.state != "Idle" or self.busy:
            return
        if not self.can_toggle_body(body_id):
            self.statusBar().showMessage("Define this body as the work object to see it.")
            return
        self.part_tree.set_visibility([("body", body_id)])

    def delete_selected(self):
        if self.active_motion:
            return self.active_motion.command("delete")
        if vars(self).get("reports") and self.reports.selected():
            return self.reports.delete()
        if vars(self).get("scripts") and self.scripts.selected():
            return self.scripts.delete()
        if self.active_simulation:
            return self.active_simulation.delete()
        if self.active_product:
            return self.active_product.delete_selected()
        if not self.history or not self.part_tree.deletable():
            return
        if self.part_tree.keys() == [("material", None)]:
            apply_material(self, None)
            return
        self.preselection.clear()
        self.viewport.cancel_navigation()
        plan = Deletion(self.history.document, self.history.snapshot, self.part_tree.keys())
        if all(kind == "measure" for kind, _ in plan.selected):
            commit_measures(self, plan.draft())
            self.part_selection.pick(None)
            return
        if plan.issues:
            self._show_delete_dialog(plan)
        else:
            # Only the rebuild can tell whether later operations still work.
            self.evaluate_deletion(plan)

    def _show_delete_dialog(self, plan):
        dialog = self.delete_dialog = DeleteDialog(self, plan)
        self.state = "Deleting"
        self._set_busy(False)
        self._prompt()

        def finished(result):
            if dialog is not self.delete_dialog:
                return
            if self.busy:
                self.kernel.cancel()
            self.delete_dialog = None
            self.state = "Idle"
            if result == QDialog.DialogCode.Accepted:
                self._show_document()
            else:
                self._set_busy(False)
                self._prompt()
            dialog.deleteLater()
        dialog.finished.connect(finished)
        dialog.open()

    def evaluate_deletion(self, plan, dialog=None):
        if self.busy or dialog is not self.delete_dialog:
            return
        draft = plan.draft()
        self._set_busy(True)
        self.statusBar().showMessage("Rebuilding the remaining features…")

        def completed(snapshot, error):
            if dialog is not self.delete_dialog:
                return
            self._set_busy(False)
            if error or snapshot is None:
                error = error or "The remaining geometry could not be built."
                if dialog is not None:
                    dialog.failed(error)
                    self._prompt()
                else:
                    plan.failed(error)
                    if plan.issues:
                        self._show_delete_dialog(plan)
                    else:
                        self._error(plan.rebuild_error)
                return
            self.history.commit(draft, snapshot)
            if dialog is None:
                self._show_document()
            else:
                dialog.accept()

        self.kernel.submit(draft, completed)

    def show_parents(self, key):
        if self.state != "Idle" or self.busy or not self.history:
            return
        self.preselection.clear()
        self.viewport.cancel_navigation()
        dialog = self.parents_dialog = ParentsDialog(self, key)
        self.state = "Dependencies"
        self._set_busy(False)

        def highlight(target):
            if target[0] == "global":
                self.viewport.select(None)
                direction = np.eye(3)["XYZ".index(target[1])]
                self.viewport.polyline([-100 * direction, 100 * direction], "#ffae3c", 3)
                self.viewport.redraw()
                self.selection_label.setText(dialog.graph.label(target))
                return
            item = self.items.get(target)
            if item:
                with QSignalBlocker(self.tree):
                    self.tree.setCurrentItem(item)
                self.tree.scrollToItem(item)
                if target[0] == "sketch":
                    self.sketch_display.highlight_dependency(target[1])
                else:
                    self._tree_selected(item, None)

        def finished():
            self.parents_dialog = None
            self.state = "Idle"
            self.viewport.select(None)
            self._set_busy(False)
            self._prompt()
            dialog.deleteLater()

        dialog.highlight.connect(highlight)
        dialog.finished.connect(finished)
        highlight(key)
        dialog.open()

    def properties(self, body_id=None):
        if self.active_motion:
            return self.active_motion.command("edit")
        if body_id is None and vars(self).get("reports") and self.reports.selected():
            return self.reports.properties()
        if body_id is None and vars(self).get("scripts") and self.scripts.selected():
            return self.scripts.properties()
        if self.active_simulation:
            return self.active_simulation.edit()
        if self.active_product:
            return self.active_product.properties()
        if not self.history:
            return
        if body_id is None and self.selected_key == ("material", None):
            edit_material(self)
            return
        if body_id is None and self.selected_key and self.selected_key[0] == "body":
            body_id = self.selected_key[1]
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Part Properties")
        if self.history.document.source_versions:
            from .codeconsole import source_tabs
            general = QWidget()
            layout = QVBoxLayout(dialog)
            key = ("part", None) if body_id is None else ("body", body_id)
            layout.addWidget(source_tabs(self, dialog, key, general))
            dialog.resize(600, 435)
            form = QFormLayout(general)
        else:
            form = QFormLayout(dialog)
        session = self.history.session
        material = self.history.document.material
        for label, text in (("Part", self.history.document.name), ("File", str(session.path or "Not saved")),
                            ("Material", material.name if material else "Not assigned"),
                            ("Document ID", session.document_id), ("Save revision", session.save_revision or "Not saved"),
                            ("Model revision", session.model_revision)):
            value = QLabel()
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            value.setWordWrap(True)
            value.setText(text)
            form.addRow(label, value)
        chooser = QComboBox()
        for b in self.history.document.bodies:
            if "pending" not in b:
                chooser.addItem(b["name"], b["id"])
        chooser.setCurrentIndex(max(0, chooser.findData(self.active_body_id if body_id is None else body_id)))
        form.addRow("Body", chooser)
        values = [QLabel() for _ in range(6)]
        for label, value in zip(("Volume (mm³)", "Centroid (mm)", "Bounds (mm)", "Validation", "Solids", "Closed cavities"), values):
            form.addRow(label, value)
        bodies = self.history.snapshot["bodies"]

        def update():
            m = bodies[chooser.currentData()]["metrics"]
            values[0].setText(f"{m['volume']:,.6f}" if m else "—")
            values[1].setText(", ".join(f"{v:.6f}" for v in m["centroid"]) if m else "—")
            values[2].setText(str([[round(v, 6) for v in row] for row in m["bounds"]]) if m else "—")
            values[3].setText(("Valid connected solid" if m["solid_count"] == 1 else "Valid solids") if m else "No solid")
            values[4].setText(str(m["solid_count"] if m else 0))
            values[5].setText(str(m["void_count"] if m else 0))

        chooser.currentIndexChanged.connect(update)
        update()
        dialogs = self.manager.active.dialogs
        dialogs.append(dialog)
        dialog.finished.connect(lambda: dialogs.remove(dialog) if dialog in dialogs else None)
        dialog.show()

    def closeEvent(self, event):
        if (video := vars(self).get("video")) and video.panel:
            if video.panel.running:
                video.panel.stop()
                event.ignore()
                return
            video.panel.reject()
        if self.active_motion and self.active_motion.queue:
            self.active_motion.escape()
            event.ignore()
            return
        if (reports := vars(self).get("reports")) and reports.update.running:
            reports.update.stop()
            event.ignore()
            return
        # Stop first. A retry after the worker exits must not repeat a CAD
        # prompt or discard a pending edit if the user chooses Keep Running.
        running = self.scripts.running_editor
        if running and not running.stop_for_exit():
            event.ignore()
            return
        if self.active_simulation and self.active_simulation.editor:
            self.active_simulation.editor.reject()
        if self.material_dialog:
            self.material_dialog.reject()
        if not self.files.close_all(exiting=True):
            event.ignore()
            return
        self.ai_dock.shutdown()
        self.timer.stop()
        self.files.pool.shutdown(wait=False)
        self.kernel.close()
        super().closeEvent(event)


def run(holes=None):
    if holes not in (None, 4):
        raise ValueError("The CAD workbench provides the four-hole sample only.")
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    from .reports.preview import prepare_preview
    prepare_preview()
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("WATCAD")
    app.setWindowIcon(application_icon())
    window = ViewerWindow(sample=holes == 4)
    window.show()
    return app.exec()
