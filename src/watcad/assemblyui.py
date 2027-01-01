"""Assembly Design controls. Definitions are staged until explicit Update."""
from copy import deepcopy

from PySide6.QtCore import QSize, Qt, QSignalBlocker
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget,
    QPushButton, QToolBar, QToolButton, QVBoxLayout,
)

from . import assembly
from .assemblyicons import icon
from .assemblyrefs import resolve_target, target_index
from .assemblyview import ConstraintLayer
from .chrome import RepeatToolPalette, highlight_tool, single_activation
from .panels import number, panel_button
from .product import CONSTRAINTS, ROOT

_LOCKS = ("Fix", "Fix Together")
_ROOT_HINT = "The root product defines the origin. Select a component to fix."
_FIX_HINT = "Select a component in the tree or on the model to fix it."


def _label(ws, target):
    if not target:
        return "Select…"
    doc = ws.history.document
    node = target["node"]
    name = doc.node(node)["name"]
    if target.get("kind", "node") == "node":
        return name
    try:
        path = tuple(target.get("path", ()))
        part, snapshot, _ = ws.parts[node, path]
        if path:
            # A linked assembly may contain the same Part many times.
            labels = ws.resolved.labels
            name += "".join(" / " + labels[node, path[:i]]["name"] for i in range(1, len(path)+1))
        idx = target_index(snapshot, target)
        kind = target["kind"]
        text = (part.geometry(idx)["name"] if kind == "geometry" else
                f"{idx} plane" if kind == "plane" else f"{kind.title()} {idx + 1}")
        return name + " · " + text
    except (KeyError, IndexError, StopIteration, TypeError, ValueError):
        return name + " · Missing reference"


def _component(doc, target, parent):
    if target["node"] == ROOT:
        raise ValueError(_ROOT_HINT)
    owner = doc.branch(target["node"], parent)
    if not owner:
        raise ValueError("Select a component inside the active Product.")
    return dict(node=owner, path=[], kind="node", mode="auto")


def _combo(items, value):
    combo = QComboBox()
    for code, title in items:
        combo.addItem(title, code)
    combo.setCurrentIndex(max(0, combo.findData(value)))
    return combo


def _field(text, slot):
    button = QPushButton(text)
    button.setCheckable(True)
    button.setAutoDefault(False)
    button.setMinimumWidth(135)
    button.setStyleSheet("QPushButton:checked {background:#d2e9fa; color:#153d61;"
                         "border:1px solid #4288ba; padding:4px; border-radius:4px;}")
    button.clicked.connect(slot)
    return button


def _field_text(widget, label):
    widget.setToolTip(label)
    widget.setText(widget.fontMetrics().elidedText(label, Qt.TextElideMode.ElideMiddle, 195))


class _Definition(QDialog):
    """Modeless target fields also work for replacing broken references."""

    def __init__(self, controls, kind, record):
        super().__init__(controls.window, Qt.WindowType.Tool)
        self.controls = controls
        self.kind = kind
        self.record = record
        self.field = 0
        self.fields = []
        self.modes = []
        self.targets = deepcopy(record["targets"]) if record else []
        self.setWindowIcon(icon(kind))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        form.addRow("Product", QLabel(controls.ws.history.document.node(controls.parent_id)["name"]))
        if kind == "Fix Together":
            self.listing = QListWidget()
            self.listing.setFixedHeight(110)
            form.addRow("Components", self.listing)
            remove = QPushButton("Remove")
            remove.setAutoDefault(False)
            remove.clicked.connect(self._remove)
            form.addRow("", remove)
        else:
            for i in range(1 if kind == "Fix" else 2):
                button = _field("Select…", lambda _, n=i: self.arm(n))
                self.fields.append(button)
                row = QHBoxLayout()
                row.addWidget(button, 1)
                mode = QComboBox()
                mode.currentIndexChanged.connect(lambda _, n=i: self._interpret(n))
                self.modes.append(mode)
                row.addWidget(mode)
                form.addRow("Component" if kind == "Fix" else f"Element {i+1}", row)
        values = record or {}
        self.orientation = _combo([("auto", "Automatic"), ("same", "Same"), ("opposite", "Opposite")],
                                  values.get("orientation"))
        self.mode = _combo(([("angle", "Angle"), ("parallel", "Parallel"), ("perpendicular", "Perpendicular")]
                            if kind == "Angle" else [("external", "External"), ("internal", "Internal")]),
                           values.get("mode"))
        self.sector = _combo([(i, f"Sector {i}") for i in range(1, 5)], values.get("sector"))
        self.value = number(values.get("value", 90 if kind == "Angle" else 0))
        angle = kind == "Angle"
        if angle or kind == "Contact":
            form.addRow("Type", self.mode)
        if kind not in _LOCKS:
            form.addRow("Orientation", self.orientation)
        if angle or kind == "Offset":
            self.value.setSuffix("°" if angle else " mm")
            if angle:
                self.value.setRange(0, 180)
                form.addRow("Sector", self.sector)
            form.addRow(kind, self.value)
        for combo in (self.orientation, self.mode, self.sector):
            combo.currentIndexChanged.connect(self.changed)
        self.value.valueChanged.connect(self.changed)
        self.error = QLabel()
        self.error.setStyleSheet("color:#c33426;")
        self.error.setWordWrap(True)
        self.error.setMinimumWidth(300)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.ok = panel_button(buttons, "OK", controls.accept, primary=True)
        panel_button(buttons, "Clear", self.clear)
        panel_button(buttons, "Cancel", self.reject)
        self.rejected.connect(controls.cancel)

    def _interpret(self, index):
        if index < len(self.targets):
            self.targets[index]["mode"] = self.modes[index].currentData()
            self.changed()

    def arm(self, index):
        self.field = min(index, len(self.targets))
        self.changed()

    def _remove(self):
        index = self.listing.currentRow()
        if index >= 0:
            self.targets.pop(index)
            self.sync()

    def clear(self):
        self.targets.clear()
        self.field = 0
        self.sync()

    def add(self, target):
        ws = self.controls.ws
        doc = ws.history.document
        parent = self.controls.parent_id
        if self.kind in _LOCKS:
            target = _component(doc, target, parent)
        else:
            if target.get("kind", "node") == "node":
                raise ValueError("Select geometry on the component, or expand it to choose a datum.")
            if not doc.branch(target["node"], parent):
                raise ValueError("Select an element inside the active Product.")
            resolve_target(target, ws.parts)
        if self.kind == "Fix Together":
            for i, t in enumerate(self.targets):
                if t["node"] == target["node"]:
                    self.targets.pop(i)
                    return
            self.targets.append(target)
        else:
            for i, t in enumerate(self.targets):
                if (i != self.field and
                        doc.branch(t["node"], parent) == doc.branch(target["node"], parent)):
                    raise ValueError("Select two different components of the active Product.")
            if self.field == len(self.targets):
                self.targets.append(deepcopy(target))
            else:
                self.targets[self.field] = deepcopy(target)
            self.field = min(len(self.targets), len(self.fields) - 1)

    def sync(self):
        ws = self.controls.ws
        if self.kind == "Fix Together":
            self.listing.clear()
            self.listing.addItems([_label(ws, t) for t in self.targets])
            self.listing.setCurrentRow(len(self.targets)-1)
        for i, field in enumerate(self.fields):
            t = self.targets[i] if i < len(self.targets) else None
            _field_text(field, _label(ws, t))
            mode = self.modes[i]
            with QSignalBlocker(mode):
                mode.clear()
                mode.addItem("Automatic", "auto")
                if t and self.kind not in (*_LOCKS, "Contact"):
                    for value, title in (("center", "Center"), ("axis", "Axis")):
                        try:
                            resolve_target(dict(t, mode=value), ws.parts)
                            mode.addItem(title, value)
                        except ValueError:
                            pass
                    mode.setCurrentIndex(max(0, mode.findData(t.get("mode", "auto"))))
                mode.setVisible(mode.count() > 1)
        ws.set_selection(deepcopy(self.targets))
        self.changed()

    def options(self):
        options = {}
        if self.kind not in _LOCKS:
            options.update(orientation=self.orientation.currentData())
        if self.kind in ("Angle", "Contact"):
            options.update(mode=self.mode.currentData())
        if self.kind in ("Angle", "Offset"):
            options.update(value=self.value.value())
        if self.kind == "Angle":
            options.update(sector=self.sector.currentData())
        return options

    def changed(self):
        ws = self.controls.ws
        required = 1 if self.kind == "Fix" else 2
        for i, button in enumerate(self.fields):
            button.setChecked(i == self.field)
        if self.kind == "Angle":
            self.value.setEnabled(self.mode.currentData() == "angle")
            self.sector.setEnabled(self.value.isEnabled())
        complete = len(self.targets) >= required
        error = ""
        self.orientation.setEnabled(False)
        if self.kind == "Contact":
            self.mode.setEnabled(False)
        if complete:
            try:
                self.controls.definition(self.targets, self.options())
                if self.kind not in _LOCKS:
                    kinds = sorted(resolve_target(t, ws.parts)["kind"] for t in self.targets)
                    if self.kind == "Contact":
                        self.mode.setEnabled(kinds in (["cylinder", "cylinder"], ["sphere", "sphere"]))
                        self.orientation.setEnabled(kinds not in (["plane", "plane"], ["sphere", "sphere"]))
                    else:
                        kinds = [{"cylinder": "line", "sphere": "point"}.get(k, k) for k in kinds]
                        self.orientation.setEnabled("point" not in kinds and
                                                    (self.kind == "Angle" or kinds[0] == kinds[1]))
            except ValueError as exc:
                error = str(exc)
        self.ok.setEnabled(complete and not error)
        self.error.setText(error)
        self.prompt()
        self.controls.draw(ws, ws.scene_doc)

    def prompt(self):
        self.setWindowTitle(self.kind + " Definition" + (" — Repeat" if self.controls.repeat else ""))
        if self.kind == "Fix Together":
            hint = "Select components to lock together. Pick again to remove a component."
        elif self.kind == "Fix":
            hint = "Select the component to fix."
        else:
            hint = f"Select element {self.field + 1} for {self.kind}."
        if self.ok.isEnabled():
            hint = ("Choose OK to define the constraint and select the next set." if self.controls.repeat else
                    "Choose OK to define the constraint, then Update to position the assembly.")
        self.controls.hint(self.error.text() or hint)


class _FixPalette(RepeatToolPalette):
    """Show the active lock for cancellation, then return to Fix when idle."""

    def _choose(self, action):
        self.hide()

    def _can_repeat(self, action):
        controls = self.window_owner.assembly
        return action.isEnabled() and controls.kind in (None, action.data()) and not controls.editing

    def _repeat(self, action):
        self.hide()
        self.window_owner.assembly.start(action.data(), repeat=True)


class AssemblyControls:
    def __init__(self, window):
        self.window = window
        self.kind = self.editing = self.parent_id = self.panel = None
        self.repeat = False
        self.original = []
        self.toolbar = bar = QToolBar("Assembly Design", window)
        bar.setMovable(False)
        bar.setIconSize(QSize(26, 26))
        bar.setStyleSheet("""
            QToolButton[activeTool="true"] {background:#ffb553; border:1px solid #965014;}
            QToolButton[repeat="true"] {background:#ff9d24; border:2px solid #924000;}
        """)
        window.addToolBar(Qt.ToolBarArea.RightToolBarArea, bar)
        self.actions = {}
        self.palette = _FixPalette(window, bar, "AssemblyFixPalette", "Fix")
        for kind in (*CONSTRAINTS, "Manipulation"):
            action = self.actions[kind] = QAction(icon(kind), kind, window)
            action.setData(kind)
            action.setToolTip(kind)
            if kind in _LOCKS:
                self.palette.add_command(action)
            else:
                if kind == "Manipulation":
                    bar.addSeparator()
                bar.addAction(action)
                button = bar.widgetForAction(action)
                button.setAccessibleName(kind)
                if kind in CONSTRAINTS:
                    single_activation(button, on_double_click=lambda k=kind: self.start(k, repeat=True))
                else:
                    single_activation(button)
            action.triggered.connect(lambda _, k=kind: self.start(k))
        self.update_button = QToolButton(window)
        self.update_button.setIconSize(QSize(24, 24))
        self.update_button.setToolTip("Update")
        self.update_button.setAccessibleName("Update")
        self.update_button.setIcon(icon("Update"))
        self.update_button.clicked.connect(self.update_product)
        self.set_active(False)

    @property
    def ws(self):
        return None if getattr(self.window, "active_motion", None) else self.window.active_product

    @property
    def busy(self):
        return self.kind is not None

    @property
    def manipulating(self):
        return self.kind == "Manipulation"

    def update_product(self):
        if reports := getattr(self.window, "reports", None):
            reports.update.start()
        elif self.ws and not self.busy:
            self.ws.update_product()

    def set_active(self, active):
        self.toolbar.setVisible(active)
        self.update_button.setVisible(active)
        if active:
            self.refresh()

    def refresh(self):
        ws = self.ws
        enabled = bool(ws and not self.window.busy)
        self.palette.sync(self.kind, self.repeat)
        self.palette.opener.setEnabled(enabled and (not self.busy or self.kind in _LOCKS))
        for key, action in self.actions.items():
            action.setEnabled(enabled and (not self.busy or key == self.kind))
            if key not in _LOCKS:
                highlight_tool(self.toolbar.widgetForAction(action), key == self.kind,
                               self.repeat and key == self.kind)
        problem = bool(ws and ws.errors)
        pending = bool(ws and (ws.history.document.pending or getattr(ws, "stale", ()) or problem))
        self.update_button.setEnabled(enabled and not self.busy)
        self.update_button.setIcon(icon("Pending" if pending else "Update", error=problem))
        self.update_button.setStatusTip("Resolve assembly errors." if problem else
                                        "Update pending constraints." if pending else "Update the assembly.")

    def draw(self, ws, doc):
        if doc is None:
            return
        if getattr(ws, "active_motion", None):
            return
        if not hasattr(ws, "constraint_layer"):
            ws.constraint_layer = ws.viewport.measure_layer = ConstraintLayer(ws)
        preview = editing = None
        if self.ws is ws and isinstance(self.panel, _Definition) and self.busy:
            preview = dict(id=None, kind=self.kind, targets=self.panel.targets, **self.panel.options())
            editing = self.editing
        ws.constraint_layer.refresh(doc, preview, editing)

    def symbol_at(self, ws, x, y):
        if not self.busy and hasattr(ws, "constraint_layer"):
            return ws.constraint_layer.hit(x, y)

    def selection_changed(self):
        if self.ws:
            self.draw(self.ws, self.ws.scene_doc)

    def _sync(self):
        self.window._set_busy(self.window.busy)
        self.refresh()

    def edit(self, constraint_id):
        if self.ws and not self.busy:
            c = self.ws.history.document.constraint(constraint_id)
            self.start(c["kind"], c)

    def hint(self, message):
        if self.repeat:
            message = f"Repeat · {message} Press Esc or click {self.kind} to finish."
        self.ws.hint(message)

    def start(self, kind, record=None, *, repeat=False):
        repeat = repeat and kind in CONSTRAINTS and record is None
        if self.busy:
            if kind != self.kind:
                return
            if not repeat:
                self.cancel()
            elif not self.editing:
                # The first click already consumed any preselection.
                self.repeat = True
                self.refresh()
                if self.panel:
                    self.panel.prompt()
                else:
                    self.hint(_FIX_HINT)
            return
        ws = self.ws
        if not ws or self.window.busy:
            return
        self.kind = kind
        self.repeat = repeat
        self.editing = record["id"] if record else None
        self.parent_id = record["parent"] if record else ws.history.active_id
        self.original = deepcopy(ws.selection)
        self._sync()
        if kind == "Fix" and not record:
            self.hint(_FIX_HINT)
            if len(self.original) == 1:
                self.pick(self.original[0])
            elif not self.original and hasattr(ws, "tree") and ws.tree.keys() == [("node", ROOT)]:
                self.hint(_ROOT_HINT)
            return
        if kind == "Manipulation":
            from .assemblymove import Manipulation
            self.panel = Manipulation(self)
            if len(self.original) == 1:
                self.pick(self.original[0])
        else:
            self.panel = _Definition(self, kind, record)
            issues = []
            if not record:
                for target in self.original:
                    if kind != "Fix Together" and len(self.panel.targets) >= 2:
                        break
                    try:
                        self.panel.add(target)
                    except ValueError as exc:
                        issues.append(str(exc))
            self.panel.sync()
            if issues:
                self.panel.error.setText(issues[0])
        self.window._place_panel(self.panel)

    def pick(self, target):
        if not self.busy:
            return False
        if not target:
            return True
        try:
            if self.manipulating:
                self.panel.pick(target)
            elif self.panel is None:
                member = _component(self.ws.history.document, target, self.parent_id)
                draft = self.definition([member], {})
                self._finish(draft)
            else:
                self.panel.add(target)
                self.panel.sync()
        except ValueError as exc:
            if self.panel:
                self.panel.error.setText(str(exc))
            self.hint(str(exc))
        return True

    def definition(self, targets, options):
        ws = self.ws
        draft = ws.history.draft()
        if self.editing:
            c = draft.constraint(self.editing)
            c.update(targets=deepcopy(targets), **options)
            draft.pending = True
        else:
            c = draft.add_constraint(self.kind, targets, self.parent_id, **options)
        if self.kind in _LOCKS:
            assembly.capture_lock(draft, c)
        assembly.validate_constraint(draft, c, ws.parts)
        draft.validate()
        return draft

    def accept(self):
        if self.panel is None or not self.panel.ok.isEnabled():
            return
        try:
            draft = self.panel.result_doc if self.manipulating else self.definition(
                self.panel.targets, self.panel.options())
            self._finish(draft)
        except ValueError as exc:
            if self.panel:
                self.panel.error.setText(str(exc))
            else:
                self.ws.error(str(exc))

    def drag(self, stage, x, y, target=None):
        return self.manipulating and self.panel.drag(stage, x, y, target)

    def cancel(self):
        if self.busy:
            self.palette.click_time.invalidate()
            self._finish(None)

    def _finish(self, draft):
        ws = self.ws
        if self.repeat and draft is not None and ws:
            # One undo step per definition. Only the unfinished set can be
            # cancelled, so never restore a previously committed selection.
            if not ws.commit(draft):
                return
            self.original = []
            if self.panel:
                self.panel.clear()
            else:
                self.hint(_FIX_HINT)
            self.refresh()
            return
        moved = self.manipulating
        if self.panel:
            if moved:
                self.panel.motion.stop()
            self.panel.hide()
            self.panel.deleteLater()
        self.kind = self.editing = self.parent_id = self.panel = None
        self.repeat = False
        if ws:
            if draft is not None:
                ws.commit(draft)
            else:
                if moved:
                    ws.preview(None)
                ws.set_selection(self.original)
                ws.hint("")
            self.draw(ws, ws.scene_doc)
        self.original = []
        self._sync()
