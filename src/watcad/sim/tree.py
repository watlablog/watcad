"""Transparent Simulation specification tree."""
from copy import deepcopy

from PySide6.QtCore import QItemSelectionModel, Qt, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QInputDialog, QMenu, QTreeWidgetItem

from ..chrome import UPDATE_ROLE, SpecificationTree
from .icons import LABELS, sim_icon
from .specification import resolved_targets
from .study import RESTRAINTS, resolve_vertex
from .mesh_panel import resolve_conflicts, supports

ROLE = Qt.ItemDataRole.UserRole
LOADS = ("pressure", "force", "gravity")
CONDITIONS = (*RESTRAINTS, *LOADS, "traction")
MESH_ROWS = ("spec", "global", "locals", "local", "generate", "quality")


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
        selected = {item.data(0, ROLE) for item in self.selectedItems()}
        self.rows = {}

        def row(parent, kind, name, uid=None, owner=None, *, error=False, expanded=True, icon=None, status=None):
            item = QTreeWidgetItem(parent, [name])
            key = kind, uid, owner
            self.rows[key] = item
            item.setData(0, ROLE, key)
            if status:
                item.setData(0, UPDATE_ROLE, status)
            item.setIcon(0, sim_icon(icon or kind, error, pending=status == "Update Required"))
            item.setExpanded(state.get(key, expanded))
            item.setToolTip(0, name)
            return item

        def group_row(parent, kind, entry, owner=None):
            problem = None
            if "faces" in entry or "vertex" in entry:
                try:
                    if "vertex" in entry:
                        resolve_vertex(doc.part, entry["vertex"])
                    else:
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
            for mesh in doc.specs:
                uid = mesh["id"]
                history = doc.mesh_history(uid)
                definition = history.definition
                state_text = doc.mesh_status(uid)
                node = row(root, "spec", f"{mesh['name']}  ·  {state_text}", uid, icon="mesh",
                           error=state_text in ("Failed", "Broken Reference"), expanded=False, status=state_text)
                if uid in doc.mesh_errors:
                    node.setToolTip(0, doc.mesh_errors[uid])
                row(node, "global", f"Global Specification · {definition.size_mm:g} mm · {definition.element_type}",
                    uid, icon="mesh", status=state_text)
                folder = row(node, "locals", "Mesh History", uid, icon="group", status=state_text)
                for rule in history.settings["local"]:
                    problem = None
                    try:
                        resolved_targets(doc.part, rule)
                    except ValueError as exc:
                        problem = str(exc)
                    marker = "" if rule["enabled"] else " · Disabled"
                    if problem:
                        marker += " · Broken Reference"
                    item = row(folder, "local", rule["name"] + marker, rule["id"], uid,
                               error=bool(problem), icon="mesh", status=state_text if rule["enabled"] else None)
                    if problem:
                        item.setToolTip(0, f"{rule['name']}: {problem}")
                    if not rule["enabled"]:
                        item.setForeground(0, QColor("#abbac9"))
                generation = definition.operations[-1]
                step = row(folder, "generate", f"{generation.kind}.1", uid, icon="mesh", status=state_text,
                           error=state_text == "Failed")
                if uid in doc.mesh_errors:
                    step.setToolTip(0, doc.mesh_errors[uid])
                row(node, "interfaces", "Interfaces · Not applicable", uid, icon="group").setDisabled(True)
                row(node, "quality", "Mesh Quality", uid, icon="results", status=state_text)
            for case in doc.cases:
                uid = case["id"]
                status = doc.status(case)
                active = uid == doc.active_id
                node = row(root, "case", f"{case['name']}  ·  {status}", uid, uid, expanded=active,
                           error=status in ("Needs selection", "Error", "Missing Part"))
                node.setData(0, UPDATE_ROLE, status)
                if uid in doc.errors:
                    node.setToolTip(0, doc.errors[uid])
                if active:
                    font = node.font(0)
                    font.setBold(True)
                    font.setUnderline(True)
                    node.setFont(0, font)
                material = case["material"]
                if material == "from_part":
                    value = doc.part.material if doc.part else None
                    label = (value.name if value else "Unassigned") + " (Part)"
                else:
                    label = material["name"] + " (Override)"
                row(node, "material", "Material · " + label, owner=uid)
                name = doc.spec(case["mesh_id"])["name"]
                row(node, "mesh", f"{name} · {case['mesh']['size_mm']:g} mm", owner=uid)
                for section in ("restraints", "loads"):
                    folder = row(node, section, LABELS[section], owner=uid)
                    for entry in case[section]:
                        group_row(folder, entry["type"], entry, uid)
                results = row(node, "results", "Results", owner=uid, expanded=False)
                for item in case.get("evaluations", []):
                    group_row(results, item["type"], item, uid)
                if uid in doc.results:
                    for field in ("Displacement", "Von Mises", "Stress Components", "Reaction Force"):
                        row(results, "field", field, field, uid, icon="results")
            from ..pyscript.tree import refresh_rows
            refresh_rows(tab.w, self, self.rows, doc, state)
            if current in self.rows and (current[0] == "local" or current[2] in (None, doc.active_id)):
                self.setCurrentItem(self.rows[current])
                self.clearSelection()
            for key in selected.intersection(self.rows):
                self.rows[key].setSelected(True)
        self.schedule_mask()

    def evaluation_status(self):
        for uid, (item, table) in self.tab.scene.evaluations.rows.items():
            row = self.rows.get((item["type"], uid, self.tab.scene.evaluations.case["id"]))
            if row is not None:
                problem = ""
                if table is None:
                    problem = "  ·  Evaluation unavailable"
                elif not table["valid"].all():
                    problem = f'  ·  Out of Domain ({(~table["valid"]).sum()}/{len(table["valid"])})'
                row.setText(0, item["name"] + problem)
                row.setToolTip(0, item["name"] + problem)
                row.setIcon(0, sim_icon(item["type"], bool(problem)))

    def highlight(self):
        tab = self.tab
        kind, uid, owner = self.key() if self.selectedItems() else (None, None, None)
        if not tab.active or tab is not tab.w.active_simulation or not tab.w.can_switch():
            return
        if tab.scene.mode == "results":
            tab.scene.evaluations.focus = uid if kind in ("probe", "path") else None
            tab.scene.evaluations.update()
        tab.scene.condition_display.highlight(uid if kind in CONDITIONS else None)
        if tab.scene.targets.targets:
            tab.scene.targets.show([])
            tab.scene.select(tab.selected)
        if kind == "local" and tab.doc.part:
            rule = self.rule(uid, owner)
            tab.scene.setup()
            targets = [(k, i) for k, i in supports(tab.doc.part, rule) if i is not None]
            tab.scene.targets.show(targets)
        if kind in (*CONDITIONS, "group") and tab.doc.part and tab.scene.mode == "setup":
            item = tab.lookup(uid)
            try:
                indices = tab.doc.indices(item["faces"]) if "faces" in item else []
                tab.pick(indices)
                if "vertex" in item:
                    from .specification import resolve
                    tab.scene.targets.show([("point", resolve(tab.doc.part, item["vertex"]))])
            except ValueError as exc:
                tab.warning(exc, error=True)
        tab.w.simulation_tools.refresh()

    def rule(self, uid, owner):
        return next(rule for rule in self.tab.doc.spec(owner)["settings"]["local"] if rule["id"] == uid)

    def mesh_command(self, action, kind, uid, owner):
        tab, doc = self.tab, self.tab.doc
        mesh_id = owner if kind == "local" else uid
        mesh = doc.spec(mesh_id)
        users = [c for c in doc.cases if c["mesh_id"] == mesh_id]
        try:
            if action == "duplicate":
                doc.add_mesh(mesh_id)
            elif action == "generate":
                tab.compute([], True, mesh_ids=[mesh_id])
                return
            elif action == "show":
                tab.scene.mesh_id = mesh_id
                tab.show_mesh(doc.generated_mesh(mesh_id))
                return
            elif action == "assign":
                doc.assign_mesh(owner, uid)
            elif kind == "local":
                settings = deepcopy(mesh["settings"])
                rule = next(r for r in settings["local"] if r["id"] == uid)
                if action == "toggle":
                    rule["enabled"] = not rule["enabled"]
                elif action == "delete":
                    settings["local"].remove(rule)
                elif action == "rename":
                    text, ok = QInputDialog.getText(tab.w, "Rename", "Name", text=rule["name"])
                    if not ok:
                        return
                    rule["name"] = text.strip()
                case_id = None
                if action != "rename" and len(users) > 1:
                    labels = {"Update shared mesh": None}
                    labels.update({"Duplicate for " + c["name"] + " only": c["id"] for c in users})
                    choice, ok = QInputDialog.getItem(tab.w, "Shared Mesh",
                        "Used by " + ", ".join(c["name"] for c in users), list(labels), editable=False)
                    if not ok:
                        return
                    case_id = labels[choice]
                if action == "toggle" and rule["enabled"] and not resolve_conflicts(tab.w, doc.part, settings):
                    return
                doc.edit_mesh(mesh_id, settings, case_id=case_id)
            elif action == "delete":
                replacement = None
                if users:
                    choices = {m["name"]: m["id"] for m in doc.specs if m["id"] != uid}
                    if not choices:
                        tab.warning("Insert another mesh before deleting a mesh used by studies.", error=True)
                        return
                    choice, ok = QInputDialog.getItem(tab.w, "Delete " + mesh["name"],
                        "Replacement for " + ", ".join(c["name"] for c in users), list(choices), editable=False)
                    if not ok:
                        return
                    replacement = choices[choice]
                doc.delete_mesh(uid, replacement)
            elif action == "rename":
                text, ok = QInputDialog.getText(tab.w, "Rename", "Name", text=mesh["name"])
                if not ok:
                    return
                mesh["name"] = text.strip()
                doc.commit()
            tab.scene.mesh_id = None
            tab.refresh()
        except (RuntimeError, ValueError) as exc:
            tab.warning(exc, error=True)

    def keyPressEvent(self, event):
        if (scripts := vars(self.tab.w).get("scripts")) and scripts.key(event):
            return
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
            self.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        scripts = vars(tab.w).get("scripts")
        if scripts and scripts.selected() and any(k[0] not in ("folder", "script") for k in scripts.keys()):
            return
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
        if kind in ("probe", "path") and owner in tab.doc.results:
            menu.addAction("Inspect…" if tab.missing else "Edit…", lambda: tab.edit(key))
        if kind in ("material", "mesh", "group", *CONDITIONS) and tab.doc.part:
            menu.addAction("Properties…" if kind == "traction" else "Edit…", lambda: tab.edit(key))
        if kind in MESH_ROWS:
            if tab.doc.part:
                menu.addAction("Properties…", lambda: tab.edit(key))
            if kind == "spec" and tab.doc.generated_mesh(uid) is not None:
                menu.addAction("Show Mesh", lambda: self.mesh_command("show", *key))
        if kind == "results" and uid is None and owner in tab.doc.results:
            menu.addAction("Show Results", lambda: tab.edit(key))
            for choice in ("probe", "path"):
                menu.addAction(choice.title() + "…", lambda _, k=choice: tab.evaluate(k, owner=owner))
            menu.addAction("Calculation Details", lambda: tab.details(owner))
        if tab.doc.part:
            if kind == "root":
                menu.addAction(tab.w.simulation_tools.actions["new_mesh"])
            if kind == "mesh":
                chooser = menu.addMenu("Assign Mesh")
                for mesh in tab.doc.specs:
                    action = chooser.addAction(mesh["name"])
                    action.setCheckable(True)
                    action.setChecked(mesh["id"] == tab.lookup(owner)["mesh_id"])
                    action.triggered.connect(lambda _, m=mesh["id"]: self.mesh_command("assign", kind, m, owner))
            if kind in ("spec", "generate"):
                retry = tab.doc.mesh_status(uid) in ("Update Required", "Failed")
                menu.addAction("Run Remesh" if retry else "Generate Mesh", lambda: self.mesh_command("generate", *key))
            if kind == "spec":
                menu.addAction("Duplicate", lambda: self.mesh_command("duplicate", *key))
            if kind == "local":
                label = "Disable" if self.rule(uid, owner)["enabled"] else "Enable"
                menu.addAction(label, lambda: self.mesh_command("toggle", *key))
                menu.addAction("Reselect…", lambda: tab.edit(key))
            if kind in ("root", "groups"):
                menu.addAction(tab.w.simulation_tools.actions["case" if kind == "root" else "group"])
            if kind in ("restraints", "loads"):
                for cmd in (RESTRAINTS if kind == "restraints" else LOADS):
                    menu.addAction(LABELS[cmd], lambda checked=False, c=cmd: tab.create(owner, c))
            if kind in ("probe", "path", *CONDITIONS):
                menu.addAction("Hide" if tab.lookup(uid)["visible"] else "Show", lambda: tab.toggle(uid))
            if kind in ("case", "group", "spec", "local", "probe", "path", *CONDITIONS):
                menu.addAction("Rename…", lambda: tab.rename(key))
                menu.addAction("Delete", lambda: tab.delete(key))
        if scripts:
            scripts.menu(menu, scripts.keys())
        if not menu.isEmpty():
            menu.exec(self.viewport().mapToGlobal(pos))
        menu.deleteLater()
