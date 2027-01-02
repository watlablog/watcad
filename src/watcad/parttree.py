"""Specification tree commands and presentation of part history."""

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QMenu, QTreeWidgetItem

from .booleanui import MULTIPLE
from .chrome import TreeInsertion, tool_icon
from .document import PartDocument
from .geometryicons import geometry_icon
from .geometryview import visible as geometry_visible
from .materialui import apply_material, edit_material, material_icon
from .measurepanel import measure_icon
from .measureview import summary, rows
from .references import PLANES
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


def _measure_label(row, measure):
    row.setText(0, measure["name"] + "  ·  " + summary(measure))
    row.setIcon(0, measure_icon(measure["kind"], error=bool(measure["error"])))
    status = measure["error"] or ("Fixed" if measure["fixed"] else "Associative")
    detail = "\n".join(f"{k}   {v}" for k, v in rows(measure["result"]))
    row.setToolTip(0, f"{status}\n{detail}\nDouble-click to edit.")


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
        item = _row(parent, key, obj["name"])
        item.setIcon(0, geometry_icon(icon or obj.get("kind", "Sketch"), error=bool(entries or blocked)))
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
    # Keep the source tree readable while the copied geometry is unavailable.
    # Its temporary IDs must stay out of the live document's selection map.
    if model.get("geometry_groups"):
        local = PartDocument(geometry_groups=model["geometry_groups"], geometry_features=model["geometry_features"])
        todo = [(member(rows[g["body_id"]], g, icon="ShapeSet"), g["id"])
                for g in local.geometry_groups if "body_id" in g]
        while todo:
            row, group_id = todo.pop()
            for key, ident in local.group_children(group_id):
                if key == "group":
                    todo.append((member(row, local.group(ident), icon="ShapeSet"), ident))
                else:
                    member(row, local.geometry(ident))
            row.setExpanded(True)


class PartTree(QObject):
    """Only deliberate tree selections can be removed with the keyboard."""

    def __init__(self, window):
        super().__init__(window.tree)
        self.window = window
        self.tree = tree = window.tree
        self._body_order = []
        self.linked = False
        tree.can_move_sets = self.can_move_sets
        tree.move_sets = self.move_sets
        tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tree.customContextMenuRequested.connect(self.menu)
        tree.itemSelectionChanged.connect(self.selection_changed)
        tree.itemPressed.connect(self.explicit_selection)
        self.refresh_timer = QTimer(self, singleShot=True)
        self.refresh_timer.timeout.connect(self.sync_selection)
        tree.installEventFilter(self)
        tree.viewport().installEventFilter(self)

    def can_move_sets(self, keys, destination):
        from .geometryui import can_insert_rows, movable_roots
        w = self.window
        if (self.tree is not w.tree or not w.history or not w.can_switch() or self.linked
                or not keys or any(key not in w.items for key in keys)):
            return False
        doc = w.history.document
        if destination == ("part", None):
            destination = TreeInsertion(destination)
        if isinstance(destination, TreeInsertion):
            return destination.parent in w.items and can_insert_rows(doc, keys, destination)
        return (destination in w.items and destination[0] in ("body", "group")
                and bool(movable_roots(doc, keys, destination)))

    def move_sets(self, keys, destination):
        from .geometryui import edit_group
        if self.can_move_sets(keys, destination):
            # Dropping on a container appends the block in its displayed order.
            if not isinstance(destination, TreeInsertion):
                destination = TreeInsertion(destination)
            edit_group(self.window, "move", destination=destination, keys=keys)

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
                    if key[0] in ("feature", "body", "measures", "group", "folder", "script", "markdown_folder", "captures", "camera_paths")}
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
            def add_group(parent, group):
                key = ("group", group["id"])
                row = w.items[key] = _row(parent, key, group["name"])
                row.setIcon(0, geometry_icon("ShapeSet"))
                mark_source(row, key)
                for k in doc.group_children(group["id"]):
                    if k[0] == "group":
                        add_group(row, groups[k[1]])
                    else:
                        g = geometries[k[1]]
                        item = w.items[k] = _row(row, k, g["name"])
                        item.setIcon(0, geometry_icon(g["kind"]))
                        mark_source(item, k)
                row.setExpanded(expanded.get(key, True))
            negative = doc.negative_bodies()
            consumers = doc.consumers()
            # Build directly in display order to keep expanded subtrees intact.
            # Boolean tools temporarily need rows until their operations exist.
            bodies = {b["id"]: b for b in doc.bodies}
            groups = {g["id"]: g for g in doc.geometry_groups}
            geometries = {g["id"]: g for g in doc.geometry_features}
            for key in doc.tree_roots() + [("body", i) for i in consumers]:
                if key[0] == "group":
                    add_group(root, groups[key[1]])
                    continue
                body = bodies[key[1]]
                icon = "NegativeBody" if key[1] in negative else "Body"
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
                item = _row(w.items["body", owner], key, f["name"], f["kind"],
                            isolated=any(isolated_inputs(f)))
                w.items[key] = item
                warning = w.history.snapshot.get("boolean_warnings", {}).get(f["id"])
                if warning:
                    item.setToolTip(0, warning)
                mark_source(item, key)
                if "sketch_id" in f:
                    profile(item, doc.sketch(f["sketch_id"]))
                    used.add(f["sketch_id"])
                references(item, f)
                item.setExpanded(expanded.get(key, f.get("tool_body_id") is not None))
            for s in doc.sketches:
                if s["id"] not in used:
                    profile(w.items["body", s.get("body_id", 0)], s)
            # Place Body-owned sets after the solid history, even in a Boolean tool.
            for g in doc.geometry_groups:
                if "body_id" in g:
                    add_group(w.items["body", g["body_id"]], g)
            # The physical body list stays flat for copying and deletion.
            # Only the specification tree nests each operand under its consumer.
            for operand, feature in consumers.items():
                row = w.items["body", operand]
                root.removeChild(row)
                operation = w.items["feature", feature["id"]]
                operation.addChild(row)
                operation.setExpanded(expanded.get(("feature", feature["id"]), True))
            if doc.material:
                self._material_row(doc.material)
            if doc.measures:
                folder = ("measures", None)
                group = w.items[folder] = _row(root, folder, "Measures")
                for m in doc.measures:
                    key = ("measure", m["id"])
                    row = w.items[key] = _row(group, key, "")
                    _measure_label(row, m)
                group.setExpanded(expanded.get(folder, True))
                self.refresh_measure_visibility()
            root.setExpanded(True)
            for b in doc.bodies:
                key = ("body", b["id"])
                w.items[key].setExpanded(expanded.get(key, True))
            self.style_bodies()
            from .pyscript.tree import refresh_rows
            refresh_rows(w, self.tree, w.items, doc, expanded)
        self.linked = False
        w._layout_tree()

    def _material_row(self, material):
        items = self.window.items
        key = "material", None
        row = items.get(key)
        if row is None:
            root = items["part", None]
            following = next((i for i in range(root.childCount())
                              if root.child(i).data(0, ROLE)[0] in ("measures", "folder")), root.childCount())
            row = items[key] = QTreeWidgetItem()
            row.setData(0, ROLE, key)
            row.setIcon(0, material_icon())
            root.insertChild(following, row)
        row.setText(0, f"Material: {material.name}" + ("  ·  Modified" if material.modified else ""))
        row.setToolTip(0, f"All bodies  ·  {material.density:g} kg/m³\nDouble-click to edit.")

    def refresh_material(self):
        # Don't rebuild unrelated rows or lose a preselection made in 3D.
        w = self.window
        doc = w.history.document
        key = "material", None
        with QSignalBlocker(self.tree):
            if doc.material:
                self._material_row(doc.material)
            else:
                row = w.items.pop(key)
                row.parent().removeChild(row)
                if w.selected_key == key:
                    self.tree.setCurrentItem(None)
                    w.selected_key = None
                    w.selection_label.setText("No selection")
            for m in doc.measures:
                if m["kind"] == "inertia":
                    _measure_label(w.items["measure", m["id"]], m)
            if w.selected_key and w.selected_key[0] in ("material", "measure"):
                w.selection_label.setText(w.items[w.selected_key].text(0))
        w._layout_tree()

    def refresh_measure_visibility(self):
        w = self.window
        for m in w.history.document.measures:
            w.items["measure", m["id"]].setForeground(0, QColor(HIDDEN if m["hidden"] else "#edf3fa"))

    def style_planes(self):
        w = self.window
        for plane in PLANES:
            item = w.items["plane", plane]
            hidden = plane in w.history.hidden_planes
            item.setForeground(0, QColor(HIDDEN if hidden else "#edf3fa"))
            state = "Hidden" if hidden else "Visible"
            item.setToolTip(0, f"{state} — Space to toggle visibility. Select to start a sketch.")

    def style_geometry(self):
        w = self.window
        doc = w.history.document
        for key, row in w.items.items():
            if key[0] not in ("geometry", "group"):
                continue
            shown = geometry_visible(doc, key, w.history.hidden_geometry, w.manager.active.display_hidden)
            row.setForeground(0, QColor("#edf3fa" if shown else HIDDEN))
            if key[0] == "group":
                font = row.font(0)
                font.setUnderline(key == w.history.work_object)
                font.setBold(key == w.history.work_object)
                row.setFont(0, font)
        key = w.history.work_object
        if key[0] == "group":
            shown = geometry_visible(doc, key, w.history.hidden_geometry, w.manager.active.display_hidden)
            name = doc.group(key[1])["name"]
        else:
            shown = key[1] not in w.hidden_bodies
            name = doc.body(key[1])["name"]
        w.work_object.setText("Work object  " + name + ("" if shown else "  (hidden)"))

    def style_bodies(self):
        self.style_geometry()
        w = self.window
        doc = w.history.document
        for f in doc.features:
            hidden = f.get("body_id", 0) in w.manager.active.display_hidden
            w.items["feature", f["id"]].setForeground(0, QColor(HIDDEN if hidden else "#edf3fa"))
        for b in doc.bodies:
            row = w.items["body", b["id"]]
            if "pending" in b:
                row.setToolTip(0, b["pending"]["message"] + "\nDouble-click to repair references.")
                continue
            active = ("body", b["id"]) == w.history.work_object
            hidden = b["id"] in w.manager.active.display_hidden
            font = row.font(0)
            font.setUnderline(active)
            font.setBold(active)
            row.setFont(0, font)
            row.setForeground(0, QColor(HIDDEN if hidden else "#ffffff" if active else "#edf3fa"))
            label = "Work object" if active else "Right-click to define as work object"
            row.setToolTip(0, label + (" · Hidden" if hidden else " · Visible"))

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
            elif kind in ("group", "geometry"):
                states.add(geometry_visible(w.history.document, (kind, ident), w.history.hidden_geometry,
                                            w.manager.active.display_hidden))
            elif kind == "plane" and ident in PLANES:
                states.add(bool(w.viewport.datums[ident].visibility))
            elif kind == "sketch" and ident in w.sketch_display.visible:
                shown = (w.state != "Sketcher" or ident == w.panel.sketch["id"]
                         or (kind, ident) in w.viewport.sketch_revealed)
                states.add(shown and w.sketch_display.visible[ident])
            elif kind in ("measure", "measures"):
                states.update(w.manager.active.measure_layer.shown(m) for m in w.history.document.measures
                              if kind == "measures" or m["id"] == ident)
            else:
                return set()
        return states

    def set_visibility(self, keys, visible=None):
        w = self.window
        if self.tree is not w.tree or not w.history or w.busy or w.files.active:
            return
        states = self.visibility_states(keys)
        if not states:
            return
        if visible is None:
            visible = not any(states)
        bodies = {i for kind, i in keys if kind == "body"}
        if visible:
            from .geohistory import group_body
            for kind, i in keys:
                if kind in ("group", "geometry"):
                    body = group_body(w.history.document, kind, i)
                    if body is not None and body in w.manager.active.display_hidden:
                        if not w.can_toggle_body(body):
                            w.statusBar().showMessage("Define the owning body as the work object to show this ShapeSet.")
                            return
                        bodies.add(body)
        planes = {i for kind, i in keys if kind == "plane"}
        sketches = {i for kind, i in keys if kind == "sketch"}
        measurements = {i for kind, i in keys if kind in ("measure", "measures")}
        part, owner = w.manager.active, w.active_body_id
        consumer = (w.history.document.consumer(owner)
                    if not w.boolean_command and w._display_owner() == owner else None)
        includes_parent = consumer is not None and consumer["body_id"] in bodies
        if includes_parent:
            bodies.remove(consumer["body_id"])
        current = self.tree.currentItem()
        current_key = current.data(0, ROLE) if current else None
        order = self._body_order.copy()

        def apply(snapshot=None):
            w.preselection.clear(render=False)
            source = part.source_snapshot
            if w.state == "Sketcher":
                revealed = w.viewport.sketch_revealed
                if visible:
                    revealed.update(key for key in keys if key[0] in ("plane", "sketch"))
                    # The edited sketch is already drawn by the live Sketcher canvas.
                    revealed.discard(("sketch", w.panel.sketch["id"]))
                else:
                    revealed.difference_update(keys)
            geom = [key for key in keys if key[0] in ("group", "geometry")]
            if geom:
                from .geohistory import ancestors
                doc = w.history.document
                hidden = w.history.hidden_geometry
                for kind, i in geom:
                    if visible:
                        hidden.discard(i)
                        hidden.difference_update(ancestors(doc, kind, i))
                    else:
                        hidden.add(i)
                if not bodies and not includes_parent:
                    self.style_geometry()
                    if w.geometry_command:
                        w.geometry_command.render()
                    else:
                        w.viewport.geometry_layer.show(doc, w.visible_snapshot)
            if measurements:
                from .measureui import set_measure_visibility
                set_measure_visibility(w, measurements, visible)
            if includes_parent:
                part.work_parent = (w.history.snapshot, owner, snapshot) if visible else None
            for hidden, ids in ((w.hidden_bodies, bodies), (w.history.hidden_planes, planes)):
                if visible:
                    hidden.difference_update(ids)
                else:
                    hidden.update(ids)

            idle = w.state == "Idle"
            if bodies or includes_parent:
                # The mesh refresh also rebuilds sketches and datums.
                w.sketch_display.visible.update(dict.fromkeys(sketches, visible))
                if idle:
                    w._show_document()
                    self._body_order = order
                    self.select_keys(keys, current_key)
                    return
                self._refresh_bodies(bodies, visible, includes_parent)
            else:
                if planes:
                    w.viewport.update_plane_visibility()
                    if idle:
                        w.viewport.clear_overlays()
                        for plane in planes:
                            w.highlight_plane(plane)
                w.sketch_display.set_visibility(sketches, visible)
                if measurements and idle:
                    self.select_keys(keys, current_key)

            if planes:
                self.style_planes()
            if w.measure_command:
                changed = includes_parent and source is not part.source_snapshot
                w.measure_command.visibility_changed(source_changed=changed, labels_changed=bool(measurements))
            elif w.feature_view:
                w.feature_view.refresh()
            w.viewport.redraw()

        # A tool's parent is shown at its pre-operation step. Defer the
        # entire selection until that geometry is available.
        if includes_parent and visible and not part.work_parent:
            if w.measure_command and part.source_snapshot is not w.history.snapshot:
                apply(part.source_snapshot)
                return

            def failed(reason):
                # Loading the work prefix uses the same worker as distance queries.
                if w.measure_command and w.measure_command.waiting:
                    w.measure_command.changed()
                w.statusBar().showMessage(f"Cannot show the target body. {reason}")

            w._evaluate(w.history.document.work_prefix(owner), apply,
                        "Preparing the target before the operation…", on_error=failed)
        else:
            apply(part.work_parent[2] if part.work_parent else None)

    def _refresh_bodies(self, bodies, visible, includes_parent):
        """Refilter the command's actual input or preview, keeping the edit in progress."""
        w = self.window
        part = w.manager.active
        source = part.source_snapshot
        hidden = part.display_hidden - bodies if visible else part.display_hidden | bodies
        if includes_parent:
            parent = w.history.document.consumer(w.active_body_id)["body_id"]
            if visible:
                hidden.discard(parent)
                if source is w.history.snapshot:
                    source = w._work_snapshot()
            else:
                hidden.add(parent)
                # A measured face can exist only before the Boolean. Retain
                # that geometry until the measurement is closed.
                if w.state == "AwaitSupport":
                    source = w.history.snapshot
        center = w.viewport.rotation_center
        if includes_parent and (visible or not w.measure_command):
            w.manager.retain_geometry()
        boolean = w.boolean_command
        replaced = boolean.replaced_bodies() if boolean else ()
        previous, w._syncing = w._syncing, True
        try:
            w._render_snapshot(source, hidden=hidden, replaced=replaced)
            w.viewport.rotation_center = center
            self.style_bodies()
            w.sketch_display.refresh()
            w._update_point_markers()
            if w.state == "Sketcher" and w.panel.relations.ready:
                w.panel.relations.bind()
            if w.geometry_command:
                w.geometry_command.render()
            if w.dressup_command:
                w.dressup_command.visibility_changed()
            if w.pattern_command:
                w.pattern_command.visibility_changed()
            if boolean:
                boolean.visibility_changed(bodies, visible)
            if w.preview_active and (w.feature_view or w.dressup_command or w.pattern_command):
                w._highlight_rows([("feature", w.panel.feature["id"])])
        finally:
            w._syncing = previous

    def deletable(self):
        keys = self.keys()
        return (not self.linked and bool(keys) and self.window.state == "Idle" and not self.window.busy
                and (keys == [("material", None)] or all(
                    k[0] in ("body", "feature", "sketch", "measure", "geometry", "group") and k != ("body", 0)
                    for k in keys)))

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
        if self.tree is not w.tree or not item or not w.history or w.busy or w.files.active:
            return
        if w.state == "Idle":
            if not item.isSelected():
                self.tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
            self.explicit_selection()
            if self.refresh_timer.isActive():
                self.refresh_timer.stop()
                self.sync_selection()
        keys = tuple(self.keys()) if item.isSelected() else (item.data(0, ROLE),)
        if not keys:
            return
        menu = QMenu(self.tree)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        pending = any(kind == "body" and "pending" in w.history.document.body(i) for kind, i in keys)
        if w.state == "Idle":
            if not any(k[0] in ("script", "folder", "markdown_folder", "markdown_document", "capture", "captures", "camera_path", "camera_paths") for k in keys):
                self._add_commands(menu, item, keys, pending)
                w.appearance.add_edits(menu, keys)
            if scripts := vars(w).get("scripts"):
                scripts.menu(menu, keys)
        else:
            self._add_visibility(menu, keys)
        if (w.state in ("Idle", "Sketcher") and not pending
                and all(k[0] in ("part", "body", "feature", "sketch", "geometry", "group") for k in keys)):
            w.appearance.add_reset(menu, keys)
        if self.deletable() and keys != (("material", None),):
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(w.delete_action)
        if menu.isEmpty():
            menu.deleteLater()
            return
        menu.popup(self.tree.viewport().mapToGlobal(pos))

    def _add_visibility(self, menu, keys):
        states = self.visibility_states(keys)
        if True in states:
            menu.addAction("Hide", lambda: self.set_visibility(keys, False))
        if False in states:
            menu.addAction("Show", lambda: self.set_visibility(keys, True))
        if keys and all(kind == "group" for kind, _ in keys):
            from .geohistory import descendants
            doc = self.window.history.document
            children = list(dict.fromkeys(key for _, i in keys for key in descendants(doc, i)
                                          if key != ("group", i)))
            if children:
                menu.addAction("Hide Components", lambda: self.set_visibility(children, False))
                menu.addAction("Show Components", lambda: self.set_visibility(children, True))

    def _add_commands(self, menu, item, keys, pending):
        w = self.window
        kind, ident = key = item.data(0, ROLE)
        single = len(keys) == 1
        commands = w.body_commands
        if commands.copy_action.isEnabled():
            menu.addAction(commands.copy_action)
        if single and commands.elements and not pending and kind in (
                "part", "body", "feature", "sketch", "group", "geometry", "plane", "measure", "measures"):
            menu.addAction(commands.paste_action)
        elif single and kind in ("part", "body") and not commands.script_clip:
            paste = menu.addAction("Paste...", lambda: commands.paste(special=True, anchor=ident))
            paste.setEnabled(commands.paste_action.isEnabled())
        if not single and all(k in ("group", "geometry") for k, _ in keys):
            from .geometryui import sets_menu
            sets_menu(menu, w, keys)
        if not pending and all(k == "body" for k, _ in keys):
            if single:
                from .geometryui import edit_group
                menu.addAction(geometry_icon("ShapeSet"), "New ShapeSet", lambda: edit_group(w, "new", key))
                menu.addMenu("Boolean Operations").addActions(w.boolean_actions)
            elif not any(w.history.document.consumer(i) for _, i in keys):
                actions = [a for a in w.boolean_actions if a.data() in MULTIPLE]
                menu.addMenu("Boolean Operations").addActions(actions)
        self._add_visibility(menu, keys)
        if single:
            if kind == "part":
                menu.addAction(w.material_action)
            elif kind == "material":
                menu.addAction("Properties", lambda: edit_material(w))
                menu.addAction("Change Material", lambda: edit_material(w))
                menu.addAction("Remove Material", lambda: apply_material(w, None))
                return
            if kind in ("group", "geometry"):
                from .geometryui import group_menu
                group_menu(menu, w, key)
                if kind == "group":
                    from .codeconsole import element_properties
                    menu.addAction("Properties", lambda: element_properties(w, key))
            if pending or kind == "pending":
                owner = ident if pending else ident[0]
                menu.addAction("Repair References...", lambda: commands.repair(owner))
            elif kind == "isolated":
                menu.addAction("Replace Reference...", lambda: commands.repair(ident[0], ident))
            elif kind == "body":
                work = menu.addAction("Define In Work Object", lambda: w.define_in_work_object(ident))
                work.setEnabled(key != w.history.work_object or ident in w.hidden_bodies)
            elif kind in ("feature", "sketch", "measure", "geometry"):
                solid = kind == "feature" and any(f["id"] == ident and f["kind"] == "Solid"
                                                   for f in w.history.document.features)
                menu.addAction("Properties" if solid else "Edit", lambda: w._edit_item(item))
                if not solid:
                    from .codeconsole import element_properties
                    menu.addAction("Properties", lambda: element_properties(w, key))
            if not pending and kind in ("body", "sketch", "feature", "plane", "measure", "geometry", "group"):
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
        # Tree picks can immediately set a sketch support, replace a measurement
        # target or add a Boolean tool. Let only the context-menu event through.
        if (event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                             QEvent.Type.MouseButtonDblClick)
                and event.button() == Qt.MouseButton.RightButton and self.window.state != "Idle"):
            return True
        if (event.type() == QEvent.Type.KeyPress and self.tree is self.window.tree and self.window.boolean_command
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            if not event.isAutoRepeat():
                self.window.boolean_command.ok.click()
            return True
        if (event.type() != QEvent.Type.KeyPress or self.tree is not self.window.tree
                or self.window.state != "Idle" or self.window.busy):
            return False
        if (scripts := vars(self.window).get("scripts")) and scripts.key(event):
            return True
        if event.key() == Qt.Key.Key_F2 and not self.linked:
            keys = self.keys()
            if len(keys) == 1 and keys[0][0] in ("group", "geometry"):
                from .geometryui import edit_group
                if not event.isAutoRepeat():
                    edit_group(self.window, "rename", keys[0])
                return True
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
