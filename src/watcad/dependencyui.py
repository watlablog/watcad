"""Window-modal tree dialogs. All edits remain tentative until a rebuild succeeds."""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QListWidget, QListWidgetItem, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .dependencies import Deletion, DependencyGraph, ORDER


def _label(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class DeleteDialog(QDialog):
    """List the exact deletion, keeping isolate and cascade choices reversible."""

    def __init__(self, window, plan: Deletion):
        super().__init__(window)
        self.owner = window
        self.plan = plan
        self.busy = False
        self.setWindowTitle("Delete")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(680, 440 if self.plan.issues else 280)
        layout = QVBoxLayout(self)
        self.count = _label("")
        layout.addWidget(self.count)
        self.summary = QTreeWidget()
        self.summary.setRootIsDecorated(False)
        self.summary.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.summary.setHeaderLabels(["Action", "Element", "Reason"])
        self.summary.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.summary.header().resizeSection(1, 210)
        self.summary.setAlternatingRowColors(True)
        self.summary.setIndentation(0)
        self.summary.setStyleSheet("QTreeWidget::item { min-height: 22px; }")
        layout.addWidget(self.summary, 2)

        self.errors = QGroupBox("Dependency errors")
        group = QVBoxLayout(self.errors)
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        self.issues.setMinimumHeight(82)
        self.issues.setStyleSheet("QListWidget::item { padding: 5px; }")
        self.issues.currentRowChanged.connect(self._buttons)
        group.addWidget(self.issues)
        row = QHBoxLayout()
        self.isolate = QPushButton("Isolate reference")
        self.delete_dependent = QPushButton("Delete dependent element")
        self.delete_dependent.setToolTip("Add the affected element to the deletion.")
        self.isolate.clicked.connect(lambda: self._resolve(self.plan.isolate))
        self.delete_dependent.clicked.connect(lambda: self._resolve(self.plan.delete_dependent))
        row.addWidget(self.isolate)
        row.addWidget(self.delete_dependent)
        row.addStretch()
        group.addLayout(row)
        layout.addWidget(self.errors, 1)

        self.status = _label("")
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.reset = QPushButton("Reset choices")
        self.reset.clicked.connect(self._reset)
        row.addWidget(self.reset)
        row.addStretch()
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.reject)
        self.delete_button = QPushButton("Delete")
        self.delete_button.clicked.connect(self._delete)
        row.addWidget(self.cancel)
        row.addWidget(self.delete_button)
        layout.addLayout(row)
        for button in (self.isolate, self.delete_dependent, self.reset, self.cancel):
            button.setAutoDefault(False)
        self.delete_button.setDefault(True)
        # Item views can consume Return before it reaches the dialog default.
        for widget in (self, self.summary, self.issues, *self.findChildren(QPushButton)):
            widget.installEventFilter(self)
        self._refresh()

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)):
            if not event.isAutoRepeat():
                self.delete_button.click()
            return True
        return super().eventFilter(obj, event)

    def _refresh(self):
        self.summary.clear()
        for key, action, reason in self.plan.summary():
            item = QTreeWidgetItem(self.summary, [action, self.plan.graph.label(key), reason])
            if action == "Delete":
                item.setForeground(0, QColor("#db4842"))
            for column in range(3):
                item.setToolTip(column, item.text(column))
        self.count.setText(f"{len(self.plan.selected)} selected    {len(self.plan.removed)} to delete"
                           f"    {len(self.plan.isolated)} to isolate")
        self.issues.clear()
        for issue in self.plan.issues:
            text = f"{self.plan.graph.label(issue.key)}    {issue.reason}"
            item = QListWidgetItem(text, self.issues)
            item.setToolTip(text)
        self.errors.setVisible(bool(self.plan.issues))
        if self.plan.issues:
            self.issues.setCurrentRow(0)
        self._buttons()

    def _current(self):
        index = self.issues.currentRow()
        return self.plan.issues[index] if 0 <= index < len(self.plan.issues) else None

    def _buttons(self):
        issue = self._current()
        measure = issue is not None and issue.key[0] == "measure"
        self.isolate.setToolTip("Keep the last verified measurement as Fixed and break all its links."
                                if measure else "Keep the current position and orientation and break the link.")
        self.isolate.setEnabled(not self.busy and issue is not None and issue.can_isolate)
        self.delete_dependent.setEnabled(not self.busy and issue is not None)
        self.reset.setEnabled(not self.busy)
        self.delete_button.setEnabled(not self.busy and not self.plan.issues and not self.plan.rebuild_error)
        if self.busy:
            text = "Checking the remaining geometry…"
        elif self.plan.rebuild_error:
            text = self.plan.rebuild_error
        elif measure and issue.can_isolate:
            text = "Isolate keeps the last verified measurement as Fixed. Cancel keeps the entire part unchanged."
        elif issue and issue.can_isolate:
            text = "Isolate keeps the current position and orientation. Cancel keeps the entire part unchanged."
        elif self.plan.issues:
            text = "This element cannot be isolated. Delete it too, reset your choices or cancel."
        else:
            text = "Press Enter or click Delete to rebuild the part in one undo step. Cancel discards all choices."
        self.status.setText(text)

    def _resolve(self, action):
        issue = self._current()
        if issue and not self.busy:
            action(issue.key)
            self._refresh()

    def _reset(self):
        self.plan.reset()
        self._refresh()

    def _delete(self):
        if self.delete_button.isEnabled():
            self.set_busy(True)
            self.owner.evaluate_deletion(self.plan, self)

    def set_busy(self, busy):
        self.busy = busy
        self._buttons()

    def failed(self, error):
        self.busy = False
        self.plan.failed(error)
        if self.plan.issues and not self.errors.isVisible():
            self.resize(self.width(), max(440, self.height()))
        self._refresh()


class ParentsDialog(QDialog):
    """Browse both ends of a direct relationship. Double-click to change focus."""

    highlight = Signal(object)

    def __init__(self, window, key):
        super().__init__(window)
        self.graph = DependencyGraph(window.history.document)
        self.setWindowTitle("Parents/Children")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(760, 330)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.parents = self._column(row, "Parents")
        self.current = _label("")
        self.current.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.current.setMinimumWidth(142)
        self.current.setMaximumWidth(175)
        self.current.setStyleSheet("background: #263e58; color: #ffbf62; padding: 12px; border-radius: 5px;"
                                   "font-weight: bold;")
        row.addWidget(QLabel("→"))
        self.current.setMinimumHeight(68)
        row.addWidget(self.current, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(QLabel("→"))
        self.children = self._column(row, "Children")
        layout.addLayout(row, 1)
        layout.addWidget(_label("Click to highlight. Double-click to follow a link. Body order shows which "
                                "operation runs next."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.show_key(key)

    def _column(self, row, title):
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        items = QListWidget()
        items.setAlternatingRowColors(True)
        items.setWordWrap(True)
        items.setStyleSheet("QListWidget::item { padding: 5px; }")
        items.itemClicked.connect(lambda item: self._highlight(item.data(Qt.ItemDataRole.UserRole)))
        items.itemDoubleClicked.connect(lambda item: self.show_key(item.data(Qt.ItemDataRole.UserRole)))
        layout.addWidget(items)
        row.addWidget(box, 1)
        return items

    def _highlight(self, key):
        self.highlight.emit(key)

    def show_key(self, key):
        self.key = key
        self.current.setText(self.graph.label(key).replace(" / ", "\n"))
        for items, links in ((self.parents, self.graph.parents(key)), (self.children, self.graph.children(key))):
            items.clear()
            for link in links:
                related = link.source if items is self.parents else link.target
                role = link.role
                if key[0] == "body" and role != "Member" and link.source != key:
                    member = link.target if items is self.parents else link.source
                    role += " · " + self.graph.nodes[member]["name"]
                text = self.graph.label(related) + "\n" + role
                item = QListWidgetItem(text, items)
                item.setToolTip(text)
                item.setData(Qt.ItemDataRole.UserRole, related)
                if role == ORDER:
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
        self._highlight(key)
