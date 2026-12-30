"""Tree adapters and metadata dialogs. A folder is an annotation on a local owner."""

from functools import lru_cache
from html import escape

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QPlainTextEdit,
    QTreeWidgetItem,
)

from ..chrome import _INK, _path, render_icon
from .library import ROOT
from .snapshot import Snapshot

ROLE = Qt.ItemDataRole.UserRole
KINDS = ("folder", "script")
TABS = {"script_output": "output", "script_plots": "plots", "script_values": "values"}


@lru_cache
def icon(kind):
    if kind == "folder":
        return render_icon(_path("M2 7H12L15 11H29V26H2Z", _INK, 1.8, "#ffc760")
                           + _path("M2 13H30L27 27H2Z", _INK, 1.8, "#ffdf86")
                           + _path("M12 17L8 20L12 23M19 17L23 20L19 23", "#1c527c", 2))
    return render_icon(_path("M5 2H19L27 10V30H5Z", _INK, 1.8, "#226eaa")
                       + _path("M19 2V10H27Z", _INK, 1.6, "#ffdf86")
                       + _path("M12 14L8 19L12 24M20 14L24 19L20 24M18 13L14 25", "#ffdf86", 2))


def anchor_from_key(key):
    if not key:
        return None
    kind, uid = key[:2]
    if kind in KINDS:
        return kind, uid
    if len(key) == 3:
        # Simulation also has 'body' and 'group' rows, neither of which is local.
        if kind == "root":
            return ROOT
        if kind == "results":
            return kind, key[2]
        if kind in ("case", "spec"):
            return kind, uid
    elif kind == "part" or key == ("node", "root"):
        return ROOT
    elif kind in ("body", "group", "node"):
        return kind, uid
    return None


def places(rows):
    """Keep the same labels and hierarchy as the tree, including duplicate leaf names."""
    for key, row in rows.items():
        anchor = anchor_from_key(key)
        if anchor and anchor[0] != "script":
            path = []
            while row is not None:
                path.append(row.text(0))
                row = row.parent()
            yield anchor, " / ".join(reversed(path))


def refresh_rows(window, tree, rows, doc, expanded=None, select=()):
    """Only rebuild script rows when changing code. Preserve the CAD tree and viewport."""
    tree.script_commands = vars(window).get("scripts")
    selected = set()
    if expanded is None:
        expanded = {}
        detached = []
        for key in list(rows):
            if key[0] not in KINDS and key[0] not in TABS:
                continue
            row = rows.pop(key)
            expanded[key] = row.isExpanded()
            if row.isSelected():
                selected.add(key[1])
            parent = row.parent()
            if parent and parent.data(0, ROLE)[0] not in KINDS:
                detached.append((parent, row))
        for parent, row in detached:
            parent.removeChild(row)
    if not doc.scripts:
        return
    index = doc.scripts._index()
    simulation = ("root", None, None) in rows

    snapshot = None

    def append(parent, anchor):
        nonlocal snapshot
        for entry in index.get(anchor, ()):
            key = (entry.kind, entry.uid, None) if simulation else (entry.kind, entry.uid)
            row = rows[key] = QTreeWidgetItem(parent, [entry.name])
            row.setData(0, ROLE, key)
            row.setIcon(0, icon(entry.kind))
            tip = f"Python Script · Revision {entry.revision}" if entry.kind == "script" else "Python Scripts"
            row.setToolTip(0, "<b>" + tip + "</b><br>" + escape(entry.description).replace("\n", "<br>"))
            if entry.kind == "folder":
                append(row, ("folder", entry.uid))
                row.setExpanded(expanded.get(key, True))
            elif entry.references or entry.keep_results:
                if snapshot is None:
                    try:
                        snapshot = tree.script_commands.tree_snapshot(tree) if tree.script_commands else Snapshot()
                    except (ValueError, KeyError, RuntimeError, OSError):
                        # An unavailable model must never hide the saved output.
                        snapshot = Snapshot()
                check = Snapshot(snapshot.records, entry.references)
                status = check.status(entry.source, entry.result)
                row.setText(0, f"{entry.name}  ·  {status}")
                if status == "Broken Reference":
                    row.setForeground(0, QColor("#ff897d"))
                elif status in ("Update Required", "Environment Mismatch"):
                    row.setForeground(0, QColor("#ffb553"))
                if entry.result:
                    for kind, tab in TABS.items():
                        if tab != "output" and not getattr(entry.result, tab):
                            continue
                        subkey = (kind, *key[1:])
                        child = rows[subkey] = QTreeWidgetItem(row, [tab.title()])
                        child.setData(0, ROLE, subkey)
                        child.setToolTip(0, status)
                    row.setExpanded(expanded.get(key, True))
            if entry.uid in (select or selected):
                row.setSelected(True)

    if select:
        tree.clearSelection()
    for key, row in list(rows.items()):
        if (anchor := anchor_from_key(key)) in index:
            append(row, anchor)
    if select:
        for row in tree.selectedItems():
            parent = row.parent()
            while parent:
                parent.setExpanded(True)
                parent = parent.parent()
        if tree.selectedItems():
            row = tree.selectedItems()[-1]
            tree.setCurrentItem(row, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            tree.scrollToItem(row)


def redraw(window, tree, rows, doc, select=()):
    with QSignalBlocker(tree):
        refresh_rows(window, tree, rows, doc, select=select)
    tree.schedule_mask()


class MetadataDialog(QDialog):
    def __init__(self, window, kind, name, *, locations=None, parent=ROOT, entry=None):
        super().__init__(window)
        self.setWindowTitle(("Python Script" if kind == "script" else "Python Scripts")
                            + (" Properties" if entry else ""))
        self.setMinimumWidth(410)
        form = QFormLayout(self)
        self.name = QLineEdit(name)
        self.name.selectAll()
        form.addRow("Name", self.name)
        if locations:
            self.location = QComboBox()
            self.location.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.location.setMinimumContentsLength(28)
            for i, (anchor, path) in enumerate(locations):
                self.location.addItem(path, anchor)
                if anchor == parent:
                    self.location.setCurrentIndex(i)
            form.addRow("Location", self.location)
        self.description = QPlainTextEdit()
        self.description.setMaximumHeight(86)
        if entry:
            self.description.setPlainText(entry.description)
        if kind == "script" or entry:
            form.addRow("Description", self.description)
        if entry:
            if kind == "script":
                form.addRow("Revision", QLineEdit(str(entry.revision), readOnly=True))
            form.addRow("Updated (UTC)", QLineEdit(entry.updated_at, readOnly=True))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.name.textChanged.connect(lambda text: ok.setEnabled(bool(text.strip())))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
