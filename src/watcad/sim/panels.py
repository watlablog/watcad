"""Modeless face-selection drafts and case-scoped settings."""
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QVBoxLayout,
)

from .. import materials
from ..materialui import MaterialDialog
from ..panels import number, panel_button
from .icons import LABELS, sim_icon
from .study import FIELDS

CHECKED = Qt.CheckState.Checked
ROLE = Qt.ItemDataRole.UserRole


def edit_material(tab):
    case = tab.doc.active
    part = tab.doc.part.material
    inherited = case["material"] == "from_part"
    current = part if inherited else materials.from_record(case["material"])

    class CaseMaterial(MaterialDialog):
        def accept(self):
            if self.material is not None or self.use_part.isChecked():
                QDialog.accept(self)

    dlg = CaseMaterial(tab.w, SimpleNamespace(name=case["name"], material=current), scope="This case only")
    dlg.setWindowTitle("Analysis Material")
    use = dlg.use_part = QCheckBox(f"Use Part material  ·  {part.name if part else 'Not assigned'}")
    dlg.layout().insertWidget(1, use)
    use.setChecked(inherited and part is not None)
    for column in dlg.panes:
        column.setDisabled(use.isChecked())
        use.toggled.connect(column.setDisabled)
    use.toggled.connect(lambda on: dlg.ok.setEnabled(on or dlg.material is not None))
    if dlg.exec():
        case["material"] = "from_part" if use.isChecked() else materials.to_record(dlg.material)
        tab.commit()
    dlg.deleteLater()


def edit_mesh(tab):
    doc = tab.doc
    case = doc.active
    dlg = QDialog(tab.w)
    dlg.setWindowTitle("Mesh Definition")
    form = QFormLayout(dlg)
    form.addRow("Element", QLabel("Quadratic tetrahedron"))
    size = number(case["mesh"]["size_mm"], positive=True)
    size.setSuffix(" mm")
    form.addRow("Target size", size)
    mesh = doc.meshes.get(doc.mesh_key(case))
    if mesh is not None:
        quality = mesh["quality"]
        form.addRow("Last mesh", QLabel(f"{len(mesh['tets']):,} elements"))
        form.addRow("Surface size", QLabel(f"{quality['surface_size_mm']:g} mm"))
        form.addRow("Minimum quality", QLabel(f"{quality['min_quality']:.4g}"))
        form.addRow("Volume error", QLabel(f"{quality['volume_error']:.3%}"))
        form.addRow("Max. face area error", QLabel(f"{quality['max_face_area_error']:.3%}"))
    buttons = QHBoxLayout()
    form.addRow(buttons)
    panel_button(buttons, "OK", dlg.accept, primary=True)
    panel_button(buttons, "Cancel", dlg.reject)
    if dlg.exec():
        case["mesh"]["size_mm"] = size.value()
        tab.commit()
    dlg.deleteLater()


class Definition(QDialog):
    """Select directly or use a shared group. Only OK touches the document."""

    def __init__(self, tab, kind, item=None):
        super().__init__(tab.w, Qt.WindowType.Tool)
        self.tab, self.kind, self.item = tab, kind, item
        self.case = tab.doc.active
        self.uid = item["id"] if item else str(uuid4())
        self.setWindowTitle(LABELS[kind] + " Definition")
        self.setWindowIcon(sim_icon(kind))
        self.setFixedWidth(316)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        objects = tab.doc.groups if kind == "group" else self.case["restraints"] + self.case["loads"]
        names = {obj["name"] for obj in objects}
        default = next(n for i in range(1, len(names) + 2) if (n := f"{LABELS[kind]}.{i}") not in names)
        self.name = QLineEdit(item["name"] if item else default)
        form.addRow("Name", self.name)
        self.group = QComboBox(self)
        self.group.addItem("Selected faces", None)
        self.faces = QListWidget(self)
        self.faces.setFixedHeight(88)
        self.faces.setVisible(kind != "gravity")
        self.group.setVisible(kind not in ("gravity", "group"))
        self.selection = [] if kind == "gravity" else list(tab.selected)
        if kind != "gravity":
            if kind != "group":
                for group in tab.doc.groups:
                    self.group.addItem(group["name"], group["id"])
                form.addRow("Support", self.group)
            if item:
                if isinstance(item["faces"], str):
                    self.group.setCurrentIndex(self.group.findData(item["faces"]))
                try:
                    self.selection = tab.doc.indices(item["faces"])
                except ValueError:
                    self.selection = []
            layout.addWidget(self.faces)
            buttons = QHBoxLayout()
            self.remove = panel_button(buttons, "Remove", self._remove)
            self.clear = panel_button(buttons, "Clear", lambda: self.pick([]))
            layout.addLayout(buttons)
            self.group.currentIndexChanged.connect(self._group)
        self.numbers, self.axes = [], []
        values = QFormLayout()
        layout.addLayout(values)
        if kind == "pressure":
            spin = number(item["pressure_MPa"] if item else 1.)
            spin.setSuffix(" MPa")
            values.addRow("Pressure", spin)
            self.numbers.append(spin)
            layout.addWidget(QLabel("Positive pressure acts into the solid."))
        if kind in ("gravity", "force", "displacement"):
            unit = dict(gravity="m/s²", force="N", displacement="mm")[kind]
            vector = item[FIELDS[kind]] if item else {
                "gravity": [0, 0, -9.80665], "force": [0, 0, -100], "displacement": [0, 0, 0]}[kind]
            for axis, value in zip("XYZ", vector):
                spin = number(value or 0., maximum=1e12)
                spin.setMinimum(-1e12)
                spin.setSuffix(" " + unit)
                self.numbers.append(spin)
                if kind == "displacement":
                    box = QCheckBox(axis)
                    box.setChecked(value is not None)
                    spin.setEnabled(box.isChecked())
                    box.toggled.connect(spin.setEnabled)
                    box.toggled.connect(self.preview)
                    self.axes.append(box)
                    values.addRow(box, spin)
                else:
                    values.addRow(axis, spin)
            if kind == "force":
                layout.addWidget(QLabel("Total force across all selected faces."))
            if kind == "displacement":
                layout.addWidget(QLabel("Unchecked components are free."))
        for spin in self.numbers:
            spin.setKeyboardTracking(True)
            spin.valueChanged.connect(self.preview)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#bd3524")
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.ok = panel_button(buttons, "OK", self.accept, primary=True)
        panel_button(buttons, "Cancel", self.reject)
        self.name.textChanged.connect(self.preview)

    def _remove(self):
        row = self.faces.currentRow()
        if row >= 0:
            self.pick(self.selection[:row] + self.selection[row+1:])

    def _group(self):
        group = self.group.currentData()
        if group:
            try:
                self.selection = self.tab.doc.indices(group)
            except ValueError:
                self.selection = []
        self.preview()

    def pick(self, selected):
        if self.kind != "gravity" and not self.group.currentData():
            self.selection = list(selected)
        self.preview()

    def draft(self):
        draft = dict(id=self.uid, name=self.name.text().strip())
        if self.kind != "gravity":
            draft["faces"] = self.group.currentData() or [self.tab.faces[i].record() for i in self.selection]
        if self.kind != "group":
            draft.update(type=self.kind, visible=True if not self.item else self.item["visible"])
        if self.numbers:
            values = [n.value() if not self.axes or self.axes[i].isChecked() else None
                      for i, n in enumerate(self.numbers)]
            draft[FIELDS[self.kind]] = values[0] if self.kind == "pressure" else values
        return draft

    def preview(self):
        draft = self.draft()
        message = ""
        if self.kind != "gravity":
            self.faces.clear()
            for index in self.selection:
                face = self.tab.faces[index]
                self.faces.addItem(f"{face.label}  ·  {face.kind}  ·  {face.area_mm2:.4g} mm²")
            self.remove.setEnabled(not self.group.currentData())
            self.clear.setEnabled(not self.group.currentData())
            if not self.selection:
                message = "Reselect the faces in Face Groups." if self.group.currentData() else "Select one or more faces."
            self.tab.scene.select(self.selection)
        if self.axes and not any(axis.isChecked() for axis in self.axes):
            message = "Check at least one displacement component."
        self.error.setText(message)
        self.ok.setEnabled(bool(draft["name"]) and not message)
        self.tab.symbols(draft if not message else None)

    def accept(self):
        if not self.ok.isEnabled():
            return
        draft = self.draft()
        if self.kind == "group" and self.item and draft["faces"] != self.item["faces"]:
            affected = [case["name"] for case in self.tab.doc.cases if any(
                c.get("faces") == self.uid for c in case["loads"] + case["restraints"])]
            if affected and QMessageBox.question(self, "Update shared faces",
                    "Update this group for the following cases?\n" + "\n".join(affected)
                    ) != QMessageBox.StandardButton.Yes:
                return
        if self.item:
            self.item.update(draft)
        elif self.kind == "group":
            self.tab.doc.groups.append(draft)
        else:
            section = "restraints" if self.kind in ("clamp", "displacement") else "loads"
            self.case[section].append(draft)
        try:
            self.tab.doc.commit()
        except ValueError as exc:
            self.error.setText(str(exc))
            self.case = self.tab.doc.active
            if self.item:
                self.item = self.tab.lookup(self.uid)
            return
        super().accept()


class ComputeDialog(QDialog):
    def __init__(self, tab):
        super().__init__(tab.w)
        self.setWindowTitle("Compute")
        self.setMinimumWidth(375)
        layout = QVBoxLayout(self)
        self.all = QCheckBox("ALL")
        layout.addWidget(self.all)
        self.cases = QListWidget()
        layout.addWidget(self.cases)
        self.mesh_only = False
        selected = tab.selected_cases() or [tab.doc.active_id]
        for case in tab.doc.cases:
            row = QListWidgetItem(sim_icon("case"), f"{case['name']}    ·    {tab.doc.status(case)}", self.cases)
            row.setData(ROLE, case["id"])
            row.setCheckState(CHECKED if case["id"] in selected else Qt.CheckState.Unchecked)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.mesh = panel_button(buttons, "Mesh Only", self._mesh)
        self.run = panel_button(buttons, "Mesh and Run", self.accept, primary=True)
        panel_button(buttons, "Cancel", self.reject)
        self.all.clicked.connect(self.check_all)
        self.cases.itemChanged.connect(self.sync)
        self.sync()

    def _mesh(self):
        self.mesh_only = True
        self.accept()

    def checked(self):
        return [self.cases.item(i).data(ROLE) for i in range(self.cases.count())
                if self.cases.item(i).checkState() == CHECKED]

    def check_all(self, checked):
        with QSignalBlocker(self.cases):
            for i in range(self.cases.count()):
                self.cases.item(i).setCheckState(CHECKED if checked else Qt.CheckState.Unchecked)
        self.sync()

    def sync(self):
        count = len(self.checked())
        self.all.setChecked(count == self.cases.count())
        self.run.setEnabled(bool(count))
        self.mesh.setEnabled(bool(count))
