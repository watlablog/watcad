"""Edit a complete, isolated draft of one named mesh in the Simulation viewport."""
from copy import deepcopy

import numpy as np
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from ..panels import number, panel_button
from . import specification as spec
from .sizing import MAX_DIVISIONS


def note(text):
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setText(text)
    return label


def quantity(form, data, key, title, tip, default=None):
    """Provide an explicit toggle whenever the optional field is automatic."""
    spin = number(data.get(key) or default, positive=True)
    spin.setMinimum(.000001)
    spin.setToolTip(tip)
    if key.endswith("_mm"):
        spin.setSuffix(" mm")
    if default is not None:
        toggle = QCheckBox(title)
        toggle.setToolTip(tip)
        toggle.setChecked(data.get(key) is not None)
        spin.setEnabled(toggle.isChecked())
        toggle.toggled.connect(spin.setEnabled)
        toggle.toggled.connect(lambda on: data.update({key: spin.value() if on else None}))
        form.addRow(toggle, spin)
    else:
        form.addRow(title, spin)
    spin.valueChanged.connect(lambda value: data.update({key: value}))
    return spin


def choices(*pairs):
    combo = QComboBox()
    for key, label in pairs:
        combo.addItem(label, key)
    return combo


def count_spin(value, minimum=1, maximum=1000000):
    spin = QSpinBox()
    spin.setRange(minimum, maximum)
    spin.setValue(value)
    return spin


def supports(part, rule):
    for t in rule["targets"]:
        try:
            yield t["kind"], spec.resolve(part, t)
        except ValueError:
            yield t["kind"], None


def resolve_conflicts(parent, part, settings, *, shared=""):
    """Only mutate a draft and only after an explicit precedence choice."""
    for problem in spec.conflicts(part, settings):
        name = problem["name"]
        item = next(item for item in settings["local"] if item["name"] == name)
        if item["priority"] != "ask":
            continue
        msg = QMessageBox(parent)
        msg.setWindowTitle("Mesh Specification Conflict")
        msg.setTextFormat(Qt.TextFormat.PlainText)
        msg.setText(f"{name} requests {problem['requested']} divisions. "
                    f"The sag target needs at least {problem['minimum']}.")
        msg.setInformativeText(shared + "Choose which setting should take priority for this distribution.")
        role = QMessageBox.ButtonRole
        distribution = msg.addButton("Keep Divisions", role.AcceptRole)
        sag = msg.addButton("Meet Sag", role.ActionRole)
        edit = msg.addButton("Edit Settings", role.RejectRole)
        msg.setDefaultButton(edit)
        msg.exec()
        if msg.clickedButton() not in (distribution, sag):
            return False
        item["priority"] = "distribution" if msg.clickedButton() is distribution else "sag"
    return True


def confirm_priorities(tab, ids):
    """Recheck unresolved choices after importing a study or changing CAD geometry."""
    changes = []
    doc = tab.doc
    for uid in dict.fromkeys(ids):
        mesh = doc.spec(uid)
        if not any(rule.get("priority") == "ask" and rule["enabled"] for rule in mesh["settings"]["local"]):
            continue
        settings = deepcopy(mesh["settings"])
        users = [c["name"] for c in doc.cases if c["mesh_id"] == uid]
        shared = "Shared by " + ", ".join(users) + ". " if len(users) > 1 else ""
        try:
            if not resolve_conflicts(tab.w, doc.part, settings, shared=shared):
                tab.open_mesh(uid, "local")
                return False
        except ValueError:
            # The worker reports broken supports per job, without blocking unrelated studies.
            continue
        if settings != mesh["settings"]:
            changes.append((uid, settings))
    for uid, settings in changes:
        doc.edit_mesh(uid, settings)
    return True


class MeshPanel(QDialog):
    kind = "mesh"
    uid = None

    def __init__(self, tab, mesh_id=None, page="global", rule_id=None):
        super().__init__(tab.w, Qt.WindowType.Tool)
        self.tab, self.doc, self.mesh_id = tab, tab.doc, mesh_id
        self.part = self.doc.part
        entry = self.doc.spec(mesh_id) if mesh_id else None
        self.settings = deepcopy(entry["settings"]) if entry else spec.defaults(self.part)
        self.generated = self.doc.generated_mesh(mesh_id) if mesh_id else None
        self.rule = self.pick_kind = None
        self.generate = False
        self.setWindowTitle((entry["name"] if entry else "New Mesh") + " · Mesh Specification")
        layout = QVBoxLayout(self)
        users = [case for case in self.doc.cases if case["mesh_id"] == mesh_id]
        self.scope = QComboBox(self)
        self.scope.hide()
        self.scope.addItem("Update shared mesh", None)
        if len(users) > 1:
            layout.addWidget(note("Shared by " + ", ".join(case["name"] for case in users)))
            for case in users:
                self.scope.addItem("Duplicate for " + case["name"] + " only", case["id"])
            layout.addWidget(self.scope)
            self.scope.show()

        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(395)
        self.tabs.setFixedHeight(max(290, min(475, tab.w.height() - 225)))
        layout.addWidget(self.tabs)
        self.pages = {}
        for name in ("Global", "Local", "Quality", "Advanced"):
            scroll = QScrollArea()
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setWidgetResizable(True)
            inside = QWidget()
            self.pages[name.lower()] = QVBoxLayout(inside)
            scroll.setWidget(inside)
            self.tabs.addTab(scroll, name)
        self.error = note("")
        self.error.setStyleSheet("color:#bf412b")
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.ok = panel_button(buttons, "OK", self.accept, primary=True)
        panel_button(buttons, "Generate Mesh", lambda: self.accept(generate=True))
        panel_button(buttons, "Cancel", self.reject)
        self._global()
        self._local(rule_id)
        self._quality()
        self.tabs.setCurrentIndex(list(self.pages).index(page))
        self.tabs.currentChanged.connect(self.preview)

    def _global(self):
        data = self.settings
        global_page = self.pages["global"]
        advanced = self.pages["advanced"]
        for page in (global_page, advanced):
            while page.count():
                item = page.takeAt(0)
                if item.widget():
                    item.widget().hide()
                    item.widget().deleteLater()
        container = QWidget()
        global_page.addWidget(container)
        form = QFormLayout(container)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Element Type", QLabel("Tetrahedron"))
        self.size_spin = quantity(form, data, "size_mm", "Element Size", "Target edge length in PartBody.")
        self.sag = quantity(form, data, "sag_mm", "Absolute Sag",
                            "Target maximum distance from an arc to its chord.", data["size_mm"] * .01)
        self.order = choices((1, "Linear · TET4"), (2, "Parabolic · TET10"))
        self.order.setCurrentIndex(data["order"] - 1)
        self.order.setToolTip("Number of displacement nodes per tetrahedron.")
        self.geometry = choices(("curved", "Follow CAD surfaces"), ("straight", "Straight edges"))
        self.geometry.setToolTip("Position of the midside nodes on the mesh boundary.")
        self.geometry.setCurrentIndex(self.geometry.findData(data["geometry"]))
        self.geometry.setEnabled(data["order"] == 2)
        form.addRow("Element Order", self.order)
        form.addRow("Midside Nodes", self.geometry)
        self.order.currentIndexChanged.connect(self._order)
        self.geometry.currentIndexChanged.connect(lambda: data.update(geometry=self.geometry.currentData()))
        global_page.addWidget(note("Sag controls chord error on circular arcs. Control on other surfaces "
                                   "is approximate. Check measured deviation in Quality."))
        global_page.addStretch()
        panel_button(global_page, "Restore Defaults", self.restore)
        advanced.addWidget(note("Unchecked size limits are automatic."))
        container = QWidget()
        advanced.addWidget(container)
        form = QFormLayout(container)
        form.setContentsMargins(0, 0, 0, 0)
        quantity(form, data, "min_size_mm", "Minimum Size", "Lower bound on target size.", data["size_mm"] / 10)
        quantity(form, data, "max_size_mm", "Maximum Size", "Upper bound on target size.", data["size_mm"])
        quantity(form, data, "growth", "Growth Rate", "Size transition ratio, greater than one.")
        curvature = QCheckBox("Curvature Adaptation")
        curvature.setToolTip("Decrease target size in regions with higher curvature.")
        curvature.setChecked(data["curvature"])
        curvature.toggled.connect(lambda checked: data.update(curvature=checked))
        advanced.addWidget(curvature)
        advanced.addStretch()

    def restore(self):
        defaults = spec.defaults(self.part)
        defaults.pop("local")
        self.settings.update(defaults)
        self._global()
        self._counts()

    def _order(self):
        order = self.order.currentData()
        self.settings["order"] = order
        self.geometry.setEnabled(order == 2)
        self.geometry.setCurrentIndex(0 if order == 2 else 1)
        self._counts()

    def _local(self, rule_id):
        page = self.pages["local"]
        line = QHBoxLayout()
        self.new_type = choices(*spec.TYPES.items())
        line.addWidget(self.new_type, 1)
        panel_button(line, "Add", lambda: self.add_rule(self.new_type.currentData()))
        page.addLayout(line)
        line = QHBoxLayout()
        self.rules = QComboBox()
        self.rules.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        line.addWidget(self.rules, 1)
        self.remove = panel_button(line, "Delete", self.delete_rule)
        page.addLayout(line)
        self.rule_widget = None
        self.rules.currentIndexChanged.connect(self._edit_rule)
        self._list_rules(rule_id)

    def _list_rules(self, selected):
        with QSignalBlocker(self.rules):
            self.rules.clear()
            for item in self.settings["local"]:
                self.rules.addItem(item["name"], item["id"])
            if selected:
                self.rules.setCurrentIndex(self.rules.findData(selected))
        self._edit_rule()

    def add_rule(self, kind):
        h = self.settings["size_mm"]
        values = {"size": dict(size_mm=h / 2), "sag": dict(sag_mm=h * .01),
                  "refinement": dict(level=1, distance_mm=h * 2),
                  "edge": dict(divisions=10, priority="ask"),
                  "hole": dict(divisions=32, priority="ask", axial_size_mm=None,
                               distance_mm=None, growth=None)}
        targets = []
        if "face" in spec.SUPPORTS[kind]:
            for i in self.tab.selected:
                t = spec.target(self.part, "face", i)
                if ((kind == "hole" and t["shape"] != "cylinder")
                        or (kind == "sag" and t["shape"] == "plane")):
                    continue
                targets.append(t)
        rule = spec.local_rule(self.settings, kind, targets, **values[kind])
        self.settings["local"].append(rule)
        self._list_rules(rule["id"])

    def delete_rule(self):
        self.settings["local"].pop(self.rules.currentIndex())
        self._list_rules(None)

    def _edit_rule(self):
        if self.rule_widget:
            self.pages["local"].removeWidget(self.rule_widget)
            self.rule_widget.hide()
            self.rule_widget.deleteLater()
        self.rule_widget = QWidget()
        self.pages["local"].addWidget(self.rule_widget, 1)
        self.rule = None
        index = self.rules.currentIndex()
        self.remove.setEnabled(index >= 0)
        form = QFormLayout(self.rule_widget)
        form.setContentsMargins(0, 0, 0, 0)
        if index < 0:
            form.addRow(note("Choose a specification type and click Add. Select PartBody geometry in the 3D view."))
            self.preview()
            return
        rule = self.rule = self.settings["local"][index]
        kind = rule["type"]
        name = QLineEdit(rule["name"])
        name.textEdited.connect(lambda text: self._rename(index, text))
        enabled = QCheckBox(spec.TYPES[kind])
        enabled.setChecked(rule["enabled"])
        enabled.toggled.connect(lambda checked: rule.update(enabled=checked))
        form.addRow(enabled, name)
        self.filter = choices(*[(k, "PartBody" if k == "body" else k.title())
                                for k in ("face", "edge", "point", "body") if k in spec.SUPPORTS[kind]])
        if rule["targets"]:
            self.filter.setCurrentIndex(self.filter.findData(rule["targets"][0]["kind"]))
        self.filter.currentIndexChanged.connect(self.preview)
        buttons = QHBoxLayout()
        buttons.addWidget(self.filter)
        panel_button(buttons, "Remove", self._remove_target)
        panel_button(buttons, "Clear", self._clear)
        form.addRow(buttons)
        self.list = QListWidget()
        self.list.setFixedHeight(58)
        form.addRow(self.list)
        if kind == "size":
            quantity(form, rule, "size_mm", "Element Size", "Target size at the selected geometry.")
        elif kind == "sag":
            quantity(form, rule, "sag_mm", "Local Sag", "Approximate chord error target on curves and surfaces.")
        elif kind == "refinement":
            level = count_spin(rule["level"], maximum=12)
            level.setToolTip("Each level halves the local target size.")
            level.valueChanged.connect(lambda n: rule.update(level=n))
            form.addRow("Refinement Level", level)
            quantity(form, rule, "distance_mm", "Influence Distance", "Range of the transition to surrounding sizes.")
        else:
            self.divisions = count_spin(rule["divisions"], 3 if kind == "hole" else 1, MAX_DIVISIONS)
            self.divisions.setToolTip("Uniform segments per edge or complete hole circumference.")
            self.corners = count_spin(rule["divisions"], maximum=MAX_DIVISIONS + 1)
            self.divisions.valueChanged.connect(self._divisions)
            self.corners.valueChanged.connect(self._corners)
            form.addRow("Uniform Divisions", self.divisions)
            form.addRow("Corner Nodes", self.corners)
            self.nodes = note("")
            form.addRow(self.nodes)
            priority = choices(("ask", "Ask on conflict"), ("distribution", "Keep divisions"), ("sag", "Meet sag"))
            priority.setCurrentIndex(priority.findData(rule["priority"]))
            priority.currentIndexChanged.connect(lambda: rule.update(priority=priority.currentData()))
            form.addRow("Priority", priority)
            if kind == "hole":
                h = self.settings["size_mm"]
                quantity(form, rule, "axial_size_mm", "Axial Size", "Target along the hole axis.", h / 2)
                quantity(form, rule, "distance_mm", "Influence Distance", "Range around the hole.", h)
                quantity(form, rule, "growth", "Growth Rate", "Local transition ratio.", self.settings["growth"])
        self.preview()

    def _rename(self, index, text):
        self.rule["name"] = text.strip()
        self.rules.setItemText(index, self.rule["name"])

    def _counts(self):
        if not self.rule or self.rule["type"] not in ("edge", "hole"):
            return
        closed = set()
        for t in self.rule["targets"]:
            try:
                closed.add(self.rule["type"] == "hole" or spec.closed(self.part, t))
            except ValueError:
                pass
        if not closed:
            closed.add(self.rule["type"] == "hole")
        n = self.rule["divisions"]
        self.extra = 0 if True in closed else 1
        self.corners.setEnabled(len(closed) == 1)
        with QSignalBlocker(self.corners):
            self.corners.setRange(self.divisions.minimum() + self.extra, MAX_DIVISIONS + self.extra)
            self.corners.setValue(n + self.extra)
        total = n * self.settings["order"]
        self.nodes.setText("   ·   ".join(
            f"{'Closed' if c else 'Open'}   {n + int(not c)} corners   {total + int(not c)} nodes"
            for c in sorted(closed)))

    def _divisions(self, n):
        self.rule["divisions"] = n
        self._counts()

    def _corners(self, n):
        self.divisions.setValue(n - self.extra)

    def _clear(self):
        self.rule["targets"].clear()
        self.preview()

    def _remove_target(self):
        if self.list.currentRow() >= 0:
            self.rule["targets"].pop(self.list.currentRow())
            self.preview()

    def toggle_target(self, kind, index):
        if not self.rule or self.pick_kind != kind:
            return
        targets = self.rule["targets"]
        try:
            target = spec.target(self.part, kind, 0 if kind == "body" else index)
            if target in targets:
                targets.remove(target)
            else:
                if self.rule["type"] in ("hole", "sag"):
                    check = dict(self.rule, enabled=True, targets=[target])
                    spec.resolved(self.part, dict(self.settings, local=[check]))
                targets.append(target)
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        self.preview()

    def preview(self):
        self.error.clear()
        page = self.tabs.currentIndex()
        self.pick_kind = None
        scene = self.tab.scene
        if page == 2 and self.generated is not None:
            if scene.current_mesh is not self.generated:
                scene.mesh(self.generated)
            self._highlight()
            return
        if scene.mode != "setup":
            scene.setup()
        selection = []
        if page == 1 and self.rule:
            self.pick_kind = self.filter.currentData()
            self.list.clear()
            for k, i in supports(self.part, self.rule):
                label = "Broken Reference" if i is None else "PartBody" if k == "body" else f"{k.title()}.{i+1}"
                self.list.addItem(label)
                if i is not None:
                    selection.append((k, i))
            self.list.setCurrentRow(self.list.count()-1)
            self._counts()
        scene.targets.show(selection)
        label = f"{len(selection)} support" + ("" if len(selection) == 1 else "s")
        self.tab.w.selection_label.setText(label if self.pick_kind else "Setup")
        self.tab.w._prompt()

    def _quality(self):
        page = self.pages["quality"]
        mesh = self.generated
        if mesh is None:
            page.addWidget(note("Generate the mesh to measure its quality."))
            return
        page.addWidget(note("Last generated mesh. Edits in this dialog have not been applied."))
        q = mesh["quality"]
        form = QFormLayout()
        page.addLayout(form)
        if "nodes" not in q:
            form.addRow("Corner Nodes", QLabel(f"{len(mesh['points']):,}"))
            form.addRow("Elements", QLabel(f"{len(mesh['tets']):,}"))
        for key, label in [("volume_error", "Volume Error"), ("max_face_area_error", "Max. Face Area Error")]:
            if key in q:
                form.addRow(label, QLabel(f"{q[key]:.3%}"))
        for key, label, unit in [
                ("nodes", "Nodes", ""), ("elements", "Elements", ""), ("dofs", "Degrees of Freedom", ""),
                ("min_edge_mm", "Minimum Edge", " mm"), ("max_edge_mm", "Maximum Edge", " mm"),
                ("max_aspect_ratio", "Maximum Aspect Ratio", ""),
                ("min_jacobian_mm3", "Minimum Jacobian", " mm³"),
                ("min_scaled_jacobian", "Minimum Scaled Jacobian", ""),
                ("negative_jacobians", "Negative Jacobians", ""),
                ("min_quality", "Minimum Quality", ""),
                ("max_deviation_mm", "CAD Deviation (sampled)", " mm")]:
            if q.get(key) is not None:
                value = f"{q[key]:,}" if isinstance(q[key], int) else f"{q[key]:,.6g}"
                form.addRow(label, QLabel(value + unit))
        if "cell_quality" in mesh:
            self.worst = choices((None, "Highlight off"), (0, "Highest aspect ratios"),
                                 (1, "Lowest Jacobians"), (2, "Lowest scaled Jacobians"))
            self.limit = count_spin(10, maximum=len(mesh["tets"]))
            self.limit.setToolTip("Number of worst elements highlighted in red.")
            self.worst.currentIndexChanged.connect(self._highlight)
            self.limit.valueChanged.connect(self._highlight)
            form.addRow(self.worst, self.limit)
        else:
            page.addWidget(note("Element diagnostics are unavailable for this legacy mesh."))
        for item in q.get("distributions", []):
            page.addWidget(note(f"{item['name']} · {item['requested']} requested · "
                                f"{item['divisions']} actual · {item['corner_nodes']} corners · "
                                f"{item['nodes']} nodes"))
        page.addStretch()

    def _highlight(self):
        if hasattr(self, "worst"):
            column = self.worst.currentData()
            ids = []
            if column is not None:
                values = self.generated["cell_quality"][:, column]
                ids = np.argsort(-values if column == 0 else values)[:self.limit.value()]
            self.tab.scene.highlight_cells(ids)

    def accept(self, *, generate=False):
        settings = deepcopy(self.settings)
        try:
            if not resolve_conflicts(self, self.part, settings):
                return
            if not self.mesh_id:
                self.mesh_id = self.doc.add_mesh(settings=settings)["id"]
            elif self.scope.currentData() or settings != self.doc.spec(self.mesh_id)["settings"]:
                case_id = self.scope.currentData()
                self.mesh_id = self.doc.edit_mesh(self.mesh_id, settings, case_id=case_id)["id"]
        except (ValueError, RuntimeError) as exc:
            self.error.setText(str(exc))
            return
        self.generate = generate
        super().accept()
