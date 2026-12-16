"""English CAD workbench: transactional documents, Sketcher and Part Design."""

from copy import deepcopy
import os
import sys

os.environ["QT_API"] = "pyside6"

import numpy as np
from PySide6.QtCore import QEvent, QLocale, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QLabel, QMainWindow, QMenu,
    QMessageBox, QToolBar, QToolButton, QTreeWidgetItem, QWidget,
)

from .cadview import CADViewport, PLANES, to_world
from .chrome import SpecificationTree, tool_icon
from .document import History, KINDS, PartDocument, circle, outline, profile, rectangle, sample_document, validate_entities
from .panels import FeaturePanel
from .sketchui import SketchEditor, CONSTRAINTS, DIMENSIONS
from . import sketch as sk
from .viewport import BODY_COLOR, SELECTED_COLOR
from .worker import ModelingProcess


class ViewerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1280, 820)
        self.setWindowTitle("WATCAD — Part1")
        self.history = None
        self.panel = None
        self.state = "Idle"
        self.busy = False
        self.preview_active = False
        self.selected_support = None
        self.selected_key = None
        self.pending = []
        self.hover = None
        self.drag_target = None
        self._syncing = False
        self.viewport = CADViewport(self)
        self.setCentralWidget(self.viewport)
        self.viewport.installEventFilter(self)
        self.tree = SpecificationTree(self.viewport)
        self.tree.currentItemChanged.connect(self._tree_selected)
        self.tree.itemDoubleClicked.connect(self._edit_item)
        self.tree.raise_()
        self.viewport.selection_changed.connect(self._selection_changed)
        self.viewport.plane_selected.connect(self._plane_selected)
        self.viewport.sketch_pointer.connect(self._sketch_pointer)
        self.viewport.message.connect(self._view_message)
        self.selection_label = QLabel("No selection")
        self.statusBar().addPermanentWidget(self.selection_label)
        self.statusBar().addPermanentWidget(QLabel("  mm | Parallel  "))
        self._make_chrome()
        self.kernel = ModelingProcess()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.kernel.poll)
        self.timer.start(20)
        self._reset(sample_document())

    def _action(self, title, callback, shortcut=None, icon=None):
        action = QAction(tool_icon(icon) if icon else self.windowIcon(), title, self)
        action.setToolTip(title)
        action.triggered.connect(lambda checked=False: callback())
        if shortcut:
            action.setShortcut(shortcut)
        return action

    def _make_chrome(self):
        self.setStyleSheet("QToolBar { background: #d6dbe2; spacing: 3px; border: 1px solid #a6afbb; }"
                           "QToolButton { padding: 3px; border: 1px solid transparent; border-radius: 1px; }"
                           "QToolButton:hover { background: #edf2f7; border-color: #8b9daf; }"
                           "QStatusBar { background: #d6dbe2; color: #243448; }")
        menus = {name: self.menuBar().addMenu(name) for name in ("File", "Edit", "View", "Insert", "Tools", "Help")}
        self.new_action = self._action("New Part", self.new_part, QKeySequence.StandardKey.New)
        self.sample_action = self._action("Open Four-Hole Sample", self.open_sample)
        menus["File"].addActions([self.new_action, self.sample_action])
        menus["File"].addAction(self._action("Exit", self.close, QKeySequence.StandardKey.Quit))
        self.undo_action = self._action("Undo", self.undo, QKeySequence.StandardKey.Undo)
        self.redo_action = self._action("Redo", self.redo, QKeySequence.StandardKey.Redo)
        menus["Edit"].addActions([self.undo_action, self.redo_action])
        menus["Edit"].addAction(self._action("Properties", self.properties))
        tree_action = self._action("Specification Tree", self.toggle_tree, QKeySequence("F3"))
        menus["View"].addAction(tree_action)
        self.part_toolbar = QToolBar("Part Design", self)
        self.part_toolbar.setMovable(False)
        self.part_toolbar.setIconSize(QSize(26, 26))
        self.addToolBar(Qt.ToolBarArea.RightToolBarArea, self.part_toolbar)
        self.sketch_action = self._action("Sketch", self.start_sketch, icon="Sketch")
        self.part_toolbar.addAction(self.sketch_action)
        self.part_toolbar.addSeparator()
        self.feature_actions = []
        for kind in KINDS:
            action = self._action(kind, lambda k=kind: self.start_feature(k), icon=kind)
            self.feature_actions.append(action)
            self.part_toolbar.addAction(action)
        menus["Insert"].addAction(self.sketch_action)
        menus["Insert"].addActions(self.feature_actions)
        # The expandable palette opens toward the model space from the right.
        palette = QToolButton()
        palette.setObjectName("FeaturePalette")
        palette.setIcon(tool_icon("Pad"))
        palette.setToolTip("Sketch-Based Features")
        palette.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(palette)
        menu.addActions(self.feature_actions)
        palette.setMenu(menu)
        menu.aboutToShow.connect(lambda: QTimer.singleShot(0, lambda: menu.move(
            palette.mapToGlobal(QPoint(-menu.sizeHint().width(), 0)))))
        self.part_toolbar.addSeparator()
        self.part_toolbar.addWidget(palette)
        self.sketch_toolbar = QToolBar("Sketcher", self)
        self.sketch_toolbar.setMovable(False)
        self.sketch_toolbar.setIconSize(QSize(26, 26))
        self.addToolBar(Qt.ToolBarArea.RightToolBarArea, self.sketch_toolbar)
        self.sketch_toolbar.addAction(self._action("Select / Edit", lambda: self.set_sketch_tool("Select"), icon="Select"))
        def sketch_palette(title, entries):
            button = QToolButton(self)
            button.setObjectName(title.replace(" ", "") + "Palette")
            button.setText(title)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIcon(tool_icon(title))
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(button)
            for key, label in entries:
                menu.addAction(self._action(label, lambda k=key: self.set_sketch_tool(k), icon=key.title()))
            button.setMenu(menu)
            menu.aboutToShow.connect(lambda: QTimer.singleShot(0, lambda: menu.move(
                button.mapToGlobal(QPoint(-menu.sizeHint().width(), 0)))))
            self.sketch_toolbar.addWidget(button)
        sketch_palette("Geometry", [("point", "Point"), ("line", "Line"), ("profile", "Profile"),
                             ("rectangle", "Rectangle"), ("circle", "Circle"), ("arc", "Arc"), ("axis", "Construction Axis")])
        sketch_palette("Constraints", list(CONSTRAINTS.items()))
        sketch_palette("Dimension", list(DIMENSIONS.items()))
        sketch_palette("Operations", [("trim", "Quick Trim")])
        self.sketch_toolbar.addAction(self._action("Numeric Input (N)", lambda: self.panel.numeric() if isinstance(self.panel, SketchEditor) else None))
        self.sketch_toolbar.addAction(self._action("Standard / Construction", lambda: self.panel.toggle_construction() if isinstance(self.panel, SketchEditor) else None, icon="Axis"))
        settings = QToolButton(self); settings.setText("Settings"); settings.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        settings_menu = QMenu(settings)
        for title, attribute in (("Grid", "grid"), ("Auto Constraints", "auto"), ("Show Constraints", "show_constraints")):
            action = settings_menu.addAction(title); action.setCheckable(True); action.setChecked(True)
            def toggle(checked, attribute=attribute):
                if isinstance(self.panel, SketchEditor):
                    setattr(self.panel, attribute, checked); self.panel.draw()
            action.toggled.connect(toggle)
        self.sketch_settings_menu = settings_menu
        settings.setMenu(settings_menu); self.sketch_toolbar.addWidget(settings)
        self.sketch_toolbar.addSeparator()
        self.sketch_toolbar.addAction(self._action("Exit Sketcher", self.finish_sketch, icon="Exit"))
        self.sketch_toolbar.addAction(self._action("Cancel Sketch", self.cancel_command, icon="Cancel"))
        self.sketch_toolbar.hide()
        view = QToolBar("View", self)
        view.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, view)
        view.addAction("Fit All", self.viewport.fit)
        for title, name in (("Isometric", "iso"), ("Top", "top"), ("Front", "front"), ("Right", "right")):
            action = self._action(title, lambda n=name: self.viewport.set_view(n) if not isinstance(self.panel, SketchEditor) else None)
            view.addAction(action)
            menus["View"].addAction(action)
        view.addSeparator()
        view.addWidget(QLabel("Selection "))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Face", "face")
        self.mode_combo.addItem("Edge", "edge")
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        view.addWidget(self.mode_combo)
        self.workbench = QLabel("  Part Design  ")
        view.addWidget(self.workbench)
        self.addAction(self._action("Cancel", self.escape, QKeySequence("Esc")))
        menus["Tools"].addAction(self._action("Properties", self.properties))
        menus["Help"].addAction(self._action("Navigation", lambda: QMessageBox.information(
            self, "Navigation", "Rotate: left drag, or middle + left/right drag.\n"
            "Pan: middle drag, or two-finger scroll.\nZoom: wheel, pinch, Control + middle drag, or "
            "hold middle, click/release right or left, then drag vertically.\n"
            "Center rotation: middle click.\nF3: show/hide the tree.\n"
            "This version edits parts in memory. File saving is planned for the next stage.")))

    def _layout_tree(self):
        self.tree.setGeometry(12, 12, min(290, max(170, int(self.viewport.width() * .3))), max(100, self.viewport.height() - 24))
        self.tree.raise_()
        self.tree.schedule_mask()

    def eventFilter(self, obj, event):
        if obj is self.viewport and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._layout_tree)
        if obj is self.viewport and isinstance(self.panel, SketchEditor):
            if event.type() == QEvent.Type.Resize:
                self.panel.annotations.setGeometry(self.viewport.rect())
            if event.type() == QEvent.Type.MouseButtonDblClick:
                xy = self.viewport.plane_coordinates(event.position().x(), event.position().y())
                ref = self.panel.hit(xy)
                if ref and ref[0] == "c":
                    self.panel.edit_dimension(ref[1]); return True
            if event.type() == QEvent.Type.KeyPress and not self.busy:
                if event.key() == Qt.Key.Key_Escape:
                    self.panel.escape(); return True
                if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    self.panel.pending = []; self.panel.draw(); return True
                if event.key() == Qt.Key.Key_N:
                    self.panel.numeric(); return True
                if event.text() and event.text() in "0123456789.-" and self.panel.tool not in CONSTRAINTS:
                    self.panel.numeric()
                    if self.panel.input:
                        first = next(iter(self.panel.input.fields.values()))
                        first.lineEdit().setText(event.text())
                    return True
                if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                    self.panel.delete(); return True
        return False

    def _set_busy(self, busy):
        self.busy = busy
        available = self.history is not None and not busy
        idle = self.panel is None and self.state != "AwaitSupport"
        self.new_action.setEnabled(available and idle)
        self.sample_action.setEnabled(available and idle)
        self.sketch_action.setEnabled(available and idle)
        for action in self.feature_actions:
            action.setEnabled(available and idle)
        self.mode_combo.setEnabled(available and idle)
        self.undo_action.setEnabled(available and (isinstance(self.panel, SketchEditor) or bool(self.history.undo_stack)))
        self.redo_action.setEnabled(available and (isinstance(self.panel, SketchEditor) or bool(self.history.redo_stack)))
        if isinstance(self.panel, FeaturePanel):
            from PySide6.QtWidgets import QAbstractButton, QDoubleSpinBox, QPlainTextEdit
            for widget in self.panel.findChildren(QWidget):
                if isinstance(widget, (QAbstractButton, QDoubleSpinBox, QPlainTextEdit, QComboBox)):
                    widget.setEnabled(not busy or (hasattr(widget, "text") and "Cancel" in widget.text()))
            if isinstance(self.panel, FeaturePanel) and self.panel.feature["kind"] == "Pocket":
                self.panel.length.setEnabled(not busy and not self.panel.through_all.isChecked())

    def _evaluate(self, document, callback, message="Updating model…"):
        try:
            document.payload()
        except (ValueError, StopIteration) as error:
            self._error(str(error) or "A sketch reference is missing.", getattr(error, "identifiers", ()))
            return
        self._set_busy(True)
        self.statusBar().showMessage(message)
        def completed(snapshot, error):
            self._set_busy(False)
            if error:
                self._error(error)
            else:
                callback(snapshot)
        self.kernel.submit(document, completed)

    def _error(self, message, identifiers=()):
        if "SmStatus" in message or "SmApi" in message:
            os.makedirs(".local/m3", exist_ok=True)
            with open(".local/m3/modeling-errors.log", "a", encoding="utf-8") as stream:
                stream.write(message + "\n")
            message = "The profile could not be built. Check its shape, direction and dimensions."
        if isinstance(self.panel, SketchEditor):
            self.panel.show_error(message, identifiers)
        elif self.panel:
            self.panel.error.setText(message)
        if self.history and not isinstance(self.panel, SketchEditor):
            self.visible_snapshot = self.history.snapshot
            self.preview_active = False
            self.viewport.show_snapshot(self.history.snapshot)
        self.statusBar().showMessage(message)

    def _reset(self, document):
        def loaded(snapshot):
            self.history = History(document, snapshot)
            self.state = "Idle"
            self._show_document()
            self.viewport.set_view("iso")
            self._set_busy(False)
        self._evaluate(document, loaded, "Preparing Part1…")

    def _show_document(self):
        self.preview_active = False
        self.visible_snapshot = self.history.snapshot
        self.viewport.show_snapshot(self.visible_snapshot)
        self.selected_support = self.selected_key = None
        self.selection_label.setText("No selection")
        self._syncing = True
        self.tree.clear()
        document = self.history.document
        root = QTreeWidgetItem(self.tree, [document.name])
        root.setData(0, Qt.ItemDataRole.UserRole, ("part", None))
        font = root.font(0); font.setBold(True); root.setFont(0, font)
        self.items = {}
        for plane in PLANES:
            item = QTreeWidgetItem(root, [f"{plane} plane"])
            item.setData(0, Qt.ItemDataRole.UserRole, ("plane", plane))
            self.items[("plane", plane)] = item
        body = QTreeWidgetItem(root, ["PartBody"])
        body.setData(0, Qt.ItemDataRole.UserRole, ("body", None))
        used = set()
        for feature in document.features:
            item = QTreeWidgetItem(body, [feature["name"]])
            item.setIcon(0, tool_icon(feature["kind"]))
            item.setData(0, Qt.ItemDataRole.UserRole, ("feature", feature["id"]))
            self.items[("feature", feature["id"])] = item
            sketch = document.sketch(feature["sketch_id"])
            child = QTreeWidgetItem(item, [sketch["name"]])
            child.setIcon(0, tool_icon("Sketch"))
            child.setData(0, Qt.ItemDataRole.UserRole, ("sketch", sketch["id"]))
            self.items[("sketch", sketch["id"])] = child
            used.add(sketch["id"])
        for sketch in document.sketches:
            if sketch["id"] not in used:
                item = QTreeWidgetItem(body, [sketch["name"]])
                item.setIcon(0, tool_icon("Sketch"))
                item.setData(0, Qt.ItemDataRole.UserRole, ("sketch", sketch["id"]))
                self.items[("sketch", sketch["id"])] = item
        root.setExpanded(True); body.setExpanded(True)
        self._syncing = False
        self._layout_tree()
        self.setWindowTitle(f"WATCAD — {document.name}{' *' if self.history.dirty else ''}")
        self._set_busy(False)
        self._prompt()

    def _prompt(self):
        if self.busy:
            return
        if self.state == "AwaitSupport":
            text = "Select a plane or a planar face for the sketch."
        elif isinstance(self.panel, SketchEditor):
            text = self.panel.prompt()
        elif isinstance(self.panel, FeaturePanel):
            kind = self.panel.feature["kind"]
            text = f"Select a sketch for {kind}." if self.panel.sketch.currentData() is None else (
                "Set the angle and axis, then choose Preview or OK." if kind in ("Shaft", "Groove") else
                "Set the length and direction, then choose Preview or OK.")
        else:
            text = "Select an object or choose a tool."
        self.statusBar().showMessage(text)

    def _view_message(self, message):
        if self.state == "Idle" and self.panel is None and not self.busy:
            self.statusBar().showMessage(message)

    def _mode_changed(self):
        self.viewport.mode = self.mode_combo.currentData()
        self.viewport.pointer.cancel()
        self.viewport.select(None)
        self._prompt()

    def _tree_selected(self, item, previous):
        if self._syncing or not self.history or not item or isinstance(self.panel, SketchEditor):
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        self.selected_key = key
        self.selected_support = None
        if key[0] == "plane":
            self._plane_selected(key[1])
        elif key[0] == "sketch":
            if isinstance(self.panel, FeaturePanel):
                self.panel.sketch.setCurrentIndex(self.panel.sketch.findData(key[1]))
            else:
                sketch = self.history.document.sketch(key[1])
                self.viewport.draw_sketch(self.history.snapshot["frames"][key[1]], sk.materialize(sketch) if sketch.get("version") == 2 else sketch["entities"], sketch["axis"])
        elif key[0] == "feature" and self.viewport.data is not None:
            self.viewport.clear_overlays()
            ids = [face["index"] for face in self.visible_snapshot["faces"] if face["feature"] == key[1]]
            colors = np.tile(BODY_COLOR, (len(self.viewport.data.triangles), 1))
            colors[np.isin(self.viewport.data.face_ids, ids)] = SELECTED_COLOR
            self.viewport.surface.cell_data["colors"] = colors
            self.viewport.redraw()
        self.selection_label.setText(item.text(0))
        self._prompt()

    def _plane_selected(self, plane):
        self.selected_support = {"plane": plane}
        self.selected_key = ("plane", plane)
        if self.state == "AwaitSupport":
            self._open_sketch(self.selected_support)
        elif self.history:
            frame = PLANES[plane]
            self.viewport.clear_overlays()
            self.viewport.polyline(to_world(frame, [[-12,-12],[12,-12],[12,12],[-12,12],[-12,-12]]), "#ffd36b", 3)
            self.viewport.redraw()
            self.selection_label.setText(f"{plane} plane")
        self._prompt()

    def _selection_changed(self, selection):
        if self._syncing or not self.history:
            return
        self.selected_support = self.selected_key = None
        if selection is not None:
            self.selection_label.setText(f"{selection.kind.title()} {selection.index + 1}")
            if selection.kind == "face":
                face = self.visible_snapshot["faces"][selection.index]
                if face["planar"]:
                    self.selected_support = {"feature": face["feature"], "role": face["role"]}
                if self.state == "AwaitSupport" and self.selected_support:
                    self._open_sketch(self.selected_support)
                elif self.state == "AwaitSupport":
                    self.statusBar().showMessage("Select a planar face or a reference plane.")
                    return
                item = self.items.get(("feature", face["feature"]))
                if item:
                    self._syncing = True
                    self.tree.setCurrentItem(item)
                    self._syncing = False
        else:
            self.selection_label.setText("No selection")
        self._prompt()

    def _edit_item(self, item, column=0):
        if self.panel or self.busy:
            return
        kind, identifier = item.data(0, Qt.ItemDataRole.UserRole)
        if kind == "sketch":
            self._open_sketch(None, identifier)
        elif kind == "feature":
            feature = next(f for f in self.history.document.features if f["id"] == identifier)
            self.start_feature(feature["kind"], identifier)
        elif kind in ("part", "body"):
            self.properties()

    def _place_panel(self, panel):
        panel.adjustSize()
        point = self.viewport.mapToGlobal(QPoint(self.viewport.width() - panel.width() - 15, 15))
        panel.move(point)
        panel.show()
        panel.raise_()

    def start_sketch(self):
        if self.busy or self.panel or not self.history:
            return
        if self.selected_support:
            self._open_sketch(self.selected_support)
        else:
            self.state = "AwaitSupport"
            self.viewport.mode = "face"
            self._set_busy(False)
            self._prompt()

    def _open_sketch(self, support, identifier=None):
        if self.panel or self.busy:
            return
        self.draft_document = self.history.document.clone()
        if identifier is not None:
            sketch = self.draft_document.sketch(identifier)
            frame = self.history.snapshot["frames"][identifier]
        else:
            if "plane" in support:
                frame = PLANES[support["plane"]]
            else:
                faces = [f for f in self.history.snapshot["faces"] if f["feature"] == support["feature"] and f["role"] == support["role"]]
                if len(faces) != 1 or not faces[0]["planar"]:
                    self._error("Sketch support is ambiguous. Select a different face.")
                    return
                frame = faces[0]["frame"]
            sketch = self.draft_document.add_sketch(support, [])
        self._before_sketch_camera = (deepcopy(tuple(self.viewport.camera_position)), self.viewport.camera.parallel_scale)
        self.state = "Sketcher"
        self.pending, self.hover, self.drag_target = [], None, None
        display = sk.materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
        self.viewport.enter_sketch(frame, display, sketch["axis"])
        self.panel = SketchEditor(sketch, self)
        for action, attribute in zip(self.sketch_settings_menu.actions(), ("grid", "auto", "show_constraints")):
            setattr(self.panel, attribute, action.isChecked())
        self.part_toolbar.hide(); self.sketch_toolbar.show()
        self.workbench.setText("  Sketcher  ")
        self._set_busy(False)
        self.panel.draw()

    def set_sketch_tool(self, tool):
        if isinstance(self.panel, SketchEditor):
            self.panel.set_tool(tool)
            if self.panel.input is None:
                self.viewport.setFocus()

    def _draw_draft(self):
        if isinstance(self.panel, SketchEditor):
            self.panel.draw()

    def _sketch_pointer(self, stage, h, v, dragged):
        if isinstance(self.panel, SketchEditor) and not self.busy:
            self.panel.pointer(stage, h, v, dragged)

    def finish_sketch(self):
        if not isinstance(self.panel, SketchEditor) or self.busy or self.panel.solving:
            return
        if self.panel.pending:
            self._error("Finish or cancel the current profile before exiting Sketcher.")
            return
        panel = self.panel
        document = self.draft_document.clone()
        sketch = document.sketch(panel.sketch["id"])
        sketch.update(deepcopy(panel.sketch))
        if not sketch["entities"]:
            self.cancel_command()
            return
        def committed(snapshot):
            self._end_panel()
            self.history.commit(document, snapshot)
            self._show_document()
        self._evaluate(document, committed, "Updating sketch and dependent features…")

    def start_feature(self, kind, identifier=None):
        if self.panel or self.busy or not self.history:
            return
        self.draft_document = self.history.document.clone()
        if identifier is None:
            sketch_id = self.selected_key[1] if self.selected_key and self.selected_key[0] == "sketch" else None
            feature = self.draft_document.add_feature(kind, sketch_id)
        else:
            feature = next(f for f in self.draft_document.features if f["id"] == identifier)
        self.panel = FeaturePanel(self.history.document, feature, self)
        self.panel.evaluate_requested.connect(self.evaluate_feature)
        self.panel.cancel_requested.connect(self.cancel_command)
        self.panel.sketch.currentIndexChanged.connect(self._prompt)
        self.panel.parameters_changed.connect(self._feature_parameters_changed)
        self.state = "FeatureDefinition"
        self._place_panel(self.panel)
        self._set_busy(False)
        self._prompt()

    def evaluate_feature(self, commit):
        if not isinstance(self.panel, FeaturePanel) or self.busy:
            return
        try:
            document = self.draft_document.clone()
            values = self.panel.values()
            feature = next(f for f in document.features if f["id"] == values["id"])
            feature.update(values)
            def complete(snapshot):
                if commit:
                    self._end_panel()
                    self.history.commit(document, snapshot)
                    self._show_document()
                else:
                    self.visible_snapshot = snapshot
                    self.preview_active = True
                    self.viewport.show_snapshot(snapshot)
                    if self.viewport.data is not None:
                        self.viewport.surface.cell_data["colors"] = np.tile(SELECTED_COLOR, (len(self.viewport.data.triangles),1))
                        self.viewport.redraw()
                    self.panel.error.clear()
                    self.statusBar().showMessage("Preview ready. Choose OK to commit, or Cancel to discard.")
            self._evaluate(document, complete, f"Updating {feature['name']}…")
        except (ValueError, StopIteration) as error:
            self._error(str(error) or "Select a valid sketch.")

    def _feature_parameters_changed(self):
        if self.preview_active:
            self.preview_active = False
            self.visible_snapshot = self.history.snapshot
            self.viewport.show_snapshot(self.visible_snapshot)
        if self.panel:
            self.panel.error.clear()
        self._prompt()

    def _end_panel(self):
        panel, self.panel = self.panel, None
        if isinstance(panel, SketchEditor):
            panel.shutdown()
            self.viewport.leave_sketch()
            camera, scale = self._before_sketch_camera
            self.viewport.camera_position = camera
            self.viewport.camera.parallel_scale = scale
            self.viewport.rotation_center = np.array(self.viewport.camera.focal_point)
        if isinstance(panel, FeaturePanel):
            panel.hide()
        if panel:
            panel.deleteLater()
        self.pending, self.hover = [], None
        self.state = "Idle"
        self.sketch_toolbar.hide(); self.part_toolbar.show()
        self.workbench.setText("  Part Design  ")

    def cancel_command(self):
        self.kernel.cancel()
        self._end_panel()
        self.busy = False
        if self.history:
            self._show_document()

    def escape(self):
        self.viewport.pointer.cancel()
        if self.busy:
            self.cancel_command()
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.escape()
        elif self.panel or self.state == "AwaitSupport":
            self.cancel_command()
        else:
            self.viewport.select(None)
            self._prompt()

    def undo(self):
        if self.busy or not self.history:
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.undo()
        elif self.panel is None and self.history.undo():
            self._show_document()

    def redo(self):
        if self.busy or not self.history:
            return
        if isinstance(self.panel, SketchEditor):
            self.panel.redo()
        elif self.panel is None and self.history.redo():
            self._show_document()

    def confirm_discard(self):
        dirty = bool(self.history and self.history.dirty)
        dirty |= isinstance(self.panel, SketchEditor) and self.panel.sketch != self.panel.session.initial
        return not dirty or QMessageBox.question(self, "Discard changes?", "Changes are stored in memory only. Discard them?",
                                                  QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                                                  QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Discard

    def new_part(self):
        if not self.busy and self.confirm_discard():
            self.cancel_command()
            self._reset(PartDocument())

    def open_sample(self):
        if not self.busy and self.confirm_discard():
            self.cancel_command()
            self._reset(sample_document())

    def toggle_tree(self):
        self.tree.setVisible(not self.tree.isVisible())

    def properties(self):
        if not self.history:
            return
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Part Properties")
        form = QFormLayout(dialog)
        form.addRow("Part", QLabel(self.history.document.name))
        metrics = self.history.snapshot["metrics"]
        if metrics:
            form.addRow("Volume (mm³)", QLabel(f"{metrics['volume']:,.6f}"))
            form.addRow("Centroid (mm)", QLabel(", ".join(f"{v:.6f}" for v in metrics["centroid"])))
            form.addRow("Bounds (mm)", QLabel(str([[round(v,6) for v in row] for row in metrics["bounds"]])))
            form.addRow("Validation", QLabel("Valid connected solid"))
        else:
            form.addRow("Geometry", QLabel("Empty PartBody"))
        dialog.show()

    def closeEvent(self, event):
        if not self.confirm_discard():
            event.ignore()
            return
        self.timer.stop()
        self._end_panel()
        self.kernel.close()
        self.viewport.dispose()
        super().closeEvent(event)


def run(holes=4):
    if holes != 4:
        raise ValueError("The CAD workbench provides the four-hole sample only.")
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("WATCAD")
    window = ViewerWindow()
    window.show()
    status = app.exec()
    return status if window.history is not None else 1
