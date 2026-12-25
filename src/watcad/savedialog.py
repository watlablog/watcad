"""File > Save Management. Everything in this dialog edits a disposable plan."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .fileui import PART_FILTER, PRODUCT_FILTER, SIM_FILTER, _save_path


ROLE = Qt.ItemDataRole.UserRole
CHECKED = Qt.CheckState.Checked
FILTERS = {"Part": PART_FILTER, "Product": PRODUCT_FILTER, "Sim": SIM_FILTER}


def choose_target(parent, doc, suggestion=None, title=None):
    value, _ = QFileDialog.getSaveFileName(
        parent, title or f"Save {doc.kind} As", str(suggestion or doc.path or doc.name),
        FILTERS[doc.kind], options=QFileDialog.Option.DontConfirmOverwrite)
    if value:
        return _save_path(Path(value).absolute(), doc.path, ".wat" + doc.kind)


class SaveManagementDialog(QDialog):
    columns = ("State", "Name", "Type", "Path", "Action", "New Name", "New Path", "Dependency")

    def __init__(self, parent, plan):
        super().__init__(parent)
        self.setWindowTitle("Save Management")
        self.plan = plan
        self.resize(1170, 575)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select documents and assign actions. Files are written only after OK."))
        self.table = table = QTableWidget(len(plan.entries), len(self.columns))
        table.setHorizontalHeaderLabels(self.columns)
        table.verticalHeader().hide()
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSortingEnabled(True)
        table.sortItems(1)
        for index, width in enumerate([105, 176, 80, 145, 105, 165, 145, 180]):
            table.setColumnWidth(index, width)
        table.itemSelectionChanged.connect(self.selection)
        table.cellDoubleClicked.connect(self.double_click)
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self.menu)
        layout.addWidget(table, 1)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.actions = {}
        for label, command in (("Save", self.save), ("Save As…", self.save_as),
                               ("Reset", self.reset), ("Reset All", self.reset_all),
                               ("Propagate Directory", self.propagate), ("Switch References…", self.redirect)):
            button = self.actions[label] = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(command)
            row.addWidget(button)
        self.flatten = QCheckBox("Single folder")
        self.flatten.setToolTip("Propagate Directory will collect dependencies in the destination folder.")
        row.addWidget(self.flatten)
        row.addStretch()
        layout.addWidget(QLabel("Reference preview"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(119)
        layout.addWidget(self.preview)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    def selected(self):
        return [i.data(ROLE) for i in self.table.selectionModel().selectedRows()]

    def selection(self):
        chosen = self.selected()
        key = chosen[0] if len(chosen) == 1 else None
        for name in ("Save", "Save As…", "Reset"):
            self.actions[name].setEnabled(bool(chosen))
        can_propagate = key and self.plan.entries[key].kind != "Part"
        self.actions["Propagate Directory"].setEnabled(bool(can_propagate))
        self.flatten.setEnabled(bool(can_propagate))
        self.actions["Switch References…"].setEnabled(bool(key and self.plan.fork(key)
                                                       and self.plan.graph.parents.get(key)))

    def message(self, text, error=False):
        self.status.setStyleSheet("color: #d64c32" if error else "")
        self.status.setText(text)

    def refresh(self):
        plan, table = self.plan, self.table
        selected = set(self.selected())
        table.blockSignals(True)
        table.setSortingEnabled(False)
        table.clearContents()
        table.clearSelection()
        preview = []
        for row, (key, doc) in enumerate(plan.entries.items()):
            action = plan.action(key)
            target = plan.destination(key) if action != "None" else None
            dependencies = []
            for child in plan.graph.children.get(key, ()):
                dependency = plan.entries[child]
                linked = plan.follows(key, child)
                dest = plan.destination(child) if linked else dependency.path
                dependencies.append(dest.name if dest else dependency.name)
                if action != "None" or plan.fork(child):
                    src = target or doc.path or doc.name
                    preview.append(f"{src}   →   {dest or dependency.name}"
                                   + ("   (new link)" if (key, child) in plan.switches else ""))
            parents = [plan.entries[p].name for p in plan.graph.parents.get(key, ())]
            description = ", ".join(dependencies)
            if parents:
                description += ("   " if description else "") + "Used by " + ", ".join(parents)
            state = doc.state
            values = (state, doc.name, doc.kind, str(doc.path.parent) if doc.path else "",
                      action, target.name if target else "", str(target.parent) if target else "", description)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(ROLE, key)
                tip = plan.reasons.get(key) if col == 4 else doc.problem if col == 0 else None
                item.setToolTip(tip or value)
                if col == 0 and state in ("Conflict", "Missing", "Read Only"):
                    item.setForeground(QColor("#dc5437"))
                if col == 4 and action != "None":
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                table.setItem(row, col, item)
                if key in selected:
                    item.setSelected(True)
        table.setSortingEnabled(True)
        table.blockSignals(False)
        self.selection()
        self.preview.setPlainText("\n".join(preview) if preview else "No reference changes planned.")
        try:
            order = plan.validate()
        except (ValueError, OSError) as exc:
            self.ok.setEnabled(False)
            self.message(str(exc), bool(plan.requested))
        else:
            self.ok.setEnabled(True)
            self.message(f"Documents to save: {len(order)}   ·   Automatic: {len(plan.reasons)}")

    def menu(self, pos):
        menu = QMenu(self)
        for name, button in self.actions.items():
            action = menu.addAction(name)
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def double_click(self, row, column):
        if column == 7 and self.actions["Switch References…"].isEnabled():
            self.redirect()
        elif column == 4:
            self.save()
        else:
            self.save_as()

    def save(self):
        for key in self.selected():
            self.plan.save(key)
        self.refresh()

    def save_as(self):
        choices = {}
        try:
            for key in self.selected():
                path = choose_target(self, self.plan.entries[key], self.plan.destination(key))
                if not path:
                    return
                choices[key] = path
        except (OSError, ValueError) as exc:
            self.message(str(exc), True)
            return
        for key, target in choices.items():
            self.plan.save(key, target)
        self.refresh()

    def reset(self):
        self.plan.reset(self.selected())
        self.refresh()

    def reset_all(self):
        self.plan.reset()
        self.refresh()

    def propagate(self):
        key, = self.selected()
        try:
            self.plan.propagate(key, flatten=self.flatten.isChecked())
        except (OSError, ValueError) as exc:
            self.message(str(exc), True)
            return
        self.refresh()

    def redirect(self):
        key, = self.selected()
        dialog = QDialog(self)
        dialog.setWindowTitle("Switch References")
        layout = QVBoxLayout(dialog)
        prompt = QLabel()
        prompt.setTextFormat(Qt.TextFormat.PlainText)
        prompt.setWordWrap(True)
        prompt.setText(f"Select parents to use {self.plan.destination(key)}. "
                       "All occurrences in a selected parent switch together. Unchecked links stay unchanged.")
        layout.addWidget(prompt)
        parents = self.plan.graph.parents[key]
        choices = QListWidget()
        choices.setMinimumWidth(480)
        layout.addWidget(choices)
        for parent in parents:
            doc = self.plan.entries[parent]
            item = QListWidgetItem(str(doc.path or doc.name), choices)
            item.setCheckState(CHECKED if (parent, key) in self.plan.switches else Qt.CheckState.Unchecked)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            for row, parent in enumerate(parents):
                self.plan.redirect(parent, key, choices.item(row).checkState() == CHECKED)
            self.refresh()
        dialog.deleteLater()
