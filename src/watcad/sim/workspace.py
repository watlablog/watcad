"""Simulation lifetime inside a Part tab, with an independent edit history."""
import json
from pathlib import Path
import re

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
    QPlainTextEdit, QVBoxLayout,
)

from ..panels import panel_button
from .compute import ComputeQueue
from .conditions_display import visible_conditions
from .controls import Progress
from .document import SimulationDocument
from .mesh_panel import MeshPanel, confirm_priorities
from .panels import ComputeDialog, Definition, edit_material
from .scene import SimulationScene
from .tree import CONDITIONS, ROLE, SimulationTree
from .study import RESTRAINTS


SETTINGS = {
    "material": "Choose a material for this case.",
    "compute": "Choose cases and select Mesh Only or Mesh and Run.",
    "compare": "Choose two cases and select Compare.",
}


class SimulationTab:
    def __init__(self, ws, doc=None, *, missing=False):
        self.ws, self.w = ws, ws.window
        self.doc = doc or SimulationDocument(ws.history)
        self.missing = missing
        self.editor = self.queue = self.progress = self.scene = None
        self.selected = []
        self._part_faces = set()
        self._comparison = ()
        self._comparison_index = 0
        self.active = False
        self.tree = SimulationTree(self)
        self.tree.hide()

    @property
    def name(self):
        return self.doc.path.name if self.doc.path else self.ws.history.document.name + ".watSim"

    def warning(self, text, *, error=False):
        self.w.rebuild_warning.display(str(text), error=error, reopen=True)

    def enter(self, *, restore=False):
        w, doc, ws = self.w, self.doc, self.ws
        if self.active:
            return
        notices = doc.bind(None if self.missing else ws.history)
        # A Part pick is a hand-off only when it has changed. The Part
        # viewport keeps its picks even while Mesh or Results are displayed.
        previous = {f.key for i, f in getattr(self, "faces", {}).items() if i in self.selected and f.key}
        self.faces = {f.index: f for f in doc.part.faces} if doc.part else {}
        keys = {p.key[3][0] for p in ws.part_selection.items
                if p.kind == "face" and p.key and p.key[1] == 0}
        fresh = bool(keys) and keys != self._part_faces and not restore
        self._part_faces = keys
        wanted = keys if fresh else previous
        self.selected = [i for i, f in self.faces.items() if f.key in wanted]
        self._part_selection_text = w.selection_label.text()
        self.original_notice = (w.rebuild_warning.diagnostic, w.rebuild_warning.error,
                                not w.rebuild_warning.isHidden())
        w.rebuild_warning.display(None)
        ws.preselection.clear()
        ws.tree.hide()
        ws.measure_layer.hide()
        ws.part_tree.refresh_timer.stop()
        self.active = True
        w._selection_mode("face")
        self.scene = SimulationScene(ws.viewport, doc, self.pick, self.edit_symbol)
        self.scene.mode_changed.connect(self._mode)
        self.scene.evaluate_requested.connect(self.trigger_tool)
        self.scene.section.changed.connect(w._prompt)
        mode = doc.view.get("mode")
        self.tree.setVisible(w.settings.tree_visible)
        self.refresh()
        if not fresh and mode == "results" and len(self._comparison) == 2 and all(
                self.lookup(uid) and doc.status(self.lookup(uid)) == "Up to date"
                for uid in self._comparison):
            self.compare_pair(*self._comparison)
            if len(self.scene.results) == 2 and self._comparison_index:
                self.scene.choose(self._comparison_index)
        elif not fresh and doc.active and (not doc.part or mode == "results") and doc.active_id in doc.results:
            self.show_results()
        elif not fresh and (mode == "mesh" or not doc.part):
            mesh = self.scene._mesh()
            if mesh is not None:
                self.show_mesh(mesh)
        if restore and "camera" in doc.view:
            from ..fileui import _restore_view
            _restore_view(w, doc.view["camera"])
        if notices:
            self.warning("\n".join(notices[:3]), error=not doc.part or any(
                doc.status(c) == "Needs selection" for c in doc.cases))

    def leave(self):
        if not self.active or self.editor or self.queue:
            return
        if self.missing:
            self.relink()
            return
        w, ws = self.w, self.ws
        # Keep only the case IDs, never a reference to the old VTK scene.
        ids = {id(value): uid for uid, value in self.doc.results.items()}
        self._comparison = tuple(ids.get(id(result)) for result in self.scene.results)
        self._comparison_index = self.scene.result_index
        self.scene.clear()
        self.scene = None
        self.active = False
        self.tree.hide()
        ws.tree.setVisible(w.settings.tree_visible)
        w._selection_mode(w.settings.selection_mode)
        ws.viewport.set_render_style(w.settings.style)
        ws.measure_layer.refresh()
        ws.part_tree.style_bodies()
        ws.layout_tree()
        diagnostic, error, visible = self.original_notice
        w.rebuild_warning.display(diagnostic, error=error, reopen=True)
        w.rebuild_warning.setVisible(visible)
        w.selection_label.setText(self._part_selection_text)
        w.update_title()
        w._set_busy(w.files.active)
        w._prompt()

    def dispose(self):
        if self.active and self.scene:
            self.scene.clear()
        self.tree.hide()
        self.tree.deleteLater()

    def layout(self):
        view = self.ws.viewport
        self.tree.setGeometry(10, 12, max(1, min(395, int(view.width() * .42))), max(1, view.height()-24))
        self.tree.raise_()
        self.tree.schedule_mask()
        if self.progress:
            self.progress.place()

    def refresh(self, *, setup=True):
        self.tree.rebuild()
        self.layout()
        if setup:
            self.scene.setup(self.selected)
            self.symbols()
        self.sync_case_label()
        self.w.update_title()
        self.w._set_busy(self.w.files.active or bool(self.queue))
        self._mode(self.scene.mode)

    def sync_case_label(self):
        self.w.work_object.setText(self.doc.active["name"] if self.doc.active else "Reference Model")

    def _mode(self, mode):
        if mode == "results":
            self.tree.evaluation_status()
        if self.w.active_simulation is self:
            self.w.selection_label.setText(f"{len(self.selected)} faces" if mode == "setup" else mode.title())
            self.w._prompt()

    def prompt(self):
        if self.editor and self.editor.kind in SETTINGS:
            return SETTINGS[self.editor.kind] + " Click the active tool or press Esc to cancel."
        if self.scene and self.scene.section.active and not self.editor:
            if self.scene.section.restore is not None:
                return "Select a planar face to orient the section. Esc closes Section View."
            return "Drag the arrow to move the section or the arcs to tilt it. Esc closes Section View."
        if self.doc.empty_body:
            return "Restore a solid in Part Design to compute this study."
        if self.missing:
            return "Saved results only. Right-click Reference Model and choose Relink."
        if self.editor:
            if self.editor.kind == "mesh":
                pick = self.editor.pick_kind
                return (f"Click a {pick} to add or remove it. OK to apply, Esc to cancel." if pick
                        else "Choose Local to select geometry or Quality to inspect generated elements.")
            if self.editor.kind in ("probe", "path"):
                return "Pick on the result or section, or enter undeformed XYZ coordinates in mm. Esc to cancel."
            if self.editor.kind == "vertex_displacement":
                return "Select a PartBody vertex and check the XYZ components to prescribe. Unchecked axes are free."
            return ("Set the acceleration in global XYZ." if self.editor.kind == "gravity" else
                    "Click faces to add or remove them. OK to apply, Esc to cancel.")
        if not self.doc.active:
            return "Choose Insert > Static Analysis to create the first case."
        if self.scene and self.scene.mode == "results":
            return "Select a field or compare two cases. Choose Setup to edit conditions."
        if self.scene and self.scene.mode == "mesh":
            return "Select a restraint or load in the tree to highlight its mesh support. Choose Setup to edit."
        return "Select PartBody faces and choose a restraint or load. Double-click a case to activate it."

    def lookup(self, uid):
        for obj in self.doc.groups + self.doc.cases:
            if obj["id"] == uid:
                return obj
        for case in self.doc.cases:
            for obj in case["loads"] + case["restraints"] + case["evaluations"]:
                if obj["id"] == uid:
                    return obj
        return None

    def pick(self, indices):
        if self.editor and self.editor.kind in (*SETTINGS, "mesh", "vertex_displacement", "probe", "path"):
            return
        valid = [i for i in indices if i in self.faces and self.faces[i].key]
        if self.editor:
            self.editor.pick(valid)
        else:
            self.selected = valid
            if self.scene.targets.targets:
                self.scene.targets.show([])
            self.scene.select(valid)
        count = len(self.editor.selection) if self.editor else len(valid)
        self.w.selection_label.setText(f"{count} faces")
        if len(valid) < len(indices):
            self.warning("Choose a uniquely identifiable PartBody face.", error=True)

    def symbols(self, draft=None):
        symbols = list(visible_conditions(self.doc, exclude=getattr(self.editor, "uid", None)))
        if draft and "type" in draft:
            symbols.append((draft, self.editor.selection))
        self.scene.symbols(symbols)

    def escape(self):
        if self.editor:
            self.editor.reject()
        elif not self.queue and self.scene.section.active:
            self.scene.section.close()
        elif not self.queue and self.scene.mode in ("mesh", "results"):
            self.tree.clearSelection()
            self.scene.condition_display.highlight(None)
        elif not self.queue:
            self.pick([])

    def trigger_tool(self, kind):
        """A second activation dismisses just the matching modeless editor."""
        if self.w.active_simulation is not self or self.w.busy or self.queue:
            return
        if self.editor:
            if self.editor.kind == kind:
                self.escape()
        elif kind in ("probe", "path"):
            self.evaluate(kind)
        else:
            self.command(kind)

    def commit(self, *, setup=True):
        try:
            self.doc.commit()
        except ValueError as exc:
            self.warning(exc, error=True)
        self.refresh(setup=setup)

    def history_step(self, redo):
        if self.w.can_switch() and self.doc.part and (self.doc.redo if redo else self.doc.undo)():
            keep_view = (self.scene.mode == "results" and len(self.scene.results) == 1
                         and self.doc.results.get(self.doc.active_id) is self.scene.plot.result
                         and self.doc.status(self.doc.active) == "Up to date")
            self.scene.mesh_id = None
            self.selected = []
            if keep_view:
                self.scene.evaluations.refresh()
            self.refresh(setup=not keep_view)

    def selected_cases(self):
        return [item.data(0, ROLE)[1] for item in self.tree.selectedItems() if item.data(0, ROLE)[0] == "case"]

    def add_case(self, copy_id=None):
        self.scene.mesh_id = None
        self.doc.add_case(copy_id)
        self.tree.setCurrentItem(None)
        self.refresh()

    def activate(self, uid):
        self.scene.mesh_id = None
        if self.doc.active_id != uid:
            self.doc.active_id = uid
            self.doc.commit()
            self.selected = []
            self.refresh()
        if not self.doc.part:
            if uid in self.doc.results:
                self.show_results()
            elif (mesh := self.doc.meshes.get(self.doc.saved_mesh_key(self.doc.active))) is not None:
                self.show_mesh(mesh)

    def create(self, owner, kind):
        self.activate(owner)
        self.command(kind)

    def command(self, kind, item=None):
        if kind == "traction":
            if item and self.w.can_switch() and self.doc.part:
                from .panels import show_traction
                show_traction(self, item)
            return
        if not self.w.can_switch() or not self.w.simulation_tools.actions[kind].isEnabled():
            return
        self.w.rebuild_warning.display(None)
        try:
            if kind == "case":
                self.add_case()
            elif kind in (*CONDITIONS, "group"):
                if self.scene.mode != "setup":
                    self.scene.setup(self.selected)
                self.editor = dlg = Definition(self, kind, item)
                if kind == "vertex_displacement":
                    self.scene.targets.editor = dlg
                dlg.finished.connect(self._finish_edit)
                self.scene.controls.setEnabled(False)
                dlg.preview()
                self.w._set_busy(False)
                self.w._place_panel(dlg)
                self.w._prompt()
            elif kind == "material":
                edit_material(self)
            elif kind in ("mesh", "new_mesh"):
                mesh_id = None
                if kind == "mesh":
                    mesh_id = (self.doc.active["mesh_id"] if self.doc.active else
                               self.doc.specs[0]["id"] if self.doc.specs else None)
                    row, uid, owner = self.tree.key()
                    if row in ("spec", "global", "locals", "quality", "local"):
                        mesh_id = owner if row == "local" else uid
                self.open_mesh(mesh_id)
            elif kind == "compute":
                dlg = ComputeDialog(self)
                self.open_settings(kind, dlg, lambda: self.compute(dlg.checked(), dlg.mesh_only))
            elif kind == "results":
                self.show_results()
            elif kind == "compare":
                self.compare()
            else:
                self.transfer(kind)
        except (OSError, ValueError, RuntimeError) as exc:
            self.warning(exc, error=True)

    def open_settings(self, kind, dlg, apply):
        """Keep the toolbar reachable, with the original case and selection locked."""
        if self.w.active_simulation is not self or not self.w.can_switch():
            dlg.deleteLater()
            return

        def finished(accepted):
            if self.editor is not dlg:
                return
            # Compute needs an idle tab before acquiring its own run lock.
            self.editor = None
            self.scene.set_busy(False)
            self.tree.setEnabled(True)
            self.w._set_busy(False)
            self.w._prompt()
            try:
                if accepted:
                    apply()
            except (OSError, ValueError, RuntimeError) as exc:
                self.warning(exc, error=True)
            finally:
                dlg.deleteLater()

        self.editor = dlg
        dlg.kind = kind
        dlg.finished.connect(finished)
        self.scene.set_busy(True)
        self.tree.setEnabled(False)
        self.w._set_busy(False)
        self.w._place_panel(dlg)
        self.w._prompt()

    def open_mesh(self, mesh_id, page="global", rule_id=None):
        if not self.w.can_switch() or not self.doc.part:
            return
        self.editor = dlg = MeshPanel(self, mesh_id, page, rule_id)
        dlg.finished.connect(self._finish_edit)
        self.scene.targets.editor = dlg
        self.scene.controls.setEnabled(False)
        dlg.preview()
        self.w._set_busy(False)
        self.w._place_panel(dlg)

    def _finish_edit(self, accepted):
        generate = None
        inspect_mesh = None
        if self.editor.kind in ("mesh", "vertex_displacement"):
            self.scene.targets.editor = None
            self.scene.targets.show([])
        if self.editor.kind == "mesh":
            if accepted and self.editor.generate:
                generate = self.editor.mesh_id
            elif self.scene.mode == "mesh" and self.editor.mesh_id:
                inspect_mesh = self.editor.mesh_id
        self.editor.deleteLater()
        self.editor = None
        self.scene.controls.setEnabled(True)
        if accepted:
            self.selected = []
        self.refresh()
        if generate:
            self.compute([], True, mesh_ids=[generate])
        elif inspect_mesh and (mesh := self.doc.generated_mesh(inspect_mesh)) is not None:
            self.scene.mesh_id = inspect_mesh
            self.show_mesh(mesh)

    def evaluate(self, kind, item=None, owner=None):
        from .evaluation_panel import EvaluationPanel

        if not self.w.can_switch() or self.w.active_simulation is not self:
            return
        if owner is not None:
            if owner not in self.doc.results:
                self.warning("Compute this study to evaluate results.")
                return
            if not self.scene.plot or self.scene.plot.result is not self.doc.results[owner]:
                self.activate(owner)
                self.show_results()
        if self.scene.mode != "results" or not self.scene.evaluations.case:
            return
        dlg = EvaluationPanel(self, kind, item)
        self.editor = self.scene.evaluations.editor = dlg
        dlg.finished.connect(self._finish_evaluation)
        self.scene.controls.set_inspection(kind)
        self.w._set_busy(False)
        self.w._place_panel(dlg)
        # Keep the active Probe/Path button reachable on short viewports.
        button = self.scene.controls.inspection[kind]
        if dlg.frameGeometry().intersects(button.rect().translated(button.mapToGlobal(QPoint()))):
            left = self.scene.controls.x() - dlg.width() - 12
            dlg.move(self.ws.viewport.mapToGlobal(QPoint(max(0, left), 0)).x(), dlg.y())
        self.w._prompt()

    def _finish_evaluation(self, accepted):
        editor = self.editor
        editor.timer.stop()
        self.editor = self.scene.evaluations.editor = None
        self.scene.controls.set_inspection(None)
        if accepted:
            self.scene.evaluations.refresh()
            self.refresh(setup=False)
            key = editor.kind, editor.uid, editor.case["id"]
            if key in self.tree.rows:
                row = self.tree.rows[key]
                row.parent().parent().setExpanded(True)
                row.parent().setExpanded(True)
                self.tree.setCurrentItem(row)
        else:
            self.scene.evaluations.preview()
            self.w._set_busy(False)
            self.w._prompt()
        editor.deleteLater()

    def edit_symbol(self, uid):
        item = self.lookup(uid)
        if item and not self.editor:
            self.command(item["type"], item)

    def edit(self, key=None):
        if self.w.active_simulation is not self or not self.w.can_switch():
            return
        kind, uid, owner = key or self.tree.key()
        if kind in ("camera_paths", "camera_path"):
            return self.w.video.edit(uid)
        if (reports := vars(self.w).get("reports")) and reports.edit(kind, uid):
            return
        if kind == "script_output":
            return self.w.scripts.open(uid, "output")
        if kind == "script":
            return self.w.scripts.open(uid)
        if kind in ("spec", "global", "locals", "local", "quality"):
            mesh_id = owner if kind == "local" else uid
            if self.doc.part:
                page = {"locals": "local", "local": "local", "quality": "quality"}.get(kind, "global")
                self.open_mesh(mesh_id, page, uid if kind == "local" else None)
            elif (mesh := self.doc.generated_mesh(mesh_id)) is not None:
                self.scene.mesh_id = mesh_id
                self.show_mesh(mesh)
            return
        if kind in ("probe", "path"):
            self.evaluate(kind, self.lookup(uid), owner)
            return
        if owner:
            self.activate(owner)
        if kind in ("reference", "part", "body"):
            self.leave()
        elif kind in (*CONDITIONS, "group"):
            self.command(kind, self.lookup(uid))
        elif kind == "mesh" and not self.doc.part:
            self.scene.switch("mesh")
        elif kind == "mesh":
            self.open_mesh(self.doc.active["mesh_id"])
        elif kind in ("material", "results"):
            self.command(kind)
        elif kind == "field":
            self.doc.view["field"] = {"Displacement": "Displacement [mm]", "Von Mises": "Von Mises [MPa]",
                                      "Stress Components": "σxx [MPa]", "Reaction Force": "Reaction force [N]"}[uid]
            self.show_results()
        elif kind in ("restraints", "loads", "groups"):
            self.command({"restraints": "clamp", "loads": "force", "groups": "group"}[kind])

    def toggle(self, uid):
        item = self.lookup(uid)
        item["visible"] = not item["visible"]
        self.commit(setup=False)
        if item["type"] in ("probe", "path"):
            if self.scene.mode == "results":
                self.scene.evaluations.refresh()
            return
        self.symbols()
        self.scene.view.redraw()

    def deletable(self):
        return self.tree.key()[0] in ("case", "group", "spec", "local", "probe", "path", *CONDITIONS) and len(self.tree.selectedItems()) == 1

    def delete(self, key=None):
        if (self.w.active_simulation is not self or not self.w.can_switch()
                or not self.doc.part or not (key or self.deletable())):
            return
        kind, uid, owner = key or self.tree.key()
        if kind in ("spec", "local"):
            self.tree.mesh_command("delete", kind, uid, owner)
        elif kind == "case":
            self.doc.delete_case(uid)
            self.refresh()
        elif kind == "group":
            users = [c["name"] for c in self.doc.cases if any(
                item.get("faces") == uid for item in c["loads"] + c["restraints"])]
            if users:
                self.warning("Group still used by " + ", ".join(users) + ". Change those supports first.", error=True)
                return
            self.doc.groups.remove(self.lookup(uid))
            self.commit()
        elif kind in ("probe", "path"):
            self.lookup(owner)["evaluations"].remove(self.lookup(uid))
            self.commit(setup=False)
            if self.scene.mode == "results":
                self.scene.evaluations.refresh()
        elif kind in CONDITIONS:
            case = self.lookup(owner)
            case["restraints" if kind in RESTRAINTS else "loads"].remove(self.lookup(uid))
            self.commit()

    def rename(self, key=None):
        kind, uid, owner = key or self.tree.key()
        if kind in ("spec", "local") and self.w.active_simulation is self and self.w.can_switch() and self.doc.part:
            self.tree.mesh_command("rename", kind, uid, owner)
            return
        if (kind in ("case", "group", "probe", "path", *CONDITIONS) and self.w.active_simulation is self
                and self.w.can_switch() and self.doc.part):
            item = self.lookup(uid)
            value, ok = QInputDialog.getText(self.w, "Rename", "Name", text=item["name"])
            if ok:
                item["name"] = value.strip()
                self.commit(setup=kind not in ("probe", "path"))
                if self.scene.mode == "results":
                    self.scene.evaluations.refresh()

    def compute(self, ids, mesh_only=False, *, mesh_ids=None, done=None):
        if not self.w.can_switch() or not (ids or mesh_ids) or not self.doc.part:
            return
        self.jobs = list(dict.fromkeys(ids))
        self.mesh_jobs = list(dict.fromkeys(mesh_ids or []))
        meshes = self.mesh_jobs + [self.lookup(uid)["mesh_id"] for uid in self.jobs]
        if not confirm_priorities(self, meshes):
            return
        self.mesh_only = mesh_only
        self.queue = ComputeQueue(self.ws.viewport)
        self.queue.finished.connect(self._computed)
        self.scene.set_busy(True)
        self.tree.setEnabled(False)
        self.w._set_busy(True)
        names = [self.lookup(uid)["name"] for uid in self.jobs]
        names.extend(self.doc.spec(uid)["name"] for uid in self.mesh_jobs)
        self.progress = Progress(self, names)
        try:
            self.queue.start(self.doc, self.ws.history, self.jobs, mesh_only, mesh_ids=self.mesh_jobs)
            self.tree.rebuild()
        except (ValueError, RuntimeError, OSError) as exc:
            self._computed(True)
            self.warning(exc, error=True)
            return
        if done:
            self.queue.finished.connect(done)
        return True

    def _computed(self, stopped):
        self.progress.hide()
        self.progress.deleteLater()
        self.queue.deleteLater()
        self.queue = self.progress = None
        self.scene.set_busy(False)
        self.tree.setEnabled(True)
        doc = self.doc
        if self.mesh_jobs:
            self.refresh()
            errors = [doc.mesh_errors[uid] for uid in self.mesh_jobs if uid in doc.mesh_errors]
            if stopped:
                self.warning("Stopped. Previous meshes and results are available.")
            elif errors:
                self.warning("\n".join(errors), error=True)
            else:
                self.scene.mesh_id = self.mesh_jobs[0]
                self.show_mesh(doc.generated_mesh(self.scene.mesh_id))
            return
        self.scene.mesh_id = None
        errors = [uid for uid in self.jobs if uid in doc.errors]
        if not stopped:
            if errors:
                doc.active_id = errors[0]
            elif doc.active_id not in self.jobs:
                doc.active_id = self.jobs[0]
        self.selected = []
        self.refresh()
        if stopped:
            self.warning("Stopped. Completed cases and previous results are available.")
            return
        if errors or self.mesh_only:
            mesh = doc.meshes.get(doc.mesh_key(doc.active))
            if mesh is not None and self.show_mesh(mesh):
                if errors:
                    match = re.search(r"Solid (\d+) is under-constrained", doc.errors[errors[0]])
                    if match:
                        self.scene.highlight_region(int(match[1])-1)
        else:
            self.show_results()
        if errors:
            self.warning("\n".join(f"{self.lookup(uid)['name']} — {doc.errors[uid]}" for uid in errors[:3]),
                         error=True)
        else:
            warnings = [] if self.mesh_only else [line for uid in self.jobs if uid in doc.results
                       for line in doc.results[uid].metrics.get("warnings", [])]
            if warnings:
                self.warning("\n".join(dict.fromkeys(warnings)))
            self.w.statusBar().showMessage(f"Completed {len(self.jobs)} case(s).", 5000)

    def show_mesh(self, mesh):
        try:
            self.scene.mesh(mesh)
            return True
        except (ValueError, OSError) as exc:
            self.warning(f"Mesh unavailable. {exc}", error=True)
            return False

    def show_results(self):
        try:
            self.scene.result(self.doc.results[self.doc.active_id])
        except (KeyError, ValueError, OSError) as exc:
            self.warning(f"Results unavailable. {exc}", error=True)

    def compare(self):
        cases = [case for case in self.doc.cases if self.doc.status(case) == "Up to date"]
        if len(cases) < 2:
            return
        dlg = QDialog(self.w)
        dlg.setWindowTitle("Compare Results")
        form = QFormLayout(dlg)
        a, b = QComboBox(), QComboBox()
        selected = [uid for uid in self.selected_cases() if self.doc.status(self.lookup(uid)) == "Up to date"]
        for case in cases:
            for combo in (a, b):
                combo.addItem(f"{case['name']}  ·  {self.doc.status(case)}", case["id"])
        a.setCurrentIndex(max(0, a.findData(selected[0] if selected else self.doc.active_id)))
        b.setCurrentIndex(b.findData(selected[1]) if len(selected) == 2 else (a.currentIndex()+1) % len(cases))
        for label, combo in (("A", a), ("B", b)):
            form.addRow(label, combo)
        row = QHBoxLayout()
        dlg.ok = panel_button(row, "Compare", dlg.accept, primary=True)
        def available():
            dlg.ok.setEnabled(a.currentIndex() != b.currentIndex())
        a.currentIndexChanged.connect(available)
        b.currentIndexChanged.connect(available)
        available()
        panel_button(row, "Cancel", dlg.reject)
        form.addRow(row)

        def apply():
            if a.currentIndex() != b.currentIndex():
                self.compare_pair(a.currentData(), b.currentData())

        self.open_settings("compare", dlg, apply)

    def compare_pair(self, first, second):
        doc = self.doc
        if any(doc.status(self.lookup(uid)) != "Up to date" for uid in (first, second)):
            self.warning("Update both cases on the current Part before comparing results.", error=True)
            return
        try:
            self.scene.compare(doc.results[first], doc.results[second])
        except (ValueError, OSError) as exc:
            self.warning(f"Cannot compare these results. {exc}", error=True)

    def details(self, uid):
        dlg = QDialog(self.w)
        dlg.setWindowTitle(self.lookup(uid)["name"] + " · Calculation Details")
        dlg.resize(620, 490)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        layout = QVBoxLayout(dlg)
        layout.addWidget(text)
        if uid in self.doc.errors:
            text.appendPlainText("Error: " + self.doc.errors[uid])
        if uid in self.doc.results:
            r = self.doc.results[uid]
            text.appendPlainText("Last successful run\n" + r.log)
            text.appendPlainText(json.dumps(dict(metrics=r.metrics, study=r.study), ensure_ascii=False, indent=2))
        dlg.exec()
        dlg.deleteLater()

    def relink(self):
        from .files import relink
        relink(self)

    def transfer(self, kind):
        if kind == "import":
            path, _ = QFileDialog.getOpenFileName(self.w, "Import Study", "", "Study (*.json)")
            if path:
                self.doc.import_study(json.loads(Path(path).read_text(encoding="utf-8")))
                self.refresh()
        elif kind == "export":
            path, _ = QFileDialog.getSaveFileName(self.w, "Export Study", "study.json", "Study (*.json)")
            if path:
                self.doc.study(self.doc.active).save(path)
        elif kind == "report":
            folder = QFileDialog.getExistingDirectory(self.w, "Export Results")
            if folder:
                result = self.doc.results[self.doc.active_id]
                files = self.w.files
                files._begin("Export", "Writing report…")
                files._run(lambda path: files._finish(f"Saved {path}", success=True), result.save, folder)
