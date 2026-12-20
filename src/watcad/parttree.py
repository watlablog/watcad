"""Specification tree commands and presentation of part history."""

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QMenu, QTreeWidgetItem

from .chrome import tool_icon
from .references import feature_reference
from .repairui import isolated_inputs, describe
from .sketchdisplay import HIDDEN

ROLE = Qt.ItemDataRole.UserRole


def _row(parent, key, text, icon=None, *, isolated=False, error=False):
    item = QTreeWidgetItem(parent, [text + ("  ◇" if isolated else "")])
    item.setData(0, ROLE, key)
    if icon:
        item.setIcon(0, tool_icon(icon, error=error))
    if isolated:
        item.setToolTip(0, "Isolated reference — fixed in part coordinates.")
    return item


def _pending_rows(parent, body):
    pending = body["pending"]
    model = pending["model"]
    issues = {}
    for issue in pending["issues"]:
        issues.setdefault(issue["target"], []).append(issue)
    # Keep the original hierarchy visible, but never resolve temporary IDs
    # as live sketches or features.
    sketches = {s["id"]: s for s in model["sketches"]}
    used = set()

    def member(parent, obj, blocked=False):
        ident = obj["id"]
        key = "pending", (body["id"], ident)
        entries = issues.get(ident, ())
        item = _row(parent, key, obj["name"], obj.get("kind", "Sketch"), error=bool(entries or blocked))
        item.setToolTip(0, pending["message"] if entries else "Waiting for the body to be repaired.")
        for issue in entries:
            child = _row(item, key, "Missing " + issue["kind"].title(), "Isolated", error=True)
            child.setToolTip(0, issue["label"])
        item.setExpanded(bool(entries or blocked))
        return item

    blocked = False
    for feature in model["features"]:
        sid = feature.get("sketch_id")
        blocked |= sid in issues or feature["id"] in issues
        row = member(parent, feature, blocked)
        if sid in sketches:
            member(row, sketches[sid])
            used.add(sid)
    for sid, sketch in sketches.items():
        if sid not in used:
            member(parent, sketch)


class PartTree(QObject):
    """Only deliberate tree selections can be removed with the keyboard."""

    def __init__(self, window):
        super().__init__(window.tree)
        self.window = window
        self.tree = tree = window.tree
        self.linked = False
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tree.customContextMenuRequested.connect(self.menu)
        tree.itemSelectionChanged.connect(self.selection_changed)
        tree.itemPressed.connect(self.explicit_selection)
        self.refresh_timer = QTimer(self, singleShot=True)
        self.refresh_timer.timeout.connect(self.sync_selection)
        tree.installEventFilter(self)

    def link_rows(self, owners):
        """Show the owning rows without arming tree commands or selecting entire solids."""
        w = self.window
        keys = [key for key in dict.fromkeys(owners) if key in w.items]
        row = w.items[keys[0]] if len(keys) == 1 else None
        self.refresh_timer.stop()
        self.linked = True
        w.delete_action.setEnabled(False)
        w.body_commands.refresh()
        with QSignalBlocker(self.tree):
            self.tree.clearSelection()
            self.tree.setCurrentItem(row, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            self.tree.set_linked(keys)
            if row:
                self.tree.scrollToItem(row)

    def rebuild(self):
        w = self.window
        doc = w.history.document
        expanded = {key: item.isExpanded() for key, item in w.items.items()
                    if key[0] in ("feature", "body")}
        with QSignalBlocker(self.tree):
            self.tree.set_linked(())
            self.tree.clear()
            w.items.clear()
            root = _row(self.tree, ("part", None), doc.name)
            w.items["part", None] = root
            font = root.font(0)
            font.setBold(True)
            root.setFont(0, font)
            for plane in ("XY", "YZ", "ZX"):
                key = ("plane", plane)
                w.items[key] = _row(root, key, f"{plane} plane")
            for body in doc.bodies:
                key = ("body", body["id"])
                w.items[key] = _row(root, key, body["name"], "Body", error="pending" in body)
                if "pending" in body:
                    _pending_rows(w.items[key], body)

            def references(item, obj):
                for slot, label, value in isolated_inputs(obj):
                    key = ("isolated", slot)
                    row = _row(item, key, label, "Isolated")
                    row.setToolTip(0, describe(value) + "\nDouble-click to replace this reference.")
                    w.items.setdefault(key, row)

            def profile(parent, sketch):
                key = ("sketch", sketch["id"])
                row = _row(parent, key, sketch["name"], "Sketch", isolated=any(isolated_inputs(sketch)))
                w.items.setdefault(key, row)
                references(row, sketch)

            used = set()
            for f in doc.features:
                key = ("feature", f["id"])
                owner = f.get("body_id", 0)
                ref = feature_reference(doc, f) if "sketch_id" in f else None
                item = _row(w.items["body", owner], key, f["name"], f["kind"],
                            isolated=ref and ref["kind"] == "isolated")
                w.items[key] = item
                if owner in w.hidden_bodies:
                    item.setForeground(0, QColor(HIDDEN))
                if "sketch_id" in f:
                    profile(item, doc.sketch(f["sketch_id"]))
                    used.add(f["sketch_id"])
                references(item, f)
                item.setExpanded(expanded.get(key, False))
            for s in doc.sketches:
                if s["id"] not in used:
                    profile(w.items["body", s.get("body_id", 0)], s)
            root.setExpanded(True)
            for b in doc.bodies:
                key = ("body", b["id"])
                w.items[key].setExpanded(expanded.get(key, True))
            self.style_bodies()
        self.linked = False
        w._layout_tree()

    def style_bodies(self):
        w = self.window
        doc = w.history.document
        for b in doc.bodies:
            row = w.items["body", b["id"]]
            if "pending" in b:
                row.setToolTip(0, b["pending"]["message"] + "\nDouble-click to repair references.")
                continue
            active = b["id"] == w.active_body_id
            hidden = b["id"] in w.hidden_bodies
            font = row.font(0)
            font.setUnderline(active)
            font.setBold(active)
            row.setFont(0, font)
            row.setForeground(0, QColor(HIDDEN if hidden else "#ffffff" if active else "#edf3fa"))
            label = "Work object" if active else "Right-click to define as work object"
            row.setToolTip(0, label + (" · Hidden" if hidden else " · Visible"))
        w.work_object.setText("Work object  " + doc.body(w.active_body_id)["name"] +
                              ("  (hidden)" if w.active_body_id in w.hidden_bodies else ""))

    def keys(self):
        return list(dict.fromkeys(item.data(0, ROLE) for item in self.tree.selectedItems()))

    def deletable(self):
        keys = self.keys()
        return (not self.linked and bool(keys) and self.window.state == "Idle" and not self.window.busy
                and all(k[0] in ("body", "feature", "sketch") and k != ("body", 0) for k in keys))

    def explicit_selection(self, *_):
        if self.tree is not self.window.tree:
            return
        if self.linked:
            self.tree.set_linked(())
            self.refresh_timer.start(0)
        self.window.part_selection.forget()
        self.linked = False
        self.window.delete_action.setEnabled(self.deletable())
        self.window.body_commands.refresh()

    def selection_changed(self):
        w = self.window
        if self.tree is not w.tree or w._syncing or w.state != "Idle" or w.busy or not w.history:
            return
        self.explicit_selection()
        # Qt changes the current item and the selected rows separately.
        # Resolve the whole selection after both signals have been delivered.
        self.refresh_timer.start(0)

    def sync_selection(self):
        w = self.window
        if self.tree is not w.tree or w._syncing or w.state != "Idle" or w.busy or self.linked or not w.history:
            return
        rows = self.tree.selectedItems()
        if len(rows) < 2:
            if not rows:
                w.viewport.select(None)
            elif len(rows) == 1 and rows[0].data(0, ROLE) != w.selected_key:
                w._tree_selected(rows[0], None)
            return
        w.preselection.clear()
        w._syncing = True
        try:
            w.sketch_display.tree_selected(("multiple", None))
            w.viewport.select(None)
        finally:
            w._syncing = False
        w.selected_key = w.selected_support = None
        keys = self.keys()
        w._highlight_rows(keys)
        w.selection_label.setText(f"{len(keys)} selected")
        w._prompt()

    def menu(self, pos):
        w = self.window
        item = self.tree.itemAt(pos)
        if self.tree is not w.tree or not item or w.state not in ("Idle", "Sketcher") or w.busy:
            return
        if w.state == "Sketcher":
            key = item.data(0, ROLE)
            if key[0] in ("part", "body", "feature", "sketch"):
                menu = QMenu(self.tree)
                menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
                w.appearance.add_reset(menu, (key,))
                if menu.isEmpty():
                    menu.deleteLater()
                else:
                    menu.popup(self.tree.viewport().mapToGlobal(pos))
            return
        if not item.isSelected():
            self.tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.explicit_selection()
        keys = self.keys()
        kind, ident = key = item.data(0, ROLE)
        menu = QMenu(self.tree)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        commands = w.body_commands
        if kind == "body" and commands.copy_action.isEnabled():
            menu.addAction(commands.copy_action)
        if kind in ("part", "body"):
            paste = menu.addAction("Paste...", lambda: commands.paste(special=True, anchor=ident))
            paste.setEnabled(commands.paste_action.isEnabled())
        pending = kind == "body" and "pending" in w.history.document.body(ident)
        if len(keys) == 1:
            if pending or kind == "pending":
                owner = ident if pending else ident[0]
                menu.addAction("Repair References...", lambda: commands.repair(owner))
            elif kind == "isolated":
                menu.addAction("Replace Reference...", lambda: commands.repair(ident[0], ident))
            elif kind == "body":
                work = menu.addAction("Define In Work Object", lambda: w.define_in_work_object(ident))
                work.setEnabled(ident != w.active_body_id or ident in w.hidden_bodies)
                menu.addAction("Show" if ident in w.hidden_bodies else "Hide", lambda: w.toggle_body(ident))
            elif kind in ("feature", "sketch"):
                if kind == "sketch":
                    menu.addAction("Hide" if w.sketch_display.visible[ident] else "Show",
                                   lambda: w.sketch_display.toggle(ident))
                solid = kind == "feature" and any(f["id"] == ident and f["kind"] == "Solid"
                                                   for f in w.history.document.features)
                menu.addAction("Properties" if solid else "Edit", lambda: w._edit_item(item))
            if not pending and kind in ("body", "sketch", "feature", "plane"):
                menu.addAction("Parents/Children...", lambda: w.show_parents(key))
            if kind == "feature":
                for diagnostic in w.history.snapshot.get("rebuild_diagnostics", {}).values():
                    if ident in diagnostic.related_ids:
                        menu.addAction("Rebuild Details", lambda: w.rebuild_warning.display(diagnostic, reopen=True))
                        break
            if not pending and kind in ("body", "part"):
                menu.addAction("Properties", lambda: w.properties(ident))
        if not pending and all(k[0] in ("part", "body", "feature", "sketch") for k in keys):
            w.appearance.add_reset(menu, keys)
        if self.deletable():
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(w.delete_action)
        if menu.isEmpty():
            menu.deleteLater()
            return
        menu.popup(self.tree.viewport().mapToGlobal(pos))

    def eventFilter(self, obj, event):
        if (event.type() != QEvent.Type.KeyPress or self.tree is not self.window.tree
                or self.window.state != "Idle" or self.window.busy):
            return False
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if not event.isAutoRepeat() and self.deletable():
                self.window.delete_selected()
            return True
        if event.key() == Qt.Key.Key_Space and not event.modifiers():
            keys = self.keys()
            if not self.linked and len(keys) == 1 and keys[0][0] == "body":
                if not event.isAutoRepeat():
                    self.window.toggle_body(keys[0][1])
                return True
        return False
