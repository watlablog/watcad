"""MDI pages owned by Python Scripts, separate from the CAD document graph."""

from html import escape
from itertools import count
from weakref import WeakKeyDictionary

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QMessageBox

from .tree import icon, refresh_status


class ScriptTabs:
    """Window-level lifetime and routing. Only live document identity can own a page."""

    def __init__(self, window):
        self.w = window
        # MdiWorkspace signals use integers. CAD owns positive handles.
        self._keys = count(-1, -1)
        self.pages = {}
        self._typed = WeakKeyDictionary()
        self._explained = False
        self._folders = []
        self._syncing_pages = False
        self._closing = set()

    @property
    def script_directories(self):
        return tuple(self._folders)

    def editors(self):
        return tuple(self.pages.values())

    def editors_for(self, owner):
        return tuple(e for e in self.editors() if e.binding and e.binding.owner is owner)

    @staticmethod
    def context(editor):
        return editor.binding.owner if editor.binding else editor.temp_owner

    @property
    def active_editor(self):
        return self.pages.get(self.w.workspace.current)

    @property
    def running_editor(self):
        batch = getattr(self, "_update_editor", None)
        if batch is not None and batch.runner.running:
            return batch
        return next((e for e in self.editors() if e.runner.running), None)

    def _make_editor(self):
        from .editor import ScriptEditor

        try:
            editor = ScriptEditor(self.w)
        except OSError as error:
            QMessageBox.warning(self.w, "Python Script Editor", str(error))
            return None
        editor.policy._typed = self._typed
        editor.policy.explained = self._explained
        return editor

    def _run_changed(self, source):
        if source.policy.explained and not self._explained:
            self._explained = True
            for other in self.editors():
                if other is not source and not other.references.items:
                    other.policy.explained = True
        for other in self.editors():
            other._buttons()
        self.editor_changed(source)

    def adopt(self, editor):
        if editor in self.pages.values():
            return
        key = next(self._keys)
        editor.page_key = key
        self.pages[key] = editor
        self._folders.append(editor.folders)
        editor.pendingChanged.connect(self._pending_changed)
        editor.plots.availabilityChanged.connect(self._sync_fit)
        editor.runner.stateChanged.connect(lambda *_: self._run_changed(editor))
        editor.runner.finished.connect(lambda *_: self._run_changed(editor))
        self.w.workspace.add_document(key, editor, editor.script_name, "")
        self._label(editor)

    def new_temporary(self, owner=None):
        if not self.w.can_switch():
            self.w._switch_blocked()
            return None
        editor = self._make_editor()
        if editor:
            editor.set_temp_owner(owner)
            self.adopt(editor)
            self.show(editor)
        return editor

    def _pending_changed(self):
        # Refresh CAD dirty flags without replacing the active script's title.
        self.w.manager.update_titles()
        if editor := self.active_editor:
            self._label(editor)

    def _label(self, editor):
        binding = editor.binding
        dirty = editor.pending if binding else editor.code.document().isModified()
        title = editor.script_name
        details = binding.title + " / " + binding.location if binding else str(editor.source_path or "Temporary")
        if sum(e.script_name == title for e in self.pages.values()) > 1:
            title += f" ({binding.title if binding else 'Temporary'} · {-editor.page_key})"
        title += " *" if dirty else ""
        if getattr(editor, "_tab_label", None) != (title, details):
            tooltip = f"<qt>{escape(title)}<br>{escape(details)}</qt>"
            self.w.workspace.set_title(editor.page_key, title, tooltip, page_icon=icon("script"))
            editor._tab_label = title, details
        if self.active_editor is editor:
            self.w.setWindowTitle(f"WATCAD — {title}")

    def _refresh_owner(self, owner, *, draft_only, uid=None):
        document = getattr(owner, "document", owner)
        if document.scripts and self.workspace(owner):
            tree, rows = self.widgets(owner)
            refresh_status(self.w, tree, rows, document, draft_only=draft_only, uid=uid)

    def editor_changed(self, editor):
        if self._syncing_pages or getattr(editor, "page_key", None) not in self.pages:
            return
        self._label(editor)
        if editor.binding and not self.applying:
            self._refresh_owner(editor.binding.owner, draft_only=True, uid=editor.binding.uid)
            if reports := vars(self.w).get("reports"):
                reports.debounce.start()
        if editor is self.active_editor:
            self.sync_actions()

    def _sync_fit(self):
        editor = self.active_editor
        if editor is not None:
            self.w.fit_action.setEnabled(editor.in_output and bool(editor.plots.images))

    def sync_actions(self):
        w, editor = self.w, self.active_editor
        w.script_action.setEnabled(w.can_switch())
        editing = editor is not None and not editor.in_output
        for cad, script, shortcut in (
            (w.new_action, w.script_new_action, QKeySequence.StandardKey.New),
            (w.open_action, w.script_import_action, QKeySequence.StandardKey.Open),
        ):
            if script.isVisible() != editing:
                cad.setShortcut(QKeySequence() if editing else shortcut)
                script.setShortcut(shortcut if editing else QKeySequence())
                script.setVisible(editing)
            script.setEnabled(editing and w.can_switch() and not editor.runner.running)
        if editor:
            self._sync_fit()
            editor._update_add()
            w.save_action.setEnabled(w.can_switch() and not editor.in_output and
                                     (not editor.binding or editor.binding.editable))
            w.save_as_action.setEnabled(False)
            w.close_action.setEnabled(w.can_switch())
            for action in (w.close_all_action, w.save_all_action, w.save_management_action):
                action.setEnabled(bool(w.documents) and w.can_switch())

    def activate_page(self, key):
        """Activating a Python page must suspend CAD, including native menu shortcuts."""
        w = self.w
        if key not in self.pages or not w.can_switch():
            return False
        if w.manager.active:
            w.manager.active.suspend()
            w.manager.active = None
        w.workspace.activate(key)
        editor = w.script_editor = self.pages[key]
        w.rebuild_warning.display(None)
        w.work_object.clear()
        w.selection_label.clear()
        w._set_busy(False)
        w.update_title()
        self.sync_actions()
        w.statusBar().showMessage("Python Script")
        return True

    def show(self, editor, *, output=False):
        key = getattr(editor, "page_key", None)
        if key not in self.pages or not self.activate_page(key):
            self.w._switch_blocked()
            return
        if output:
            editor.show_output()
        else:
            editor.show_editor()

    def return_to_document(self, editor):
        owner = self.context(editor)
        ws = self.workspace(owner)
        if not ws or not self.w.activate_document(ws.key):
            return
        if ws.simulation:
            if owner is ws.simulation.doc and not ws.simulation.active:
                ws.simulation.enter()
            elif owner is ws.history and ws.simulation.active:
                ws.simulation.leave()

    def close_page(self, key):
        editor = self.pages.get(key)
        if not editor or key in self._closing or not self.w.can_switch():
            return
        if editor.runner.running:
            from .editor import _choice
            if not _choice(self.w, "Python Script Running", f"Stop and close {editor.script_name}?",
                           "Stop and Close"):
                return
            if editor.runner.running:
                self._closing.add(key)

                def stopped(*_):
                    self._closing.discard(key)
                    QTimer.singleShot(0, self.w, lambda: self.close_page(key))

                editor.runner.finished.connect(stopped, Qt.SingleShotConnection)
                editor.runner.stop()
                return
        if not editor.resolve_changes():
            return
        self._remove_page(editor)
        self.w.update_title()

    def _remove_page(self, editor, *, restore=True):
        w, key = self.w, editor.page_key
        owner = self.context(editor)
        current = self.active_editor is editor
        del self.pages[key]
        if w.script_editor is editor:
            w.script_editor = next(reversed(self.pages.values()), None)
        editor.dispose()
        w.workspace.remove_document(key)
        if not restore:
            return
        if owner:
            self._refresh_owner(owner, draft_only=True)
        if current:
            ws = self.workspace(owner)
            if ws:
                w.activate_document(ws.key)
            elif self.pages:
                self.activate_page(next(reversed(self.pages)))
            elif vars(w).get("reports") and w.reports.pages:
                w.reports.activate(next(reversed(w.reports.pages)))
            elif w.manager._recent:
                w.activate_document(w.manager._recent[-1])
            else:
                w._set_busy(False)
                w.statusBar().showMessage("Ready")

    def confirm_exit(self, *, discard_bound=False):
        from .editor import confirm_outputs, _choice
        if self.running_editor:
            return False
        for editor in self.editors():
            if editor.binding:
                if editor.pending and not discard_bound:
                    editor._warning("The script changed while saving. Review it before quitting.")
                    return False
            elif not editor._confirm_buffer(switching=False):
                return False
        # Decide about every temporary folder before removing any tab or file.
        cleanup = []
        for folders in self._folders:
            try:
                has_files = folders.has_outputs()
            except (OSError, ValueError) as error:
                if not _choice(self.w, "Temporary Python Files",
                               f"Cannot check temporary files. {error}\nQuit and leave the folder intact?",
                               "Quit"):
                    return False
                continue
            try:
                if has_files and not confirm_outputs(self.w, folders, self._folders):
                    return False
            except (OSError, ValueError, RuntimeError) as error:
                self._warn(error)
                return False
            cleanup.append(folders)
        for editor in self.editors():
            self._remove_page(editor, restore=False)
        for folders in cleanup:
            try:
                folders.cleanup()
            except (OSError, ValueError) as error:
                self._warn(f"Could not remove the temporary working folder. {error}")
        self._folders.clear()
        return True
