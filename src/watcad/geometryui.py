"""ShapeSet management and transactional construction commands."""
from copy import deepcopy

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QInputDialog

from .chrome import ToolPalette, TreeInsertion
from .geohistory import ancestors, appended_line, group_roots, references, SURFACES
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
                         ("3D Curves", ("Circle", "Arc", "Spline")), ("Surfaces", SURFACES)):
        palette = ToolPalette(w.part_toolbar, title.replace(" ", "")+"Palette", title)
        w.geometry_palettes.append(palette)
        for kind in names:
            action = QAction(geometry_icon(kind), kind, w)
            action.setData(kind)
            palette.add_command(action)
            action.triggered.connect(lambda checked=False, k=kind: w.start_geometry(k))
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
    if not keys or any(kind != "group" for kind, _ in keys):
        return []
    kind, ident = destination
    roots = group_roots(doc, [i for _, i in keys])
    if kind == "group" and set(roots).intersection(ancestors(doc, "group", ident)):
        return []
    if kind == "body" and "pending" in doc.body(ident):
        return []
    placement = _placement(destination)
    if not any(doc.group(i)["parent_id"] != placement.get("parent_id") or
               doc.group(i).get("body_id") != placement.get("body_id") for i in roots):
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
    else:
        if parent[0] not in ("body", "group") or any(kind != "group" for kind, _ in keys):
            return False
        if parent[0] == "body" and "pending" in doc.body(parent[1]):
            return False
        if parent[0] == "group" and set(ancestors(doc, *parent)).intersection(i for _, i in keys):
            return False
        placement = _placement(parent)
        siblings = [("group", g["id"]) for g in doc.geometry_groups
                    if g["parent_id"] == placement.get("parent_id") and g.get("body_id") == placement.get("body_id")]
    if before is not None and before not in siblings:
        return False
    index = len(siblings) if before is None else siblings.index(before)
    return index < len(keys) or siblings[index - len(keys):index] != list(keys)


def _publish(w, doc, keys):
    # Organizational edits leave step order and the existing evaluated shapes intact.
    w.history.commit(doc, w.history.snapshot)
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
    try:
        if operation == "new":
            g = doc.add_group(**_placement(key))
            selected = [("group", g["id"])]
        elif operation == "rename":
            original = doc.group(key[1])["name"]
            name, ok = QInputDialog.getText(w, "Rename ShapeSet", "Name", text=original)
            if not ok or name.strip() == original:
                return
            doc.rename_group(key[1], name)
        elif operation == "wrap":
            group = doc.group_sets([i for _, i in keys])
            selected = [("group", group["id"])]
        elif operation == "move" and key and key[0] == "geometry":
            doc.geometry(key[1])["group_id"] = destination
        elif operation == "move" and isinstance(destination, TreeInsertion):
            if not can_insert_rows(doc, keys, destination):
                return
            selected = list(keys)
            if destination.parent == ("part", None):
                doc.move_to_root(keys, before=destination.before)
            else:
                before = destination.before[1] if destination.before else None
                doc.reorder_nested_groups([i for _, i in keys], before_group=before, **_placement(destination.parent))
        elif operation == "move":
            roots = movable_roots(doc, keys or [key], destination)
            if not roots:
                return
            doc.move_groups(roots, **_placement(destination))
            selected = [("group", i) for i in roots]
        else:
            raise ValueError("Unknown ShapeSet command.")
    except ValueError as error:
        w.statusBar().showMessage(str(error))
        return
    _publish(w, doc, selected)


def sets_menu(menu, w, keys):
    doc = w.history.document
    if len(keys) > 1 and len(group_roots(doc, [i for _, i in keys])) > 1:
        menu.addAction("Group into New ShapeSet", lambda: edit_group(w, "wrap", keys=keys))
    targets = [(("part", None), doc.name)]
    targets.extend((("body", b["id"]), b["name"]) for b in doc.bodies if "pending" not in b)
    targets.extend((("group", g["id"]), g["name"]) for g in doc.geometry_groups)
    move = None
    for target, label in targets:
        if movable_roots(doc, keys, target):
            if move is None:
                move = menu.addMenu("Move to...")
            action = move.addAction(label.replace("&", "&&"))
            action.triggered.connect(lambda checked=False, t=target: edit_group(w, "move", keys=keys, destination=t))


def group_menu(menu, w, key):
    doc = w.history.document
    kind, i = key
    if kind == "group":
        work = menu.addAction("Define In Work Object", lambda: edit_group(w, "work", key))
        work.setEnabled(key != w.history.work_object)
        menu.addAction("New ShapeSet", lambda: edit_group(w, "new", key))
        menu.addAction("Rename...", lambda: edit_group(w, "rename", key))
        sets_menu(menu, w, [key])
        return
    item = doc.geometry(i)
    if any(references(item["params"])) or "profile" in item["params"]:
        def replace():
            w.start_geometry(item["kind"], i)
            if isinstance(w.panel, GeometryPanel):
                w.panel.replace_reference()
        menu.addAction("Replace Reference...", replace)
    options = [g for g in doc.geometry_groups if g["id"] != item["group_id"]]
    if options:
        move = menu.addMenu("Move to ShapeSet")
        for target in options:
            move.addAction(target["name"].replace("&", "&&"),
                           lambda checked=False, t=target["id"]: edit_group(w, "move", key, t))


class GeometryCommand:
    """Each nested input command owns a draft. Only the root can publish it."""
    def __init__(self, w):
        self.w = w
        self.stack = []
        self.timer = QTimer(w, singleShot=True, interval=170)
        self.timer.timeout.connect(lambda: self.evaluate(False, automatic=True))
        self.preview = None
        # Last accepted nested result, independent of the transient preview.
        self.baseline = None
        self.revision = 0
        self.preview_revision = self.pending_revision = self.accept_revision = None

    def start(self, kind, identifier=None):
        w = self.w
        w.preselection.clear()
        w.viewport.cancel_navigation()
        w._command_selection = w.part_selection.capture()
        picks = [((p.kind, p.index), p.sketch_ref) for p in w.part_selection.items]
        if not picks:
            picks = [(key, None) for key in w.part_tree.keys()]
        inputs = [value for key, ref in picks if (value := self.reference(key, kind, ref))]
        self.edit_id = identifier
        self.base = w.history.draft()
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
        panel.target_changed.connect(w._prompt)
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

    def reference(self, key, command=None, sketch_ref=None):
        w = self.w
        kind, i = key
        if kind == "plane":
            return {"plane": i}, "Plane", f"{i} plane"
        if kind == "sketch":
            sketch = w.history.document.sketch(i)
            if command not in SURFACES and sketch_ref and sketch_ref[0] == "e":
                entity = next((e for e in sketch["entities"] if e["id"] == sketch_ref[1]), None)
                if entity and entity["kind"] in ("circle", "arc", "line"):
                    return ({"sketch": i, "entity": entity["id"]}, entity["kind"],
                            f'{sketch["name"]} · {entity["kind"].title()}.{entity["id"]}')
            return {"sketch": i}, "Sketch", sketch["name"]
        if kind == "geometry":
            try:
                item = self.base.geometry(i) if hasattr(self, "base") else w.history.document.geometry(i)
            except StopIteration:
                return
            return {"geometry": i}, item["kind"], item["name"]
        if kind in ("point", "edge", "face"):
            target = solid_target(w.visible_snapshot, kind, i)
            if "key" in target:
                shape = target["key"][0]
                return target, shape if shape in ("line", "circle", "arc") else kind, f"{kind.title()} {i+1}"

    def pick(self, key, x=None, y=None):
        w = self.w
        sketch_ref = None
        if x is not None and key[0] == "sketch":
            cell = w.sketch_display.picker.GetCellId()
            refs = w.sketch_display.cell_refs.get(key[1], ())
            if 0 <= cell < len(refs):
                sketch_ref = refs[cell]
        selection = self.reference(key, w.panel.kind, sketch_ref)
        if not selection:
            w.statusBar().showMessage("Choose geometry with a unique reference.")
            return
        ref, kind, label = selection
        xyz = None
        if x is not None:
            if key[0] == "geometry":
                layer = w.viewport.geometry_layer
                hit = layer.pick(x, y, w.viewport.mode)
                if hit and hit[0] == key[1]:
                    xyz = hit[1]
                    if kind in SURFACES and layer.last_face is not None:
                        ref["face"] = int(layer.last_face)
            elif key[0] == "face":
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

    def changed(self):
        self.guides.refresh()
        self.revision += 1
        self.timer.stop()
        self.w._prompt()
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
            layer.show(doc, snap)
            layer.excluded.update(ids)
            layer.highlight(ids)
            self.guides.refresh(doc, snap, ids)
        w.viewport.redraw()

    def evaluate(self, apply=False, *, automatic=False):
        w = self.w
        if w.geometry_command is not self or w.busy:
            return
        self.timer.stop()
        panel = w.panel
        revision = self.revision
        if self.pending_revision == revision:
            # OK during an automatic preview should accept that result, not
            # queue a second replay behind the one already in progress.
            if apply:
                self.accept_revision = revision
                w._set_busy(True)
                w.statusBar().showMessage("Computing geometry…")
            return
        if apply and self.preview is not None and self.preview_revision == revision:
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
                self.render()
                w._prompt()

        def preview_ready(value, error):
            if w.geometry_command is not self or revision != self.revision:
                return
            self.pending_revision = None
            if self.accept_revision == revision:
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
