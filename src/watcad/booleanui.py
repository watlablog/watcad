"""Body operands and transient Boolean definitions in the Part Design workbench."""

from PySide6.QtCore import QEvent, QSignalBlocker, QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QVBoxLayout,
)

from .booleanview import RegionDisplay
from .chrome import tool_icon
from .dependencies import DependencyGraph
from .document import BOOLEAN_KINDS
from .graphics import TOPOLOGY
from .panels import panel_button

LABELS = {name: name for name in BOOLEAN_KINDS}
LABELS.update(UnionTrim="Union Trim", RemoveLump="Remove Lump")
MULTIPLE = ("Add", "Remove", "Assemble")
REGIONS = ("UnionTrim", "RemoveLump")
ROLE = Qt.ItemDataRole.UserRole


def _owner(snapshot, kind, index):
    if kind == "face":
        return snapshot["faces"][index]["body_id"]
    if kind in ("point", "edge"):
        return snapshot[kind + "_body_ids"][index]


def _preselected(w):
    if w.part_selection.items:
        return list(dict.fromkeys(i for item in w.part_selection.items
                                  if (i := _owner(w.visible_snapshot, item.kind, item.index)) is not None))
    return w.part_tree.ordered_bodies()


def _can_refine_legacy_trim(doc, feature):
    """Upgrade only on explicit re-edit, never during Open or a parent rebuild."""
    if feature["kind"] != "UnionTrim" or "refine" in feature:
        return False
    # Body order also protects implicit uses, e.g. a later face fillet
    # that depends on the whole perimeter rather than a named single edge.
    if DependencyGraph(doc).children(("feature", feature["id"])):
        return False
    return not any(key[0] in TOPOLOGY and key[1] == feature["body_id"]
                   for key in doc.appearance)


class BooleanPanel(QDialog):
    """Modeless. The worker gets a fresh draft for each preview, never the live part."""

    def __init__(self, w, kind, identifier=None, *, pasted=None):
        super().__init__(w, Qt.WindowType.Tool)
        self.window, self.view = w, w.viewport
        self.kind, self.identifier = kind, identifier
        self.pasted = pasted is not None
        self.doc = pasted if self.pasted else w.history.document
        self.edited = next((f for f in self.doc.features if f["id"] == identifier), None)
        self.upgrade_trim = self.edited is not None and _can_refine_legacy_trim(self.doc, self.edited)
        self.base = self.doc.before_feature(identifier) if self.edited else self.doc
        self.blocked_tools = set()
        self.tools = []
        self.marks = {}
        self.records = {}
        self.overlay = RegionDisplay(self.view, self.doc.appearance)
        self.hidden_operands = set()
        self.original = None
        self.waiting = False
        self.result = None
        self.lump = kind == "RemoveLump"
        self.trim = kind in REGIONS
        self.selecting = "remove"
        self.setWindowTitle({"UnionTrim": "Trim Definition", "RemoveLump": "Remove Lump Definition"}
                            .get(kind, LABELS[kind] + " Definition"))
        self.setMinimumWidth(334)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.target = QComboBox()
        self.target.setAccessibleName("Target body")
        self.names = {b["id"]: b["name"] for b in self.base.bodies if "pending" not in b}
        self.negative = self.base.negative_bodies()
        for owner, name in self.names.items():
            icon = "NegativeBody" if owner in self.negative else "Body"
            self.target.addItem(tool_icon(icon), name, owner)
        initial = _preselected(w) if not self.edited else []
        if self.edited:
            target = self.edited["body_id"]
            if not self.lump:
                self.tools = [self.edited["tool_body_id"]]
            self.marks = {key: field for field in ("keep", "remove", "fill") for key in self.edited[field]}
        else:
            target = (initial[0] if len(initial) == 1 else w.active_body_id) if self.lump else 0
            if not self.lump:
                self.tools = [i for i in initial if i and self._available(i)]
                if len(self.tools) > 1 and kind not in MULTIPLE:
                    self.tools.clear()
        self.excluded = QLabel()
        self.excluded.setWordWrap(True)
        self.excluded.setStyleSheet("color:#a65d04")
        self.excluded.hide()
        layout.addWidget(self.excluded)
        self.initial = initial
        self.target.setCurrentIndex(max(0, self.target.findData(target)))
        self.target.setEnabled(not self.edited)
        form.addRow("Target body", self.target)
        self.after = QLabel()
        form.addRow("After", self.after)

        def row():
            line = QHBoxLayout()
            layout.addLayout(line)
            return line

        if not self.lump:
            layout.addWidget(QLabel("Tool bodies" if self.multi else "Tool body"))
            self.tools_list = QListWidget()
            self.tools_list.setMaximumHeight(86 if self.multi else 46)
            layout.addWidget(self.tools_list)
            line = row()
            panel_button(line, "Remove", self.drop_tool)
            panel_button(line, "Clear", self.clear_tools)
            if self.multi:
                panel_button(line, "↑", lambda: self.move_tool(-1)).setToolTip("Move up")
                panel_button(line, "↓", lambda: self.move_tool(1)).setToolTip("Move down")
        if self.trim:
            line = row()
            self.pick_buttons = {}
            for field, label in (("remove", "Faces to remove"), ("keep", "Faces to keep")):
                b = panel_button(line, label, lambda checked=False, k=field: self.mode(k), checkable=True)
                self.pick_buttons[field] = b
            self.region_list = QListWidget()
            self.region_list.setMaximumHeight(145)
            self.region_list.setMouseTracking(True)
            self.region_list.itemClicked.connect(lambda item: self.mark(item.data(ROLE)))
            self.region_list.itemEntered.connect(lambda item: self.hover(item.data(ROLE)))
            self.region_list.viewport().installEventFilter(self)
            layout.addWidget(self.region_list)
            if self.lump:
                self.cavities = QCheckBox("Select closed cavities through solid")
                self.cavities.setEnabled(False)
                self.cavities.toggled.connect(self.overlay.show_cavities)
                self.cavities.toggled.connect(w._prompt)
                layout.addWidget(self.cavities)
            panel_button(row(), "Clear selection", self.clear_marks)
        self.summary, self.error = QLabel(), QLabel()
        for label in (self.summary, self.error):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.error.setStyleSheet("color:#c03730")
        line = row()
        self.ok = panel_button(line, "OK", lambda: self.evaluate(True), primary=True)
        self.preview = panel_button(line, "Preview", self.preview_clicked)
        self.cancel = panel_button(line, "Cancel", self.reject)
        self.target.currentIndexChanged.connect(self.change_target)
        self.auto_preview = QTimer(self, singleShot=True, interval=90)
        self.auto_preview.timeout.connect(lambda: self.evaluate(False))

    @property
    def multi(self):
        return self.kind in MULTIPLE and self.identifier is None

    @property
    def owner(self):
        return self.target.currentData()

    def _available(self, owner):
        consumer = self.doc.consumer(owner)
        return owner in self.names and owner not in self.blocked_tools and (consumer is None or consumer is self.edited)

    def start(self):
        w = self.window
        w._command_selection = w.part_selection.capture()
        w.preselection.clear()
        self.view.cancel_navigation()
        self.view.select(None)
        w.state = "BooleanDefinition"
        w.panel = w.boolean_command = self
        w.tree.itemClicked.connect(self.tree_click)
        self.view.interactor.installEventFilter(self)
        w._place_panel(self)
        w._set_busy(False)
        self.change_target()

    def shutdown(self):
        self.auto_preview.stop()
        self.window.kernel.cancel()
        self.view.interactor.removeEventFilter(self)
        self.window.tree.itemClicked.disconnect(self.tree_click)
        self.overlay.clear()
        self.hide()

    def reject(self):
        if self.window.boolean_command is self:
            self.window.cancel_command()

    def change_target(self):
        selected = self.initial or self.tools
        self.initial = []
        if not self.edited:
            self.marks.clear()
        prefix = self.base if self.edited else self.doc.work_prefix(self.owner)
        earlier = set(prefix.step_ids())
        self.blocked_tools = {obj["body_id"] for obj in (*self.doc.features, *self.doc.sketches)
                              if obj["id"] not in earlier}
        self.tools = [i for i in self.tools if i != self.owner and self._available(i)]
        self.excluded.hide()
        if not self.lump:
            skipped = [i for i in selected if i != self.owner and i not in self.tools]
            if skipped:
                self.excluded.setText("Some bodies were skipped. Choose independent tools available at this step."
                                      if self.multi else "Choose one available tool body.")
                self.excluded.show()
        previous = [f for f in prefix.features if f.get("body_id", 0) == self.owner]
        self.after.setText(previous[-1]["name"] if previous else "Start of body")
        self.invalidate()
        self.records.clear()
        self.original = None
        if prefix is self.doc:
            self.original = self.window.history.snapshot
            self.refresh_tools()
        else:
            def prepared(snapshot):
                self.original = snapshot
                self.refresh_tools()
            self.request(prefix, prepared, lock=True)

    def tree_click(self, item, column=0):
        kind, owner = item.data(0, ROLE)
        if kind == "body":
            self.toggle(owner)

    def toggle(self, owner):
        if self.window.busy or self.original is None:
            return
        if self.lump:
            if not self.edited and owner in self.names:
                self.target.setCurrentIndex(self.target.findData(owner))
            return
        if owner == self.owner or owner == 0:
            self.error.setText("Select another tool body. PartBody can only be a target.")
            return
        if owner in self.blocked_tools:
            self.error.setText("This body has later features. Choose a tool available before this operation.")
            return
        if not self._available(owner):
            self.error.setText("Choose an independent body without unresolved errors.")
            return
        self.excluded.hide()
        if owner in self.tools:
            self.tools.remove(owner)
        elif self.multi:
            self.tools.append(owner)
        else:
            self.tools = [owner]
        self.marks.clear()
        self.refresh_tools()

    def drop_tool(self):
        if self.tools and self.tools_list.currentRow() >= 0:
            self.toggle(self.tools[self.tools_list.currentRow()])

    def clear_tools(self):
        if self.window.busy:
            return
        self.excluded.hide()
        self.tools.clear()
        self.marks.clear()
        self.refresh_tools()

    def move_tool(self, delta):
        if self.window.busy:
            return
        i = self.tools_list.currentRow()
        if i >= 0 and 0 <= i + delta < len(self.tools):
            self.tools.insert(i + delta, self.tools.pop(i))
            self.refresh_tools()
            self.tools_list.setCurrentRow(i + delta)

    def invalidate(self):
        self.window.kernel.cancel()
        self.auto_preview.stop()
        self.result = None
        self.waiting = False
        self.error.clear()
        self.summary.clear()
        self.window.preview_active = False
        self.window.rebuild_warning.display(None)
        self.preview.setText("Preview")

    def replaced_bodies(self):
        return [self.owner, *self.tools] if self.overlay.parts else ()

    def visibility_changed(self, bodies, visible):
        if visible:
            self.hidden_operands.difference_update(bodies)
        else:
            self.hidden_operands.update(bodies)
        if self.overlay.parts:
            self.overlay.restore(self.window.manager.active.display_hidden)
        elif not self.window.preview_active:
            self.window._highlight_rows([("body", i) for i in self.tools])

    def show_geometry(self, snapshot, *, operands=False, split=False):
        w = self.window
        self.overlay.clear()
        hidden = set(w.hidden_bodies) | set(snapshot.get("consumed", {}))
        hidden.discard(self.owner)
        if operands or split:
            hidden.difference_update(self.tools)
        else:
            hidden.update(self.tools)
        hidden.update(self.hidden_operands)
        with QSignalBlocker(w.tree):
            w._syncing = True
            try:
                w._show_snapshot(snapshot, hidden=hidden, replaced=[self.owner, *self.tools] if split else ())
                w.part_tree.style_bodies()
                w.sketch_display.refresh()
            finally:
                w._syncing = False

    def refresh_tools(self):
        self.invalidate()
        self.records.clear()
        if self.original is None:
            return
        self.show_geometry(self.original, operands=True)
        if not self.lump:
            self.tools_list.clear()
            for owner in self.tools:
                name = self.names[owner]
                if self.kind == "Assemble":
                    name += "    − Remove" if owner in self.negative else "    + Add"
                self.tools_list.addItem(name)
            self.tools_list.setCurrentRow(len(self.tools) - 1)
            if self.view.data is not None:
                self.view.highlight_faces([f["index"] for f in self.window.visible_snapshot["faces"]
                                           if f["body_id"] in self.tools])
            self.view.redraw()
        if self.trim:
            if self.lump:
                self.cavities.setChecked(False)
                self.cavities.setEnabled(False)
            self.mode("remove")
            self.region_list.clear()
            if self.tools or self.lump:
                self.analyze()
        self.buttons()

    def mode(self, field):
        self.selecting = field
        for key, button in self.pick_buttons.items():
            button.setChecked(key == field)
        self.window._prompt()

    def draft(self, analyze=False):
        draft = self.doc.clone() if self.pasted else self.window.history.draft()
        fields = {k: [key for key, value in self.marks.items() if value == k]
                  for k in ("keep", "remove", "fill")}
        if self.edited:
            feature = next(f for f in draft.features if f["id"] == self.identifier)
            if self.upgrade_trim:
                feature["refine"] = True
            if not self.lump and feature["tool_body_id"] != self.tools[0]:
                feature.pop("role_map", None)
            old_tool = feature["tool_body_id"]
            feature.update(fields, tool_body_id=None if self.lump else self.tools[0])
            if (self.pasted and old_tool != feature["tool_body_id"]
                    and self.window.body_commands.workflow.single):
                self.window.body_commands.workflow.plan.prune_inputs(draft)
        else:
            for tool in self.tools or [None]:
                feature = draft.add_boolean(self.kind, tool, body_id=self.owner, **fields)
        if analyze:
            feature["analyze"] = True
            draft = draft.through_feature(feature["id"])
        return draft, feature["id"]

    def analyze(self):
        try:
            draft, fid = self.draft(True)
        except ValueError as exc:
            self.failure(str(exc))
            return

        def ready(snapshot):
            records = snapshot["boolean_regions"][fid]
            if not self.lump and not any(r["side"] == "common" for r in records):
                self.failure("Union Trim requires two bodies with a shared volume.")
                return
            self.records = {r["key"]: r for r in records if r["side"] != "common"}
            if self.marks.keys() - self.records.keys():
                self.marks.clear()
                self.error.setText("Regions have changed. Select the faces again.")
            self.show_geometry(self.original, split=True)
            self.overlay.load(records, self.owner, self.tools, self.hidden_operands)
            if self.lump:
                self.cavities.setEnabled(any(r["side"] == "cavity" for r in records))
            self.colors()
            if not self.records:
                self.failure("No selectable regions. Check the operands.")
            elif self.marks:
                self.auto_preview.start()
            self.buttons()

        self.request(draft, ready)

    def request(self, draft, done, *, lock=False):
        w = self.window
        self.waiting = True
        if lock:
            w._set_busy(True)
        self.buttons()

        def completed(snapshot, error):
            if w.boolean_command is not self:
                return
            if lock:
                w._set_busy(False)
            self.waiting = False
            if error:
                self.failure(str(error))
                return
            done(snapshot)
            if w.boolean_command is self:
                self.buttons()
        w.kernel.submit(draft, completed)

    def failure(self, message):
        self.error.setText(message)
        if self.records:
            self.overlay.fail()
        self.window.rebuild_warning.display(message, error=True, reopen=True)
        self.buttons()

    def buttons(self):
        ready = self.original is not None and (self.lump or bool(self.tools)) and not self.window.busy
        if self.trim:
            ready = ready and bool(self.records and self.marks)
        self.ok.setEnabled(ready)
        self.preview.setEnabled(ready and not self.waiting)
        self.target.setEnabled(not self.edited and not self.window.busy)
        if not self.lump:
            self.tools_list.setEnabled(not self.window.busy)
        self.window._prompt()

    def mark(self, key):
        if self.window.busy or key not in self.records:
            return
        self.invalidate()
        value = "fill" if self.records[key]["side"] == "cavity" else self.selecting
        if self.marks.get(key) == value:
            del self.marks[key]
        else:
            self.marks[key] = value
        self.colors()
        self.buttons()
        if self.marks:
            self.auto_preview.start()

    def clear_marks(self):
        if self.window.busy or not self.records:
            return
        self.invalidate()
        self.marks.clear()
        self.colors()
        self.buttons()

    def colors(self):
        self.region_list.clear()
        self.overlay.paint(self.marks)
        labels = {"cavity": "Cavity", "target": "Lump" if self.lump else "Target", "tool": "Tool"}
        seq = {}
        for key, r in self.records.items():
            side = r["side"]
            seq[side] = seq.get(side, 0) + 1
            state = self.overlay.states.get(key, "")
            row = QListWidgetItem(f'{labels[side]}.{seq[side]}    {r["volume"]:,.3f} mm³    {state.title()}')
            row.setData(ROLE, key)
            if state:
                color = {"keep": "#186fce", "remove": "#bc3651", "fill": "#087367"}
                row.setForeground(QColor(color[state]))
            self.region_list.addItem(row)
        for field, b in self.pick_buttons.items():
            b.setText(f"Faces to {field} ({list(self.marks.values()).count(field)})")
        self.region_list.clearSelection()

    def preview_clicked(self):
        if self.window.preview_active and not self.trim:
            self.refresh_tools()
        else:
            self.evaluate(False)

    def evaluate(self, commit):
        w = self.window
        if w.busy or not self.ok.isEnabled():
            return
        self.auto_preview.stop()
        if commit and self.result:
            self.commit(*self.result)
            return
        self.error.clear()
        try:
            draft, _ = self.draft()
        except ValueError as exc:
            self.failure(str(exc))
            return

        def ready(snapshot):
            self.result = (draft, snapshot)
            if commit:
                self.commit(*self.result)
                return
            metrics = snapshot["bodies"][self.owner]["metrics"]
            if self.trim:
                self.overlay.preview(snapshot, self.owner)
            else:
                self.show_geometry(snapshot)
                self.preview.setText("Exit Preview")
            self.show_warnings(draft, snapshot)
            if metrics:
                n = metrics["solid_count"]
                self.summary.setText(f'Volume   {metrics["volume"]:,.3f} mm³   ·   {n} solid' + ("s" if n != 1 else ""))
            else:
                self.summary.setText("Empty tool · Waiting for geometry")
            w.preview_active = True
            self.buttons()
        self.request(draft, ready, lock=commit)

    def show_warnings(self, draft, snapshot):
        warnings = snapshot.get("boolean_warnings", {})
        ids = {self.identifier} if self.edited else set(draft.step_ids()) - set(self.doc.step_ids())
        texts = [f'{f["name"]} · {warnings[f["id"]]}' for f in draft.features
                 if f["id"] in ids and f["id"] in warnings]
        message = texts[0] if texts else None
        if len(texts) > 1:
            message += f"  (+{len(texts)-1} more)"
        self.window.rebuild_warning.display(message)

    def commit(self, draft, snapshot):
        w = self.window
        owner = self.owner
        if self.pasted:
            w._end_panel()
            w.body_commands.workflow.edited(draft, snapshot)
            return
        # A cached or pending preview may predate a kept label's Hide/Show command.
        for m in draft.measures:
            m["hidden"] = w.history.document.measure(m["id"])["hidden"]
        w._end_panel()
        w.history.commit(draft, snapshot, activate=owner if not self.edited else None)
        if owner not in self.hidden_operands:
            w.history.hidden_bodies.discard(owner)
        w._show_document()
        w.items["body", owner].setExpanded(True)

    def prompt(self):
        if self.waiting:
            return "Computing solid regions…" if self.trim else "Updating model…"
        if self.error.text():
            return self.error.text()
        if not self.lump and not self.tools:
            return "Select a tool body in the tree or click its geometry. Choose the target in the dialog."
        if self.lump and (self.cavities.isChecked() or "fill" in self.marks.values()):
            return "Select a closed cavity to fill it. Click again to undo the selection or choose OK to confirm."
        if self.trim:
            return f"Select faces to {self.selecting}. Click again to undo a selection. Check the preview and choose OK."
        return "Click bodies to change the tool selection. Choose Preview, then OK to confirm."

    def pick(self, x, y):
        if self.window.busy or self.view.navigating:
            return
        if self.records:
            self.mark(self.overlay.pick(x, y))
        else:
            hit = self.view.pick(x, y, "all") or self.view.pick(x, y, "face")
            if hit:
                self.toggle(_owner(self.window.visible_snapshot, hit.kind, hit.index))

    def hover(self, key):
        self.overlay.hover(key)

    def eventFilter(self, obj, event):
        if self.trim and self.records and not self.window.busy:
            if event.type() == QEvent.Type.MouseMove and obj is self.view.interactor:
                key = None if event.buttons() else self.overlay.pick(event.position().x(), event.position().y())
                self.hover(key)
            elif event.type() in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel):
                self.hover(None)
        return False
