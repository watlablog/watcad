"""Product Simulation reuses the assembly viewport, never the assembly solver."""
from contextlib import contextmanager

from PySide6.QtCore import QObject, QPoint, Qt, Slot
from PySide6.QtWidgets import QInputDialog, QMenu, QMessageBox

from ..controls import Progress
from .dialogs import CouplingDialog, DriveDialog, JointDialog, MarkerDialog, SettingsDialog
from .display import FrameOverlay, SolveTask, SummaryDialog, diagnostic_text, summary_text
from .model import DOFS
from .product import ProductSource
from .document import MotionDocument
from .playback import MotionPlayback
from .setup import BodiesDialog, KinematicsDialog
from .tree import MODEL_FIELDS, MODEL_ROWS, MotionTree


@contextmanager
def _dialog(dialog):
    try:
        yield dialog if dialog.exec() else None
    finally:
        dialog.deleteLater()


def _choose(parent, title, prompt, choices):
    if not choices:
        raise ValueError("No available entries for this operation.")
    labels = [f"{i}. {label}" for i, (_, label) in enumerate(choices, 1)]
    text, ok = QInputDialog.getItem(parent, title, prompt, labels, editable=False)
    return choices[labels.index(text)][0] if ok else None


def _shared_choice(parent, model, study):
    affected = model.affected_cases
    if len(affected) < 2:
        return "shared"
    box = QMessageBox(parent)
    box.setWindowTitle("Edit Shared Mechanism")
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(f"{model.name} is shared by {len(affected)} cases.")
    box.setInformativeText("\n".join(name for _, name in affected) +
                           f"\n\nUpdate all cases or make a private copy for {study.name}?")
    shared = box.addButton("Update Shared", QMessageBox.ButtonRole.AcceptRole)
    fork = box.addButton("Make Independent", QMessageBox.ButtonRole.ActionRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    clicked = box.clickedButton()
    box.deleteLater()
    return "fork" if clicked is fork else "shared" if clicked is shared else None


class MotionTab(QObject):
    def __init__(self, workspace, source, doc=None):
        super().__init__(workspace)
        self.ws, self.w = workspace, workspace.window
        self.source = source
        self.doc = doc or MotionDocument.create(workspace.history, source)
        self.missing_path = None
        self.active = False
        self.queue = self.progress = self.picked = None
        self.tree = MotionTree(self)
        self.overlay = FrameOverlay(workspace.viewport)
        self.playback = MotionPlayback(self)

    @property
    def session(self):
        return self.doc.session

    @property
    def name(self):
        return self.doc.path.name if self.doc.path else self.ws.history.document.name + ".watSim"

    @property
    def missing(self):
        return self.doc.missing

    def enter(self, source):
        ws = self.ws
        self.doc.bind(source)
        self.source = source
        ws.clear()
        ws.viewport.cancel_navigation()
        original = ws.selection[0] if len(ws.selection) == 1 else None
        ws.set_selection([])
        ws.tree.hide()
        ws.constraint_layer.hide()
        ws.viewport.measure_layer = self.overlay
        self.active = True
        self.tree.setVisible(self.w.settings.tree_visible)
        self.refresh()
        if source and original and original.get("kind") != "node":
            self.pick(original)

    def revalidate(self):
        # Another CAD tab may have changed while this tab was suspended.
        self.playback.close()
        if self.missing:
            self.refresh()
            return
        try:
            self.source = ProductSource.from_workspace(self.ws)
            self.doc.bind(self.source)
        except ValueError as exc:
            self.source = None
            self.doc.bind(None)
            self.refresh()
            self.ws.error(exc)
            return
        self.refresh()

    def leave(self):
        if not self.active or self.queue or self.missing:
            return
        self.playback.close()
        ws = self.ws
        self.active = False
        self.picked = None
        ws.clear()
        self.tree.hide()
        self.overlay.hide()
        ws.viewport.measure_layer = ws.constraint_layer
        ws.tree.setVisible(self.w.settings.tree_visible)
        ws.set_selection([])
        ws.layout_tree()
        ws.update_work_label()
        ws._report()
        self.w.update_title()
        self.w._set_busy(self.w.busy)
        self.w._prompt()

    def dispose(self):
        self.playback.dispose()
        self.tree.deleteLater()
        self.overlay.deleteLater()

    def layout(self):
        view = self.ws.viewport
        self.overlay.setGeometry(view.rect())
        self.tree.setGeometry(10, 12, max(1, min(425, int(view.width() * .43))), max(1, view.height()-24))
        self.tree.raise_()
        self.tree.schedule_mask()
        self.playback.layout()
        if self.progress:
            self.progress.place()

    def prompt(self):
        if self.playback.active:
            return "Use the slider or arrows to inspect samples. Stop or Esc restores the assembly."
        if self.missing:
            return "Use Relink Product to reconnect the original assembly."
        if self.source is None:
            return "Check the component links and Update in Assembly Design."
        if not self.session.studies:
            return "Choose Insert > Mechanism Analysis > Kinematics to start a study."
        if self.picked:
            return "Create a joint or marker from this selection. Esc clears the selection."
        return "Select a face, axis or point. Check Mechanism before Run Kinematics."

    def refresh(self, focus=None):
        self.playback.close()
        self.picked = None
        self.w.rebuild_warning.display(None)
        self.tree.rebuild(focus)
        self.layout()
        self.selection_changed()
        self.w.update_title()
        self.w._set_busy(bool(self.queue) or self.w.files.active)
        self.w._prompt()

    def _model(self):
        kind, _, owner = self.tree.key()
        if kind in MODEL_ROWS:
            return self.session.models.get(owner)
        if self.session.active:
            return self.session.active.model
        return next(iter(self.session.models.values()), None)

    def selection_changed(self):
        if not self.active or self.queue:
            return
        self.playback.close()
        kind, uid, owner = self.tree.key()
        session = self.session
        # Keep a preselection for re-binding a marker/joint from the tree.
        if kind not in ("joint", "marker", "link"):
            self.picked = None
        if owner in session.studies and session.active_id != owner:
            session.select(owner)
            self.tree.sync_active()
        model = self._model()
        active = session.active
        self.w.work_object.setText(active.name if active else "Kinematics")
        self.w.selection_label.setText("No selection")
        markers, targets = [], []
        if kind == "instance":
            targets.append(self.source.occurrences[uid].target)
        if model:
            if kind == "marker":
                markers.append(uid)
            elif kind in ("joint", "drive"):
                joint = model.joints[uid if kind == "joint" else active.drives[uid].joint_id]
                markers.extend((joint.a, joint.b))
            bodies = [model.bodies[uid]] if kind == "body" else []
            bodies.extend(model.bodies[model.markers[mid].body_id] for mid in markers)
            for body in bodies:
                occurrence = self.source and self.source.occurrences.get(body.instance_id)
                if occurrence:
                    targets.append(occurrence.target)
            problem = session.errors.get(model.id)
            if problem:
                self.ws.error(problem)
        if self.source:
            self.overlay.show_frames(model, markers)
        else:
            self.overlay.hide()
            self.ws.error(self.prompt())
        if self.picked:
            self.w.selection_label.setText(self._pick_label())
            targets = [self.picked.target]
        self.ws.scene.select(self.ws.viewport, targets)
        self.w.body_commands.refresh()
        self.w.benches.motion.refresh()

    def _pick_label(self):
        return self.source.occurrences[self.picked.instance_id].name + " · " + self.picked.kind.title()

    def pick(self, target):
        if self.queue or self.playback.active or not self.source:
            return
        self.picked = None
        self.w.rebuild_warning.display(None)
        self.overlay.hide()
        self.w.selection_label.setText("No selection")
        try:
            if target:
                self.picked = self.source.pick(target)
                self.w.selection_label.setText(self._pick_label())
        except ValueError as exc:
            self.ws.error(exc)
        self.ws.scene.select(self.ws.viewport, [target] if self.picked else [])
        self.w.benches.motion.refresh()
        self.w._prompt()

    def context_menu(self, x, y):
        if self.playback.active or not self.source:
            return
        self.pick(self.ws.scene.hit(self.ws.viewport, x, y))
        menu = QMenu(self.ws.viewport)
        other = menu.addMenu("Other Selection…")
        for mode in ("face", "edge", "point"):
            hit = self.ws.scene.hit(self.ws.viewport, x, y, mode)
            if not hit:
                continue
            try:
                pick = self.source.pick(hit)
            except ValueError:
                continue
            name = self.source.occurrences[pick.instance_id].name
            other.addAction(f"{name} · {mode.title()} · {pick.kind.title()}",
                            lambda checked=False, t=hit: self.pick(t))
        other.setEnabled(bool(other.actions()))
        menu.addActions(list(self.w.benches.motion.actions.values()))
        menu.exec(self.ws.viewport.mapToGlobal(QPoint(round(x), round(y))))
        menu.deleteLater()

    def escape(self):
        if self.queue:
            self.queue.stop()
        elif self.playback.active:
            self.playback.close()
            self.selection_changed()
            self.w._prompt()
        elif not self.w.busy:
            self.pick(None)

    def can(self, action):
        kind, uid, _ = self.tree.key()
        session, model = self.session, self._model()
        case = session.active
        if action == "product_link":
            return self.missing
        if action == "playback":
            return bool(self.source and case and case.model is model and session.status(case) == "Up to date")
        if action in ("edit", "delete") and self.tree.is_script():
            return action == "edit" or not self.missing and kind not in ("script_output", "captures")
        if action == "edit" and kind == "results":
            return bool(case and case.last_result is not None)
        if self.source is None:
            return bool(case and case.last_result is not None and
                        (action == "results" or action == "edit" and kind == "results"))
        if action == "case":
            return True
        if action == "undo":
            return session.can_undo
        if action == "redo":
            return session.can_redo
        if action == "edit":
            if self.picked and kind not in ("joint", "marker", "link"):
                return False
            return kind in {*MODEL_FIELDS, "model", "case", "link", "drive", "settings", "results"}
        if action == "delete":
            return not self.picked and kind in {*MODEL_FIELDS, "model", "case", "drive"}
        if action == "duplicate":
            return kind in ("model", "case")
        if action == "bodies":
            return bool(model and set(self.source.occurrences) - {b.instance_id for b in model.bodies.values()})
        if action in ("joint", "marker", "coupling"):
            return bool(model and (action == "marker" or action == "joint" and len(model.bodies) > 1
                                   or action == "coupling" and model.joints))
        if action == "drive":
            if not case or case.model is not model:
                return False
            if kind == "joint":
                return bool(DOFS[model.joints[uid].kind])
            return any(DOFS[j.kind] for j in model.joints.values())
        if action == "results":
            return bool(case and case.model is model and case.last_result is not None)
        if action in ("settings", "diagnose", "compute"):
            return bool(case and case.model is model)
        return True

    def command(self, action):
        if (not self.active or self.w.active_motion is not self
                or not self.w.can_switch(playback=action == "playback") or not self.can(action)):
            return
        if action == "playback" and self.playback.active:
            return self.escape()
        try:
            self.playback.close()
            self._dispatch(action)
        except ValueError as exc:
            self.ws.error(exc)

    def _dispatch(self, action):
        session, case = self.session, self.session.active
        kind, uid, owner = self.tree.key()
        if action in ("undo", "redo"):
            if self.w.scripts.history_step(action == "redo"):
                return
            if (session.undo if action == "undo" else session.redo)():
                # A previously selected case may still exist after undoing
                # a deletion or redoing a duplicate. Restore the active case.
                active = session.active_id
                self.refresh(("case", active, active) if active and owner in session.studies
                             and owner != active else None)
        elif action == "product_link":
            from .files import relink
            relink(self)
        elif action in ("edit", "delete") and self.tree.is_script():
            self.tree.script_command(action)
        elif action == "playback" or (action == "edit" and kind == "results" and self.can("playback")):
            self.ws.clear()
            self.playback.open()
            self.w._prompt()
        elif action == "case":
            with _dialog(KinematicsDialog(self.w, self.source, session)) as dlg:
                if dlg:
                    study = session.add_study(dlg.model())
                    self.refresh(("case", study.id, study.id))
        elif action == "duplicate":
            if kind == "model":
                model = session.duplicate_model(uid)
                self.refresh(("model", model.id, model.id))
            else:
                study = session.duplicate_study(uid)
                self.refresh(("case", study.id, study.id))
        elif action == "fork":
            with session.edit_mechanism(case.id, mode="fork"):
                pass
            self.refresh(("case", case.id, case.id))
        elif action == "rename" or action == "edit" and kind in ("model", "body"):
            self._rename(kind, uid)
        elif action == "delete":
            if kind == "model":
                session.delete_model(uid)
            elif kind == "case":
                session.delete_study(uid)
            elif kind == "drive":
                with session.edit_study(owner) as draft:
                    draft.delete_drive(uid)
            else:
                with session.edit_model(owner) as draft:
                    draft.delete(uid)
            self.refresh()
        elif action == "relink":
            self._relink(uid)
        elif action == "element" or action == "edit" and kind == "link":
            self._choose_element(case.model)
        elif action == "settings" or action == "edit" and kind in ("settings", "case"):
            self._edit_case("settings")
        elif action == "drive" or action == "edit" and kind == "drive":
            self._edit_case("drive", uid if action == "edit" else None)
        elif action == "diagnose":
            self._diagnose()
        elif action == "compute":
            self._run()
        elif action == "results" or action == "edit" and kind == "results":
            with _dialog(SummaryDialog(self.w, session)):
                pass
        elif action == "edit":
            self._edit_model(kind, uid)
        else:
            self._edit_model(action)

    def _rename(self, kind, uid):
        session = self.session
        obj = (session.studies[uid] if kind == "case" else session.models[uid] if kind == "model"
               else self._model().bodies[uid])
        name, ok = QInputDialog.getText(self.w, "Rename", "Name", text=obj.name)
        if not ok or name == obj.name:
            return
        if kind == "case":
            with session.edit_study(uid) as draft:
                draft.rename(name)
        else:
            with session.edit_model(self._model().id) as draft:
                if kind == "body":
                    draft.edit(uid, name=name)
                else:
                    draft.rename(name)
        self.refresh()

    def _relink(self, uid):
        model = self._model()
        used = {b.instance_id for b in model.bodies.values()}
        choices = [(i, o.name) for i, o in self.source.occurrences.items() if i not in used]
        replacement = _choose(self.w, "Reassign Occurrence", "Linked markers will need review.", choices)
        if replacement:
            with self.session.edit_model(model.id) as draft:
                self.source.reassign(draft, uid, replacement, self.session.bindings(draft))
            self.refresh()

    def _choose_element(self, model):
        options = [((kind, e.id), f"{kind.title()} · {e.name}")
                   for kind in ("joint", "marker", "coupling")
                   for e in getattr(model, MODEL_FIELDS[kind]).values()]
        choice = _choose(self.w, "Edit Mechanism Element", model.name, options)
        if choice:
            self._edit_model(*choice)

    def _edit_model(self, kind, uid=None):
        session = self.session
        model = self._model()
        key, selected, _ = self.tree.key()
        item = getattr(model, MODEL_FIELDS[kind])[uid] if uid else None
        picked = self.picked
        if (picked and not item and kind in ("joint", "marker")
                and not any(b.instance_id == picked.instance_id for b in model.bodies.values())):
            raise ValueError("Add this component to the mechanism with Add Rigid Bodies first.")
        body_id = selected if key in ("body", "ground") else None
        if kind == "joint":
            dialog = JointDialog(self.w, model, item, child_id=body_id if key == "body" else None, pick=picked)
        elif kind == "marker":
            dialog = MarkerDialog(self.w, model, item, body_id=body_id, pick=picked,
                                  bound=uid in session.bindings(model))
        elif kind == "bodies":
            dialog = BodiesDialog(self.w, self.source, model)
        else:
            dialog = CouplingDialog(self.w, model, item)
        with _dialog(dialog) as dlg:
            if not dlg:
                return
            via_case = key not in MODEL_ROWS and session.active is not None
            if via_case:
                mode = _shared_choice(self.w, model, session.active)
                if not mode:
                    return
                context = session.edit_mechanism(session.active_id, mode=mode)
            else:
                context = session.edit_model(model.id)
            with context as draft:
                if kind == "bodies":
                    obj = dlg.apply(draft)[0]
                    kind = "body"
                else:
                    obj = dlg.apply(draft, bindings=session.bindings(draft))
            if via_case:
                self.refresh(("case", session.active_id, session.active_id))
            else:
                self.refresh((kind, obj.id, model.id))

    def _edit_case(self, kind, uid=None):
        case = self.session.active
        selected, joint_id, _ = self.tree.key()
        dialog = (SettingsDialog(self.w, case) if kind == "settings" else
                  DriveDialog(self.w, case, case.drives.get(uid), joint_id=joint_id if selected == "joint" else None))
        with _dialog(dialog) as dlg:
            if dlg:
                with self.session.edit_study(case.id) as draft:
                    obj = dlg.apply(draft)
                self.refresh((kind, obj.id, case.id))

    def _diagnose(self):
        diagnostic = self.session.diagnose(self.session.active_id)
        notice = QMessageBox(self.w)
        notice.setWindowTitle("Check Mechanism")
        notice.setTextFormat(Qt.TextFormat.PlainText)
        notice.setText(diagnostic_text(diagnostic))
        notice.setIcon(QMessageBox.Icon.Information if diagnostic.ready else QMessageBox.Icon.Warning)
        notice.exec()
        notice.deleteLater()

    def _run(self):
        study = self.session.snapshot(self.session.active_id)
        task = self.queue = SolveTask(self.tree, study)
        self.progress = Progress(self, None, samples=True)
        self.progress.title.setText("Solving " + study.name)
        self.tree.setEnabled(False)
        self.refresh(("case", study.id, study.id))
        task.finished.connect(self._finished)
        task.start()

    @Slot()
    def _finished(self):
        task = self.queue
        self.queue = None
        self.progress.hide()
        self.progress.deleteLater()
        self.progress = None
        self.tree.setEnabled(True)
        task.deleteLater()
        stopped = task.stop_requested.is_set()
        published = not stopped and self.session.publish(task.study)
        uid = task.study.id
        self.refresh(("results" if published and not task.error else "case", uid, uid))
        if stopped:
            self.w.statusBar().showMessage("Kinematics stopped. Previous results preserved.", 5000)
        elif not published:
            self.ws.error("Inputs changed during the solve. Check the mechanism and run again.")
        elif task.error:
            self.ws.error(diagnostic_text(task.diagnostic) if task.diagnostic else task.error)
        else:
            result = task.study.last_result
            self.w.statusBar().showMessage(summary_text(result).splitlines()[0] +
                                            " · Open Results for details.", 9000)
            warnings = dict.fromkeys(w for step in result.diagnostics for w in step.warnings)
            if warnings:
                self.w.rebuild_warning.display(", ".join(warnings), reopen=True)
