"""Separate mechanism definitions and case inputs in the Product simulation tree."""
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QMenu, QTreeWidgetItem

from ...chrome import UPDATE_ROLE, SpecificationTree
from ...pyscript.tree import KINDS, TABS, refresh_rows
from ...reports.tree import KINDS as REPORTS
from .tools import motion_icon

ROLE = Qt.ItemDataRole.UserRole
MODEL_FIELDS = {"body": "bodies", "marker": "markers", "joint": "joints", "coupling": "couplings"}
MODEL_ROWS = {*MODEL_FIELDS, "model", "ground", *MODEL_FIELDS.values()}


class MotionTree(SpecificationTree):
    def __init__(self, tab):
        super().__init__(tab.ws.viewport)
        self.tab = tab
        self.rows = {}
        self.setExpandsOnDoubleClick(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.currentItemChanged.connect(lambda *_: tab.selection_changed())
        self.itemDoubleClicked.connect(self._open)
        self.hide()

    def _open(self, row, column):
        kind, uid, _ = row.data(0, ROLE)
        if kind in ("camera_paths", "camera_path"):
            self.tab.w.video.edit(uid)
        else:
            self.tab.command("edit")

    def key(self):
        return self._key(self.currentItem()) or ("root", None, None)

    def is_script(self):
        return self.key()[0] in (*KINDS, *TABS, *REPORTS)

    def script_command(self, action):
        if not self.is_script() or action not in ("edit", "delete"):
            return False
        w = self.tab.w
        if not w.can_switch() or w.active_motion is not self.tab:
            return True
        kind, uid, _ = self.key()
        if action == "delete":
            if kind in REPORTS:
                w.reports.delete()
            elif kind in KINDS:
                w.scripts.delete()
        elif kind in ("folder", "markdown_folder", "captures"):
            item = self.currentItem()
            item.setExpanded(not item.isExpanded())
        elif kind in REPORTS:
            w.reports.edit(kind, uid)
        else:
            w.scripts.open(uid, TABS.get(kind))
        return True

    def keyPressEvent(self, event):
        if self.script_commands and self.script_commands.key(event):
            return
        if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            if not event.isAutoRepeat():
                self.tab.command("delete")
            return
        super().keyPressEvent(event)

    def rebuild(self, focus=None):
        session = self.tab.session
        expanded = {k: v.isExpanded() for k, v in self.rows.items()}
        current = focus or self.key()

        def row(parent, kind, name, uid=None, owner=None, *, glyph=None, error="", opened=True):
            key = (kind, uid, owner)
            item = QTreeWidgetItem(parent, [name])
            self.rows[key] = item
            item.setData(0, ROLE, key)
            item.setIcon(0, motion_icon(glyph or kind, bool(error)))
            item.setExpanded(expanded.get(key, opened))
            item.setToolTip(0, error or name)
            return item

        with QSignalBlocker(self):
            self.rows.clear()
            self.clear()
            doc = self.tab.doc
            root = row(self, "root", self.tab.name, glyph="Simulation")
            product = doc.source["name"] if self.tab.missing else self.tab.ws.history.document.name
            ref = row(root, "reference", "Reference Model · " + product, "product", opened=False,
                      error=self.tab.prompt() if not self.tab.source else "")
            if self.tab.source:
                for occurrence in self.tab.source.occurrences.values():
                    row(ref, "instance", occurrence.name, occurrence.instance_id, glyph="body")
            for uid, model in session.models.items():
                node = row(root, "model", model.name, uid, uid, error=session.errors.get(uid))
                linked = session.bindings(uid)
                for kind, field in MODEL_FIELDS.items():
                    title = "Rigid Bodies" if field == "bodies" else field.title()
                    folder = row(node, field, title, uid, uid, glyph="group", opened=kind != "marker")
                    for item in getattr(model, field).values():
                        label = item.name
                        if kind == "marker":
                            label += " · " + model.bodies[item.body_id].name
                            if item.id in linked:
                                label += " · " + linked[item.id].kind.title()
                        if kind in ("joint", "coupling"):
                            label += " · " + item.kind.replace("_", " ").title()
                        row(folder, "ground" if item is model.ground else kind, label, item.id, uid)
            annotations = {entry.parent for lib in (doc.scripts, doc.reports) for entry in lib.items.values()}
            for uid, study in session.studies.items():
                state = session.status(uid)
                if self.tab.queue and self.tab.queue.study.id == uid:
                    state = "Running"
                problem = session.errors.get(study.model.id) or (study.last_error if state == "Error" else "")
                node = row(root, "case", f"{study.name} · {state}", uid, uid, error=problem)
                node.setData(0, UPDATE_ROLE, state)
                row(node, "link", "Mechanism Reference · " + study.model.name, study.model.id, uid, glyph="model")
                folder = row(node, "drives", "Drives", uid, uid, glyph="group")
                for drive in study.drives.values():
                    label = drive.name + " · " + study.model.joints[drive.joint_id].name
                    row(folder, "drive", label if drive.enabled else label + " · Disabled", drive.id, uid)
                row(node, "settings", f"Calculation Settings · {study.start_s:g} – {study.end_s:g} s", uid, uid)
                if study.last_result is not None or ("results", uid) in annotations:
                    row(node, "results", f"Results · {state}", uid, uid)
            refresh_rows(self.tab.w, self, self.rows, doc, expanded)
            self.sync_active()
            item = self.rows.get(current)
            if item is None and session.active:
                item = self.rows["case", session.active.id, session.active.id]
            if item is not None:
                self.setCurrentItem(item)
                if focus:
                    self.scrollToItem(item)
        self.schedule_mask()

    def sync_active(self):
        for uid, case in self.tab.session.studies.items():
            row = self.rows["case", uid, uid]
            font = row.font(0)
            font.setBold(case is self.tab.session.active)
            font.setUnderline(font.bold())
            row.setFont(0, font)

    def menu(self, pos):
        if not self.tab.w.can_switch():
            return
        if item := self.itemAt(pos):
            self.setCurrentItem(item)
        kind, _, _ = self.key()
        menu = QMenu(self)
        if self.script_commands and self.script_commands.menu(menu, self.script_commands.keys()):
            menu.exec(self.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        actions = self.tab.w.benches.motion.actions

        def add(label, command):
            menu.addAction(label, lambda checked=False: self.tab.command(command))

        if self.tab.can("edit"):
            label = "Playback" if self.tab.can("playback") else "Calculation Summary"
            add("Edit…" if kind != "results" else label, "edit")
        if kind in ("model", "case") and self.tab.source:
            add("Rename…", "rename")
            add("Duplicate", "duplicate")
        if kind in ("case", "link") and self.tab.source:
            add("Make Mechanism Independent", "fork")
            add("Edit Mechanism Element…", "element")
        if kind == "body" and self.tab.source:
            add("Reassign Occurrence…", "relink")
        if self.tab.can("delete"):
            add("Delete", "delete")
        menu.addSeparator()
        menu.addActions(list(actions.values()))
        menu.exec(self.viewport().mapToGlobal(pos))
        menu.deleteLater()
