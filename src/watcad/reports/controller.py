"""Session-bound report tabs, annotation commits and owner-scoped commands."""
from dataclasses import replace
from functools import partial
from html import escape
from weakref import ref

from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import QInputDialog, QMainWindow, QMessageBox, QWidget

from ..pyscript.binding import Binding as OwnerInfo
from ..pyscript.library import ScriptLibrary
from ..pyscript.snapshot import Snapshot
from ..pyscript.tree import MetadataDialog
from . import tree
from .library import Library, ROOT
from .references import Resolver, figure_png


class PopOut(QMainWindow):
    def __init__(self, host):
        super().__init__(host.w, Qt.Window)
        self.host = host
        self.resize(1120, 750)
        QShortcut(QKeySequence.Save, self, activated=lambda: self.centralWidget().save())
        QShortcut(QKeySequence.Close, self, activated=self.close)

    def closeEvent(self, event):
        self.hide()
        event.ignore()


class ReportController:
    def __init__(self, w):
        from .update import UpdateController
        self.w = w
        self.pages = {}
        self.mode = "Split"
        self.dialogs = {}
        self.popout = None
        self.clip = None
        self.flushing = self.updating = False
        self.actions = [w._action("Markdown Documents", self.new_folder),
                        w._action("Markdown Document", self.new_document)]
        for action, kind in zip(self.actions, tree.DOCS):
            action.setIcon(tree.icon(kind))
        self.temporary = w._action("Markdown Editor", self.new_temporary)
        self.manager = w._action("Asset Manager", self.assets)
        self.manager.setIcon(tree.icon("assets"))
        w.menus["Tools"].addActions([self.temporary, self.manager])
        self.camera = w._action("Capture View", self.capture)
        self.camera.setIcon(tree.icon("capture"))
        w.menus["View"].addAction(self.camera)
        w.view_toolbar.addAction(self.camera)
        self.update = UpdateController(self)
        self.debounce = QTimer(w, interval=300, singleShot=True)
        self.debounce.timeout.connect(self.sync)

    @property
    def active_editor(self):
        return self.pages.get(self.w.workspace.current)

    @property
    def owner(self):
        page = self.active_editor
        return page.owner if page else self.w.manager.active_document

    @staticmethod
    def document(owner):
        return getattr(owner, "document", owner)

    @staticmethod
    def title(owner):
        return OwnerInfo(owner, None, ROOT, "").title if owner else "Temporary"

    def workspace(self, owner):
        return self.w.scripts.workspace(owner)

    def editable(self, owner):
        return bool(owner and self.w.scripts._editable(owner))

    def editors(self, owner):
        return [e for e in self.pages.values() if e.owner is owner]

    def pending(self, *owners):
        return [e for owner in owners for e in self.editors(owner) if e.uid and e.pending]

    def states(self, owner):
        from .capture import capture_status
        ws, doc = self.workspace(owner), self.document(owner)
        states = {}
        if not ws:
            return states
        if doc.scripts:
            try:
                records = self.w.scripts.snapshot(owner).records
            except (ValueError, KeyError, RuntimeError, OSError):
                records = {}
            drafts = {e.binding.uid: e for e in self.w.scripts.editors_for(owner)}
            for entry in doc.scripts.items.values():
                if entry.kind != "script":
                    continue
                page = drafts.get(entry.uid)
                status = Snapshot(records, page.references.items if page else entry.references).status(
                    page.code.toPlainText() if page else entry.source, entry.result)
                if page and page.runner.running:
                    status = "Running"
                elif page and not page.keep.isChecked() and entry.keep_results:
                    status = "Update Required"
                states[entry.uid] = status
        for c in doc.reports.captures.values():
            states[c.uid] = capture_status(owner, c, ws)
        states.update(self.update.failures(owner))
        return states

    def resolver(self, page):
        doc = self.document(page.owner)
        return Resolver(page.library(), page.draft(), doc.scripts if doc else ScriptLibrary(),
                        self.states(page.owner) if doc else {})

    def refresh_status(self, owner, snapshot=None):
        doc = self.document(owner)
        if not doc or not doc.reports:
            return
        states = self.states(owner) if snapshot is None else dict(snapshot)
        drafts = {p.uid: p.draft() for p in self.pending(owner)}
        for item in doc.reports.items.values():
            if item.kind == "document":
                page = drafts.get(item.uid)
                lib = doc.reports
                if page:
                    lib = next(e.library() for e in self.editors(owner) if e.uid == page.uid)
                states[item.uid] = Resolver(lib, page or item, doc.scripts, states).status()
        widget, rows = self.w.scripts.widgets(owner)
        with QSignalBlocker(widget):
            tree.status(rows, doc.reports, states, drafts)
        widget.schedule_mask()

    def sync_actions(self):
        ready = self.w.can_switch()
        self.temporary.setEnabled(ready)
        self.camera.setEnabled(ready and self.editable(self.owner))
        self.manager.setEnabled(ready and bool(self.owner or self.active_editor))
        for a in self.actions:
            a.setEnabled(ready and self.editable(self.owner))
        if self.active_editor:
            self.w.close_action.setEnabled(ready)
            self.w.save_action.setEnabled(ready and (not self.owner or self.editable(self.owner)))
            self.w.save_as_action.setEnabled(False)
            for a in (self.w.save_all_action, self.w.close_all_action, self.w.save_management_action):
                a.setEnabled(ready and bool(self.w.documents))
        self.update.sync()

    def sync(self):
        if self.updating or self.flushing:
            return
        self.updating = True
        try:
            for page in list(self.pages.values()):
                if page.owner and not self.workspace(page.owner):
                    if page.uid:
                        self.remove(page, restore=False)
                        continue
                    self.detach(page)
                if page.uid:
                    item = self.document(page.owner).reports.items.get(page.uid)
                    if not item:
                        if page.pending:
                            self.detach(page)
                        else:
                            self.remove(page, restore=False)
                            continue
                    elif not page.pending and item != page.original:
                        page.load(item)
                self.label(page)
                if page.isVisible():
                    page.timer.start()
            for ws in self.w.documents.values():
                self.refresh_status(ws.history)
                if ws.simulation:
                    self.refresh_status(ws.simulation.doc)
            for key, dlg in list(self.dialogs.items()):
                if (dlg.owner and not self.workspace(dlg.owner)
                        or dlg.temporary and (dlg.temporary not in self.pages.values() or dlg.temporary.uid)):
                    self._close_manager(key)
                elif dlg.isVisible():
                    dlg.refresh()
        finally:
            self.updating = False
        self.update.sync()

    def detach(self, page):
        self._close_manager(id(page))
        shared = self.dialogs.get(id(page.owner))
        if shared and shared.page is page:
            shared.page = None
        lib = page.library()
        page.assets.update({u.asset: lib.assets[u.asset] for u in page.draft().usages if u.asset in lib.assets})
        # A different document (including a Save As copy) can have matching
        # output IDs. Preserve the aliases, but require an explicit Rebind.
        page.bindings = tuple(replace(b, target="") for b in page.bindings)
        page.uid = page.owner = None
        page.original = replace(page.original, source="", bindings=())
        page.apply_action.setText("Add to Tree")

    def label(self, page):
        title = page.original.name + (" *" if page.pending else "")
        if sum(e.original.name == page.original.name for e in self.pages.values()) > 1:
            title += f" ({self.title(page.owner)} · {-page.page_key})"
        self.w.workspace.set_title(page.page_key, title, escape(self.title(page.owner)), page_icon=tree.icon(tree.DOCS[1]))
        if page == self.active_editor:
            self.w.setWindowTitle("WATCAD — " + title)
        if self.popped(page):
            self.popout.setWindowTitle("Markdown — " + title)

    def changed(self, page):
        if page in self.pages.values():
            self.w.manager.update_titles()
            self.label(page)
            if self.dialogs:
                self.debounce.start()

    def activate_owner(self, owner):
        ws = self.workspace(owner)
        if not ws or not self.w.activate_document(ws.key):
            return False
        if ws.simulation:
            if owner is ws.simulation.doc and not ws.simulation.active:
                ws.simulation.enter()
            elif owner is ws.history and ws.simulation.active:
                ws.simulation.leave()
        return self.w.manager.active_document is owner

    def activate(self, key):
        if not self.w.can_switch():
            self.w._switch_blocked()
            return False
        page = self.pages[key]
        if self.popped(page):
            if self.popout.isVisible() and self.w.workspace.current != key:
                self.popout.raise_()
                self.popout.activateWindow()
                return True
            self.dock(page)
        if self.w.manager.active:
            self.w.manager.active.suspend()
            self.w.manager.active = None
        self.w.workspace.activate(key)
        self.w.rebuild_warning.display(None)
        self.w.work_object.clear()
        self.w.selection_label.clear()
        self.w._set_busy(False)
        self.w.update_title()
        self.sync_actions()
        self.w.statusBar().showMessage("Markdown Document")
        return True

    def popped(self, page):
        return bool(self.popout and self.popout.centralWidget() is page)

    def dock(self, page):
        self.popout.hide()
        self.popout.takeCentralWidget()
        window = self.w.workspace.windows[page.page_key]
        old = window.widget()
        window.setWidget(page)
        old.deleteLater()
        page.pop.setText("Pop Out")
        page.show()

    def toggle_pop(self, page):
        if self.popped(page):
            self.dock(page)
            self.activate(page.page_key)
            return
        if not self.popout:
            self.popout = PopOut(self)
        if other := self.popout.centralWidget():
            self.dock(other)
        window = self.w.workspace.windows[page.page_key]
        page.setParent(None)
        from PySide6.QtWidgets import QPushButton
        placeholder = QPushButton("Dock Markdown Document")
        placeholder.clicked.connect(lambda: self.activate(page.page_key))
        window.setWidget(placeholder)
        self.popout.setCentralWidget(page)
        page.pop.setText("Dock")
        self.label(page)
        self.popout.show()
        page.show()
        if page.owner:
            self.activate_owner(page.owner)

    def open(self, uid=None, *, owner=None):
        from .editor import Editor
        owner = owner or self.owner
        if not self.w.can_switch():
            return
        page = next((e for e in self.editors(owner) if uid and uid == e.uid), None)
        if not page:
            entry = self.document(owner).reports.items.get(uid) if uid else None
            if uid and (not entry or entry.kind != "document"):
                return
            page = Editor(self, owner, entry)
            key = page.page_key = next(self.w.scripts._keys)
            self.pages[key] = page
            self.w.workspace.add_document(key, page, page.original.name, "")
        self.activate(page.page_key)
        return page

    def new_temporary(self):
        return self.open()

    def close(self, key):
        page = self.pages[key]
        if self.w.can_switch() and page.resolve_changes():
            self.remove(page)

    def remove(self, page, *, restore=True):
        self._close_manager(id(page))
        dlg = self.dialogs.get(id(page.owner))
        if dlg and dlg.page is page:
            dlg.page = None
        active = self.active_editor is page
        if self.popped(page):
            self.dock(page)
        del self.pages[page.page_key]
        page.timer.stop()
        self.w.workspace.remove_document(page.page_key)
        if restore and active:
            if not self.activate_owner(page.owner):
                keys = list(self.w.workspace.windows)
                if keys:
                    self.w.activate_document(keys[-1])
                else:
                    self.w._set_busy(False)
        self.w.update_title()

    def confirm_temporary(self):
        return all(e.resolve_changes() for e in list(self.pages.values()) if not e.uid)

    def flush(self, *owners):
        self.flushing = True
        try:
            return all(self.apply(e) for e in self.pending(*owners))
        finally:
            self.flushing = False

    def commit(self, owner, lib, label="Edit Markdown", select=(), *, reload=False):
        if not self.editable(owner) or not (self.flushing or self.w.can_switch()):
            return False
        try:
            changed = owner.commit_reports(lib, label)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self.w, "Markdown", str(error))
            return False
        if reload:
            for page in self.editors(owner):
                if page.uid in lib.items:
                    page.load(lib.items[page.uid])
        if changed:
            self.w.scripts._changed(owner, select, saving=self.flushing)
        self.changed_titles(owner)
        return True

    def changed_titles(self, owner):
        self.w.manager.update_titles()
        for e in self.editors(owner):
            self.label(e)

    def apply(self, page):
        if not page.uid:
            return self.new_document(page)
        if not page.pending:
            return True
        library = page.library()
        old = library.items.get(page.uid)
        if not old or (old.source, old.bindings) != (page.original.source, page.original.bindings):
            page.warning("The report changed. Export your draft or reopen the stored version.")
            return False
        draft = page.draft()
        library.edit(page.uid, source=draft.source, usages=draft.usages, bindings=draft.bindings)
        if not self.commit(page.owner, library):
            return False
        page.load(library.items[page.uid])
        self.changed_titles(page.owner)
        return True

    def target(self, owner):
        keys = self.w.scripts.keys(owner)
        if not keys:
            return ROOT
        if len(keys) == 1:
            if keys[0][0] == tree.DOCS[1]:
                return self.document(owner).reports.items[keys[0][1]].parent
            return tree.anchor(keys[0])

    def choose_folder(self, lib, parent):
        if parent[0] == "folder":
            return parent
        children = lib.children(parent)
        if not children:
            return "folder", lib.add_folder(parent)
        if len(children) == 1:
            return "folder", children[0].uid
        names = [e.name for e in children]
        answer, ok = QInputDialog.getItem(self.w, "Markdown Documents", "Folder", names, editable=False)
        return ("folder", children[names.index(answer)].uid) if ok else None

    def new_folder(self):
        return self.new_document(folder=True)

    def new_document(self, page=None, *, folder=False):
        owner = page.owner if page else self.owner
        if not owner and page:
            choices = []
            for ws in self.w.documents.values():
                choices.append(ws.history)
                if ws.simulation and not ws.simulation.missing:
                    choices.append(ws.simulation.doc)
            if not choices:
                page.warning("Create or open a CAD document first.")
                return False
            labels = [f"{i+1}. {self.title(o)}" for i, o in enumerate(choices)]
            answer, ok = QInputDialog.getItem(page, "Add to Tree", "Document", labels, editable=False)
            if not ok:
                return False
            owner = choices[labels.index(answer)]
        if not self.editable(owner) or not self.w.can_switch():
            return False
        parent = self.target(owner) or ROOT
        kind = "Markdown Documents" if folder else "Markdown Document"
        locations = list(tree.places(self.w.scripts.widgets(owner)[1]))
        dialog = MetadataDialog(page or self.w, "folder" if folder else "script", kind,
                                locations=locations, parent=parent)
        dialog.setWindowTitle(kind)
        if not dialog.exec():
            dialog.deleteLater()
            return False
        dialog.deleteLater()
        library = self.document(owner).reports.copy()
        parent = dialog.location.currentData()
        name, description = dialog.name.text(), dialog.description.toPlainText()
        try:
            if folder:
                uid = library.add_folder(parent, name, description)
            else:
                target = self.choose_folder(library, parent)
                if not target:
                    return False
                draft = library.attach_images(page.draft(), page.assets) if page else None
                uid = library.add_document(target[1], name, draft.source if draft else "", description,
                                           bindings=draft.bindings if draft else (), usages=draft.usages if draft else ())
            if not self.commit(owner, library, "Create " + kind, [uid]):
                return False
        except ValueError as exc:
            QMessageBox.warning(page or self.w, "Markdown", str(exc))
            return False
        if not folder:
            if not page:
                return self.open(uid, owner=owner)
            self._close_manager(id(page))
            page.owner = owner
            page.load(library.items[uid])
            self.changed(page)
        return True

    def keys(self):
        return self.w.scripts.keys()

    def selected(self):
        return any(k[0] in tree.KINDS for k in self.keys())

    def refresh_clipboard(self, commands):
        keys = self.keys()
        ready = self.w.can_switch() and self.editable(self.w.manager.active_document)
        if self.selected():
            commands.copy_action.setEnabled(self.w.can_switch() and all(k[0] in tree.DOCS for k in keys))
            commands.paste_action.setEnabled(False)
            commands.special_action.setEnabled(False)
            self.w.delete_action.setEnabled(ready and all(k[0] in (*tree.DOCS, "capture") for k in keys))
        if self.clip:
            commands.paste_action.setEnabled(bool(ready and self.target(self.owner)))
            commands.special_action.setEnabled(False)

    def copy(self, *, cut=False):
        owner, keys = self.owner, self.keys()
        if not self.w.can_switch() or not keys or not all(k[0] in tree.DOCS for k in keys) or not self.flush(owner):
            return
        lib = self.document(owner).reports
        ids = lib.roots([k[1] for k in keys])
        if cut and not self.delete(confirm=False):
            return
        self.clip = (ref(owner), lib.copy(), ids)
        cmd = self.w.body_commands
        cmd.script_clip = cmd.source = cmd.clipboard = cmd.elements = cmd.component = None
        cmd.refresh()

    def paste(self, *, duplicate=False):
        owner = self.owner
        if not owner or not self.w.can_switch():
            return
        lib = self.document(owner).reports.copy()
        if duplicate:
            keys = self.keys()
            if not keys or not all(k[0] in tree.DOCS for k in keys) or not self.flush(owner):
                return
            other = self.document(owner).reports
            ids = other.roots([k[1] for k in keys])
            lib = other.copy()
            same, parent = True, other.items[ids[0]].parent
        elif self.clip:
            previous, other, ids = self.clip
            same, parent = previous() is owner, self.target(owner)
        else:
            return
        if not parent:
            return
        if parent[0] != "folder" and any(other.items[u].kind == "document" for u in ids):
            parent = self.choose_folder(lib, parent)
        if parent:
            try:
                added = lib.paste(other, ids, parent, same=same)
            except ValueError as exc:
                QMessageBox.warning(self.w, "Paste Markdown", str(exc))
                return False
            return self.commit(owner, lib, "Paste Markdown", added)

    def delete(self, *, confirm=True):
        keys, owner = self.keys(), self.owner
        if not keys or any(k[0] not in (*tree.DOCS, "capture") for k in keys):
            return False
        lib = self.document(owner).reports.copy()
        ids = [key[1] for key in keys if key[0] in tree.DOCS]
        branch = list(lib.branch(ids))
        if confirm and QMessageBox.question(self.w, "Delete", f"Delete {len(branch)+len(keys)-len(ids)} "
                                            "item(s), including any unsaved edits?") != QMessageBox.Yes:
            return False
        lib.remove(ids)
        for k in keys:
            if k[0] == "capture":
                asset = lib.captures.pop(k[1]).asset
                if not (any(u.asset == asset for e in lib.items.values() for u in e.usages)
                        or any(u.asset == asset for p in self.editors(owner) for u in p.draft().usages)):
                    lib.assets.pop(asset, None)
        for page in self.editors(owner):
            if page.uid and page.uid not in lib.items:
                page.load(page.original)
        return self.commit(owner, lib, "Delete Markdown or Capture")

    def move(self, keys, parent, before):
        if not parent or not all(k[0] in tree.DOCS for k in keys):
            return
        lib = self.document(self.owner).reports.copy()
        ids = [k[1] for k in keys]
        try:
            lib.move(ids, parent, before)
            self.commit(self.owner, lib, "Move Markdown", ids)
        except (KeyError, ValueError) as exc:
            self.w.statusBar().showMessage(str(exc))

    def properties(self):
        keys = self.keys()
        if len(keys) != 1:
            return
        kind, uid = keys[0][:2]
        if kind == "capture":
            return self.capture(uid=uid)
        if kind not in tree.DOCS:
            return
        library = self.document(self.owner).reports.copy()
        e = library.items[uid]
        dialog = MetadataDialog(self.w, "script" if e.kind == "document" else "folder", e.name, entry=e)
        dialog.setWindowTitle("Markdown Properties")
        if dialog.exec():
            try:
                library.edit(uid, name=dialog.name.text(), description=dialog.description.toPlainText())
                self.commit(self.owner, library, "Edit Markdown Properties", [uid])
            except ValueError as exc:
                QMessageBox.warning(self.w, "Markdown", str(exc))
        dialog.deleteLater()

    def edit(self, kind, uid):
        if kind not in tree.KINDS:
            return False
        if kind == "markdown_document":
            self.open(uid)
        elif kind == "capture":
            self.capture(uid=uid)
        elif self.w.active_product:
            row = self.w.active_product.items.get((kind, uid))
            if row:
                row.setExpanded(not row.isExpanded())
        return True

    def key(self, event):
        if not self.selected():
            return False
        if event.matches(QKeySequence.Cut):
            self.copy(cut=True)
        elif event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            if not event.isAutoRepeat():
                self.delete()
        elif event.key() == Qt.Key_F2:
            self.properties()
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter) and len(self.keys()) == 1:
            self.edit(*self.keys()[0][:2])
        else:
            return False
        return True

    def menu(self, menu, keys):
        reserved = any(k[0] in tree.KINDS for k in keys)
        if not keys:
            return False
        single = len(keys) == 1
        kind, uid = keys[0][:2]
        can_edit = self.editable(self.owner) and self.w.can_switch()
        commands = self.w.body_commands
        if single and kind in ("markdown_document", "capture"):
            menu.addAction("Open", lambda: self.edit(kind, uid))
            if kind == "markdown_document":
                menu.addAction("Edit", lambda: self.open(uid).edit_mode())
            if can_edit:
                menu.addAction("Properties…", self.properties)
        if reserved and all(k[0] in tree.DOCS for k in keys):
            menu.addAction(commands.copy_action)
            if can_edit:
                menu.addAction("Cut", lambda: self.copy(cut=True))
                if single:
                    menu.addAction("Duplicate", lambda: self.paste(duplicate=True))
                    menu.addAction("Rename…", self.properties)
        if can_edit and single and (tree.anchor(keys[0]) or kind == tree.DOCS[1]):
            menu.addSeparator()
            menu.addActions(self.actions)
            if self.clip and commands.paste_action not in menu.actions():
                menu.addAction(commands.paste_action)
        if single and kind in (*tree.KINDS, "part", "root", "node"):
            menu.addAction(self.manager)
        if single and kind in ("captures", "capture"):
            menu.addAction(self.camera)
        if single and can_edit and kind in ("markdown_document", "capture", "script", "script_output",
                                            "case", "spec", "results", "mesh", "field", "quality"):
            menu.addAction("Local Update", lambda: self.update.local(keys[0]))
        if can_edit and reserved and all(k[0] in (*tree.DOCS, "capture") for k in keys):
            menu.addAction(self.w.delete_action)
        return reserved

    def _close_manager(self, key):
        dialog = self.dialogs.pop(key, None)
        if dialog:
            dialog.close()
            dialog.deleteLater()

    def assets(self, page=None):
        from .asset_manager import AssetManager
        page = page or self.active_editor
        owner = page.owner if page else self.owner
        if not owner and not page:
            return
        temporary = page if page and not page.uid else None
        key = id(temporary or owner)
        if key in self.dialogs:
            dlg = self.dialogs[key]
            dlg.page = page
            dlg.refresh()
            dlg.show()
            dlg.raise_()
            return

        def library():
            if temporary:
                # A scratch tab has no authority to replace the owner's assets.
                lib = Library(assets=temporary.assets.copy())
                e = temporary.draft()
                lib.items[e.uid] = e
                return lib
            lib = self.document(owner).reports.copy()
            for draft in self.pending(owner):
                entry = draft.draft()
                lib.assets.update(draft.assets)
                lib.edit(entry.uid, source=entry.source, bindings=entry.bindings, usages=entry.usages)
            return lib

        def commit(lib, label):
            deleted = {k: a for k, a in dlg.snapshot.assets.items() if k not in lib.assets}
            if temporary:
                item = lib.items[temporary.original.uid]
                temporary.retain_deleted_images(deleted)
                temporary.assets = lib.assets.copy()
                temporary.usages = item.usages
                if temporary.code.toPlainText() != item.source:
                    temporary.code.setPlainText(item.source)
                temporary.changed()
                return
            pending = self.pending(owner)
            if pending:
                for draft in pending:
                    stored = self.document(owner).reports.items.get(draft.uid)
                    if not stored or (stored.source, stored.bindings) != (draft.original.source, draft.original.bindings):
                        raise ValueError("A report changed. Review its draft before modifying shared images.")
                prompt = QMessageBox(dlg)
                prompt.setWindowTitle("Apply Pending Reports")
                prompt.setTextFormat(Qt.PlainText)
                prompt.setText(f"Apply changes to {len(pending)} report(s) with this image operation?")
                prompt.setDetailedText("\n".join(p.original.name for p in pending))
                prompt.setStandardButtons(QMessageBox.Apply | QMessageBox.Cancel)
                prompt.setDefaultButton(QMessageBox.Cancel)
                if prompt.exec() != QMessageBox.Apply:
                    return
            if not self.commit(owner, lib, label, reload=True):
                raise ValueError("Complete the active command and try again.")
            if deleted:
                for editor in self.editors(owner):
                    editor.retain_deleted_images(deleted)

        def insert(uid):
            target = dlg.page
            if target not in self.pages.values():
                choices = self.editors(owner)
                if len(choices) > 1:
                    titles = [self.w.workspace.windows[e.page_key].windowTitle() for e in choices]
                    choice, ok = QInputDialog.getItem(dlg, "Insert Image", "Document", titles, editable=False)
                    if not ok:
                        return
                    target = choices[titles.index(choice)]
                else:
                    target = choices[0] if choices else self.open(owner=owner)
            if target and self.activate(target.page_key):
                lib = library()
                if not target.uid and not temporary:
                    # An independent scratch copy must survive a closed owner and
                    # cannot rewrite the source on a later Add to Tree.
                    a = lib.assets[uid]
                    uid = lib.add_asset(a.name, a.mime, a.width, a.height, bytes(a.blob), a.source)
                target.insert_assets([uid], lib)

        def jump(doc_id, use_id):
            from .library import usage_spans
            dest = temporary if temporary and doc_id == temporary.original.uid else self.open(doc_id, owner=owner)
            if not dest:
                return
            self.activate(dest.page_key)
            dest.edit_mode()
            entry = dest.draft()
            use = next((u for u in entry.usages if u.uid == use_id), None)
            if use:
                spans = usage_spans(entry.source)
                index = entry.usages.index(use)
                if index >= len(spans) or spans[index][0] < 0:
                    dest.warning("This image location could not be identified in the source.")
                    return
                start, end = spans[index]
                cursor = QTextCursor(dest.code.document())
                # QTextCursor counts UTF-16 code units, not Python code points.
                cursor.setPosition(len(entry.source[:start].encode("utf-16-le")) // 2)
                cursor.setPosition(len(entry.source[:end].encode("utf-16-le")) // 2, QTextCursor.KeepAnchor)
                dest.code.setTextCursor(cursor)
                dest.code.centerCursor()

        def figures():
            if owner:
                for e in self.document(owner).scripts.items.values():
                    if e.keep_results and e.result:
                        for i, plot in enumerate(e.result.plots):
                            yield f"{e.name} · Figure {i + 1}", partial(figure_png, plot), e.uid

        title = self.title(owner)
        if temporary:
            title = temporary.original.name + " (temporary)"
        dlg = AssetManager(self.w, library, commit, insert, jump, figures, owner_name=title)
        dlg.owner, dlg.page, dlg.temporary = owner, page, temporary
        self.dialogs[key] = dlg
        dlg.show()

    def capture(self, page=None, uid=None):
        from .capture_panel import create
        page = page or self.active_editor
        owner = page.owner if page else self.owner
        if self.activate_owner(owner):
            create(self, owner, page, uid)

    def recapture(self, owner, uid, done):
        from .capture_panel import recapture
        recapture(self, owner, uid, done)
