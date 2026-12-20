"""Specification tree commands and presentation of part history."""

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QMenu, QTreeWidgetItem

from .booleanui import MULTIPLE
from .chrome import tool_icon
from .measurepanel import measure_icon
from .measureview import summary, rows
from .references import PLANES, feature_reference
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
    bodies = {b["id"]: b for b in model["bodies"]}
    features = {f["id"]: f for f in model["features"]}
    order = model.get("order", sorted(features))
    by_owner = {}
    used = set()
    # An error in an operand also blocks its consuming operation and all
    # subsequent operations on that result. Other operand histories stay intact.
    affected = {s["body_id"] for s in sketches.values() if s["id"] in issues}
    blocked = set()
    failed = set()
    for fid in order:
        if fid not in features:
            continue
        feature = features[fid]
        owner = feature["body_id"]
        by_owner.setdefault(owner, []).append(feature)
        if fid in issues or feature.get("tool_body_id") in affected or feature.get("sketch_id") in issues:
            blocked.add(owner)
            affected.add(owner)
        if owner in blocked:
            failed.add(fid)

    def member(parent, obj, blocked=False, icon=None):
        ident = obj["id"]
        key = "pending", (body["id"], ident)
        entries = issues.get(ident, ())
        item = _row(parent, key, obj["name"], icon or obj.get("kind", "Sketch"), error=bool(entries or blocked))
        item.setToolTip(0, pending["message"] if entries else "Waiting for the body to be repaired.")
        for issue in entries:
            child = _row(item, key, "Missing " + issue["kind"].title(), "Isolated", error=True)
            child.setToolTip(0, issue["label"])
        item.setExpanded(bool(entries or blocked))
        return item

    rows = {body["id"]: parent}
    todo = [body["id"]]
    while todo:
        owner = todo.pop()
        for feature in by_owner.get(owner, ()):
            row = member(rows[owner], feature, feature["id"] in failed)
            sid, tool = feature.get("sketch_id"), feature.get("tool_body_id")
            if sid in sketches:
                member(row, sketches[sid])
                used.add(sid)
            if tool is not None:
                rows[tool] = member(row, bodies[tool], tool in affected, "Body")
                todo.append(tool)
    for sid, sketch in sketches.items():
        if sid not in used:
            member(rows[sketch["body_id"]], sketch)


class PartTree(QObject):
    """Only deliberate tree selections can be removed with the keyboard."""

    def __init__(self, window):
        super().__init__(window.tree)
        self.window = window
        self.tree = tree = window.tree
        self._body_order = []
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
        self._body_order.clear()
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
        origins = {}
        for source in doc.source_versions:
            for binding in source["bindings"]:
                # A later parameter edit should not replace the creation marker.
                origins.setdefault((binding["kind"], binding["id"]), source["origin"])

        def mark_source(row, key):
            if key in origins:
                origin = "AI" if origins[key] == "ai" else "Py"
                row.setText(0, row.text(0) + "   </> " + origin)
                row.setToolTip(0, (row.toolTip(0) + "\nProperties → Source Code").strip())

        self._body_order.clear()
        expanded = {key: item.isExpanded() for key, item in w.items.items()
                    if key[0] in ("feature", "body", "measures")}
        with QSignalBlocker(self.tree):
            self.tree.set_linked(())
            self.tree.clear()
            w.items.clear()
            root = _row(self.tree, ("part", None), doc.name)
            w.items["part", None] = root
            font = root.font(0)
            font.setBold(True)
            root.setFont(0, font)
            for plane in PLANES:
                key = ("plane", plane)
                w.items[key] = _row(root, key, f"{plane} plane")
            self.style_planes()
            negative = doc.negative_bodies()
            for body in doc.bodies:
                key = ("body", body["id"])
                icon = "NegativeBody" if body["id"] in negative else "Body"
                w.items[key] = _row(root, key, body["name"], icon, error="pending" in body)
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
                mark_source(row, key)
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
                warning = w.history.snapshot.get("boolean_warnings", {}).get(f["id"])
                if warning:
                    item.setToolTip(0, warning)
                mark_source(item, key)
                if owner in w.manager.active.display_hidden:
                    item.setForeground(0, QColor(HIDDEN))
                if "sketch_id" in f:
                    profile(item, doc.sketch(f["sketch_id"]))
                    used.add(f["sketch_id"])
                references(item, f)
                item.setExpanded(expanded.get(key, f.get("tool_body_id") is not None))
            for s in doc.sketches:
                if s["id"] not in used:
                    profile(w.items["body", s.get("body_id", 0)], s)
            # The physical body list stays flat for copying and deletion.
            # Only the specification tree nests each operand under its consumer.
            for operand, feature in doc.consumers().items():
                row = w.items["body", operand]
                root.removeChild(row)
                operation = w.items["feature", feature["id"]]
                operation.addChild(row)
                operation.setExpanded(expanded.get(("feature", feature["id"]), True))
            if doc.measures:
                folder = ("measures", None)
                group = w.items[folder] = _row(root, folder, "Measures")
                for m in doc.measures:
                    key = ("measure", m["id"])
                    row = w.items[key] = _row(group, key, m["name"]+"  ·  "+summary(m))
                    row.setIcon(0, measure_icon(m["kind"], error=bool(m["error"])))
                    if m["hidden"]:
                        row.setForeground(0, QColor(HIDDEN))
                    status = m["error"] or ("Fixed" if m["fixed"] else "Associative")
                    detail = "\n".join(f"{k}   {v}" for k, v in rows(m["result"]))
                    row.setToolTip(0, f"{status}\n{detail}\nDouble-click to edit.")
                group.setExpanded(expanded.get(folder, True))
            root.setExpanded(True)
            for b in doc.bodies:
                key = ("body", b["id"])
                w.items[key].setExpanded(expanded.get(key, True))
            self.style_bodies()
        self.linked = False
        w._layout_tree()

    def style_planes(self):
        w = self.window
        for plane in PLANES:
            item = w.items["plane", plane]
            hidden = plane in w.history.hidden_planes
            item.setForeground(0, QColor(HIDDEN if hidden else "#edf3fa"))
            state = "Hidden" if hidden else "Visible"
            item.setToolTip(0, f"{state} — Space to toggle visibility. Select to start a sketch.")

    def style_bodies(self):
        w = self.window
        doc = w.history.document
        for b in doc.bodies:
            row = w.items["body", b["id"]]
            if "pending" in b:
                row.setToolTip(0, b["pending"]["message"] + "\nDouble-click to repair references.")
                continue
            active = b["id"] == w.active_body_id
            hidden = b["id"] in w.manager.active.display_hidden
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

    def select_keys(self, keys, current=None):
        """Reapply a deliberate selection after rebuilding the tree."""
        w = self.window
        self.refresh_timer.stop()
        with QSignalBlocker(self.tree):
            self.tree.clearSelection()
            for key in keys:
                w.items[key].setSelected(True)
            row = w.items[current if current in keys else keys[-1]]
            self.tree.setCurrentItem(row, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.explicit_selection()
        self.sync_selection()
        self.tree.scrollToItem(row)
        self.tree.setFocus()

    def visibility_states(self, keys):
        """Empty means visibility is not a shared command for this selection."""
        w = self.window
        states = set()
        for kind, ident in keys:
            if kind == "body" and w.can_toggle_body(ident):
                states.add(ident not in w.manager.active.display_hidden)
            elif kind == "plane" and ident in PLANES:
                states.add(ident not in w.history.hidden_planes)
            elif kind == "sketch" and ident in w.sketch_display.visible:
                states.add(w.sketch_display.visible[ident])
            elif kind in ("measure", "measures"):
                states.update(not m["hidden"] for m in w.history.document.measures
                              if kind == "measures" or m["id"] == ident)
            else:
                return set()
        return states

    def set_visibility(self, keys, visible=None):
        w = self.window
        if self.tree is not w.tree or not w.can_switch():
            return
        states = self.visibility_states(keys)
        if not states:
            return
        if visible is None:
            visible = not any(states)
        bodies = {i for kind, i in keys if kind == "body"}
        planes = {i for kind, i in keys if kind == "plane"}
        sketches = {i for kind, i in keys if kind == "sketch"}
        measurements = {i for kind, i in keys if kind in ("measure", "measures")}
        part, owner = w.manager.active, w.active_body_id
        consumer = w.history.document.consumer(owner)
        includes_parent = consumer is not None and consumer["body_id"] in bodies
        if includes_parent:
            bodies.remove(consumer["body_id"])
        current = self.tree.currentItem()
        current_key = current.data(0, ROLE) if current else None
        order = self._body_order.copy()

        def apply(snapshot=None):
            w.preselection.clear(render=False)
            if measurements:
                from .measureui import commit_measures
                draft = w.history.draft()
                for m in draft.measures:
                    if None in measurements or m["id"] in measurements:
                        m["hidden"] = not visible
                if draft.measures != w.history.document.measures:
                    commit_measures(w, draft)
            if includes_parent:
                part.work_parent = (w.history.snapshot, owner, snapshot) if visible else None
            for hidden, ids in ((w.hidden_bodies, bodies), (w.history.hidden_planes, planes)):
                if visible:
                    hidden.difference_update(ids)
                else:
                    hidden.update(ids)
            if bodies or includes_parent:
                # Refresh the combined solid and sketch actors only once.
                w.sketch_display.visible.update(dict.fromkeys(sketches, visible))
                w._show_document()
                self._body_order = order
                self.select_keys(keys, current_key)
            else:
                if planes:
                    w.viewport.clear_overlays()
                    w.viewport.update_plane_visibility()
                    self.style_planes()
                    for plane in planes:
                        w.highlight_plane(plane)
                w.sketch_display.set_visibility(sketches, visible)
                if measurements:
                    self.select_keys(keys, current_key)
                w.viewport.redraw()

        # A tool's parent is shown at its pre-operation step. Defer the
        # entire selection until that geometry is available.
        if includes_parent and visible and not part.work_parent:
            w._evaluate(w.history.document.work_prefix(owner), apply, "Preparing the target before the operation…")
        else:
            apply(part.work_parent[2] if part.work_parent else None)

    def deletable(self):
        keys = self.keys()
        return (not self.linked and bool(keys) and self.window.state == "Idle" and not self.window.busy
                and all(k[0] in ("body", "feature", "sketch", "measure") and k != ("body", 0) for k in keys))

    def ordered_bodies(self):
        selected = [owner for kind, owner in self.keys() if kind == "body"]
        self._body_order = [i for i in self._body_order if i in selected]
        self._body_order.extend(i for i in selected if i not in self._body_order)
        return self._body_order.copy()

    def explicit_selection(self, *_):
        if self.tree is not self.window.tree or self.window.measure_command:
            return
        if self.linked:
            self.tree.set_linked(())
            self.refresh_timer.start(0)
        self.ordered_bodies()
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
        keys = self.keys()
        if len(keys) < 2:
            if not keys:
                w.viewport.select(None)
            elif keys[0] != w.selected_key:
                w._tree_selected(self.tree.selectedItems()[0], None)
            return
        w.preselection.clear()
        w._syncing = True
        try:
            w.sketch_display.tree_selected(("multiple", None))
            w.viewport.select(None)
        finally:
            w._syncing = False
        w.selected_key = w.selected_support = None
        w._highlight_rows(keys)
        w.selection_label.setText(f"{len(keys)} selected")
        w._prompt()

    def menu(self, pos):
        w = self.window
        item = self.tree.itemAt(pos)
        if self.tree is not w.tree or not item or w.state not in ("Idle", "Sketcher") or w.busy:
            return
        if not item.isSelected():
            self.tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        if w.state == "Idle":
            self.explicit_selection()
            if self.refresh_timer.isActive():
                self.refresh_timer.stop()
                self.sync_selection()
        keys = tuple(self.keys())
        if not keys:
            return
        menu = QMenu(self.tree)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        pending = any(kind == "body" and "pending" in w.history.document.body(i) for kind, i in keys)
        if w.state == "Idle":
            self._add_commands(menu, item, keys, pending)
            w.appearance.add_edits(menu, keys)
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

    def _add_commands(self, menu, item, keys, pending):
        w = self.window
        kind, ident = key = item.data(0, ROLE)
        single = len(keys) == 1
        commands = w.body_commands
        if commands.copy_action.isEnabled():
            menu.addAction(commands.copy_action)
        if single and kind in ("part", "body"):
            paste = menu.addAction("Paste...", lambda: commands.paste(special=True, anchor=ident))
            paste.setEnabled(commands.paste_action.isEnabled())
        if not pending and all(k == "body" for k, _ in keys):
            if single:
                menu.addMenu("Boolean Operations").addActions(w.boolean_actions)
            elif not any(w.history.document.consumer(i) for _, i in keys):
                actions = [a for a in w.boolean_actions if a.data() in MULTIPLE]
                menu.addMenu("Boolean Operations").addActions(actions)
        states = self.visibility_states(keys)
        if True in states:
            menu.addAction("Hide", lambda: self.set_visibility(keys, False))
        if False in states:
            menu.addAction("Show", lambda: self.set_visibility(keys, True))
        if single:
            if pending or kind == "pending":
                owner = ident if pending else ident[0]
                menu.addAction("Repair References...", lambda: commands.repair(owner))
            elif kind == "isolated":
                menu.addAction("Replace Reference...", lambda: commands.repair(ident[0], ident))
            elif kind == "body":
                work = menu.addAction("Define In Work Object", lambda: w.define_in_work_object(ident))
                work.setEnabled(ident != w.active_body_id or ident in w.hidden_bodies)
            elif kind in ("feature", "sketch", "measure"):
                solid = kind == "feature" and any(f["id"] == ident and f["kind"] == "Solid"
                                                   for f in w.history.document.features)
                menu.addAction("Properties" if solid else "Edit", lambda: w._edit_item(item))
                if not solid and kind in ("feature", "sketch"):
                    from .codeconsole import element_properties
                    menu.addAction("Properties", lambda: element_properties(w, key))
            if not pending and kind in ("body", "sketch", "feature", "plane", "measure"):
                menu.addAction("Parents/Children...", lambda: w.show_parents(key))
            if kind == "feature":
                warning = w.history.snapshot.get("boolean_warnings", {}).get(ident)
                if warning:
                    detail = f"{item.text(0)} · {warning}"
                    menu.addAction("Rebuild Details", lambda: w.rebuild_warning.display(detail, reopen=True))
                for diagnostic in w.history.snapshot.get("rebuild_diagnostics", {}).values():
                    if ident in diagnostic.related_ids:
                        menu.addAction("Rebuild Details", lambda: w.rebuild_warning.display(diagnostic, reopen=True))
                        break
            if not pending and kind in ("body", "part"):
                menu.addAction("Properties", lambda: w.properties(ident))

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.KeyPress and self.tree is self.window.tree and self.window.boolean_command
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            if not event.isAutoRepeat():
                self.window.boolean_command.ok.click()
            return True
        if (event.type() != QEvent.Type.KeyPress or self.tree is not self.window.tree
                or self.window.state != "Idle" or self.window.busy):
            return False
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if not event.isAutoRepeat() and self.deletable():
                self.window.delete_selected()
            return True
        if event.key() == Qt.Key.Key_Space and not event.modifiers():
            keys = self.keys()
            if not self.linked and keys:
                if not event.isAutoRepeat():
                    self.set_visibility(keys)
                return True
        return False
