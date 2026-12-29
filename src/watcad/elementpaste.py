"""Review and edit a clipboard transaction without publishing a partial Part."""
from copy import deepcopy

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from .document import KINDS
from .external import support_frame
from .panels import panel_button
from .repairui import ReferencePicker, _sync

_FIELDS = ("support", "projection", "axis", "direction", "first", "second")
_EDITABLE = ("feature", "measure", "geometry")


def _destination(w, clip, same_part):
    if w.part_tree.linked:
        selected = [(p.kind, p.index) for p in w.part_selection.items if p.kind in ("sketch", "plane", "geometry")]
    else:
        selected = w.part_tree.keys()
    # Repeated paste is useful with the original selection still active.
    if not selected or same_part and set(selected) == set(clip.keys) and (
            len(selected) > 1 or selected[0][0] in ("plane", "feature", "group")):
        if len(selected) == 1 and selected[0][0] == "group":
            group = w.history.document.group(selected[0][1])
            if group["parent_id"] is not None:
                return ("group", group["parent_id"])
            return ("body", group["body_id"]) if "body_id" in group else ("part", None)
        if any(kind in ("sketch", "feature") for kind, _ in clip.keys):
            return ("body", w.active_body_id)
        return w.history.work_object
    if len(selected) != 1:
        raise ValueError("Select one destination before pasting.")
    if selected[0][0] in ("isolated", "pending"):
        raise ValueError("Select an editable destination.")
    return selected[0]


def paste_elements(w, clip, same_part):
    from .elementcopy import prepare
    target = _destination(w, clip, same_part)
    body_id = w.active_body_id
    # A selected edge or face identifies its owner even in a multi-body Part.
    owners = {p.key[1] for p in w.part_selection.items if p.kind in ("face", "edge") and p.key}
    if w.part_tree.linked and len(owners) == 1 and target[0] in ("body", "group"):
        body_id = next(iter(owners))
        target = ("body", body_id)
    plan = prepare(w.history.draft(), clip, target=target, body_id=body_id, same_part=same_part)
    if not plan.keys:
        raise ValueError("Nothing to paste.")
    if w.part_tree.linked and len(plan.keys) == 1 and w.selected_support and "feature" in w.selected_support:
        kind, i = plan.keys[0]
        sid = i if kind == "sketch" else plan.items[i].get("sketch_id")
        if sid in plan.items:
            plan.items[sid]["support"] = deepcopy(w.selected_support)
            for issue in plan.issues:
                if issue["target"] == sid and issue["kind"] == "support":
                    issue.update(resolved=True, status="Replaced")
    dialog = PasteElements(w, plan)
    w.body_commands.workflow = dialog
    try:
        dialog.start()
    except Exception:
        dialog.reject()
        raise


class PasteElements(ReferencePicker):
    """A single feature uses its normal editor. A group owns one review and one Undo."""

    def __init__(self, w, plan):
        super().__init__(w, Qt.WindowType.Tool)
        self.owner, self.plan = w, plan
        self.document = plan.draft
        self.single = len(plan.keys) == 1
        self.original_keys = w.part_tree.keys()
        self.original_picks = w.part_selection.capture()
        self.issues = list(plan.issues)
        self.picking = self.reviewing = False
        self.preview = self.current = None
        self.rows = []
        self.setWindowTitle("Paste Elements" if not self.single else "Paste Definition")
        self.setMinimumWidth(414)
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Element", "Input", "Status"])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 144)
        self.tree.setColumnWidth(1, 98)
        self.tree.setMaximumHeight(245)
        layout.addWidget(self.tree)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setStyleSheet("color: #c13326;")
        layout.addWidget(self.message)
        self.choices = QComboBox()
        self.choices.activated.connect(self._choose)
        layout.addWidget(self.choices)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.edit = panel_button(controls, "Edit…", self.edit_selected)
        self.replace = panel_button(controls, "Replace Reference", self.begin_pick)
        self.isolate = panel_button(controls, "Isolate", self.isolate_selected)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.ok = panel_button(buttons, "OK", lambda: self.evaluate(True), primary=True)
        self.show_preview = panel_button(buttons, "Preview", lambda: self.evaluate(False))
        self.cancel = panel_button(buttons, "Cancel", self.reject)
        self.tree.currentItemChanged.connect(self.row_changed)
        self.tree.itemDoubleClicked.connect(lambda *_: self.edit_selected())
        for s in self.document.sketches:
            if s["id"] in plan.items and not any(
                    i["target"] == s["id"] and i["kind"] == "support" for i in self.issues):
                self.issues.append(dict(target=s["id"], kind="support", original=s["support"],
                                        resolved=True, fallback=None, label="Sketch support"))

    def start(self):
        key = self.plan.keys[0]
        if self.single and self.can_edit(key) and not self.blocked(key):
            self.open_editor(key)
        else:
            self.review()

    def can_edit(self, key):
        kind, i = key
        item = self.plan.items.get(i, {})
        return kind in _EDITABLE and item.get("kind") != "Solid" and not item.get("fixed")

    def blocked(self, key):
        ranks = self.document.ranks()
        for issue in self.issues:
            if issue["resolved"]:
                continue
            if issue["target"] == key[1]:
                # A blank single selection field can be filled in its own
                # editor. Nested and list inputs need a specific slot first.
                if issue["kind"] == "geometry" and len(issue["path"]) > 1:
                    return True
                continue
            if (issue["kind"] != "measure"
                    and ranks.get(issue["target"], -1) < ranks.get(key[1], float("inf"))):
                return True
        return False

    def _kind(self, identifier):
        for kind, objects in (("feature", self.document.features), ("geometry", self.document.geometry_features),
                              ("measure", self.document.measures), ("sketch", self.document.sketches)):
            if any(x["id"] == identifier for x in objects):
                return kind, identifier
        return None

    def review(self, message=""):
        w = self.owner
        w.body_commands.dialog = self
        w.state = "Repairing"
        w.preview_active = False
        w.preselection.clear()
        self.reviewing = True
        self.preview = None
        self.message.setText(message)
        self.rows = []
        with QSignalBlocker(self.tree):
            self.tree.clear()
            def add(key, label, field, status, issue=None):
                self.rows.append((key, issue))
                row = QTreeWidgetItem(self.tree, [label, field, status])
                row.setToolTip(0, label)
                row.setToolTip(1, issue["label"] if issue else field)
                if issue and not issue["resolved"]:
                    row.setForeground(2, QColor("#d64036"))
            for key in self.plan.keys:
                obj = self.plan.items[key[1]]
                add(key, obj["name"], "", "Ready")
            for issue in self.issues:
                obj = self.plan.items[issue["target"]]
                status = issue.get("status") or ("Required" if not issue["resolved"] else
                                                 "Isolated" if issue.get("fallback") is not None else "Ready")
                add(self._kind(issue["target"]), obj["name"], issue["kind"].title(), status, issue)
            first = next((i for i, (_, issue) in enumerate(self.rows)
                          if issue and not issue["resolved"]), 0)
            self.tree.setCurrentItem(self.tree.topLevelItem(first))
        self._original()
        self.row_changed()
        w._place_panel(self)

    def _original(self):
        w = self.owner
        with _sync(w):
            w._show_snapshot(w._work_snapshot())
            w.sketch_display.refresh()

    def _row(self):
        return self.rows[self.tree.indexOfTopLevelItem(self.tree.currentItem())]

    @property
    def issue(self):
        return self._row()[1]

    def row_changed(self, *_):
        self.picking = False
        self.choices.hide()
        self.buttons(False)
        self.owner._prompt()

    def prompt(self):
        if self.picking:
            return "Select a replacement in the 3D view or the tree, or choose a reference from the list."
        if self.preview:
            return "Preview ready. Choose OK to paste all elements or Cancel to discard."
        return "Review the copied elements. Edit a definition or replace a required input before pasting."

    def buttons(self, busy):
        self.owner._set_busy(busy)
        if not self.rows:
            return
        key, issue = self._row()
        self.tree.setEnabled(not busy)
        self.edit.setEnabled(not busy and bool(key and self.can_edit(key) and not self.blocked(key)))
        self.replace.setEnabled(not busy and bool(issue and issue["kind"] in (*_FIELDS, "geometry")))
        self.isolate.setEnabled(not busy and bool(issue and issue.get("fallback") is not None))
        ready = not busy and all(i["resolved"] for i in self.issues)
        self.show_preview.setEnabled(ready)
        self.ok.setEnabled(ready and (self.single or self.preview is not None))

    def begin_pick(self):
        if not self.replace.isEnabled():
            return
        self.preview = None
        self.message.clear()
        self._original()
        self.picking = True
        if self.issue["kind"] == "geometry":
            self.choices.clear()
            self.options = [None]
            self.choices.addItem("Choose geometry in the tree or the 3D view…")
            self.choices.show()
        else:
            self._options()
        self.buttons(False)
        self.owner._prompt()

    def _projection_inputs(self):
        sketch = self.document.sketch(self.issue["target"])
        record = self.issue.get("fallback") or self.issue["original"]
        if not sketch.get("support"):
            raise ValueError("Select a sketch support before replacing a projection.")
        support = sketch["support"]
        if (support.get("feature") in self.plan.items or support.get("geometry") in self.plan.items):
            frame = self.issue.get("frame")
            if frame is None:
                raise ValueError("Choose an existing sketch support before replacing this projection.")
        else:
            frame = support_frame(self.owner.visible_snapshot, support)
        return frame, record["geometry"]["kind"], record["center"]

    def isolate_selected(self):
        if self.isolate.isEnabled():
            self.assign(self.issue["fallback"], "Isolated")

    def assign(self, ref, text):
        try:
            self.plan.replace(self.issue, deepcopy(ref))
        except (ValueError, KeyError, TypeError, StopIteration) as exc:
            self.message.setText(str(exc) or "Select a compatible input.")
            return
        self.issue["status"] = text
        if self.preview:
            self._original()
        self.preview = None
        self.tree.currentItem().setText(2, text)
        self.tree.currentItem().setForeground(2, QColor("#168555"))
        self.message.clear()
        self.row_changed()

    def pick_plane(self, plane):
        if self.picking and self.issue["kind"] == "geometry":
            self._geometry_pick(("plane", plane))
        else:
            super().pick_plane(plane)

    def pick_geometry(self, ident):
        if self.picking and self.issue["kind"] == "geometry":
            return self._geometry_pick(("geometry", ident))
        return super().pick_geometry(ident)

    def pick_tree(self, key):
        if not self.picking:
            return
        if self.issue["kind"] == "geometry":
            self._geometry_pick(key)
        elif key[0] == "geometry":
            self.pick_geometry(key[1])
        elif key[0] == "plane":
            self.pick_plane(key[1])

    def _geometry_pick(self, key, part=None, sketch_ref=None):
        from .geometrypanel import _reference_type, accepts_reference
        from .geometryui import GeometryCommand
        item = self.plan.items[self.issue["target"]]
        selection = GeometryCommand.selection(self.owner, key, item["kind"], sketch_ref, part)
        if selection:
            ref, kind, label = selection
            field = next(k for k in reversed(self.issue["path"]) if isinstance(k, str))
            actual = _reference_type(ref, kind, self.document)
            if accepts_reference(item["kind"], item["params"].get("method"), field, actual):
                self.assign(ref, label)
                return True
        self.message.setText("Select a compatible input for " + self.issue["label"] + ".")
        return False

    def pick(self, x, y):
        if not self.picking or self.owner.busy:
            return
        if self.issue["kind"] != "geometry":
            super().pick(x, y)
            return
        w = self.owner
        view = w.viewport
        if (sid := w.sketch_display.pick(x, y)) is not None:
            cell = w.sketch_display.picker.GetCellId()
            refs = w.sketch_display.cell_refs.get(sid, ())
            ref = refs[cell] if 0 <= cell < len(refs) else None
            if self._geometry_pick(("sketch", sid), sketch_ref=ref):
                return
        part = None
        if hit := view.geometry_layer.pick(x, y, "all"):
            key = "geometry", hit[0]
            part = view.geometry_layer.last_part
        elif plane := view.pick_datum(x, y):
            key = "plane", plane
        elif hit := view.pick(x, y, "all"):
            key = hit.kind, hit.index
        else:
            return
        self._geometry_pick(key, part)

    def edit_selected(self):
        if self.edit.isEnabled():
            self.open_editor(self._row()[0])

    def open_editor(self, key):
        from .geometryui import GeometryCommand
        from .measureui import MeasureCommand
        w = self.owner
        kind, i = self.current = key
        self.preview = None
        self.hide()
        w.body_commands.dialog = None
        w.state = "Idle"
        if self.reviewing:
            self._original()
        self.message.clear()
        draft = self.document.clone()
        if kind != "measure" and not self.single:
            # Later inputs may still require assignment. Validate just this
            # prefix in the sub-editor and replay everything in the final preview.
            draft = draft.through_feature(i)
        item = self.plan.items[i]
        if kind == "measure":
            record = deepcopy(item)
            if record["kind"] == "inertia" and None in record["targets"]:
                record["targets"] = []
            MeasureCommand(w, item["kind"], pasted=record).start()
        elif kind == "geometry":
            w.geometry_command = GeometryCommand(w)
            w.geometry_command.start(item["kind"], i, pasted=draft)
        elif item["kind"] in KINDS:
            # A copied sketch has no frame in the published snapshot.
            def prepared(snapshot):
                w.state = "Idle"
                w.start_feature(item["kind"], i, pasted=draft, inputs=snapshot)
                if item["sketch_id"] in self.plan.items:
                    button = QPushButton("Change Sketch Support…")
                    button.setAutoDefault(False)
                    button.clicked.connect(self.support)
                    sketch = w.panel.sketch
                    sketch.currentIndexChanged.connect(
                        lambda: button.setEnabled(sketch.currentData() in self.plan.items))
                    w.panel.main_column.insertWidget(1, button)
                    w.panel.change_support = button
            w.state = "PreparingPaste"
            w._evaluate(draft.before_feature(i), prepared, "Preparing copied profile…", on_error=self.failed)
        else:
            w.start_feature(item["kind"], i, pasted=draft)
            if not w.panel:
                self.edit_cancelled()

    def support(self):
        w = self.owner
        if w.busy:
            return
        item = self.plan.items[self.current[1]]
        try:
            item.update(w.panel.values())
        except ValueError:
            pass
        sid = item["sketch_id"]
        w._end_panel()
        self.review()
        for row, (_, issue) in enumerate(self.rows):
            if issue and issue["target"] == sid and issue["kind"] == "support":
                self.tree.setCurrentItem(self.tree.topLevelItem(row))
                self.begin_pick()
                return

    def edit_cancelled(self):
        if self.reviewing:
            self.review()
        else:
            self.reject()

    def edited(self, draft, snapshot):
        """Only an accepted single edit or the final batch preview may publish."""
        if self.single and self.current == self.plan.keys[0]:
            self.commit(draft, snapshot)
            return
        kind, ident = self.current
        if kind == "geometry":
            value = draft.geometry(ident)
            original = {g["id"] for g in self.document.geometry_features}
            order = self.document.step_ids()
            for g in draft.geometry_features:
                if g["id"] not in original:
                    self.document.geometry_features.append(g)
                    order.insert(order.index(ident), g["id"])
                    parent = self.document.group(g["group_id"])
                    if "child_order" in parent:
                        parent["child_order"].append(g["id"])
            self.document.set_order(order)
            self.document.next_id = draft.next_id
            self.document.name_counters.update(draft.name_counters)
        else:
            value = next(f for f in draft.features if f["id"] == ident)
        # An editor can explicitly remove optional fields, e.g. Variable pitch.
        self.plan.items[ident].clear()
        self.plan.items[ident].update(value)
        self._resolved(ident)
        self.review()

    def _resolved(self, ident):
        for issue in self.issues:
            if issue["target"] == ident:
                issue.update(resolved=True, status="Updated")

    def measure_edited(self, record):
        i = self.current[1]
        record.pop("id")
        self.plan.items[i].update(record, error="")
        self._resolved(i)
        if self.single:
            self.owner.state = "PreparingPaste"
            self.evaluate(True)
        else:
            self.review()

    def failed(self, reason):
        self.review(str(reason) or "Check the copied inputs.")

    def evaluate(self, commit):
        if self.owner.busy or not all(issue["resolved"] for issue in self.issues):
            return
        if commit and self.preview:
            self.commit(*self.preview)
            return
        self.picking = False
        self.choices.hide()
        self.buttons(True)
        self.message.clear()
        self.owner.state = "Repairing" if self.owner.body_commands.dialog else "PreparingPaste"
        draft = self.document.clone()
        try:
            self.plan.prune_inputs(draft)
        except (ValueError, StopIteration) as exc:
            self.failed(exc)
            return

        def completed(snapshot):
            for record in draft.measures:
                result = snapshot.get("measure_results", {}).get(record["id"])
                if record["id"] in self.plan.items and isinstance(result, str):
                    self.failed(result)
                    return
            if commit:
                self.commit(draft, snapshot)
            else:
                self.preview = draft, snapshot
                w = self.owner
                with _sync(w):
                    w._show_snapshot(snapshot)
                    w.sketch_display.refresh()
                    w.viewport.geometry_layer.show(draft, w.visible_snapshot)
                    self._preview_sketches(draft, snapshot)
                self.buttons(False)
                w._prompt()
        self.owner._evaluate(draft, completed, "Checking pasted elements…", on_error=self.failed)

    def _preview_sketches(self, draft, snapshot):
        from .sketchdisplay import _mesh, SELECTED
        display = self.owner.sketch_display
        for s in draft.sketches:
            i = s["id"]
            if i in self.plan.items and i in snapshot["frames"]:
                mesh = _mesh(snapshot.get("resolved_sketches", {}).get(i, s), snapshot["frames"][i])
                if mesh is not None:
                    actor = display._add_actor(mesh, pickable=False)
                    actor.prop.color, actor.prop.line_width = SELECTED, 3

    def commit(self, draft, snapshot):
        w = self.owner
        try:
            w.history.commit(draft, snapshot)
        except ValueError as exc:
            self.failed(exc)
            return
        keys = self.plan.keys
        self.finish()
        if selected := [k for k in keys if k in w.items]:
            w.part_tree.select_keys(selected)

    def finish(self):
        w = self.owner
        w.body_commands.dialog = w.body_commands.workflow = None
        w.state = "Idle"
        self.hide()
        w._show_document()
        self.deleteLater()

    def reject(self):
        w = self.owner
        if w.body_commands.workflow is self:
            if w.busy:
                w.kernel.cancel()
            self.finish()
            if self.original_picks:
                w.part_selection.restore(self.original_picks)
            elif selected := [k for k in self.original_keys if k in w.items]:
                w.part_tree.select_keys(selected)
