"""Shared actions for recording and editing document-level camera paths."""
from dataclasses import replace
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ..chrome import highlight_tool, single_activation
from .tree import KINDS, icon


class VideoController:
    def __init__(self, window):
        self.w = window
        self.panel = None
        self.locked = False
        self.action = window._action("Record Video", self.toggle)
        self.action.setIcon(icon())
        window.menus["View"].addAction(self.action)
        toolbar = window.view_toolbar
        actions = toolbar.actions()
        i = actions.index(window.reports.camera)+1
        toolbar.insertAction(actions[i] if i < len(actions) else None, self.action)
        self.button = toolbar.widgetForAction(self.action)
        self.button.setAccessibleName("Record Video")
        self.button.setFocusPolicy(Qt.NoFocus)
        single_activation(self.button)

    @property
    def owner(self):
        return self.w.manager.active_document

    @property
    def doc(self):
        return getattr(self.owner, "document", self.owner)

    def sync(self):
        self.action.setEnabled(bool(self.panel or self.w.can_switch() and self.owner))
        highlight_tool(self.button, self.panel is not None)
        if self.panel:
            self.panel.sync()

    def toggle(self):
        if self.panel:
            if self.panel.running:
                self.panel.stop()
            else:
                self.panel.reject()
        else:
            self.open()

    def open(self, path=None, *, run=False):
        from .panel import RecordPanel
        if not self.owner or not self.w.can_switch():
            return
        if self.panel:
            if self.panel.running:
                return
            self.panel.reject()
        self.panel = RecordPanel(self, path)
        self.panel.finished.connect(self._closed)
        self.w._place_panel(self.panel)
        self.sync()
        if run:
            self.panel.run()

    def _closed(self):
        if self.panel:
            self.panel.deleteLater()
        self.panel = None
        self.sync()

    def _find(self, uid):
        return next((p for p in getattr(self.doc, "camera_paths", ()) if p.id == uid), None)

    def edit(self, uid):
        if not uid:
            tree, _ = self.w.scripts.widgets(self.owner)
            item = tree.currentItem()
            if item:
                item.setExpanded(not item.isExpanded())
        elif path := self._find(uid):
            self.open(path)

    def commit(self, old, new):
        if not self.w.scripts.can_edit():
            raise ValueError("Return to the source document and finish the current command.")
        paths = self.doc.camera_paths
        if old is not None:
            if old != self._find(old.id):
                raise ValueError("The path has changed. Reopen it before editing.")
            paths = tuple((new if p == old else p) for p in paths if new or p != old)
        elif new:
            paths += (new,)
        if self.owner.commit_camera_paths(paths):
            self.w.scripts._changed(self.owner)

    def _change(self, path, action):
        if self.panel and self.panel.running:
            return
        try:
            if action == "delete":
                self.commit(path, None)
            elif action == "duplicate":
                names = {p.name for p in self.doc.camera_paths}
                i = 2
                while f"{path.name} ({i})" in names:
                    i += 1
                self.commit(None, replace(path, id=str(uuid4()), name=f"{path.name} ({i})"))
            elif action == "rename":
                name, ok = QInputDialog.getText(self.w, "Rename Camera Path", "Name", text=path.name)
                if ok:
                    self.commit(path, replace(path, name=name.strip()))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self.w, "Camera Path", str(exc))

    def menu(self, menu, keys):
        if not any(k[0] in KINDS for k in keys):
            return False
        if len(keys) == 1 and self.w.can_switch():
            path = self._find(keys[0][1])
            if path is None:
                menu.addAction("New Camera Path…", self.new_path)
            else:
                menu.addAction("Edit…", lambda: self.open(path))
                menu.addAction("Run…", lambda: self.open(path, run=True))
                if self.w.scripts.can_edit():
                    for title in ("Duplicate", "Rename", "Delete"):
                        menu.addAction(title, lambda checked=False, t=title: self._change(path, t.lower()))
        return True

    def new_path(self):
        self.open()
        if self.panel:
            self.panel.tabs.setCurrentIndex(1)

    def key(self, event, keys):
        if len(keys) != 1 or keys[0][0] not in KINDS:
            return False
        uid = keys[0][1]
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.edit(uid)
        elif event.key() in (Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_F2):
            if not event.isAutoRepeat() and (path := self._find(uid)) and self.w.scripts.can_edit():
                self._change(path, "rename" if event.key() == Qt.Key_F2 else "delete")
        else:
            return False
        return True
