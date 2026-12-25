"""Transparent Simulation specification tree."""
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QMenu, QTreeWidgetItem

from ..chrome import SpecificationTree
from .icons import LABELS, sim_icon

ROLE = Qt.ItemDataRole.UserRole
CONDITIONS = ("clamp", "displacement", "pressure", "force", "gravity")


class SimulationTree(SpecificationTree):
    def __init__(self, tab):
        super().__init__(tab.ws.viewport)
        self.tab = tab
        self.rows = {}
        self.setSelectionMode(self.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.context)
        self.itemSelectionChanged.connect(self.highlight)
        # Re-clicking the selected row after changing viewer modes does not
        # emit itemSelectionChanged. Restore its transient emphasis too.
        self.itemClicked.connect(lambda *_: self.highlight() if tab.active and tab.scene.mode != "setup" else None)
        self.itemDoubleClicked.connect(lambda item, _: tab.edit(item.data(0, ROLE)))

    def key(self):
        item = self.currentItem()
        return item.data(0, ROLE) if item else (None, None, None)

    def rebuild(self):
        tab, doc = self.tab, self.tab.doc
        state = {key: item.isExpanded() for key, item in self.rows.items()}
        current = self.key()
        self.rows = {}

        def row(parent, kind, name, uid=None, owner=None, *, error=False, expanded=True, icon=None):
            item = QTreeWidgetItem(parent, [name])
            key = kind, uid, owner
            self.rows[key] = item
            item.setData(0, ROLE, key)
            item.setIcon(0, sim_icon(icon or kind, error))
            item.setExpanded(state.get(key, expanded))
            item.setToolTip(0, name)
            return item

        def group_row(parent, kind, entry, owner=None):
            problem = None
            if "faces" in entry:
                try:
                    doc.indices(entry["faces"])
                except ValueError as exc:
                    problem = str(exc)
            item = row(parent, kind, entry["name"], entry["id"], owner, error=bool(problem))
            if problem:
                item.setToolTip(0, problem)
            if not entry.get("visible", True):
                item.setForeground(0, QColor("#abbac9"))

        with QSignalBlocker(self):
            self.clear()
            root = row(self, "root", tab.name)
            ref = row(root, "reference", "Reference Model", error=not doc.part, icon="group")
            part = row(ref, "part", doc.source["name"], icon="group", error=not doc.part)
            if doc.part:
                row(part, "body", "PartBody", icon="group")
            if doc.groups:
                shared = row(root, "groups", "Face Groups")
                for group in doc.groups:
                    group_row(shared, "group", group)
            for case in doc.cases:
                uid = case["id"]
                status = doc.status(case)
                active = uid == doc.active_id
                node = row(root, "case", f"{case['name']}  ·  {status}", uid, uid, expanded=active,
                           error=status in ("Needs selection", "Error", "Missing Part"))
                if uid in doc.errors:
                    node.setToolTip(0, doc.errors[uid])
                if active:
                    font = node.font(0)
                    font.setBold(True)
                    font.setUnderline(True)
                    node.setFont(0, font)
                    node.setExpanded(True)
                material = case["material"]
                if material == "from_part":
                    value = doc.part.material if doc.part else None
                    label = (value.name if value else "Unassigned") + " (Part)"
                else:
                    label = material["name"] + " (Override)"
                row(node, "material", "Material · " + label, owner=uid)
                row(node, "mesh", f"Mesh · {case['mesh']['size_mm']:g} mm", owner=uid)
                for section in ("restraints", "loads"):
                    folder = row(node, section, LABELS[section], owner=uid)
                    for entry in case[section]:
                        group_row(folder, entry["type"], entry, uid)
                results = row(node, "results", "Results", owner=uid, expanded=False)
                if uid in doc.results:
                    for field in ("Displacement", "Von Mises", "Stress Components", "Reaction Force"):
                        row(results, "field", field, field, uid, icon="results")
            if current in self.rows and current[2] in (None, doc.active_id):
                self.setCurrentItem(self.rows[current])
        self.schedule_mask()

    def highlight(self):
        tab = self.tab
        kind, uid, owner = self.key() if self.selectedItems() else (None, None, None)
        if not tab.active or tab is not tab.w.active_simulation or not tab.w.can_switch():
            return
        tab.scene.condition_display.highlight(uid if kind in CONDITIONS else None)
        if kind in (*CONDITIONS, "group") and tab.doc.part and tab.scene.mode == "setup":
            item = tab.lookup(uid)
            try:
                indices = tab.doc.indices(item["faces"]) if "faces" in item else []
                tab.pick(indices)
            except ValueError as exc:
                tab.warning(exc, error=True)
        tab.w.simulation_tools.refresh()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.tab.delete()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.tab.edit()
        elif event.key() == Qt.Key.Key_F2:
            self.tab.rename()
        else:
            super().keyPressEvent(event)

    def context(self, pos):
        item = self.itemAt(pos)
        tab = self.tab
        if not item or not tab.w.can_switch() or tab is not tab.w.active_simulation:
            return
        if not item.isSelected():
            self.setCurrentItem(item)
        key = item.data(0, ROLE)
        kind, uid, owner = key
        menu = QMenu(self)
        if kind in ("part", "reference", "body") and tab.missing:
            menu.addAction("Relink…", tab.relink)
        if kind == "case":
            menu.addAction("Activate", lambda: tab.activate(uid))
            if tab.doc.part:
                menu.addAction("Duplicate", lambda: tab.add_case(uid))
                menu.addAction("Compute…", lambda: tab.command("compute"))
            if tab.w.simulation_tools.actions["compare"].isEnabled():
                menu.addAction("Compare…", tab.compare)
            if uid in tab.doc.results or uid in tab.doc.errors:
                menu.addAction("Calculation Details", lambda: tab.details(uid))
        if kind in ("material", "mesh", "group", *CONDITIONS) and tab.doc.part:
            menu.addAction("Edit…", lambda: tab.edit(key))
        if kind == "results" and uid is None and owner in tab.doc.results:
            menu.addAction("Show Results", lambda: tab.edit(key))
            menu.addAction("Calculation Details", lambda: tab.details(owner))
        if tab.doc.part:
            if kind in ("root", "groups"):
                menu.addAction(tab.w.simulation_tools.actions["case" if kind == "root" else "group"])
            if kind in ("restraints", "loads"):
                for cmd in (CONDITIONS[:2] if kind == "restraints" else CONDITIONS[2:]):
                    menu.addAction(LABELS[cmd], lambda checked=False, c=cmd: tab.create(owner, c))
            if kind in CONDITIONS:
                menu.addAction("Hide" if tab.lookup(uid)["visible"] else "Show", lambda: tab.toggle(uid))
            if kind in ("case", "group", *CONDITIONS):
                menu.addAction("Rename…", lambda: tab.rename(key))
                menu.addAction("Delete", lambda: tab.delete(key))
        if not menu.isEmpty():
            menu.exec(self.viewport().mapToGlobal(pos))
        menu.deleteLater()
