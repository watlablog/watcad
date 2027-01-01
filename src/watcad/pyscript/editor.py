"""One Python workspace page, with independent editing and read-only result views."""

import json
from pathlib import Path
import sys
from time import monotonic
from weakref import WeakKeyDictionary

from PySide6.QtCore import QIODevice, QSaveFile, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QSplitter, QStyle, QTabWidget,
    QToolButton, QVBoxLayout, QWidget,
)

from .binding import Binding, analysis_of
from .code import FindBar, ScriptCode
from .environment import WorkingFolder, environment_text, read_script
from .output import Output
from .outputview import OutputView
from .references import References
from .snapshot import Snapshot, plot_bytes
from .runner import ScriptRunner
from .security import MAX_SOURCE_BYTES, RunPolicy

_BUTTON = QMessageBox.StandardButton
_CLOSED_DOCUMENT = object()


def _button(row, text, slot, icon=None):
    button = QPushButton(text)
    button.setAutoDefault(False)
    if icon is not None:
        button.setIcon(button.style().standardIcon(icon))
    button.clicked.connect(lambda: slot())
    row.addWidget(button)
    return button


def _choice(parent, title, message, action):
    box = QMessageBox(QMessageBox.Icon.Warning, title, "", _BUTTON.Cancel, parent)
    box.setTextFormat(Qt.PlainText)
    box.setText(message)
    accept = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(_BUTTON.Cancel)
    box.exec()
    return box.clickedButton() is accept


def confirm_outputs(owner, folders, temporary_folders=()):
    """An editor can already be closed when the user quits the application."""
    box = QMessageBox(QMessageBox.Warning, "Temporary Python Files", "",
                      _BUTTON.Discard | _BUTTON.Cancel, owner)
    box.setTextFormat(Qt.PlainText)
    box.setText(f"These temporary files will be removed when WATCAD quits. "
                f"Copy them to a new folder first?\n\n{folders.temporary}")
    copy = box.addButton("Copy Files…", QMessageBox.AcceptRole)
    box.setDefaultButton(copy)
    box.exec()
    if box.clickedButton() is not copy:
        return box.clickedButton() is box.button(_BUTTON.Discard)
    name = QFileDialog.getExistingDirectory(owner, "Copy Temporary Python Files", str(Path.home()))
    if not name:
        return False
    if any(folder.is_temporary(Path(name)) for folder in temporary_folders):
        raise ValueError("Choose a location outside all temporary Python folders.")
    saved = folders.copy_outputs(Path(name))
    QMessageBox.information(owner, "Temporary Python Files", f"Files copied to {saved}")
    return True


class ScriptEditor(QWidget):
    pendingChanged = Signal()

    def __init__(self, window, *, folders=None):
        super().__init__(window)
        self.window_owner = window
        self._host = getattr(window, "scripts", None)
        self._initializing = True
        self.temp_owner = getattr(window.manager, "active_document", None)
        self._documents = []
        self._document_titles = ()
        self._disposed = False
        self.folders = folders or WorkingFolder()
        self.policy = RunPolicy()
        self.binding = None
        self._was_pending = False
        self.last_success = self.deferred = None
        self._last_owner = self._run_owner = None
        self._snapshot = Snapshot()
        self._selected_run = False
        self._busy_retry = QTimer(self, interval=400)
        self._busy_retry.timeout.connect(self._retry_retain)
        self._manual_folders = WeakKeyDictionary()
        self._temporary_manual = None
        self.source_path = None
        self.run_folder = None
        self.runner = ScriptRunner(self)
        self.state = "Idle"
        self.started_at = None
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self._update_time)
        self.environment_header = environment_text()
        self._make_ui()
        self._shortcuts()
        self._status_widget()
        self.runner.stateChanged.connect(self._state_changed)
        self.runner.output.connect(self._write)
        self.runner.finished.connect(self._finished)
        self.code.document().modificationChanged.connect(self._title)
        self.code.externalInput.connect(self.policy.mark_external)
        self.code.inputRejected.connect(self._warning)
        self.code.referenceDropped.connect(lambda key: self.window_owner.scripts.insert_reference(key, editor=self))
        self.code.selectionChanged.connect(self._buttons)
        self.code.textChanged.connect(self._buttons)
        self.code.textChanged.connect(self._freshness)
        self.keep.toggled.connect(self._buttons)
        self.references.changed.connect(self._buttons)
        self.references.changed.connect(self._freshness)
        self.references.changed.connect(self._references_changed)
        self.refresh_documents()
        self._title()
        self._buttons()
        self.refresh_folder()
        self.code.textChanged.connect(self._changed)
        self.keep.toggled.connect(self._changed)
        self.references.changed.connect(self._changed)
        self.tabs.currentChanged.connect(self._changed)
        self._initializing = False
        self.code.setFocus()

    def _make_ui(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        main.addWidget(self.tabs)
        self.editor_page = QWidget()
        self.output_view = OutputView()
        self.tabs.addTab(self.editor_page, "Editor")
        self.tabs.addTab(self.output_view, "Output")
        self.plots = self.output_view.plots
        self.plots.is_temporary = self._is_temporary
        self.values = self.output_view.values
        from ..reports.clipboard import install
        install(self)
        self.return_button = QPushButton("Return to Document")
        self.return_button.clicked.connect(self._return_to_document)
        self.tabs.setCornerWidget(self.return_button)

        layout = QVBoxLayout(self.editor_page)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.new = _button(controls, "New", self.new_script)
        self.load = _button(controls, "Import…", self.import_script)
        _button(controls, "Export…", self.export_script)
        _button(controls, "Find", lambda: self.find.open_find())
        self.env_button = QPushButton("Environment")
        self.env_button.setCheckable(True)
        controls.addWidget(self.env_button)
        controls.addStretch()
        self.run_button = _button(controls, "Run", self.run, QStyle.SP_MediaPlay)
        self.run_button.setToolTip("Run the entire script (F5)")
        self.selection = _button(controls, "Run Selection", lambda: self.run(selected=True))
        self.selection.setToolTip("Run selected code in a fresh process (Shift+Enter)")
        self.stop = _button(controls, "Stop", self.runner.stop, QStyle.SP_MediaStop)

        self.details = QWidget()
        controls = QHBoxLayout(self.details)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.addWidget(QLabel("Document"))
        self.documents = QComboBox()
        self.documents.setAccessibleName("Reference document")
        self.documents.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.documents.setMinimumContentsLength(10)
        self.documents.currentIndexChanged.connect(self._choose_document)
        controls.addWidget(self.documents, 2)
        self.owner_name = QLineEdit(readOnly=True)
        self.owner_name.setAccessibleName("Script document")
        controls.addWidget(self.owner_name, 2)
        self.location = QLineEdit(readOnly=True)
        self.location.setAccessibleName("Script location")
        controls.addWidget(self.location, 3)
        self.revision = QLabel()
        controls.addWidget(self.revision)
        self.add_button = _button(controls, "Add to Tree…", self.add_to_tree)
        self.apply_button = _button(controls, "Apply", self.apply)
        self.apply_button.setToolTip("Update the script in its document without running it")
        self.keep = QCheckBox("Keep Results")
        self.keep.setToolTip("Save the latest successful full run with this script, including output and figures")
        controls.addWidget(self.keep)
        layout.addWidget(self.details)

        paths = QHBoxLayout()
        layout.addLayout(paths)
        paths.addWidget(QLabel("Working Folder"))
        self.folder_path = QLineEdit(readOnly=True)
        self.folder_path.setAccessibleName("Working Folder")
        paths.addWidget(self.folder_path, 1)
        self.temporary = QLabel("Temporary")
        paths.addWidget(self.temporary)
        self.browse = _button(paths, "Browse…", self.choose_folder)
        self.auto = QCheckBox("Auto")
        self.auto.setChecked(True)
        self.auto.setToolTip("Use the selected document's folder, or a temporary folder if unsaved.")
        self.auto.toggled.connect(self._set_auto)
        paths.addWidget(self.auto)
        self.environment = QPlainTextEdit(readOnly=True)
        self.environment.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.environment.setMaximumHeight(165)
        self.environment.hide()
        self.env_button.toggled.connect(self.environment.setVisible)
        layout.addWidget(self.environment)

        self.code = ScriptCode()
        self.code.setAccessibleName("Python script")
        self.code.setPlaceholderText("Enter Python code here. Use Run or select lines and press Shift+Enter.")
        self.find = FindBar(self.code)
        layout.addWidget(self.find)
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        layout.addWidget(self.split, 1)
        top = QSplitter(Qt.Horizontal)
        self.references = References(self)
        top.addWidget(self.references)
        top.addWidget(self.code)
        top.setSizes([260, 730])
        top.setCollapsible(1, False)
        self.split.addWidget(top)
        console = QWidget()
        pane = QVBoxLayout(console)
        pane.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        pane.addLayout(bar)
        self.console_toggle = QToolButton()
        self.console_toggle.setText("Console")
        self.console_toggle.setCheckable(True)
        self.console_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        bar.addWidget(self.console_toggle)
        self.truncated = QLabel("Earlier output omitted")
        self.truncated.hide()
        bar.addWidget(self.truncated)
        bar.addStretch()
        self.clear = _button(bar, "Clear", self._clear_output)
        self.output = Output()
        self.output.setPlaceholderText("Python output, warnings and errors appear here.")
        pane.addWidget(self.output)
        self.split.addWidget(console)
        self.split.setStretchFactor(0, 1)
        self._console_height = 154
        self._console_maximum = console.maximumHeight()
        self.split.setSizes([480, self._console_height])
        self.console_toggle.setChecked(True)
        self.console_toggle.setArrowType(Qt.DownArrow)
        self.console_toggle.toggled.connect(self._toggle_console)

        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.status = QLabel("Idle")
        footer.addWidget(self.status)
        self.freshness = QLabel()
        footer.addWidget(self.freshness)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(84)
        self.progress.setTextVisible(False)
        self.progress.hide()
        footer.addWidget(self.progress)
        self.unapplied = QLabel("Unapplied Changes")
        self.unapplied.hide()
        footer.addWidget(self.unapplied)
        footer.addStretch()
        footer.addWidget(QLabel(f"Python {sys.version.split()[0]}   ·   Fresh process per run"))

    def _toggle_console(self, show):
        if not show:
            self._console_height = max(100, self.split.sizes()[1])
        self.console_toggle.setArrowType(Qt.DownArrow if show else Qt.RightArrow)
        self.output.setVisible(show)
        pane = self.split.widget(1)
        pane.setMaximumHeight(self._console_maximum if show else pane.sizeHint().height())
        height = self._console_height if show else pane.sizeHint().height()
        self.split.setSizes([max(1, self.split.height() - height), height])

    def _status_widget(self):
        # Permanent widgets coexist with normal CAD hints and modeling Stop.
        self.indicator = QWidget()
        row = QHBoxLayout(self.indicator)
        row.setContentsMargins(3, 0, 3, 0)
        self.activity = QLabel()
        self.activity.setTextFormat(Qt.PlainText)
        row.addWidget(self.activity)
        _button(row, "Open", self.present)
        self.main_stop = _button(row, "Stop", self.runner.stop)
        self.main_stop.setToolTip("Stop Python script")
        self.window_owner.statusBar().addPermanentWidget(self.indicator)
        self.indicator.hide()

    def _shortcuts(self):
        # The application handles window-level actions (including Save and Close).
        for key, slot in (("Ctrl+F", self.find.open_find), ("F5", self.run)):
            shortcut = QShortcut(QKeySequence(key), self.editor_page)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(slot)
        for key in ("Return", "Enter"):
            for modifier in ("Ctrl", "Shift"):
                shortcut = QShortcut(QKeySequence(f"{modifier}+{key}"), self.code)
                shortcut.setContext(Qt.WidgetShortcut)
                shortcut.setAutoRepeat(False)
                shortcut.activated.connect(lambda selected=modifier == "Shift": self.run(selected=selected))

    def _escape(self):
        if not self.find.isHidden():
            self.find.close_find()
        else:
            self.runner.stop()

    @property
    def in_output(self):
        return self.tabs.currentWidget() is self.output_view

    def show_output(self):
        """Opening Python Output always selects the full run without rerunning it."""
        self.output_view.show_full(self.binding.result if self.binding else self.last_success)
        self.tabs.setCurrentWidget(self.output_view)

    def show_editor(self):
        self.tabs.setCurrentWidget(self.editor_page)
        self.code.setFocus()

    def _return_to_document(self):
        if self._host:
            self._host.return_to_document(self)

    def _changed(self):
        if self._host and not self._disposed and not self._initializing:
            self._host.editor_changed(self)

    def dispose(self):
        """The MDI host owns our page but the status bar owns the running indicator."""
        if self._disposed:
            return
        self._disposed = True
        self._busy_retry.stop()
        self.timer.stop()
        self.indicator.hide()
        self.window_owner.statusBar().removeWidget(self.indicator)
        self.indicator.deleteLater()
        self.references.release_owner()
        self._documents.clear()
        self.binding = None
        self.output_view.display_saved(None)
        self.last_success = self.deferred = self._last_owner = self._run_owner = self.temp_owner = None
        self._snapshot = Snapshot()

    def present(self):
        self.refresh_folder()
        if self._host:
            self._host.show(self)
        else:
            self.show()

    def _choose_document(self, index):
        if not self.binding and index >= 0 and not self.runner.running:
            self.set_temp_owner(self._documents[index])

    def set_temp_owner(self, owner):
        """Never infer an execution target from a change in the active CAD tab."""
        if self.binding:
            return
        changed = self.temp_owner is not owner
        self.temp_owner = owner
        self.refresh_documents()
        self.refresh_folder()
        if changed:
            self.policy.explained = False
            self.refresh_inputs()
            self._changed()

    def refresh_documents(self):
        """Use live document identity, including separate Part and Simulation owners."""
        if self.binding:
            self.temp_owner = None
            self._documents.clear()
            return
        owners, titles, hints = [None], ["No document"], ["No model references"]
        for ws in getattr(self.window_owner, "documents", {}).values():
            simulation = analysis_of(ws)
            for document in (ws.history, simulation.doc if simulation else None):
                if document is None or (document is ws.history and getattr(simulation, "missing", False)):
                    continue
                info = Binding(document, None, ("root", None), "")
                owners.append(document)
                titles.append(info.title)
                hints.append(str(info.path or info.title))
        selected = next((i for i, owner in enumerate(owners) if self.temp_owner is owner), 0)
        if not selected and self.temp_owner is not None:
            self.temp_owner = None
            self.references.release_owner()
            self.policy.explained = False
        # The absence of a document is a valid context for scratch code. Do
        # not mistake a closed document's results for one from that context.
        if self._last_owner is not None and all(self._last_owner is not doc for doc in owners):
            self._last_owner = _CLOSED_DOCUMENT
        if self._run_owner is not None and all(self._run_owner is not doc for doc in owners):
            self._run_owner = _CLOSED_DOCUMENT
        self._documents = owners
        rows = tuple(zip(titles, hints))
        with QSignalBlocker(self.documents):
            if rows != self._document_titles:
                self._document_titles = rows
                self.documents.clear()
                for i, (title, hint) in enumerate(rows):
                    # Finder copies and unsaved parts can have identical filenames.
                    text = f"{title} ({titles[:i].count(title) + 1})" if titles.count(title) > 1 else title
                    self.documents.addItem(text)
                    self.documents.setItemData(i, hint, Qt.ToolTipRole)
            self.documents.setCurrentIndex(selected)
            self.documents.setToolTip(hints[selected])

    @property
    def script_name(self):
        if self.binding:
            return self.binding.name
        return self.source_path.name if self.source_path else "Untitled.py"

    @property
    def _page_title(self):
        if self._host and hasattr(self, "page_key"):
            return self.window_owner.workspace.windows[self.page_key].windowTitle()
        return self.script_name

    def _title(self):
        changed = self.pending if self.binding else self.code.document().isModified()
        star = " *" if changed else ""
        title = f"Python Script Editor — {self.script_name}{star}"
        if title != self.windowTitle():
            self.setWindowTitle(title)
            self._changed()

    def _warning(self, text):
        QMessageBox.warning(self if self.isVisible() else self.window_owner, "Python Script Editor", text)

    @property
    def pending(self):
        """An unapplied change to a particular document, independent of .py exports."""
        if not self.binding:
            return False
        # Several tab labels and Save Management can ask about the same
        # buffer. Avoid materializing its entire text once per document.
        if self.binding.uid and (self.references.items != self.binding.references
                                 or self.keep.isChecked() != self.binding.keep_results):
            return True
        key = self.code.document().revision(), self.binding.uid, self.binding.source
        if key == getattr(self, "_pending_key", None):
            return self._pending_value
        text = self.code.toPlainText()
        self._pending_key = key
        self._pending_value = bool(text.strip()) if self.binding.uid is None else text != self.binding.source
        return self._pending_value

    def _can_add(self):
        controller = getattr(self.window_owner, "scripts", None)
        return bool(controller and controller.can_add(self))

    def _remember_folder(self):
        if self.binding is None:
            self._temporary_manual = self.folders.manual
        elif self.binding.uid:
            self._manual_folders.setdefault(self.binding.owner, {})[self.binding.uid] = self.folders.manual

    def _restore_folder(self):
        b = self.binding
        self.folders.manual = self._manual_folders.get(b.owner, {}).get(b.uid) if b else self._temporary_manual
        with QSignalBlocker(self.auto):
            self.auto.setChecked(self.folders.manual is None)
        self.refresh_folder()

    def open_binding(self, binding):
        """Open or revisit one tree entry without executing any code."""
        if (self.binding and binding.owner is self.binding.owner
                and binding.uid and binding.uid == self.binding.uid):
            self.sync_binding(binding)
            return True
        if self.runner.running:
            self._warning("Wait for the current script to finish or choose Stop before opening another script.")
            return False
        if self.binding is None and binding.uid is None:
            if not self._confirm_buffer(draft=binding):
                return False
            # Add to Tree used the requested destination. Keep editing that
            # entry instead of replacing it with a second, empty draft.
            if self.binding is not None:
                return True
        elif not self.resolve_changes():
            return False
        self._set_buffer(None, binding.source, binding)
        return True

    def sync_binding(self, binding):
        """Follow a rename, tree move, Save As or change in document history."""
        previous = self.binding
        if not previous or binding.owner is not previous.owner or binding.uid != previous.uid:
            return
        if ((previous.source != binding.source and self.code.toPlainText() != binding.source)
                or previous.references != binding.references or previous.keep_results != binding.keep_results):
            if self.pending or self.runner.running:
                # Never overwrite an independent draft or attach live output to different code.
                self.detach()
                self.window_owner.statusBar().showMessage(
                    "The saved script changed. Your current code is now a temporary script.", 6000)
                return
            self._set_buffer(None, binding.source, binding)
            return
        self.binding = binding
        if previous.result != binding.result and not self.runner.running:
            self.display_saved(binding.result)
        self.refresh_inputs()
        self._title()
        self._buttons()
        self.refresh_folder()

    def detach(self):
        """Keep the buffer, figures and any running process after losing its owner."""
        if not self.binding:
            return
        self._remember_folder()
        self.binding = self.source_path = None
        self._last_owner = self._run_owner = _CLOSED_DOCUMENT
        self.deferred = self.temp_owner = None
        self.references.release_owner()
        self.refresh_documents()
        self.refresh_inputs()
        self.code.document().setModified(not self.code.document().isEmpty())
        self._restore_folder()
        self._title()
        self._buttons()

    def apply(self):
        if not self.pending:
            return True
        # CAD Save can flush the full buffer during Run Selection. The worker
        # already has its own copy of the selection and cannot change it.
        if not self.binding.editable:
            return False
        if not self.window_owner.scripts.apply(self):
            return False
        self.policy.registered(self.binding)
        self.code.document().setModified(False)
        self._title()
        self._buttons()
        self.refresh_folder()
        return True

    def add_to_tree(self, *, draft=None):
        if self.runner.running or self.binding or not self._can_add() or not self.code.toPlainText().strip():
            return False
        binding = draft or self.window_owner.scripts.destination(self)
        if binding is None:
            return False
        self._remember_folder()
        if self.references.items and binding.owner is not self.references._owner:
            self._warning("Choose the original document or rebind the references before adding this script.")
            return False
        self.binding = binding
        if not self.apply():
            self.binding = None
            self._restore_folder()
            self._buttons()
            self._title()
            return False
        self.refresh_documents()
        self._changed()
        self.pendingChanged.emit()
        return True

    def save(self):
        if self.in_output:
            return False
        if self.binding is None:
            return self.export_script()
        if self.binding.editable and self.apply() and self.binding.uid:
            self.window_owner.scripts.save(self)

    def resolve_changes(self):
        if not self.binding:
            return self._confirm_buffer()
        if not self.pending:
            return True
        box = QMessageBox(QMessageBox.Question, "Unapplied Python Script", "",
                          _BUTTON.Apply | _BUTTON.Discard | _BUTTON.Cancel,
                          self if self.isVisible() else self.window_owner)
        box.setTextFormat(Qt.PlainText)
        box.setText(f"Apply changes to {self.binding.name} in {self.binding.title}?")
        box.setDefaultButton(_BUTTON.Apply)
        box.exec()
        if box.clickedButton() is box.button(_BUTTON.Apply):
            return self.apply()
        if box.clickedButton() is box.button(_BUTTON.Discard):
            self._set_buffer(None, self.binding.source, self.binding)
            return True
        return False

    def _confirm_buffer(self, *, switching=True, draft=None):
        if not self.code.document().isModified():
            return True
        parent = self if self.isVisible() else self.window_owner
        title = self._page_title
        if switching and self._can_add() and self.code.toPlainText().strip():
            box = QMessageBox(QMessageBox.Question, "Unsaved Python Script", "",
                              _BUTTON.Discard | _BUTTON.Cancel, parent)
            box.setTextFormat(Qt.PlainText)
            box.setText(f'Add this temporary code to "{draft.name}" and continue editing it?'
                        if draft else f"Keep {title} before closing it?")
            add = box.addButton("Add to Tree…", QMessageBox.AcceptRole)
            export = box.addButton("Export…", QMessageBox.ActionRole)
            box.setDefaultButton(add)
            box.exec()
            if box.clickedButton() is add:
                return self.add_to_tree(draft=draft)
            if box.clickedButton() is export:
                return self.export_script()
            return box.clickedButton() is box.button(_BUTTON.Discard)
        reply = QMessageBox.question(parent, f"Unsaved Python Script — {title}", "Export your Python code before continuing?",
                                     _BUTTON.Save | _BUTTON.Discard | _BUTTON.Cancel, _BUTTON.Save)
        return reply == _BUTTON.Discard or (reply == _BUTTON.Save and self.export_script())

    def _set_buffer(self, path, source, binding=None):
        self._remember_folder()
        self._pending_key = None
        self.binding = binding
        self.refresh_documents()
        self.find.reset()
        self.last_success = self.deferred = self._last_owner = None
        with QSignalBlocker(self.keep):
            self.keep.setChecked(bool(binding and binding.keep_results))
        self.references.load(binding.references if binding else (), {})
        if binding:
            self.policy.load(binding)
        else:
            self.policy.new_buffer(imported=path is not None)
        self.source_path = path
        self.code.setPlainText(source)
        self.code.document().setModified(False)
        self._restore_folder()
        self._title()
        self._buttons()
        self._clear_output()
        self.display_saved(binding.result if binding else None)
        self.refresh_inputs()
        self.show_editor()
        self.state = "Idle"
        self.status.setText("Idle")
        self.code.setFocus()

    def new_script(self):
        if self._host:
            self._host.new_temporary(self.references.context())
        elif not self.runner.running and self.resolve_changes():
            self._set_buffer(None, "")

    def _default_path(self):
        path = self.source_path or self.folder / "Untitled.py"
        folders = self._host.script_directories if self._host else (self.folders,)
        return Path.home() / path.name if any(path.is_relative_to(f.temporary) for f in folders) else path

    def _is_temporary(self, directory):
        folders = self._host.script_directories if self._host else (self.folders,)
        return any(f.is_temporary(directory) for f in folders)

    def import_script(self):
        if self.runner.running:
            return
        name, _ = QFileDialog.getOpenFileName(self, "Import Python File", str(self._default_path().parent),
                                              "Python files (*.py)")
        if not name:
            return
        new_tab = self._host and (self.binding or self.source_path or not self.code.document().isEmpty()
                                  or self.references.items or self.last_success)
        if not new_tab and not self.resolve_changes():
            return
        try:
            source = read_script(Path(name))
        except (OSError, ValueError) as error:
            self._warning(str(error))
            return
        target = self._host.new_temporary(self.references.context()) if new_tab else self
        if target:
            target._set_buffer(Path(name), source)

    def export_script(self):
        parent = self if self.isVisible() else self.window_owner
        name, _ = QFileDialog.getSaveFileName(parent, "Export Python File", str(self._default_path()),
                                              "Python files (*.py)", options=QFileDialog.DontConfirmOverwrite)
        if not name:
            return False
        path = Path(name if name.lower().endswith(".py") else name + ".py")
        try:
            if self._is_temporary(path.parent):
                self._warning("Choose a location outside the temporary working folder.")
                return False
        except (OSError, RuntimeError) as exc:
            self._warning(str(exc))
            return False
        data = self.code.toPlainText().encode("utf-8")
        if len(data) > MAX_SOURCE_BYTES and not _choice(
                parent, "Large Python File", "This file exceeds 1 MiB. It cannot be imported or run "
                "in WATCAD until you reduce its size.", "Export Anyway"):
            return False
        if path.exists() and not _choice(parent, "Replace Python File?", f"Replace this file?\n{path}", "Replace"):
            return False
        out = QSaveFile(str(path))
        if not (out.open(QIODevice.WriteOnly) and out.write(data) == len(data) and out.commit()):
            self._warning(f"Could not export the script. {out.errorString()}")
            return False
        self.source_path = path
        if not self.binding:
            self.code.document().setModified(False)
        self._title()
        return True

    def refresh_folder(self):
        b = self.binding
        self.documents.setVisible(b is None)
        self.add_button.setVisible(b is None)
        for widget in (self.owner_name, self.location, self.revision, self.apply_button):
            widget.setVisible(b is not None)
        self.return_button.setEnabled(b is not None or self.temp_owner is not None)
        if b:
            self.owner_name.setText(b.title)
            self.owner_name.setToolTip(str(b.path or b.title))
            self.location.setText(b.location)
            self.location.setToolTip(b.location)
            self.revision.setText("Read only" if not b.editable else f"Revision {b.revision}" if b.uid else "Draft")
            path = b.path
        else:
            path = Binding(self.temp_owner, None, ("root", None), "").path if self.temp_owner else None
        self._update_add()
        folder = self.run_folder or self.folders.current(path)
        if getattr(self, "folder", None) == folder:
            return
        self.folder = folder
        self.folder_path.setText(str(self.folder))
        self.folder_path.end(False)
        self.folder_path.setToolTip(str(self.folder))
        self.temporary.setVisible(self.folder == self.folders.temporary)
        self._environment()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Working Folder", str(self.folder))
        if folder:
            self.folders.manual = Path(folder)
            with QSignalBlocker(self.auto):
                self.auto.setChecked(False)
            self.refresh_folder()

    def _set_auto(self, enabled):
        self.folders.manual = None if enabled else self.folder
        self.refresh_folder()

    def _update_add(self):
        self.add_button.setEnabled(not self.binding and not self.runner.running
                                   and not self.code.document().isEmpty() and self._can_add())

    def _buttons(self):
        running = self.runner.running
        editable = not self.binding or self.binding.editable
        self.references.setEnabled(editable and not running)
        self.keep.setEnabled(editable and not running)
        for control in (self.new, self.load, self.browse, self.auto, self.clear):
            control.setEnabled(not running)
        if self.code.isReadOnly() != (running or not editable):
            self.code.setReadOnly(running or not editable)
        pending = self.pending
        self._update_add()
        self.documents.setEnabled(not running)
        self.unapplied.setVisible(pending)
        self.apply_button.setEnabled(editable and not running and pending)
        available = editable and not running and not (self._host and self._host.running_editor)
        self.run_button.setEnabled(available and not self.code.document().isEmpty())
        self.selection.setEnabled(available and self.code.textCursor().hasSelection())
        for button in (self.stop, self.main_stop):
            button.setEnabled(running and self.state != "Stopping")
        self.indicator.setVisible(running)
        self.progress.setVisible(running)
        if pending != self._was_pending:
            self._was_pending = pending
            self._title()
            self.pendingChanged.emit()

    def _environment(self):
        extra = ""
        if self.last_success:
            meta = json.loads(self.last_success.metadata)
            extra = "\n\nLast successful full run\n" + json.dumps(
                {k: meta[k] for k in ("time", "elapsed_s", "environment", "documents") if k in meta},
                ensure_ascii=False, indent=2)
        self.environment.setPlainText(f"{self.environment_header}\nWorking Folder {self.folder}{extra}")

    def _references_changed(self):
        # The user gets to review a newly selected data scope before running.
        self.policy.explained = False
        self._title()

    def snapshot(self, *, numerical=False, for_binding=False):
        owner = self.references.context()
        controller = getattr(self.window_owner, "scripts", None)
        refs = self.references.items
        if not for_binding and refs and owner is not self.references._owner:
            return Snapshot({}, refs)
        if owner is not None and controller and (hasattr(owner, "document") or hasattr(owner, "cases")):
            return controller.snapshot(owner, refs, numerical=numerical)
        return Snapshot({}, refs)

    def refresh_inputs(self):
        if self.references.items or self.last_success:
            try:
                self.references.refresh()
            except (ValueError, KeyError, RuntimeError, OSError):
                self.references.refresh({})
        self._freshness()

    def _freshness(self):
        snapshot = Snapshot(self.references.records, self.references.items)
        saved = self.last_success
        state = snapshot.status(self.code.toPlainText(), saved) if saved or snapshot.broken else ""
        if not snapshot.broken and self._last_owner is not self.references.context() and saved:
            state = "Update Required"
        self.freshness.setText(state)
        self.freshness.setStyleSheet("color:#c44137; font-weight:bold" if state == "Broken Reference" else
                                    "color:#b26a00; font-weight:bold" if state and state != "Up to date" else "")
        self.freshness.setToolTip(", ".join(snapshot.broken))

        self.output_view.set_freshness(state)

    def display_saved(self, saved):
        self.last_success = saved
        self._last_owner = self.references.context() if saved else None
        self._clear_output()
        self.plots.folder = self.folder if self.folder != self.folders.temporary else Path.home()
        self.output_view.display_saved(saved)
        if saved:
            for start in range(0, len(saved.output), 8192):
                self.output.write(saved.output[start:start+8192])
            self.truncated.setVisible(self.output.truncated)
        self._environment()
        self._freshness()

    def transferable(self):
        if self.last_success and self._last_owner is self.references.context():
            snap = self.snapshot()
            meta = json.loads(self.last_success.metadata)
            refs = [[r.alias, r.key, r.numerical] for r in self.references.items]
            if (meta.get("bindings") == refs and
                    snap.status(self.code.toPlainText(), self.last_success) == "Up to date"):
                return self.last_success

    def _retry_retain(self):
        if self.deferred is not None and self.binding and not self.window_owner.can_switch():
            return
        self._busy_retry.stop()
        saved, self.deferred = self.deferred, None
        if self.binding and not self.pending and saved and saved is self.last_success:
            self.window_owner.scripts.retain(self, saved)

    def _confirm_run(self, selected, folder):
        if not self.policy.needs_confirmation:
            return True
        target = "selected code" if selected else "entire script"
        origin = "This script includes code from a document, file or paste. " if self.policy.external else ""
        apply = (f"Run also updates {self.binding.name} in {self.binding.title} before execution.\n\n"
                 if not selected and self.pending else "")
        scope = ", ".join(r.alias + (" (numerical)" if r.numerical else "") for r in self.references.items)
        if scope:
            apply += f"References: {scope}\n\n"
        approved = _choice(self, "Run Python Script?",
                           f"{origin}Run the {target} only if you trust it.\n\n"
                           f"{apply}"
                           "Python runs with your permissions. It can read or overwrite files, "
                           "access the network and start other programs. Stop cannot undo these actions.\n\n"
                           f"Python {sys.version.split()[0]}\n{sys.executable}\n\nWorking Folder\n{folder}", "Run Once")
        if approved and not self.policy.external:
            self.policy.explained = True
        return approved

    def run(self, *, selected=False, approval=None):
        if self.runner.running or (self._host and self._host.running_editor) or (
                self.binding and not self.binding.editable):
            return
        source = self.code.selected_source() if selected else self.code.toPlainText()
        if not source.strip():
            return
        self.refresh_folder()
        folder = self.folder
        owner, refs = self.references.context(), self.references.items
        # A batch Update has a separate explicit Run Once review. Reject a
        # changed buffer/scope rather than using a user's earlier decision.
        if approval is not None:
            if selected or not approval.consume(self, source, folder, owner, refs):
                return
        elif not self._confirm_run(selected, folder):
            return
        if self._disposed or (self._host and self._host.running_editor):
            return
        # The native confirmation dialog runs a nested event loop. Do not
        # use its approval for a different script, document or data scope.
        if ((self.code.selected_source() if selected else self.code.toPlainText()) != source
                or owner is not self.references.context() or refs != self.references.items
                or folder != self.folder):
            self.policy.explained = False
            return
        if not selected and not self.apply():
            return
        self._run_owner = owner
        self._selected_run = selected
        self._run_source = source
        self.run_folder = folder
        self.code.mark([])
        self._clear_output()
        self.output_view.begin(selected)
        self.started_at = monotonic()
        self.timer.start()
        try:
            self._snapshot = self.snapshot(numerical=True)
            if self._snapshot.broken:
                raise ValueError("Broken Reference. Rebind before running: " + ", ".join(self._snapshot.broken))
            if self._snapshot.records:
                self.runner.start(source, folder, self._snapshot)
            else:
                self.runner.start(source, folder)
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            self._write(f"{exc}\n", True)
            self._finished("Failed", [], 0)

    def _clear_output(self):
        self.output.clear()
        self.truncated.hide()

    def _write(self, text, error):
        self.output.write(text, error)
        self.output_view.write(text, error)
        if error:
            self.console_toggle.setChecked(True)
        if self.output.truncated:
            self.truncated.show()

    def _state_changed(self, state):
        self.state = state
        self._update_time()
        self._buttons()
        self._changed()

    def _update_time(self):
        elapsed = monotonic() - self.started_at
        minutes, seconds = divmod(int(elapsed), 60)
        hours, minutes = divmod(minutes, 60)
        clock = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        self.status.setText(f"{self.state}   {clock}")
        title = self._page_title
        name = self.activity.fontMetrics().elidedText(title, Qt.ElideMiddle, 220)
        self.activity.setText(f"Python · {name} · {self.state}   {clock}")
        self.activity.setToolTip(title)

    def _finished(self, status, images, line):
        self.timer.stop()
        self.state = status
        self.status.setText(f"{status}   {monotonic() - self.started_at:.2f} s")
        self._buttons()
        self.plots.folder = self.run_folder if self.run_folder != self.folders.temporary else Path.home()
        saved = None
        values = ()
        if status == "Completed":
            report = self.runner.report
            values = report[1]
            if not self._selected_run:
                try:
                    saved = self._snapshot.saved(self._run_source, report, self.output.toPlainText(),
                                                 plot_bytes(images), monotonic() - self.started_at)
                    self.last_success, self._last_owner = saved, self._run_owner
                    self._environment()
                    if self.binding and self.binding.owner is self._run_owner and self.keep.isChecked():
                        self.window_owner.scripts.retain(self, saved)
                        if self.deferred is not None:
                            self._busy_retry.start()
                except (ValueError, TypeError, OverflowError) as exc:
                    self._write(f"Cannot retain this result. {exc}\n", True)
        self.output_view.finish(status, images, values, saved)
        self._snapshot = Snapshot()
        self._run_owner = None
        self.refresh_inputs()
        if line:
            self.code.mark([line], error=True)
        self.run_folder = None
        self.refresh_folder()
        if not self._selected_run and self.binding and (reports := vars(self.window_owner).get("reports")):
            reports.update.script_finished(self, status)
        self._changed()

    def stop_for_exit(self):
        """Return False while the process exits. Retry only on explicit stop and exit."""
        if not self.runner.running:
            return True
        if self.state == "Stopping" or not _choice(
                self.window_owner, "Python Script Running",
                "Stop the running Python script and continue quitting WATCAD?", "Stop and Quit"):
            return False
        if not self.runner.running:  # It finished while the question was open.
            return True
        self.runner.finished.connect(self._resume_close, Qt.SingleShotConnection)
        self.runner.stop()
        return False

    def _resume_close(self, *_):
        QTimer.singleShot(0, self.window_owner, self.window_owner.close)

    def _confirm_outputs(self):
        return confirm_outputs(self.window_owner, self.folders)

    def confirm_exit(self, *, discard_bound=False):
        if not self.stop_for_exit():
            return False
        if self.pending and not discard_bound:
            self._warning("The script changed while saving. Apply your latest changes before quitting.")
            return False
        if self.binding is None and not self._confirm_buffer(switching=False):
            return False
        cleanup = True
        try:
            has_output = self.folders.has_outputs()
        except (OSError, ValueError) as exc:
            if not _choice(self.window_owner, "Temporary Python Files",
                           f"Cannot check temporary files. {exc}\nQuit and leave the folder intact?", "Quit"):
                return False
            has_output = cleanup = False
        try:
            if has_output and not self._confirm_outputs():
                return False
        except (OSError, ValueError, RuntimeError) as error:
            self._warning(str(error))
            return False
        self.hide()
        self.indicator.hide()
        try:
            if cleanup:
                self.folders.cleanup()
        except (OSError, ValueError) as error:
            self._warning(f"Could not remove the temporary working folder. {error}")
        return True
