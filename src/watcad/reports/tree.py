"""Common report rows for the three specification trees."""
from functools import lru_cache
from html import escape

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QTreeWidgetItem

from ..assemblyicons import _swirl
from ..chrome import UPDATE_ROLE, _GOLD, _INK, _path, render_icon
from ..pyscript.tree import ROLE, anchor_from_key
from .library import ROOT

DOCS = ("markdown_folder", "markdown_document")
KINDS = (*DOCS, "capture", "captures")


def anchor(key):
    if not key or key[0] in ("folder", "script"):
        return None
    if key[0] == DOCS[0]:
        return "folder", key[1]
    if len(key) == 2 and key[0] in ("feature", "sketch", "geometry") and type(key[1]) is int:
        return key
    return anchor_from_key(key)


def places(rows):
    for key, row in rows.items():
        if parent := anchor(key):
            path = []
            while row:
                path.append(row.text(0))
                row = row.parent()
            yield parent, " / ".join(reversed(path))


@lru_cache
def icon(kind, state=""):
    if kind in ("capture", "captures"):
        shape = (_path("M2 9H9L12 5H20L23 9H30V27H2Z", _INK, 2, "#63cced")
                 + '<circle cx="16" cy="17" r="6.4" stroke="#182e45" stroke-width="2.2" fill="white"/>')
    elif kind == "assets":
        shape = (_path("M2 9H24V30H2ZM8 3H30V24H8Z", _INK, 1.6, "#afeaff")
                 + _path("M8 21L14 12L20 18L24 15L30 21V24H8Z", _INK, 1.4, "#1badac"))
    else:
        folder = kind == DOCS[0]
        shape = (_path("M2 7H12L15 10H30V28H2Z", _INK, 1.8, "#85d8ff") if folder else
                 _path("M2 4H30V28H2Z", _INK, 1.8, "#1373ad"))
        color = _INK if folder else "#f3fbff"
        shape += _path("M7 22V13L12 19L17 13V22M24 12V21M20 18L24 22L28 18", color, 2.4)
    if state in ("Update Required", "Environment Mismatch", "Running"):
        shape += '<g transform="translate(9 10) scale(.74)">' + _swirl(_GOLD) + '</g>'
    return render_icon(shape, error=state in ("Error", "Broken Reference", "Missing Asset", "Not Executed"))


def status(rows, library, states, drafts):
    for key, row in rows.items():
        kind, uid = key[:2]
        if kind not in (DOCS[1], "capture"):
            continue
        obj = (library.captures if kind == "capture" else library.items).get(uid)
        if not obj:
            continue
        state = states.get(uid, "")
        row.setData(0, UPDATE_ROLE, state)
        flags = [state] if state and state != "Up to date" else []
        if uid in drafts:
            flags.append("Unapplied Changes")
        text = "  ·  ".join((obj.name, *flags))
        if row.data(0, ROLE+3) == (text, state):
            continue
        row.setData(0, ROLE+3, (text, state))
        row.setText(0, text)
        row.setIcon(0, icon(kind, state))
        tip = getattr(obj, "description", "") or obj.updated_at
        row.setToolTip(0, f"<b>{escape(state)}</b><br>{escape(tip)}")
        alert = "#ffb553" if state in ("Update Required", "Running", "Environment Mismatch") else "#ff897d"
        row.setData(0, Qt.ForegroundRole, QBrush(QColor(alert)) if state and state != "Up to date" else None)


def rebuild(tree, rows, library, expanded=None, select=()):
    sim = ("root", None, None) in rows
    selected = set()
    with QSignalBlocker(tree):
        if expanded is None:
            expanded = {}
            detached = []
            for key in list(rows):
                if key[0] in KINDS:
                    row = rows.pop(key)
                    expanded[key] = row.isExpanded()
                    if row.isSelected():
                        selected.add(key)
                    parent = row.parent()
                    if parent and parent.data(0, ROLE)[0] not in KINDS:
                        detached.append((parent, row))
            # Removing a folder can destroy its children immediately in Qt.
            # Read all descendants' state while their parent is still alive.
            for parent, row in detached:
                parent.removeChild(row)
        if not library:
            return
        if select:
            tree.clearSelection()

        def append(parent, kind, uid, name):
            key = (kind, uid, None) if sim else (kind, uid)
            row = rows[key] = QTreeWidgetItem(parent, [name])
            row.setData(0, ROLE, key)
            row.setIcon(0, icon(kind))
            row.setExpanded(expanded.get(key, True))
            if uid in select or not select and key in selected:
                row.setSelected(True)
                if select:
                    while parent:
                        parent.setExpanded(True)
                        parent = parent.parent()
                    tree.scrollToItem(row)
            return row

        index = library._index()

        def walk(at, parent):
            for e in index.get(at, ()):
                child = append(parent, "markdown_" + e.kind, e.uid, e.name)
                if e.kind == "folder":
                    walk(("folder", e.uid), child)

        for key, parent in list(rows.items()):
            where = anchor(key)
            if where == ROOT and library.captures:
                folder = append(parent, "captures", None, "Capture Views")
                for view in library.captures.values():
                    append(folder, "capture", view.uid, view.name)
            if where in index and where[0] != "folder":
                walk(where, parent)
