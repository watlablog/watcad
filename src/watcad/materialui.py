"""Part-wide material assignment, independent of graphic properties."""

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QVBoxLayout,
)

from .chrome import _INK, _path, render_icon
from .materials import preset, presets, set_material
from .panels import panel_button


def material_icon():
    # A stack of metal samples, with a round bore in the top plate.
    shape = ""
    for y, top, light, dark in ((12, "#e5eaf2", "#a4bed1", "#607f9c"),
                                (7, "#ffe29f", "#ffc35b", "#c77826"),
                                (2, "#c5f2ee", "#5dcabd", "#168c8b")):
        shape += (f'<g transform="translate(0 {y})">'
                  + _path("M2 7L16 0L30 7L16 14Z", _INK, 1.6, top)
                  + _path("M2 7L16 14V18L2 11Z", _INK, 1.6, light)
                  + _path("M30 7L16 14V18L30 11Z", _INK, 1.6, dark) + '</g>')
    return render_icon(shape + '<ellipse cx="16" cy="9" rx="4.6" ry="2.2" fill="#428580"/>')


def _fields(material):
    return (material.name, str(material.density), str(material.young_modulus_gpa),
            str(material.poisson_ratio))


class MaterialDialog(QDialog):
    def __init__(self, window, document, *, scope="All bodies"):
        super().__init__(window)
        self.setWindowTitle("Apply Material")
        self.setWindowIcon(material_icon())
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        heading = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(self.windowIcon().pixmap(24, 24))
        heading.addWidget(icon)
        target = QLabel(document.name)
        target.setTextFormat(Qt.TextFormat.PlainText)
        target.setWordWrap(True)
        font = target.font()
        font.setBold(True)
        target.setFont(font)
        heading.addWidget(target, 1)
        heading.addWidget(QLabel(scope))
        layout.addLayout(heading)
        columns = QHBoxLayout()
        layout.addLayout(columns)
        library = QGroupBox("Metals")
        catalogue = QVBoxLayout(library)
        self.metals = QListWidget()
        self.metals.setAccessibleName("Material presets")
        self.metals.setFixedWidth(116)
        self.metals.addItems([m.preset_id for m in presets()])
        catalogue.addWidget(self.metals)
        columns.addWidget(library)

        properties = QGroupBox("Material Properties")
        columns.addWidget(properties, 1)
        self.panes = library, properties
        details = QVBoxLayout(properties)
        form = QFormLayout()
        details.addLayout(form)
        self.name, self.density, self.young, self.poisson = self.fields = (
            QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit())
        for field, label in zip(self.fields, ("Name", "Density (kg/m³)", "Young's Modulus (GPa)", "Poisson's Ratio")):
            field.setAccessibleName(label)
            field.textChanged.connect(self._validate)
            form.addRow(label, field)
        self.reference = QLabel()
        self.reference.setTextFormat(Qt.TextFormat.PlainText)
        self.reference.setWordWrap(True)
        details.addWidget(self.reference)
        details.addStretch()
        controls = QHBoxLayout()
        self.status = QLabel()
        controls.addWidget(self.status, 1)
        self.reset = panel_button(controls, "Reset to Preset", self._reset)
        details.addLayout(controls)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setStyleSheet("color: #bc3021")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.ok = panel_button(buttons, "OK", self.accept, primary=True)
        panel_button(buttons, "Cancel", self.reject)
        layout.addLayout(buttons)

        self._sources = {m.preset_id: m for m in presets()}
        current = document.material or presets()[0]
        self._sources[current.preset_id] = current
        self._drafts = {key: _fields(m) for key, m in self._sources.items()}
        self._selected = None
        self.metals.currentTextChanged.connect(self._select)
        self.metals.setCurrentRow(list(self._drafts).index(current.preset_id))

    def _select(self, identifier):
        if self._selected:
            self._drafts[self._selected] = tuple(field.text() for field in self.fields)
        self._selected = identifier
        self._fill(self._drafts[identifier])

    def _reset(self):
        self._sources[self._selected] = preset(self._selected)
        self._fill(_fields(self._sources[self._selected]))

    def _fill(self, values):
        self.reference.setText("Reference\n" + self._sources[self._selected].reference)
        for field, text in zip(self.fields, values):
            field.setText(text)
        self._validate()

    def _validate(self):
        try:
            density, modulus, ratio = (float(field.text()) for field in self.fields[1:])
        except ValueError:
            message = "Enter a number for each physical property."
        else:
            try:
                self.material = replace(self._sources[self._selected], name=self.name.text(), density=density,
                                        young_modulus_gpa=modulus, poisson_ratio=ratio)
                message = ""
            except ValueError as exc:
                message = str(exc)
        if message:
            self.material = None
        self.error.setText(message)
        self.error.setVisible(bool(message))
        self.ok.setEnabled(self.material is not None)
        self.reset.setEnabled(self.material is None or self.material.modified)
        self.status.setText("Modified" if self.reset.isEnabled() else "")

    def accept(self):
        if self.material is None:
            return
        try:
            apply_material(self.parent(), self.material)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        super().accept()


def edit_material(window):
    if not window.history or window.active_product or not window.can_switch():
        return
    window.preselection.clear()
    window.viewport.cancel_navigation()
    dialog = window.material_dialog = MaterialDialog(window, window.history.document)
    window.state = "Material"
    window._set_busy(False)
    window._prompt()

    def finished():
        window.material_dialog = None
        window.state = "Idle"
        window._set_busy(False)
        window._prompt()
        dialog.deleteLater()

    dialog.finished.connect(finished)
    # The Material state keeps other edits and document switching locked.
    # Keep the toolbar accessible so its active icon can dismiss this draft.
    dialog.show()


def apply_material(window, material):
    """Keep the active work view and picks while refreshing mass annotations."""
    if not window.history or window.active_product or not (window.material_dialog or window.can_switch()):
        return
    history = window.history
    previous = history.snapshot
    if not set_material(history, material):
        return
    part = window.manager.active
    if part.source_snapshot is previous:
        part.source_snapshot = history.snapshot
    if part.work_parent:
        _, owner, before = part.work_parent
        part.work_parent = history.snapshot, owner, before
    window.part_tree.refresh_material()
    window.update_title()
    if not window.material_dialog:
        window._set_busy(False)
        window._prompt()
