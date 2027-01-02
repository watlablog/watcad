"""Tree adapters and metadata dialogs. A folder is an annotation on a local owner."""

from functools import lru_cache
from html import escape

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QPlainTextEdit,
    QTreeWidgetItem,
)

from ..assemblyicons import _swirl
from ..chrome import UPDATE_ROLE, _GOLD, _INK, _path, render_icon
from .library import ROOT
from .snapshot import Snapshot

ROLE = Qt.ItemDataRole.UserRole
_SAVED_STATUS = ROLE + 1
_DISPLAY_STATUS = ROLE + 2
KINDS = ("folder", "script")
TABS = {"script_output": "output"}
_HINTS = {
    "Not Executed": "Enable Keep Results and run the full script to keep its output.",
    "Up to date": "The code and tracked inputs match the last successful full run.",
    "Update Required": "The code or a tracked input has changed. Check inputs and run the script again.",
    "Broken Reference": "Open References in the editor and rebind the missing inputs.",
    "Environment Mismatch": "The current Python environment differs from the saved run.",
    "Error": "The last full run failed. Any stored output is from an earlier successful run.",
}


@lru_cache
def icon(kind, status=""):
    if kind == "folder":
        return render_icon(_path("M2 7H12L15 11H29V26H2Z", _INK, 1.8, "#ffc760")
                           + _path("M2 13H30L27 27H2Z", _INK, 1.8, "#ffdf86")
                           + _path("M12 17L8 20L12 23M19 17L23 20L19 23", "#1c527c", 2))
    if kind == "script_output":
        shape = (_path("M2 4H30V28H2Z", _INK, 1.8, "#e7f6fa")
                 + _path("M6 8V24H26", _INK, 1.6)
                 + _path("M9 20L14 15L18 17L26 9", "#077d91", 3))
    else:
        shape = (_path("M5 2H19L27 10V30H5Z", _INK, 1.8, "#226eaa")
                 + _path("M19 2V10H27Z", _INK, 1.6, "#ffdf86")
                 + _path("M12 14L8 19L12 24M20 14L24 19L20 24M18 13L14 25", "#ffdf86", 2))
    if status == "Update Required":
        shape += '<g transform="translate(9 10) scale(.74)">' + _swirl(_GOLD) + '</g>'
    elif status == "Environment Mismatch":
        shape += (_path("M21 10L31 30H11Z", _INK, 1.6, _GOLD)
                  + _path("M21 17V22M21 26v.1", _INK, 2.5))
    elif status == "Running":
        shape += _path("M14 9L31 20L14 31Z", _INK, 1.8, "#62e8a6")
    return render_icon(shape, error=status in ("Broken Reference", "Error"))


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


def _show_status(entry, row, status, running, pending):
    """Style the script and its single output child together, even when collapsed."""
    flags = []
    if running:
        flags.append("Running")
    if entry.result or entry.keep_results or status in ("Broken Reference", "Error"):
        flags.append(status)
    if pending:
        flags.append("Unapplied Changes")
    state = " · ".join(flags) if flags else status
    row.setData(0, UPDATE_ROLE, status if entry.keep_results else None)
    if state == row.data(0, _DISPLAY_STATUS):
        return False
    row.setData(0, _DISPLAY_STATUS, state)
    title = "  ·  ".join([entry.name, *flags])
    changed = title != row.text(0)
    if changed:
        row.setText(0, title)
    warning = status in ("Update Required", "Environment Mismatch")
    error = status in ("Broken Reference", "Error")
    badge = status if error or warning else "Running" if running else ""
    color = QColor("#ff897d") if error else QColor("#ffb553") if warning else None
    tip = f"<b>{state}</b><br>{_HINTS[status]}<br>"
    for kind, item in (("script", row), ("script_output", row.child(0))):
        if item is None:
            continue
        info = "Double-click to view the last successful full run."
        if kind == "script":
            info = f"Python Script · Revision {entry.revision}"
            if entry.description:
                info += "<br>" + escape(entry.description).replace("\n", "<br>")
        item.setToolTip(0, tip + info)
        item.setIcon(0, icon(kind, badge))
        item.setData(0, Qt.ForegroundRole, QBrush(color) if color else None)
    return changed


def refresh_status(window, tree, rows, doc, *, draft_only=False, uid=None):
    """Update both badges in place, including closed scripts in a background document.

    Each model refresh shares one metadata snapshot. Typing only needs the
    editor's current input records and the last committed status on the row.
    """
    entries = doc.scripts.items
    if not entries or (uid is not None and uid not in entries):
        return
    scripts = vars(window).get("scripts")
    reports = vars(window).get("reports")
    failures = reports.update.failures_for(doc) if reports else {}
    editors = {b.uid: editor for editor in (scripts.editors() if scripts else ())
               if (b := editor.binding) and getattr(b.owner, "document", b.owner) is doc}
    suffix = (None,) if ("root", None, None) in rows else ()
    records = None
    changed = False
    with QSignalBlocker(tree):
        for entry in (entries[uid],) if uid is not None else entries.values():
            if entry.kind != "script":
                continue
            key = ("script", entry.uid, *suffix)
            row = rows.get(key)
            if row is None:
                continue
            base = row.data(0, _SAVED_STATUS)
            if not draft_only or base is None:
                if records is None and (entry.references or entry.result):
                    try:
                        records = scripts.tree_snapshot(tree).records if scripts else {}
                    except (ValueError, KeyError, RuntimeError, OSError):
                        # An unavailable model must never hide the saved output.
                        records = {}
                base = Snapshot(records or {}, entry.references).status(entry.source, entry.result)
                row.setData(0, _SAVED_STATUS, base)
            editor = editors.get(entry.uid)
            pending = editor and editor.pending
            running = editor and editor.runner.running
            status = base
            if pending:
                refs = editor.references
                inputs = refs.records if records is None else records
                status = Snapshot(inputs, refs.items).status(editor.code.toPlainText(), entry.result)
            if failures.get(entry.uid) == "Running":
                running = True
            elif entry.uid in failures and status != "Broken Reference":
                status = failures[entry.uid]
            changed |= _show_status(entry, row, status, running, pending)
    if changed:
        tree.schedule_mask()


def refresh_rows(window, tree, rows, doc, expanded=None, select=()):
    """Only rebuild script rows when changing code. Preserve the CAD tree and viewport."""
    tree.script_commands = vars(window).get("scripts")
    if getattr(doc, "camera_paths", ()) or any(k[0] == "camera_paths" for k in rows):
        from ..video.tree import rebuild as rebuild_cameras
        rebuild_cameras(tree, rows, doc, expanded)
    if hasattr(doc, "reports"):
        from ..reports.tree import rebuild
        rebuild(tree, rows, doc.reports, expanded, select)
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
                selected.add(key)
            parent = row.parent()
            if parent and parent.data(0, ROLE)[0] not in KINDS:
                detached.append((parent, row))
        for parent, row in detached:
            parent.removeChild(row)
    if not doc.scripts:
        return
    index = doc.scripts._index()
    simulation = ("root", None, None) in rows

    def append(parent, anchor):
        for entry in index.get(anchor, ()):
            key = (entry.kind, entry.uid, None) if simulation else (entry.kind, entry.uid)
            row = rows[key] = QTreeWidgetItem(parent, [entry.name])
            row.setData(0, ROLE, key)
            if entry.kind == "folder":
                row.setIcon(0, icon("folder"))
                row.setToolTip(0, "<b>Python Scripts</b><br>" + escape(entry.description).replace("\n", "<br>"))
                append(row, ("folder", entry.uid))
                row.setExpanded(expanded.get(key, True))
            elif entry.keep_results and entry.result:
                subkey = ("script_output", *key[1:])
                child = rows[subkey] = QTreeWidgetItem(row, ["Python Output"])
                child.setData(0, ROLE, subkey)
                if not select and subkey in selected:
                    child.setSelected(True)
                row.setExpanded(expanded.get(key, True))
            if entry.uid in select or not select and key in selected:
                row.setSelected(True)

    if select and any(uid in doc.scripts.items for uid in select):
        tree.clearSelection()
    for key, row in list(rows.items()):
        if (anchor := anchor_from_key(key)) in index:
            append(row, anchor)
    refresh_status(window, tree, rows, doc)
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
