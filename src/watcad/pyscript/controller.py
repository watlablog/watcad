"""Window-wide Python Scripts commands. Files and part revisions never identify a live editor."""

from dataclasses import replace
from weakref import ref as weakref

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog, QMessageBox

from .binding import Binding, analysis_of
from .library import ROOT, owners
from .records import remap
from .references import record_key
from .snapshot import Snapshot
from .tabs import ScriptTabs
from .tree import TABS, KINDS, ROLE, MetadataDialog, anchor_from_key, icon, places, redraw


def _document(owner):
    return getattr(owner, "document", owner)


class ScriptController(ScriptTabs):
    def __init__(self, window):
        super().__init__(window)
        self.flushing = False
        self.applying = False
        self.actions = []
        for kind, label, callback in (("folder", "Python Scripts", self.new_folder),
                                      ("script", "Python Script", self.new_script)):
            action = window._action(label, callback)
            action.setIcon(icon(kind))
            self.actions.append(action)

    @property
    def owner(self):
        return getattr(self.w.manager, "active_document", None)

    @property
    def editor(self):
        return getattr(self.w, "script_editor", None)

    def workspace(self, owner):
        if owner is None:
            return None
        for ws in self.w.documents.values():
            if owner is ws.history or ((tab := analysis_of(ws)) and owner is tab.doc):
                return ws

    def widgets(self, owner):
        ws = self.workspace(owner)
        if owner is ws.history:
            return ws.tree, ws.items
        tree = analysis_of(ws).tree
        return tree, tree.rows

    def _editable(self, owner):
        ws = self.workspace(owner)
        # Removing the last solid only blocks simulation operations. Its
        # scripts are still editable, including drafts waiting for CAD Save.
        return bool(ws and (owner is ws.history or not analysis_of(ws).missing))

    def can_edit(self):
        return bool(self.owner and self.w.can_switch() and self._editable(self.owner))

    def can_add(self, editor=None):
        owner = self.context(editor) if editor else self.owner
        return bool(owner and self._editable(owner) and self.w.can_switch())

    def pending(self, *owners):
        return tuple(e for e in self.editors() if e.binding and e.pending
                     and any(owner is e.binding.owner for owner in owners))

    def flush(self, *owners):
        # A document may have many buffers. Apply only the confirmed save set.
        self.flushing = True
        try:
            return all(editor.apply() for editor in self.pending(*owners))
        finally:
            self.flushing = False

    def snapshot(self, owner, references=(), *, numerical=False):
        ws = self.workspace(owner)
        if ws is None:
            return Snapshot({}, references)
        history = None if owner is ws.history else ws.history
        catalog = getattr(ws, "catalog", None)
        if catalog is not None:
            # The registered editor also runs while a linked Part's tab is active.
            # Observe newer generations without performing an assembly Update.
            catalog.watch(self.w.documents.values())
        cache = getattr(self, "_snapshots", None)
        if cache is None or numerical:
            return Snapshot.capture(owner, references, history=history, catalog=catalog, numerical=numerical)
        if id(owner) not in cache:
            cache[id(owner)] = Snapshot.capture(owner, (), history=history, catalog=catalog, numerical=False)
        return replace(cache[id(owner)], references=references)

    def saved_links(self, owner):
        """Only the successful Save transaction may redirect a live editor's references."""
        for editor in self.editors_for(owner):
            self._redirect_editor(editor, owner)

    def _redirect_editor(self, editor, owner):
        binding = editor.binding
        entry = _document(owner).scripts.items.get(binding.uid)
        if (entry and entry.source == binding.source and entry.revision == binding.revision
                and entry.references != binding.references and editor.references.items == binding.references):
            editor.binding = replace(binding, references=entry.references)
            editor.references.load(entry.references, {})
            editor.policy.registered(editor.binding)

    def tree_snapshot(self, tree):
        for ws in self.w.documents.values():
            if tree is ws.tree:
                return self.snapshot(ws.history)
            if (tab := analysis_of(ws)) and tree is tab.tree:
                return self.snapshot(tab.doc)
        return Snapshot()

    def _binding(self, owner, uid):
        entry = _document(owner).scripts.items[uid]
        location = dict(places(self.widgets(owner)[1])).get(entry.parent, "")
        return Binding(owner, uid, entry.parent, entry.name, entry.description,
                       revision=entry.revision, source=entry.source, location=location,
                       editable=self._editable(owner), references=entry.references,
                       keep_results=entry.keep_results, result=entry.result)

    def sync(self):
        """Refresh all page bindings and unopened tree results after CAD changes."""
        if self.applying or self._syncing_pages:
            return
        self._syncing_pages = True
        try:
            self._snapshots = {}
            for editor in self.editors():
                self._sync_page(editor)
            for ws in self.w.documents.values():
                self._refresh_owner(ws.history, draft_only=False)
                if tab := analysis_of(ws):
                    self._refresh_owner(tab.doc, draft_only=False)
            for editor in self.editors():
                self._label(editor)
            if reports := vars(self.w).get("reports"):
                reports.sync()
        finally:
            self._snapshots = None
            self._syncing_pages = False

    def _sync_page(self, editor):
        b = editor.binding
        if b:
            removed = not self.workspace(b.owner)
            if removed or b.uid not in _document(b.owner).scripts.items:
                if editor.runner.running or (not removed and editor.pending):
                    editor.detach()
                else:
                    self._remove_page(editor, restore=False)
                    return
            else:
                editor.sync_binding(self._binding(b.owner, b.uid))
        editor.refresh_documents()
        if not editor.binding:
            editor.refresh_inputs()
        editor.refresh_folder()

    def _changed(self, owner, select=(), *, saving=False):
        ws = self.workspace(owner)
        doc = _document(owner)
        if owner is ws.history:
            if hasattr(doc, "bodies"):
                ws.sketch_display.preserve_visibility(owner)
            else:
                ws.scene_doc = doc
        tree, rows = self.widgets(owner)
        active = self.owner is owner and not saving
        redraw(self.w, tree, rows, doc, select if active and not self.flushing else ())
        if active and not self.flushing:
            if hasattr(doc, "bodies"):
                ws.part_tree.explicit_selection()
                ws.part_tree.sync_selection()
            elif hasattr(doc, "nodes"):
                tree._selected()
            self.w._set_busy(False)
        self.w.update_title()

    def _warn(self, error):
        editor = self.editor
        QMessageBox.warning(editor if editor and editor.isVisible() else self.w, "Python Scripts", str(error))

    def apply(self, editor):
        b = editor.binding
        if not self._editable(b.owner) or not (self.flushing or self.w.can_switch()):
            self._warn("Finish the current CAD command and make sure the target is editable before applying.")
            return False
        source = editor.code.toPlainText()
        library = _document(b.owner).scripts.copy()
        uid = b.uid
        settings = dict(references=editor.references.items, keep_results=editor.keep.isChecked())
        if settings["keep_results"] and (not uid or not b.keep_results):
            saved = editor.transferable()
            if saved is not None:
                settings["result"] = saved
        self.applying = True
        try:
            if uid:
                if (uid not in library.items or library.items[uid].source != b.source
                        or library.items[uid].references != b.references):
                    raise ValueError("The original script has changed. Reopen it or export your current code.")
                library.edit(uid, source=source, **settings)
            else:
                if not source.strip():
                    return True
                folder = (b.parent[1] if b.parent[0] == "folder" else
                          library.add_folder(b.parent, b.folder_name or "Python Scripts"))
                uid = library.add_script(folder, b.name, source, b.description, **settings)
            changed = b.owner.commit_scripts(library)
            if changed:
                self._changed(b.owner, [uid])
            editor.binding = self._binding(b.owner, uid)
            return True
        except ValueError as exc:
            self._warn(exc)
            return False
        finally:
            self.applying = False

    def retain(self, editor, saved):
        """Commit only to the same script. Closing a tab cannot redirect a running worker."""
        b = editor.binding
        if not b or not b.uid or not b.keep_results or not self._editable(b.owner):
            return
        library = _document(b.owner).scripts.copy()
        entry = library.items.get(b.uid)
        if (not entry or not entry.keep_results or entry.source != b.source
                or entry.references != b.references):
            return
        if not self.w.can_switch():
            editor.deferred = saved
            return
        self.applying = True
        try:
            library.edit(b.uid, result=saved)
            if b.owner.commit_scripts(library):
                self._changed(b.owner)
            editor.binding = self._binding(b.owner, b.uid)
        except ValueError as exc:
            editor._write(f"Could not keep the script result. {exc}\n", True)
        finally:
            self.applying = False

    def save(self, editor):
        ws = self.workspace(editor.binding.owner)
        if not ws or not self.w.can_switch():
            self._warn("Finish the current CAD command before saving the registered document.")
            return
        self.w.files.save(workspace=ws)

    def history_step(self, redo):
        owner = self.owner
        if not owner or not self.w.can_switch() or not owner.scripts_only_step(redo):
            return False
        if not self._editable(owner):
            return True
        if reports := vars(self.w).get("reports"):
            before = _document(owner).reports
            for page in reports.pending(owner):
                if not page.resolve_changes() or before != _document(owner).reports:
                    return True
        if pending := self.pending(owner):
            before = _document(owner).scripts
            if not all(editor.resolve_changes() for editor in pending):
                return True
            # Applying the pending buffer is a new history step. Don't undo it
            # (or consume a different redo target) in the same action.
            if before != _document(owner).scripts or not owner.scripts_only_step(redo):
                return True
        if (owner.redo if redo else owner.undo)():
            self._changed(owner)
        return True

    def keys(self, owner=None):
        owner = owner if owner is not None else self.owner
        if owner:
            return [row.data(0, ROLE) for row in self.widgets(owner)[0].selectedItems()]
        return []

    def selected(self):
        return any(k[0] in KINDS for k in self.keys())

    def _target(self, owner=None):
        owner = owner if owner is not None else self.owner
        keys = self.keys(owner)
        if len(keys) != 1:
            return ROOT if not keys else None
        parent = anchor_from_key(keys[0])
        if parent and parent[0] == "script":
            return _document(owner).scripts.items[parent[1]].parent
        return parent

    def _folder(self, library, parent):
        if parent[0] == "folder":
            return parent
        existing = library.children(parent)
        if not existing:
            return parent  # create the default folder with the script in one transaction
        if len(existing) == 1:
            return "folder", existing[0].uid
        choices = {e.name: e.uid for e in existing}
        name, ok = QInputDialog.getItem(self.w, "Python Scripts", "Choose a folder", list(choices), 0, False)
        return ("folder", choices[name]) if ok else None

    def _new(self, kind, editor=None):
        if not self.can_add(editor):
            return
        owner = self.context(editor) if editor else self.owner
        library = _document(owner).scripts
        parent = self._target(owner) or ROOT
        locations = list(places(self.widgets(owner)[1]))
        default = "Python Scripts" if kind == "folder" else "Script"
        dialog = MetadataDialog(self.w, kind, library.unique(parent, default), locations=locations, parent=parent)
        accepted = dialog.exec()
        dialog.deleteLater()
        if not accepted or not self.can_add(editor) or (self.context(editor) if editor else self.owner) is not owner:
            return
        parent = dialog.location.currentData()
        name = dialog.name.text().strip()
        description = dialog.description.toPlainText()
        library = _document(owner).scripts.copy()
        try:
            if kind == "folder":
                uid = library.add_folder(parent, name)
                self._commit(library, [uid])
                return
            parent = self._folder(library, parent)
            if not parent:
                return
            location = dict(locations)[parent]
            folder = None
            if parent[0] != "folder":
                folder = "Python Scripts"
                location += " / " + folder
            return Binding(owner, None, parent, library.unique(parent, name),
                           description, folder_name=folder, location=location)
        except ValueError as exc:
            self._warn(exc)

    def new_folder(self):
        self._new("folder")

    def destination(self, editor=None):
        return self._new("script", editor)

    def new_script(self):
        if not (b := self.destination()):
            return
        library = _document(b.owner).scripts.copy()
        try:
            folder = b.parent[1] if b.parent[0] == "folder" else library.add_folder(b.parent, b.folder_name)
            uid = library.add_script(folder, b.name, "", b.description)
        except ValueError as error:
            self._warn(error)
            return
        if self._commit(library, [uid]):
            return self.open(uid, created=True)

    def open(self, uid, tab=None, *, created=False):
        owner = self.owner or (self.active_editor and self.context(self.active_editor))
        if not owner or not self.w.can_switch() or uid not in _document(owner).scripts.items:
            return
        editor = next((e for e in self.editors_for(owner) if e.binding.uid == uid), None)
        if editor is None:
            editor = self._make_editor()
            if not editor:
                return
            binding = self._binding(owner, uid)
            if created:
                editor.policy.registered(binding)
            editor.open_binding(binding)
            self.adopt(editor)
        self.show(editor, output=tab == "output")
        return editor

    def candidates(self, owner):
        return [e for e in self.editors() if self.context(e) is owner and not e.code.isReadOnly()
                and not e.runner.running]

    def insert_reference(self, key, action="reference", *, editor=None):
        owner = self.context(editor) if editor else self.owner
        if not owner or not self.w.can_switch():
            return
        candidates = self.candidates(owner)
        if editor is None and len(candidates) > 1:
            names = [self.w.workspace.windows[e.page_key].windowTitle() for e in candidates]
            name, ok = QInputDialog.getItem(self.w, "Python Reference", "Insert into", names, 0, False)
            if not ok:
                return
            editor = candidates[names.index(name)]
        if editor is None:
            editor = candidates[0] if candidates else self.new_temporary(owner)
        if editor and editor in self.candidates(owner):
            self.show(editor)
            editor.references.choose(key, action=action)

    def _commit(self, library, select=()):
        try:
            if self.can_edit() and self.owner.commit_scripts(library):
                self._changed(self.owner, select)
                return True
        except ValueError as error:
            self._warn(error)
        return False

    def properties(self):
        keys = self.keys()
        if not self.can_edit() or len(keys) != 1 or keys[0][0] not in KINDS:
            return
        library = _document(self.owner).scripts.copy()
        entry = library.items[keys[0][1]]
        dialog = MetadataDialog(self.w, entry.kind, entry.name, entry=entry)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted:
            try:
                library.edit(entry.uid, name=dialog.name.text(), description=dialog.description.toPlainText())
                self._commit(library, [entry.uid])
            except ValueError as exc:
                self._warn(exc)

    def delete(self):
        keys = self.keys()
        if not self.can_edit() or not keys or not all(k[0] in KINDS for k in keys):
            return
        ids = [k[1] for k in keys]
        library = _document(self.owner).scripts
        entries = list(library.branch(ids))
        for editor in self.pending(self.owner):
            b = editor.binding
            if any(e.uid in (b.uid, b.parent[1]) for e in entries):
                if not editor.resolve_changes():
                    return
                library = _document(self.owner).scripts
                entries = list(library.branch(ids))
        if len(entries) > len(library.roots(ids)):
            names = [e.name for e in entries if e.kind == "script"]
            box = QMessageBox(QMessageBox.Icon.Question, "Delete Python Scripts", "", parent=self.w)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(f"Delete the selected folders and {len(names)} scripts?")
            box.setInformativeText("\n".join(names[:10]))
            if len(names) > 10:
                box.setDetailedText("\n".join(names))
            remove = box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is not remove:
                return
        updated = library.copy()
        updated.remove(ids)
        self._commit(updated)

    def move(self, keys, parent, before=None):
        if not self.can_edit() or not keys or any(k[0] not in KINDS for k in keys):
            return False
        library = _document(self.owner).scripts.copy()
        ids = [k[1] for k in keys]
        if not parent or any(uid not in library.items for uid in ids):
            return False
        try:
            library.move(ids, parent, before)
            return self._commit(library, ids)
        except ValueError as exc:
            self.w.statusBar().showMessage(str(exc))
            return False

    def copy(self, commands):
        keys = self.keys()
        if not keys or not all(k[0] in KINDS for k in keys) or not self.w.can_switch():
            return
        library = _document(self.owner).scripts
        self._copied_from = weakref(self.owner)
        commands.script_clip = tuple(library.branch([k[1] for k in keys]))
        commands.clipboard = commands.source = commands.elements = commands.component = None
        commands.refresh()
        self.w.statusBar().showMessage("Python Scripts copied. Choose a destination and paste.")

    def paste(self, entries):
        if not self.can_edit() or not (parent := self._target()):
            return
        library = _document(self.owner).scripts.copy()
        folders = {e.uid for e in entries if e.kind == "folder"}
        if any(e.kind == "script" and e.parent[1] not in folders for e in entries):
            parent = self._folder(library, parent)
            if not parent:
                return
            if parent[0] != "folder":
                parent = ("folder", library.add_folder(parent))
        try:
            same = getattr(self, "_copied_from", lambda: None)() is self.owner
            added = library.paste(entries, parent, remap=lambda r: remap(r, {}, same=same))
            self._commit(library, added)
        except ValueError as exc:
            self._warn(exc)

    def refresh_clipboard(self, commands):
        keys = self.keys()
        if any(k[0] in KINDS for k in keys):
            only = all(k[0] in KINDS for k in keys)
            commands.copy_action.setEnabled(only and self.w.can_switch())
            self.w.delete_action.setEnabled(only and self.can_edit())
            commands.paste_action.setEnabled(False)
            commands.special_action.setEnabled(False)
        if commands.script_clip:
            commands.paste_action.setEnabled(self.can_edit() and self._target() is not None)
            commands.special_action.setEnabled(False)

    def menu(self, menu, keys):
        """Return True when the selection is reserved for script commands."""
        if (video := vars(self.w).get("video")) and video.menu(menu, keys):
            return True
        if (reports := vars(self.w).get("reports")) and reports.menu(menu, keys):
            return True
        if len(keys) == 1 and (target := record_key(keys[0])):
            menu.addSeparator()
            for title, action in (("Copy Python Reference", "copy"), ("Insert Python Reference", "reference"),
                                  ("Insert Property…", "property"), ("Insert Result…", "result")):
                if action != "result" or target.partition(":")[0] in ("case", "results", "probe", "path"):
                    menu.addAction(title, lambda checked=False, a=action: self.insert_reference(target, a))
        if any(k[0] in TABS for k in keys):
            if len(keys) == 1:
                menu.addAction("Open", lambda: self.open(keys[0][1], TABS[keys[0][0]]))
            return True
        script = any(k[0] in KINDS for k in keys)
        if script and not all(k[0] in KINDS for k in keys):
            return True
        commands = self.w.body_commands
        if script:
            if len(keys) == 1 and keys[0][0] == "script":
                menu.addAction(icon("script"), "Open", lambda: self.open(keys[0][1]))
            menu.addAction(commands.copy_action)
        if len(keys) == 1 and anchor_from_key(keys[0]):
            if commands.script_clip and commands.paste_action not in menu.actions():
                menu.addAction(commands.paste_action)
            if self.can_edit():
                if not menu.isEmpty():
                    menu.addSeparator()
                menu.addActions(self.actions)
        if script and self.can_edit():
            if len(keys) == 1:
                menu.addAction("Properties…", self.properties)
            menu.addAction(self.w.delete_action)
        return script

    def key(self, event):
        if (video := vars(self.w).get("video")) and video.key(event, self.keys()):
            return True
        if (reports := vars(self.w).get("reports")) and reports.key(event):
            return True
        keys = self.keys()
        if len(keys) == 1 and keys[0][0] in TABS:
            if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
                self.open(keys[0][1], TABS[keys[0][0]])
                return True
            return event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_F2)
        if not self.selected():
            return False
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if not event.isAutoRepeat():
                self.delete()
        elif key == Qt.Key.Key_F2:
            self.properties()
        elif key in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            keys = self.keys()
            if len(keys) != 1 or keys[0][0] != "script":
                return False
            self.open(keys[0][1])
        else:
            return False
        return True
