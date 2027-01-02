"""Assembly specification tree with local occurrence and Python script moves."""

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QInputDialog, QMenu, QMessageBox, QTreeWidgetItem

from .assemblyicons import icon
from .assemblyrefs import make_target
from .chrome import SpecificationTree, TreeInsertion
from .geometryicons import geometry_icon
from .product import MoveConfirmation
from .references import PLANES

ROLE = Qt.ItemDataRole.UserRole


def item_key(node, path):
    return ("external", (node, tuple(path))) if path else ("node", node)


class ProductTree(SpecificationTree):
    def bind(self, ws):
        self.ws = ws
        self.can_move_sets = self._can_move
        self.move_sets = self._move
        self.setExpandsOnDoubleClick(False)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.itemSelectionChanged.connect(self._selected)
        self.itemClicked.connect(self._clicked)
        self.itemDoubleClicked.connect(self._edit)
        self.order = []

    def _draggable(self, row):
        key = self._key(row)
        if self._script_row(key):
            return self._script_draggable(key)
        return key and key[0] == "node" and key[1] != "root" and self.ws.window.can_switch()

    def _drop_site(self, pos):
        row = self.itemAt(pos)
        if row is None:
            return ("node", "root"), None
        key = self._key(row)
        if key[0] == "node":
            rect = self.visualItemRect(row)
            if key[1] != "root" and min(pos.y()-rect.top(), rect.bottom()-pos.y()) < rect.height() / 4:
                return self._gap(row, pos.y() > rect.center().y())
            if self.ws.history.document.node(key[1])["kind"] == "Internal":
                return key, None
        if key[0] == "constraints":
            return self._gap(row, False)
        return None, None

    def _can_move(self, keys, dest):
        if not keys or not self.ws.window.can_switch():
            return False
        parent = dest.parent[1] if isinstance(dest, TreeInsertion) else dest[1]
        return all(parent != i and parent not in self.ws.history.document.descendants(i) for _, i in keys)

    def _move(self, keys, dest):
        doc = self.ws.history.draft()
        ids = [i for _, i in keys]
        parent, index = (dest.parent[1], None) if isinstance(dest, TreeInsertion) else (dest[1], None)
        if isinstance(dest, TreeInsertion) and dest.before and dest.before[0] == "node":
            index = [n["id"] for n in doc.children(parent)].index(dest.before[1])
        try:
            try:
                doc.move(ids, parent, index)
            except MoveConfirmation as exc:
                if QMessageBox.question(self, "Move Components",
                        "Moving will deactivate these constraints. Continue?\n" + "\n".join(exc.affected),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                        QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                    return
                doc.move(ids, parent, index, confirm=True)
            if self.ws.commit(doc):
                self.select(keys)
        except ValueError as exc:
            self.ws.error(str(exc))

    def _row(self, parent, key, text, glyph, *, error=None, hidden=False, pending=False):
        item = QTreeWidgetItem(parent, [text])
        self.ws.items[key] = item
        item.setData(0, ROLE, key)
        item.setIcon(0, icon(glyph, error=bool(error)) if isinstance(glyph, str) else glyph)
        if error:
            item.setToolTip(0, error)
        color = "#ff897d" if error else "#96a7b9" if hidden else "#ffb553" if pending else None
        if color:
            item.setForeground(0, QColor(color))
        if key in self.expanded_keys:
            item.setExpanded(True)
        return item

    def rebuild(self):
        ws = self.ws
        doc = ws.history.document
        with QSignalBlocker(self):
            expanded = {k: row.isExpanded() for k, row in ws.items.items()}
            self.expanded_keys = {k for k, open_ in expanded.items() if open_}
            existing_groups = {i for kind, i in ws.items if kind == "constraints"}
            self.clear()
            self.order = []
            ws.items.clear()
            root = self._row(self, ("node", "root"), doc.name, "Product", error=ws.errors.get("root"))
            root.setExpanded(True)
            for (node, path), n in ws.resolved.labels.items():
                parent = item_key(node, path[:-1]) if path else ("node", n["parent"])
                source = ws.resolved.sources.get((node, path))
                name = n["name"]
                if n["kind"] != "Internal":
                    label = source.history.document.name if source else n["kind"]
                    name = f"{label} ({name})"
                error = ws.errors.get(node) if not path or not source and n["kind"] != "Internal" else None
                row = self._row(ws.items[parent], item_key(node, path), name, n["kind"],
                                error=error, hidden=not n["visible"], pending=node in ws.stale)
                if not error:
                    row.setToolTip(0, n["path"] or name)
                if source and n["kind"] == "Part":
                    for plane in PLANES:
                        self._row(row, ("plane", (node, path, plane)), plane + " plane", geometry_icon("Plane"))
                    for g in source.history.document.geometry_features:
                        self._row(row, ("geometry", (node, path, g["id"])), g["name"], geometry_icon(g["kind"]))
            applied = {c["id"]: c for c in doc.applied}
            shown = {c["parent"] for c in doc.constraints if c.get("visible", True)}
            for c in doc.constraints:
                ident, parent = c["id"], c["parent"]
                group = ws.items.get(("constraints", parent))
                if group is None:
                    group = self._row(ws.items["node", parent], ("constraints", parent),
                                      "Constraints", "Constraints", hidden=parent not in shown)
                    if parent not in existing_groups and parent in shown:
                        group.setExpanded(True)
                row = self._row(group, ("constraint", ident), c["name"] + ("" if c["enabled"] else " (inactive)"),
                                c["kind"], error=ws.errors.get(ident), hidden=not c["enabled"] or not c.get("visible", True),
                                pending=applied.get(ident) != c or ident in ws.warnings)
                if ident in ws.warnings:
                    row.setToolTip(0, ws.warnings[ident])
            active = ws.items["node", ws.history.active_id]
            font = active.font(0)
            font.setUnderline(True)
            font.setBold(True)
            active.setFont(0, font)
            active.setForeground(0, QColor("#8bdaff"))
            active.setBackground(0, QColor(21, 96, 174, 165))
            while active:
                active.setExpanded(True)
                active = active.parent()
            from .pyscript.tree import refresh_rows
            refresh_rows(ws.window, self, ws.items, doc, expanded)
        self.schedule_mask()

    def keys(self):
        return [self._key(i) for i in self.selectedItems()]

    def select(self, keys):
        with QSignalBlocker(self):
            self.clearSelection()
            for key in keys:
                item = self.ws.items.get(key)
                if item:
                    item.setSelected(True)
                    self.scrollToItem(item)
        self.order = list(keys)
        self._selected()
        self.schedule_mask()

    def target(self, key):
        kind, ident = key
        if kind == "node":
            if ident != "root":
                return dict(node=ident, path=[], kind="node")
        elif kind == "external":
            return dict(node=ident[0], path=list(ident[1]), kind="node")
        elif kind in ("plane", "geometry"):
            node, path, index = ident
            return make_target(node, path, self.ws.parts[node, path][1], kind, index)

    def _selected(self):
        ws = self.ws
        if ws is not ws.window.active_product or ws.window.assembly.busy or ws.window.busy:
            return
        keys = self.keys()
        self.order = list(dict.fromkeys([k for k in self.order if k in keys] + keys))
        constraint = keys[0][1] if len(keys) == 1 and keys[0][0] == "constraint" else None
        targets = [t for key in self.order if (t := self.target(key))]
        ws.set_selection(targets, from_tree=True, constraint=constraint)

    def _clicked(self, row, column):
        if self.ws.window.assembly.busy and not self.ws.window.busy:
            key = self._key(row)
            self.ws.window.assembly.pick(dict(node="root", kind="node", path=[])
                                         if key == ("node", "root") else self.target(key))

    def _edit(self, row, column):
        if not self.ws.window.can_switch():
            return
        kind, ident = self._key(row)
        if kind in ("camera_paths", "camera_path"):
            return self.ws.window.video.edit(ident)
        if (reports := vars(self.ws.window).get("reports")) and reports.edit(kind, ident):
            return
        if kind == "script_output":
            return self.ws.window.scripts.open(ident, "output")
        if kind == "script":
            self.ws.window.scripts.open(ident)
        elif kind == "folder":
            row.setExpanded(not row.isExpanded())
        elif kind == "constraint":
            self.ws.window.assembly.edit(ident)
        elif kind in ("node", "external"):
            self.ws.open_node(ident if kind == "node" else ident[0])

    def toggle(self, keys):
        draft = self.ws.history.draft()
        rows = []
        for kind, i in keys:
            if kind == "constraints":
                rows.extend(c for c in draft.constraints if c["parent"] == i)
            else:
                rows.append(draft.node(i) if kind == "node" else draft.constraint(i))
        visible = not all(n.get("visible", True) for n in rows)
        ids = {n["id"] for n in rows}
        for n in rows:
            n["visible"] = visible
        # Symbol visibility is independent of the last solve and any pending edits.
        for c in draft.applied:
            if c["id"] in ids:
                c["visible"] = visible
        if self.ws.history.commit(draft):
            # Display-only edits do not invalidate solver warnings or DOF.
            self.ws.refresh()

    def _rename(self, ident):
        draft = self.ws.history.draft()
        name, ok = QInputDialog.getText(self, "Rename", "Name", text=draft.node(ident)["name"])
        if ok:
            try:
                draft.rename(ident, name)
                self.ws.commit(draft)
            except ValueError as exc:
                self.ws.error(str(exc))

    def _enable(self, ident):
        draft = self.ws.history.draft()
        c = draft.constraint(ident)
        c["enabled"] = not c["enabled"]
        draft.pending = True
        self.ws.commit(draft)

    def keyPressEvent(self, event):
        if self.ws.window.can_switch():
            if (scripts := vars(self.ws.window).get("scripts")) and scripts.key(event):
                return
            if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.ws.delete_selected()
                return
            if event.key() == Qt.Key.Key_Space and (self.ws.deletable() or
                    self.keys() and all(k == "constraints" for k, _ in self.keys())):
                self.toggle(self.keys())
                return
        super().keyPressEvent(event)

    def menu(self, pos):
        ws, row = self.ws, self.itemAt(pos)
        if not row or not ws.window.can_switch():
            return
        if not row.isSelected():
            self.select([self._key(row)])
        keys = self.keys()
        single = len(keys) == 1
        kind, ident = self._key(row)
        menu = QMenu(self)
        scripts = vars(ws.window).get("scripts")
        if scripts and any(k[0] in ("script", "folder", "markdown_folder", "markdown_document", "capture", "captures", "camera_path", "camera_paths") for k in keys):
            scripts.menu(menu, keys)
            if not menu.isEmpty():
                menu.exec(self.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        if single and kind == "node":
            node = ws.history.document.node(ident)
            if node["kind"] == "Internal":
                menu.addAction("Define In Work Object", lambda: ws.open_node(ident))
                menu.addAction(ws.window.benches.add_child)
                menu.addAction(ws.window.benches.insert_component)
                if ident == "root":
                    menu.addAction(ws.window.body_commands.copy_action)
                menu.addAction(ws.window.body_commands.paste_action)
            else:
                menu.addAction("Open in New Window", lambda: ws.open_node(ident))
                menu.addAction("Relink…", lambda: ws.relink(ident))
            menu.addAction("Rename…", lambda: self._rename(ident))
        elif single and kind == "constraint":
            c = ws.history.document.constraint(ident)
            menu.addAction("Edit…", lambda: ws.window.assembly.edit(ident))
            menu.addAction("Deactivate" if c["enabled"] else "Activate", lambda: self._enable(ident))
        if ws.deletable() or single and kind == "constraints":
            menu.addAction("Hide / Show", lambda: self.toggle(keys))
        if ws.deletable():
            menu.addAction(ws.window.delete_action)
        if single and kind != "constraints":
            menu.addAction(ws.window.properties_action)
        if scripts:
            scripts.menu(menu, keys)
        menu.exec(self.viewport().mapToGlobal(pos))
        menu.deleteLater()
