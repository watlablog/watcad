"""Document-level camera annotations shared by CAD, static and motion trees."""
from functools import lru_cache

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTreeWidgetItem

from ..chrome import UPDATE_ROLE, render_icon

KINDS = ("camera_paths", "camera_path")
ROLE = Qt.ItemDataRole.UserRole


@lru_cache
def icon(error=False):
    return render_icon(
        '<path fill="#53cdea" d="M2 7h19v18H2zM21 13l9-5v16l-9-5z"/>'
        '<circle cx="11.5" cy="16" r="6" fill="#f9fcff"/>'
        '<circle cx="11.5" cy="16" r="3.1" fill="#e05246" stroke="none"/>', error=error)


def status(doc, path):
    if path.mode in ("part", "product"):
        return ""
    if getattr(doc, "missing", False):
        return "Missing Reference"
    case = next((c for c in doc.cases if c["id"] == path.case_id), None)
    if path.case_id and not case or path.mesh_id and not any(s["id"] == path.mesh_id for s in doc.specs):
        return "Missing Reference"
    if path.mode == "motion":
        if not case:
            return "Missing Reference"
        state = doc.session.status(path.case_id)
        return "" if state == "Up to date" else "Missing Reference" if state == "Missing Reference" else "Update Required"
    if not doc.part:
        return "Missing Reference"
    if path.mode == "mesh" and (not path.mesh_id or doc.mesh_status(path.mesh_id) != "Up to Date"):
        return "Update Required"
    if path.mode == "results":
        if not case or path.mesh_id and case["mesh_id"] != path.mesh_id:
            return "Missing Reference"
        if doc.status(case) != "Up to date":
            return "Update Required"
    return ""


def rebuild(tree, rows, doc, expanded=None):
    root = tree.topLevelItem(0)
    if root is None:
        return
    suffix = (None,) if ("root", None, None) in rows else ()
    folder_key = ("camera_paths", None, *suffix)
    old = rows.get(folder_key)
    selected = set()
    with QSignalBlocker(tree):
        if old is not None:
            expanded = {folder_key: old.isExpanded()}
            for key in list(rows):
                if key[0] in KINDS:
                    if rows.pop(key).isSelected():
                        selected.add(key)
            root.removeChild(old)
        if not doc.camera_paths:
            return
        folder = rows[folder_key] = QTreeWidgetItem(root, ["Camera Paths"])
        folder.setData(0, ROLE, folder_key)
        folder.setIcon(0, icon())
        folder.setExpanded((expanded or {}).get(folder_key, True))
        for path in doc.camera_paths:
            key = ("camera_path", path.id, *suffix)
            state = status(doc, path)
            item = rows[key] = QTreeWidgetItem(folder, [path.name + ("  ·  " + state if state else "")])
            item.setData(0, ROLE, key)
            item.setIcon(0, icon(bool(state)))
            item.setToolTip(0, f"{path.mode.title()}  ·  {path.duration:g} s  ·  {path.fps} fps")
            if state:
                item.setData(0, UPDATE_ROLE, state)
                item.setForeground(0, QColor("#ffb553" if state == "Update Required" else "#ff897d"))
            if key in selected:
                item.setSelected(True)
