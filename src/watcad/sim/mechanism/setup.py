"""Select Product occurrences or reuse a mechanism within a Simulation session."""
from collections import Counter

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from .dialogs import _choices, _name


class _Occurrences(QDialog):
    def __init__(self, parent, title, source, assigned=()):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.source = source
        self.stack = QVBoxLayout(self)
        self.selector = QWidget()
        layout = QVBoxLayout(self.selector)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Rigid bodies"))
        row.addStretch()
        self.select_all = QPushButton("Select All")
        self.clear = QPushButton("Clear")
        for button in (self.select_all, self.clear):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.select_all.clicked.connect(lambda: self._check(Qt.CheckState.Checked))
        self.clear.clicked.connect(lambda: self._check(Qt.CheckState.Unchecked))
        layout.addLayout(row)
        self.parts = QListWidget()
        self.parts.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.parts.setMinimumHeight(130)
        self.parts.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        records = source.occurrences
        counts = Counter(o.name for o in records.values())
        for uid, part in records.items():
            if uid in assigned:
                continue
            text = part.name if counts[part.name] == 1 else f"{part.name} · {uid[:8]}"
            item = QListWidgetItem(text, self.parts)
            item.setData(Qt.ItemDataRole.UserRole, uid)
            item.setToolTip(text)
            item.setCheckState(Qt.CheckState.Checked)
        self.parts.itemChanged.connect(self._summary)
        layout.addWidget(self.parts)
        self.count = QLabel()
        layout.addWidget(self.count)
        self.stack.addWidget(self.selector)
        note = QLabel("Session only. Mechanisms, cases and results are lost when the Product closes. "
                      "Saving the Product saves the assembly only.")
        note.setWordWrap(True)
        self.stack.addWidget(note)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setStyleSheet("color:#bd3524")
        self.stack.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.stack.addWidget(buttons)
        self._summary()

    def _check(self, state):
        with QSignalBlocker(self.parts):
            for i in range(self.parts.count()):
                self.parts.item(i).setCheckState(state)
        self._summary()

    def _ids(self):
        return [self.parts.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.parts.count())
                if self.parts.item(i).checkState() == Qt.CheckState.Checked]

    def _summary(self):
        n = len(self._ids())
        total = self.parts.count()
        self.count.setText(f"{n} of {total} occurrences selected" if total else "No unassigned occurrences.")
        self.ok.setEnabled(self.selector.isHidden() or n > 0)


class KinematicsDialog(_Occurrences):
    def __init__(self, parent, source, session):
        super().__init__(parent, "Kinematics", source)
        self.session = session
        self._model = None
        options = [(None, "New mechanism")] + [(m.id, m.name) for m in session.models.values()]
        default = session.active.mechanism_id if session.active else next(iter(session.models), None)
        self.mechanism = _choices(options, default)
        self.name = QLineEdit(_name(session.models, "Mechanism"))
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.addRow("Mechanism", self.mechanism)
        self.form.addRow("Name", self.name)
        self.stack.insertLayout(0, self.form)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.stack.insertWidget(1, self.note)
        self.mechanism.currentIndexChanged.connect(self._mode)
        self._mode()

    def _mode(self):
        new = self.mechanism.currentData() is None
        self.form.setRowVisible(self.name, new)
        self.selector.setVisible(new)
        self.note.setText("Use the current Product positions. Define joints here in Simulation." if new else
                          "Shares bodies, markers, joints and couplings. Drives and time settings stay independent.")
        self.error.clear()
        self._summary()
        self.adjustSize()

    def model(self):
        if self._model is not None:
            return self._model
        uid = self.mechanism.currentData()
        if uid is not None:
            if uid not in self.session.models:
                raise ValueError("This mechanism was removed. Select another mechanism.")
            return self.session.models[uid]
        name = self.name.text().strip()
        if any(m.name == name for m in self.session.models.values()):
            raise ValueError("Choose a distinct name for the new mechanism.")
        return self.source.model(name=name, instance_ids=self._ids())

    def accept(self):
        try:
            self._model = self.model()
        except ValueError as error:
            self.error.setText(str(error))
            self.adjustSize()
            return
        super().accept()


class BodiesDialog(_Occurrences):
    def __init__(self, parent, source, model):
        super().__init__(parent, "Add Rigid Bodies", source, {b.instance_id for b in model.bodies.values()})

    def apply(self, draft):
        return self.source.add_bodies(draft, self._ids())
