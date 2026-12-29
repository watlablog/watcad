"""ShapeSet management and transactional construction commands."""
from copy import deepcopy

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog

from .chrome import ToolPalette, TreeInsertion
from . import shapesets
from .geohistory import ancestors, appended_line, references, SURFACES
from .geometryguides import GeometryGuides
from .geometryicons import geometry_icon
from .geometrypanel import GeometryPanel
from .measurement import solid_target


def add_palettes(w, insert_menu):
    w.group_action = QAction(geometry_icon("ShapeSet"), "ShapeSet", w)
    w.group_action.triggered.connect(lambda: edit_group(w, "new"))
    insert_menu.addAction(w.group_action)
    w.geometry_palettes = []
    w.geometry_actions = {}
    w.part_toolbar.addSeparator()
    for title, names in (("Reference Geometry", ("Plane", "Point", "Line")),
                         ("3D Curves", ("Circle", "Arc", "Spline")),
                         ("Derived Geometry", ("Projection", "Intersection", "Boundary", "Extract")),
                         ("Surfaces", ("Extrude", "Revolve", "Fill")),
                         ("Shape Operations", ("Join", "Split", "Trim"))):
        palette = ToolPalette(w.part_toolbar, title.replace(" ", "")+"Palette", title)
        w.geometry_palettes.append(palette)
        for kind in names:
            action = QAction(geometry_icon(kind), kind, w)
            action.setData(kind)
            palette.add_command(action)
            action.triggered.connect(lambda checked=False, k=kind: w._part_tool_clicked(k))
            w.geometry_actions[kind] = action


def _placement(destination):
    if not destination or destination == ("part", None):
        return {}
    kind, ident = destination
    if kind == "body":
        return {"body_id": ident}
    if kind == "group":
        return {"parent_id": ident}
    raise ValueError("Choose the Part, a Body or a ShapeSet.")


def movable_roots(doc, keys, destination):
    """Shared eligibility for drops and the Move to menu, including no-ops."""
    if not keys or any(kind not in ("group", "geometry") for kind, _ in keys):
        return []
    kind, ident = destination
    roots = shapesets.roots(doc, keys)
    if kind == "group":
        if set(ancestors(doc, "group", ident)).intersection(i for k, i in roots if k == "group"):
            return []
        children = set(doc.group_children(ident))
        return [key for key in roots if key not in children]
    if any(k == "geometry" for k, _ in roots):
        return []
    if kind == "body" and "pending" in doc.body(ident):
        return []
    placement = _placement(destination)
    if not any(doc.group(i)["parent_id"] != placement.get("parent_id") or
               doc.group(i).get("body_id") != placement.get("body_id") for _, i in roots):
        return []
    return roots


def can_insert_rows(doc, keys, gap):
    """Check the destination and reject gaps that would leave the tree unchanged."""
    parent, before = gap.parent, gap.before
    if not keys or before in keys or before == ("body", 0):
        return False
    if parent == ("part", None):
        siblings = doc.tree_roots()
        if any(kind != "group" and (kind != "body" or i == 0 or (kind, i) not in siblings)
               for kind, i in keys):
            return False
    elif parent[0] == "group":
        if any(k not in ("group", "geometry") for k, _ in keys):
            return False
        if set(ancestors(doc, *parent)).intersection(i for k, i in keys if k == "group"):
            return False
        siblings = doc.group_children(parent[1])
    else:
        if (parent[0] != "body" or any(kind != "group" for kind, _ in keys)
                or "pending" in doc.body(parent[1])):
            return False
        placement = _placement(parent)
        siblings = [("group", g["id"]) for g in doc.geometry_groups
                    if g["parent_id"] == placement.get("parent_id") and g.get("body_id") == placement.get("body_id")]
    if before is not None and before not in siblings:
        return False
    index = len(siblings) if before is None else siblings.index(before)
    return index < len(keys) or siblings[index - len(keys):index] != list(keys)


def _publish(w, doc, keys, hide=()):
    # Organizational edits leave step order and the existing evaluated shapes intact.
    w.history.commit(doc, w.history.snapshot, hide_geometry=hide)
    w._show_document()
    for key in keys:
        parent = w.items[key].parent()
        while parent is not None:
            parent.setExpanded(True)
            parent = parent.parent()
    w.part_tree.select_keys(keys)
    w.tree.schedule_mask()


def edit_group(w, operation, key=None, destination=None, *, keys=()):
    if not w.can_switch() or not w.history:
        return
    if operation == "work":
        w.define_group_in_work_object(key[1])
        return
    doc = w.history.draft()
    selected = [key]
    hide = ()
    try:
        if operation == "new":
            g = doc.add_group(**_placement(key))
            selected = [("group", g["id"])]
        elif operation == "rename":
            is_group = key[0] == "group"
            original = (doc.group if is_group else doc.geometry)(key[1])["name"]
            title = "Rename ShapeSet" if is_group else "Rename Geometry"
            name, ok = QInputDialog.getText(w, title, "Name", text=original)
            if not ok or name.strip() == original:
                return
            (doc.rename_group if is_group else doc.rename_geometry)(key[1], name)
        elif operation == "wrap":
            group = shapesets.wrap(doc, keys)
            selected = [("group", group["id"])]
        elif operation == "unwrap":
            parent = doc.group(key[1])["parent_id"]
            children = shapesets.unwrap(doc, key[1])
            if key[1] in w.history.hidden_geometry:
                hide = [i for _, i in children]
            selected = children or [("group", parent)]
        elif operation in ("sort", "reorder"):
            if operation == "sort":
                order = shapesets.automatic_order(doc, key[1])
            else:
                from .shapesetdialogs import reorder
                order = reorder(w, doc, key[1])
            if order is None or order == [i for _, i in doc.group_children(key[1])]:
                return
            doc.set_group_order(key[1], order)
        elif operation == "parents":
            from .shapesetdialogs import move_with_parents
            choice = move_with_parents(w, doc, keys)
            if not choice:
                return
            selected, group = choice
            shapesets.move(doc, selected, group)
        elif operation == "move" and isinstance(destination, TreeInsertion):
            if not can_insert_rows(doc, keys, destination):
                return
            selected = list(keys)
            if destination.parent == ("part", None):
                doc.move_to_root(keys, before=destination.before)
            elif destination.parent[0] == "group":
                shapesets.move(doc, keys, destination.parent[1], before=destination.before)
            else:
                before = destination.before[1] if destination.before else None
                doc.reorder_nested_groups([i for _, i in keys], before_group=before, **_placement(destination.parent))
        elif operation == "move":
            if key and key[0] == "geometry" and type(destination) is int:
                destination = ("group", destination)
            keys = keys or [key]
            if not movable_roots(doc, keys, destination):
                return
            selected = shapesets.roots(doc, keys)
            if destination[0] == "group":
                shapesets.move(doc, selected, destination[1])
            else:
                doc.move_groups([i for _, i in selected], **_placement(destination))
        else:
            raise ValueError("Unknown ShapeSet command.")
    except ValueError as error:
        w.statusBar().showMessage(str(error))
        return
    _publish(w, doc, selected, hide)


def sets_menu(menu, w, keys):
    doc = w.history.document
    keys = shapesets.roots(doc, keys)
    has_geometry = any(kind == "geometry" for kind, _ in keys)
    if len(keys) > 1 or has_geometry:
        menu.addAction("Group into New ShapeSet", lambda: edit_group(w, "wrap", keys=keys))
    targets = [(("part", None), doc.name)]
    targets.extend((("body", b["id"]), b["name"]) for b in doc.bodies if "pending" not in b)
    targets.extend((("group", g["id"]), g["name"]) for g in doc.geometry_groups)
    move = None
    can_move_to_set = False
    for target, label in targets:
        if movable_roots(doc, keys, target):
            can_move_to_set |= target[0] == "group"
            if move is None:
                move = menu.addMenu("Move to ShapeSet" if has_geometry else "Move to...")
            action = move.addAction(label.replace("&", "&&"))
            action.triggered.connect(lambda checked=False, t=target: edit_group(w, "move", keys=keys, destination=t))
    if can_move_to_set:
        menu.addAction("Move with Parents...", lambda: edit_group(w, "parents", keys=keys))


def group_menu(menu, w, key):
    doc = w.history.document
    kind, i = key
    if kind == "group":
        work = menu.addAction("Define In Work Object", lambda: edit_group(w, "work", key))
        work.setEnabled(key != w.history.work_object)
        menu.addAction("New ShapeSet", lambda: edit_group(w, "new", key))
        menu.addAction("Rename...", lambda: edit_group(w, "rename", key))
        sets_menu(menu, w, [key])
        if len(doc.group_children(i)) > 1:
            menu.addAction("Reorder Children...", lambda: edit_group(w, "reorder", key))
            menu.addAction("Auto Sort", lambda: edit_group(w, "sort", key))
        if doc.group(i)["parent_id"] is not None:
            menu.addAction("Remove ShapeSet", lambda: edit_group(w, "unwrap", key))
        return
    item = doc.geometry(i)
    if any(references(item["params"])) or "profile" in item["params"]:
        def replace():
            w.start_geometry(item["kind"], i)
            if isinstance(w.panel, GeometryPanel):
                w.panel.replace_reference()
        menu.addAction("Replace Reference...", replace)
    menu.addAction("Rename...", lambda: edit_group(w, "rename", key))
    sets_menu(menu, w, [key])


class GeometryCommand:
    """Each nested input command owns a draft. Only the root can publish it."""
    def __init__(self, w):
        self.w = w
        self.stack = []
        self.timer = QTimer(w, singleShot=True, interval=35)
        self.timer.timeout.connect(lambda: self.evaluate(False, automatic=True))
        self.preview = None
        # Last accepted nested result, independent of the transient preview.
        self.baseline = None
        self.revision = 0
        self.preview_revision = self.pending_revision = self.accept_revision = None

    def start(self, kind, identifier=None, *, pasted=None):
        w = self.w
        w.preselection.clear()
        w.viewport.cancel_navigation()
        w._command_selection = w.part_selection.capture()
        picks = [((p.kind, p.index), p.sketch_ref, p.side if p.kind == "geometry" else None)
                 for p in w.part_selection.items]
        if not picks:
            picks = [(key, None, None) for key in w.part_tree.keys()]
        inputs = [value for key, ref, part in picks if (value := self.reference(key, kind, ref, part))]
        self.edit_id = identifier
        self.base = w.history.draft() if pasted is None else pasted
        if pasted is not None:
            inputs = []
        self.before = identifier
        if identifier is None and (consumer := self.base.consumer(w.active_body_id)):
            self.before = consumer["id"]
        w.state = "GeometryDefinition"
        w._saved_mode = w.viewport.mode
        w._selection_mode("all")
        w.viewport.select(None)
        self.open(kind, identifier, inputs)

    def open(self, kind, identifier=None, inputs=()):
        w = self.w
        self.revision += 1
        feature = deepcopy(self.base.geometry(identifier)) if identifier is not None else {"kind": kind}
        panel = w.panel = GeometryPanel(feature, w, document=self.base, editing=identifier is not None)
        if inputs:
            panel.preselect(inputs)
        panel.parameters_changed.connect(self.changed)
        panel.target_changed.connect(self._target_changed)
        panel.cancel_requested.connect(self.cancel)
        panel.evaluate_requested.connect(self.evaluate)
        panel.create_requested.connect(self.create)
        self.guides = GeometryGuides(w)
        w._place_panel(panel)
        w._set_busy(False)
        self.changed()

    def create(self, kind):
        if self.w.busy:
            return
        self.timer.stop()
        panel = self.w.panel
        self.guides.close()
        panel.hide()
        self.stack.append((panel, self.base, self.baseline))
        self.base = self.base.clone()
        self.preview = None
        self.render()
        self.open(kind)

    def back(self, accepted=None):
        w = self.w
        self.timer.stop()
        self.revision += 1
        self.guides.close()
        w.panel.hide()
        w.panel.deleteLater()
        w.panel, self.base, self.baseline = self.stack.pop()
        self.preview = None
        self.guides = GeometryGuides(w)
        if accepted is not None:
            self.base, self.baseline, item = accepted
            w.panel.document = self.base
            w.panel.pick({"geometry": item["id"]}, item["kind"], item["name"])
        w.panel.show()
        w.panel.raise_()
        w._set_busy(False)
        self.render()
        self.changed()

    def cancel(self):
        if self.stack:
            self.w.kernel.cancel()
            self.back()
        else:
            self.w.cancel_command()

    def shutdown(self):
        self.guides.close()
        self.timer.stop()
        self.timer.deleteLater()
        for panel, _, _ in self.stack:
            panel.deleteLater()
        self.stack.clear()

    def reference(self, key, command=None, sketch_ref=None, part=None):
        return self.selection(self.w, key, command, sketch_ref, part, getattr(self, "base", None))

    @staticmethod
    def selection(w, key, command=None, sketch_ref=None, part=None, base=None):
        """Resolve the same tree or viewport inputs in definition and paste panels."""
        kind, i = key
        if kind == "plane":
            return {"plane": i}, "Plane", f"{i} plane"
        if kind == "body" and command == "Intersection":
            return {"solid": i}, "solid", w.history.document.body(i)["name"]
        if kind == "sketch":
            sketch = w.history.document.sketch(i)
            if command not in (*SURFACES, "Projection", "Intersection") and sketch_ref and sketch_ref[0] == "e":
                entity = next((e for e in sketch["entities"] if e["id"] == sketch_ref[1]), None)
                if entity and entity["kind"] in ("circle", "arc", "line"):
                    return ({"sketch": i, "entity": entity["id"]}, entity["kind"],
                            f'{sketch["name"]} · {entity["kind"].title()}.{entity["id"]}')
            return {"sketch": i}, "Sketch", sketch["name"]
        if kind == "geometry":
            try:
                item = (base or w.history.document).geometry(i)
            except StopIteration:
                return
            ref = {"geometry": i}
            value = w.viewport.geometry_layer.values.get(i, item)
            shape, label = value["kind"], item["name"]
            if part:
                from .geometryview import subpart_label
                field, ident = part[:2]
                if field == "component":
                    component = next((c for c in value.get("components", ()) if c["key"] == ident), None)
                    if component is None:
                        return
                    shape = component["kind"]
                elif field == "edge":
                    shape = "edge"
                    if len(part) == 3:
                        ref["role"] = part[2]
                        shape = "Point"
                ref[field] = ident
                label += " · " + subpart_label(part, value)
            return ref, shape, label
        if kind in ("point", "edge", "face"):
            target = solid_target(w.visible_snapshot, kind, i)
            if "key" in target:
                shape = target["key"][0]
                return target, shape if shape in ("line", "circle", "arc") else kind, f"{kind.title()} {i+1}"

    def pick(self, key, x=None, y=None):
        w = self.w
        sketch_ref = part = xyz = None
        if x is not None and key[0] == "sketch":
            cell = w.sketch_display.picker.GetCellId()
            refs = w.sketch_display.cell_refs.get(key[1], ())
            if 0 <= cell < len(refs):
                sketch_ref = refs[cell]
        if x is not None and key[0] == "geometry":
            layer = w.viewport.geometry_layer
            hit = layer.pick(x, y, w.viewport.mode)
            if hit and hit[0] == key[1]:
                xyz = hit[1]
                part = layer.last_part
        selection = self.reference(key, w.panel.kind, sketch_ref, part)
        if not selection:
            w.statusBar().showMessage("Choose geometry with a unique reference.")
            return
        ref, kind, label = selection
        if x is not None:
            if key[0] == "face":
                hit = w.viewport.pick_surface(x, y)
                xyz = hit[1].tolist() if hit else None
            elif key[0] == "plane":
                from .references import PLANES
                f = PLANES[key[1]]
                n = np.cross(f["u"], f["v"])
                d = np.asarray(w.viewport.camera.direction)
                if abs(d@n) > 1e-9:
                    q = w.viewport.pivot_at(x, y)
                    xyz = (q + d*((f["o"]-q)@n)/(d@n)).tolist()
        if w.panel.pick(ref, kind, label, xyz=xyz):
            w._prompt()

    def result_at(self, x, y):
        panel = self.w.panel
        if self.preview and panel.results and panel.results.active:
            return self.w.viewport.geometry_layer.pick_result(x, y)

    def _target_changed(self):
        panel = self.w.panel
        if self.preview and panel.target and panel.results and self.w.viewport.geometry_layer.results:
            # Switch from choosing pieces back to picking original surfaces.
            self.preview = None
            self.render()
        self.w._prompt()

    def changed(self):
        self.guides.refresh()
        self.revision += 1
        self.timer.stop()
        self.w._prompt()
        results = self.w.panel.results
        if self.preview and results and results.active and self.w.viewport.geometry_layer.results:
            # Branch/region selections only recolor the current partition.
            # Defer final recomposition of the kept shape to Preview or OK.
            self.w.viewport.geometry_layer.color_results(results.included())
            return
        if self.w.panel.preview.isEnabled() and not self.w.busy:
            self.timer.start()
        elif self.preview is not None:
            self.preview = None
            self.render()

    def render(self):
        w = self.w
        if self.preview is None:
            if self.baseline is not None:
                w.viewport.geometry_layer.show(self.base, self.baseline)
            else:
                w.viewport.geometry_layer.show(w.history.document, w.visible_snapshot)
        else:
            doc, snap, ids = self.preview
            layer = w.viewport.geometry_layer
            layer.show(doc, snap, selected=ids)
            layer.excluded.update(ids)
            results = w.panel.results
            if results and len(results.choices) > 1:
                params = w.panel.params
                hidden = []
                if results.regions:
                    keys = ("target", "cutter") if w.panel.kind == "Trim" else ("target",)
                    hidden = [params[key]["geometry"] for key in keys if "geometry" in params.get(key, {})]
                layer.preview_results(ids[-1], results.choices, hidden)
                layer.color_results(results.included())
            self.guides.refresh(doc, snap, ids)
        w.viewport.redraw()

    def evaluate(self, apply=False, *, automatic=False):
        w = self.w
        if w.geometry_command is not self or w.busy:
            return
        self.timer.stop()
        panel = w.panel
        if panel.results and panel.target and panel.preview.isEnabled():
            panel.set_target("")
        revision = self.revision
        if self.pending_revision == revision:
            # OK during an automatic preview should accept that result, not
            # queue a second replay behind the one already in progress.
            if apply:
                self.accept_revision = revision
                w._set_busy(True)
                w.statusBar().showMessage("Computing geometry…")
            return
        if self.preview is not None and self.preview_revision == revision:
            if apply:
                self._accept(*self.preview)
            return
        draft = self.base.clone()
        ids = []
        for params in panel.repeated_params():
            if not self.stack and self.edit_id is not None:
                item = draft.geometry(self.edit_id)
                item["params"] = params
            else:
                item = draft.add_geometry(panel.kind, before=self.before, **params)
            ids.append(item["id"])
        def failed(reason):
            if w.geometry_command is self and revision == self.revision:
                panel.set_error(str(reason))
                w.statusBar().showMessage(str(reason))
                self.preview = None
                self.guides.refresh()
                self.render()

        def done(snapshot):
            if w.geometry_command is not self or revision != self.revision:
                return
            panel.set_error("")
            if apply or self.accept_revision == revision:
                self._accept(draft, snapshot, ids)
            else:
                self.preview = draft, snapshot, ids
                self.preview_revision = revision
                if panel.results:
                    panel.results.load(snapshot["geometries"][ids[-1]])
                self.render()
                w._prompt()

        def preview_ready(value, error):
            if w.geometry_command is not self or revision != self.revision:
                return
            self.pending_revision = None
            if self.accept_revision == revision or not automatic:
                w._set_busy(False)
            if error:
                self.accept_revision = None
                failed(error)
            else:
                done(value)

        if self.before is None and panel.kind == "Line":
            # Only an append can use the complete solid. A historical edit or
            # insertion before a Boolean consumer needs its own earlier inputs.
            try:
                result = appended_line(draft, self.baseline or w.history.snapshot, item)
            except ValueError as error:
                failed(error)
                return
            if result is not None:
                done(result)
                return
        # Always start from the retained Part, even inside nested commands.
        # A transient preview can be evicted as soon as another one finishes.
        # The worker checks the history, including downstream consumers.
        base = w.history.snapshot
        if base.get("_measure_token") or base.get("_solid_token"):
            if not automatic:
                w._set_busy(True)
                w.statusBar().showMessage("Computing geometry…")
            self.pending_revision = revision
            w.kernel.extend_geometry(draft, base, preview_ready)
            return
        if automatic:
            self.pending_revision = revision
            w.kernel.submit(draft, preview_ready)
        else:
            w._evaluate(draft, done, "Computing geometry…", on_error=failed)

    def _accept(self, draft, snapshot, ids):
        if self.stack:
            self.back((draft, snapshot, draft.geometry(ids[-1])))
            return
        w = self.w
        if w.body_commands.workflow:
            w._end_panel()
            w.body_commands.workflow.edited(draft, snapshot)
            return
        w.history.commit(draft, snapshot)
        w._end_panel()
        w._show_document()
        row = w.items["geometry", ids[-1]]
        w.tree.scrollToItem(row)
        actors = w.viewport.geometry_layer.actors.get(ids[-1])
        if actors:
            x, y = w.viewport.qt_position(actors[0].center)
            if not (0 < x < w.viewport.width() and 0 < y < w.viewport.height()):
                w.viewport.fit()
