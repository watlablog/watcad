"""Batch open, transactional saves and deferred close for Parts and Products."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
from html import escape
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QVBoxLayout,
)

from . import productfile, samples
from .product import ProductHistory
from .productlinks import Catalog, ProductClipboard, Reference, external_nodes, history_key, link_key
from .session import mark_saved
from .saveplan import DocumentGraph, SavePlan
from .saveexec import execute, find_conflicts, inspect_plan, redirect_product


PART_FILTER = "WATCAD Part (*.watPart *.watpart *.WATPART)"
PRODUCT_FILTER = "WATCAD Product (*.watProduct *.watproduct *.WATPRODUCT)"
SIM_FILTER = "WATCAD Simulation (*.watSim *.watsim *.WATSIM)"
DOCUMENT_FILTER = ("WATCAD (*.watPart *.watpart *.WATPART *.watProduct *.watproduct *.WATPRODUCT "
                   "*.watSim *.watsim *.WATSIM);;" + PART_FILTER + ";;" + PRODUCT_FILTER + ";;" + SIM_FILTER)
BUTTON = QMessageBox.StandardButton


def _capture_view(w):
    viewport = w.viewport
    camera = viewport.camera
    doc = w.history.document
    camera_data = {
        "position": list(camera.position), "focal_point": list(camera.focal_point),
        "up": list(camera.up), "parallel_scale": camera.parallel_scale,
        "rotation_center": viewport.rotation_center.tolist(),
    }
    if isinstance(w.history, ProductHistory):
        return dict(camera=camera_data, style=viewport.render_style, active_id=w.history.active_id)
    geometry = {g["id"] for g in (*doc.geometry_features, *doc.geometry_groups)}
    return {
        **({"hidden_geometry": sorted(geometry & w.history.hidden_geometry)} if geometry else {}),
        "active_body": w.active_body_id,
        "hidden_bodies": sorted(w.hidden_bodies),
        "hidden_planes": sorted(w.history.hidden_planes),
        "visible_sketches": sorted(i for i, visible in w.sketch_display.visible.items() if visible),
        **camera_data,
        "style": viewport.render_style,
    }


def _restore_view(w, view):
    viewport = w.viewport
    viewport.camera_position = (view["position"], view["focal_point"], view["up"])
    viewport.camera.parallel_projection = True
    viewport.camera.parallel_scale = view["parallel_scale"]
    viewport.rotation_center = np.array(view["rotation_center"], float)
    viewport.redraw()


def _save_path(path, current, suffix=".watPart"):
    if path.suffix.lower() != suffix.lower():
        path = path.with_name(path.name + suffix)
    if current is not None:
        if path == current:
            return current
        # A case-insensitive spelling of the current directory entry is Save.
        # Distinct hard links are separate destinations for atomic replacement.
        if (not path.is_symlink() and path.exists() and current.exists()
                and path.samefile(current) and path.stat().st_nlink == 1):
            return current
    # On a case-sensitive volume keep an existing mixed-case destination
    # intact. Normalize the suffix for new files.
    return path if path.exists() else path.with_suffix(suffix)


class PartFiles:
    """Keep file I/O and native modeling off the Qt thread.

    Opening a file builds a complete candidate history in the modeling process.
    Saving holds the current history still until the I/O thread finishes.
    """

    def __init__(self, window):
        self._script_done = None
        self.window = window
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="PartFile")
        self.pending = None
        self.action = None

    @property
    def active(self):
        return self.action is not None

    def _discard_draft(self):
        w = self.window
        if w.measure_command:
            w.measure_command.close()
        if w.state == "AwaitSupport":
            w.cancel_command()
        if w.panel is not None:
            answer = QMessageBox.question(w, "Unfinished edit",
                                          "Discard the current edit? Only completed edits can be saved.",
                                          BUTTON.Discard | BUTTON.Cancel, BUTTON.Cancel)
            if answer != BUTTON.Discard:
                return False
            w.cancel_command()
        if w.body_commands.workflow:
            w.body_commands.workflow.reject()
        return True

    def confirm_discard(self):
        w = self.window
        if not self._discard_draft():
            return False
        if not w.history or not w.manager.active.dirty:
            return True
        ws = w.manager.active
        name = ws.close_label.rstrip(" *") if ws.analysis else w.history.session.path or w.history.document.name
        answer = QMessageBox.question(w, "Unsaved changes", f"<p>Save changes to “{escape(str(name))}”?</p>",
                                      BUTTON.Save | BUTTON.Discard | BUTTON.Cancel, BUTTON.Save)
        return answer if answer == BUTTON.Save else answer == BUTTON.Discard

    def confirm_modified(self, keys):
        """Return the keys to save, [] to discard all, or None to cancel."""
        dialog = QDialog(self.window)
        dialog.setWindowTitle("Save Modified Documents")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Select the documents to save."))
        parts = QListWidget()
        parts.setMinimumWidth(440)
        for key in keys:
            history = self.window.documents[key].history
            path = history.session.path
            label = f"{path.name}  —  {path.parent}" if path else history.document.name
            if self.window.documents[key].analysis:
                label = self.window.documents[key].close_label
            item = QListWidgetItem(label, parts)
            item.setToolTip(str(path) if path else label)
            item.setCheckState(Qt.CheckState.Checked)
        layout.addWidget(parts)
        layout.addWidget(QLabel("Unchecked changes will be discarded."))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        save = buttons.addButton("Save Selected", QDialogButtonBox.ButtonRole.AcceptRole)
        discard = buttons.addButton("Discard All", QDialogButtonBox.ButtonRole.DestructiveRole)
        layout.addWidget(buttons)

        def selected():
            return [key for row, key in enumerate(keys)
                    if parts.item(row).checkState() == Qt.CheckState.Checked]

        parts.itemChanged.connect(lambda item: save.setEnabled(bool(selected())))
        save.setDefault(True)
        save.clicked.connect(dialog.accept)
        discard.clicked.connect(lambda: dialog.done(BUTTON.Discard.value))
        buttons.rejected.connect(dialog.reject)
        try:
            result = dialog.exec()
            if result == QDialog.DialogCode.Accepted:
                return selected()
            return [] if result == BUTTON.Discard.value else None
        finally:
            dialog.deleteLater()

    def close_document(self, key):
        w = self.window
        if key not in w.documents or not w.can_switch():
            return False
        return self._close([key], exiting=False)

    def close_all(self, *, exiting=False):
        w = self.window
        if self.active or w.busy or w.assembly.busy or (not exiting and not w.can_switch()):
            return False
        if exiting and w.state in ("Dependencies", "Deleting", "Repairing"):
            # Dismiss the modal review while its owning viewport still exists.
            w.escape()
        if exiting and (reports := vars(w).get("reports")) and not reports.confirm_temporary():
            return False
        return self._close(list(w.documents), exiting=exiting)

    def _pending_scripts(self, keys):
        """Snapshot every draft covered by the user's close decision."""
        w = self.window
        scripts = vars(w).get("scripts")
        if not scripts:
            return {}
        drafts = {}
        for key in keys:
            ws = w.documents[key]
            owners = (ws.history, ws.analysis.doc) if ws.analysis else (ws.history,)
            if reports := vars(w).get("reports"):
                for page in reports.pending(*owners):
                    drafts[key, id(page.owner), page.uid] = page.draft()
            for editor in scripts.pending(*owners):
                b = editor.binding
                drafts[key, id(b.owner), b.uid] = (editor.code.toPlainText(), editor.references.items,
                                                   editor.keep.isChecked())
        return drafts

    def _close(self, keys, *, exiting):
        """Do not remove any view until every requested save has succeeded."""
        w = self.window
        reviewed = self._pending_scripts(keys)
        to_save = []

        def remove(closed):
            # Resolve the editor after any asynchronous saves but before
            # losing tabs. File > Close All never touches temporary scripts.
            pending = self._pending_scripts(closed)
            if any(uid[0] in to_save or draft != reviewed.get(uid) for uid, draft in pending.items()):
                w.statusBar().showMessage("Document content changed while saving. Review it before closing.", 6000)
                return False
            if exiting:
                allowed = w.confirm_script_exit(discard_bound=True) if pending else w.confirm_script_exit()
                if not allowed:
                    return False
            if closed:
                w.remove_documents(closed)
            return True

        if not keys:
            return remove(keys)
        if len(keys) > 1 and not self._discard_draft():
            return False
        dirty = [key for key in keys if w.documents[key].dirty]
        if len(dirty) > 1:
            to_save = self.confirm_modified(dirty)
            if to_save is None:
                return False
        elif dirty or w.panel is not None or w.state == "AwaitSupport":
            if dirty and dirty[0] != w.active_key and not w.activate_document(dirty[0]):
                return False
            answer = w.confirm_discard()
            if answer not in (True, BUTTON.Discard, BUTTON.Save):
                return False
            if w.panel is not None or w.state == "AwaitSupport":
                w.cancel_command()
            to_save = dirty if answer == BUTTON.Save else []
        if not to_save:
            return remove(keys)

        closing_all = set(keys) == set(w.documents)

        def priority(key):
            ws = w.documents[key]
            if not isinstance(ws.history, ProductHistory):
                return 1
            return 0 if self._bundle(ws) else 2

        remaining = iter(sorted(to_save, key=priority))

        def save_next():
            key = next(remaining, None)
            if key is None:
                # Saving a Product can reopen a previously closed, unsaved Part.
                if remove(list(w.documents) if closing_all else keys) and exiting:
                    w.close()
                return
            if not w.documents[key].dirty:
                save_next()
                return
            if key != w.active_key and not w.activate_document(key):
                return
            self.save(after=save_next)

        save_next()
        return False

    def _begin(self, action, text):
        w = self.window
        if w.active_key is not None:
            w.viewport.cancel_navigation()
        self.action = action
        w._set_busy(True)
        w.statusBar().showMessage(text)

    def _finish(self, text="", *, success=False):
        self.action = None
        w = self.window
        w._set_busy(False)
        w._prompt()
        if text:
            w.statusBar().showMessage(text, 5000)
        if self._script_done:
            callback, self._script_done = self._script_done, None
            callback(success)

    def _error(self, error):
        w = self.window
        text = f"{self.action or 'File operation'} failed. {error}"
        self._finish(text)
        w.rebuild_warning.display(text, error=True, reopen=True)

    def _run(self, callback, operation, *args):
        self.pending = self.pool.submit(operation, *args), callback

    def poll(self):
        if self.pending is None:
            return
        future, callback = self.pending
        if future.done():
            self.pending = None
            try:
                result = future.result()
            except Exception as error:
                self._error(error)
                return
            callback(result)

    def _existing(self, path, *, exclude=None):
        """An open path stays reserved, even after an external replacement."""
        for key, part in self.window.documents.items():
            current = part.history.session.path
            if path.suffix.lower() == ".watsim":
                current = part.analysis.doc.path if part.analysis else None
            if current is None or key == exclude:
                continue
            if current == path:
                return key
            try:
                if path.samefile(current):
                    return key
            except FileNotFoundError:
                continue
        return None

    def open(self):
        w = self.window
        if not w.can_switch():
            return
        current = w.history.session.path if w.history else None
        names, _ = QFileDialog.getOpenFileNames(w, "Open Documents", str(current.parent) if current else "",
                                                DOCUMENT_FILTER + ";;All files (*)")
        self.open_paths(names)

    def open_paths(self, paths, *, done=None):
        """The modeling worker replaces pending requests, so send only one at a time."""
        w = self.window
        paths = [Path(path).absolute() for path in paths]
        if not paths or not w.can_switch():
            if done:
                done(False)
            return
        self._script_done = done
        pending = enumerate(paths, 1)
        errors, warnings = [], []
        self._begin("Open", "Opening documents…")

        def load_next():
            for index, path in pending:
                w.statusBar().showMessage(f"Opening {index} of {len(paths)} — {path.name}…")
                try:
                    if path.suffix.lower() not in (".watpart", ".watproduct", ".watsim") or path.is_symlink():
                        raise ValueError("Select an original .watPart, .watProduct or .watSim file.")
                    existing = self._existing(path)
                except (OSError, ValueError) as error:
                    errors.append(f"{path.name} — {error}")
                    continue
                if existing is not None:
                    w.activate_document(existing)
                    if path.suffix.lower() == ".watproduct" and w.active_motion:
                        w.active_motion.leave()
                    if path.suffix.lower() == ".watpart" and w.active_simulation and not w.active_simulation.missing:
                        w.active_simulation.leave()
                    if path.suffix.lower() == ".watsim":
                        try:
                            if w.active_product:
                                w.active_product.enter_motion()
                            else:
                                w.manager.active.simulation.enter()
                        except ValueError as exc:
                            errors.append(f"{path.name} — {exc}")
                    continue
                if path.suffix.lower() == ".watsim":
                    from .sim.files import open_analysis
                    open_analysis(self, path, load_next, errors)
                elif samples.bundled(path):
                    w.kernel.read_components([path], {}, partial(sample_loaded, path))
                elif path.suffix.lower() == ".watproduct":
                    w.kernel.read_components([path], {}, partial(product_loaded, path))
                else:
                    w.kernel.open_part(path, partial(completed, path))
                return
            self._finish(f"Opened {len(paths) - len(errors)} of {len(paths)}.", success=not errors)
            if errors or warnings:
                self._report_open(errors, warnings)

        def sample_loaded(path, result, error):
            if error:
                completed(path, None, error)
                return
            try:
                history, view, catalog = samples.detach(path, *result)
            except (KeyError, ValueError, OSError) as exc:
                completed(path, None, str(exc))
                return
            completed(path, (history, view), None, catalog)

        def product_loaded(path, result, error):
            if error:
                completed(path, None, error)
                return
            loaded, failed = result
            product = loaded.pop(str(path), None)
            if not product:
                completed(path, None, failed.get(str(path), "Unable to open Product."))
                return
            catalog = Catalog()
            catalog.accept(loaded, failed)
            try:
                catalog.resolve(product.history.document, product.history.session.document_id)
            except ValueError as exc:
                completed(path, None, str(exc))
                return
            completed(path, (product.history, product.view), None, catalog)

        def completed(path, result, error, catalog=None):
            if error or result is None:
                errors.append(f"{path.name} — {error or 'The part could not be rebuilt.'}")
            else:
                history, view = result
                for part in w.documents.values():
                    session = part.history.session
                    if session.document_id == history.session.document_id:
                        warnings.append(f"{path.name} and {session.path}")
                        break
                key = w.add_document(history, view, catalog)
                if samples.bundled(path) and history.document.camera_paths:
                    from .sampleui import reveal_lesson
                    ws = w.documents[key]
                    reveal_lesson(ws.tree, ws.items, path)
            load_next()

        load_next()

    def _report_open(self, errors, duplicates):
        """Keep a long list of failed paths from stretching the workbench."""
        lines = errors[:3]
        if len(errors) > len(lines):
            lines.append(f"{len(errors) - len(lines)} more files could not be opened.")
            dialog = QDialog(self.window)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.setWindowTitle("Files That Could Not Be Opened")
            layout = QVBoxLayout(dialog)
            failures = QListWidget()
            failures.addItems(errors)
            layout.addWidget(failures)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.resize(620, 320)
            dialog.show()
        if duplicates:
            details = f"{duplicates[0]} share the same document ID." if len(duplicates) == 1 else (
                f"{len(duplicates)} files have the same document ID as another open document.")
            lines.append(("Warning — " if errors else "") + details + " Use Save As to create an independent document.")
        self.window.rebuild_warning.display("\n".join(lines), error=bool(errors), reopen=True)

    @staticmethod
    def _bundle(ws):
        return not ws.history.session.path and isinstance(ws.catalog, samples.SampleCatalog)

    def _first_save(self, history):
        # A new Part or Product keeps its identity on first save. Save As on a previously
        # saved document deliberately does not redirect any references.
        uid, _ = history_key(history)
        w = self.window
        for ws in w.documents.values():
            if isinstance(ws.history, ProductHistory):
                ws.catalog.bind_first_save(history)
                if any(n["document_id"] == uid and not n["path"] for n in external_nodes(ws.history.document)):
                    ws.catalog.register(Reference.capture(history))
                    ws.catalog.normalize(ws.history.document)
        clip = w.body_commands.component
        if isinstance(clip, ProductClipboard):
            clip.bind_first_save(history)
        elif clip and history_key(clip.history) == (uid, ""):
            w.body_commands.component = Reference.capture(history)

    def confirm_replace(self, path):
        box = QMessageBox(self.window)
        kind = "Simulation" if path.suffix.lower() == ".watsim" else "Product" if path.suffix.lower() == ".watproduct" else "Part"
        box.setWindowTitle("Replace " + kind)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Replace “{path.name}” with an independent {kind.lower()}?")
        box.setInformativeText(f"The existing {kind.lower()} will be lost. Products and analyses that reference "
                               "its document ID will no longer find it here.")
        replace = box.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(BUTTON.Cancel))
        box.exec()
        return box.clickedButton() is replace

    def _plan(self):
        return SavePlan(DocumentGraph.collect(self.window.documents.values(), _capture_view))

    def manage(self, *, save_all=False):
        """Even when the active tab has a broken link other documents are savable."""
        from .savedialog import SaveManagementDialog
        w = self.window
        if not w.documents or not w.can_switch():
            return
        plan = self._plan()
        if save_all:
            plan.all_modified()
            if not plan.requested:
                w.statusBar().showMessage("No modified documents.", 4000)
                return
        self._begin("Save Management", "Checking documents…")

        def review(plan):
            if save_all:
                try:
                    plan.validate()
                except (ValueError, OSError):
                    pass
                else:
                    self._execute(plan)
                    return
            dialog = SaveManagementDialog(w, plan)
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            dialog.deleteLater()
            if accepted:
                self._execute(plan)
            else:
                self._finish()

        self._run(review, find_conflicts, plan)

    def save_all(self):
        self.manage(save_all=True)

    def _sample_folder(self, plan, ws, key, suggested_name):
        title = ("Save Sample Simulation, Product and Parts in a New Folder"
                 if ws.analysis else "Save Sample Product and Parts in a New Folder")
        name, _ = QFileDialog.getSaveFileName(
            self.window, title,
            suggested_name or ws.history.document.name + ".watProduct", PRODUCT_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not name:
            return False
        folder = Path(name).absolute()
        if folder.suffix.lower() == ".watproduct":
            folder = folder.with_suffix("")
        plan.new_folders.add(folder)
        plan.save(key, folder / (folder.name + ".watProduct"))
        for child in plan.graph.children.get(key, ()):
            if child[0] not in ws.catalog.templates:
                continue
            title = ws.catalog.templates[child[0]].history.document.name
            if Path(title).name != title or title in ("", ".", ".."):
                raise ValueError("Invalid sample Part name.")
            plan.save(child, folder / "Parts" / (title + ".watPart"))
            if plan.fork(child):
                plan.redirect(key, child)
                plan.preserve_tabs.add(child)
        return True

    def _choose_save(self, plan, ws, save_as, suggested_name, script):
        from .savedialog import choose_target
        w = self.window
        model = "Product" if isinstance(ws.history, ProductHistory) else "Part"
        if ws.analysis and ws.analysis.missing:
            raise ValueError(f"Relink the {model} before saving.")
        key = history_key(ws.history)
        plan.save(key)
        bundle = isinstance(ws.history, ProductHistory) and self._bundle(ws)
        if bundle and not self._sample_folder(plan, ws, key, suggested_name):
            return False
        if ws.analysis:
            sim = next(parent for parent in plan.graph.parents[key]
                       if plan.entries[parent].kind == "Sim")
            plan.save(sim, plan.destination(key).with_suffix(".watSim") if bundle else None)
        if plan.reasons:
            labels = [str(plan.entries[k].path or plan.entries[k].name) for k in plan.reasons]
            if QMessageBox.question(w, "Save Referenced Documents",
                    "Save these references before saving the Product?\n" + "\n".join(map(escape, labels)),
                    BUTTON.Save | BUTTON.Cancel, BUTTON.Save) != BUTTON.Save:
                return False
        for target in plan.order():
            item = plan.entries[target]
            if item.source is None:
                raise ValueError(f"{item.name} is missing. Use Relink first.")
            if plan.destination(target) and not (save_as and not bundle and target in plan.requested):
                continue
            suggestion = item.path or Path(item.name)
            if suggested_name and target == key:
                suggestion = suggestion.with_name(suggested_name)
            title = None
            if ws.analysis:
                if target == sim:
                    suggestion = plan.destination(key).with_suffix(".watSim")
                title = f"Save {model} and Simulation — {item.kind}"
            path = choose_target(w, item, suggestion, title)
            if not path:
                return False
            if ws.analysis and save_as and path == item.path:
                raise ValueError("Choose two new paths for the independent copy.")
            if script and path == item.path and QMessageBox.question(
                    w, "Overwrite Part", f"Replace the current file “{escape(path.name)}”?",
                    BUTTON.Save | BUTTON.Cancel, BUTTON.Cancel) != BUTTON.Save:
                return False
            plan.save(target, path)
        if ws.analysis and plan.fork(key):
            plan.redirect(sim, key)
        return True

    def save(self, *, save_as=False, after=None, suggested_name=None, done=None, workspace=None):
        w = self.window
        target = workspace if workspace is not None else w.manager.active
        if target is None or not w.can_switch():
            if done:
                done(False)
            return
        self._script_done = done
        try:
            plan = self._plan()
            if not self._choose_save(plan, target, save_as, suggested_name, done is not None):
                self._finish()
                return
        except (ValueError, OSError) as exc:
            self._error(exc)
            return
        self._begin("Save", "Preparing documents…")
        self._execute(plan, after)

    def _execute(self, plan, after=None):
        """All file menu commands, close callbacks and AI saves converge here."""
        w = self.window

        def publish(expected):
            for key, stamp in expected.items():
                if stamp and plan.destination(key) != plan.entries[key].path:
                    if not self.confirm_replace(plan.destination(key)):
                        self._finish()
                        return
            # Only apply the editor after the user has confirmed the final
            # save set, including automatic references. Never run the code.
            scripts = vars(w).get("scripts")
            if scripts and not scripts.flush(*(plan.entries[key].source for key in expected)):
                self._finish("Save cancelled. The Python script could not be applied.")
                return
            if reports := vars(w).get("reports"):
                from .reports.persistence import size_warning
                owners = [plan.entries[k].source for k in expected]
                if not reports.flush(*owners):
                    self._finish("Save cancelled. Review the Markdown document.")
                    return
                for owner in owners:
                    doc = reports.document(owner)
                    if doc and getattr(doc, "reports", None):
                        kind = "Product" if hasattr(doc, "nodes") else "Sim" if hasattr(doc, "cases") else "Part"
                        warning = size_warning(doc.reports, kind=kind)
                        if warning:
                            QMessageBox.warning(w, "Large Document", warning)
            w.statusBar().showMessage(f"Saving {len(expected)} document(s)…")
            self._run(saved, execute, plan, expected)

        def saved(results):
            copies, warnings = self._bind_saved(plan, results)
            w.update_title()
            if len(results) == 1:
                message = f"Saved {next(iter(results.values())).path}"
            else:
                message = f"Saved {len(results)} documents."
            self._finish(message, success=True)
            if warnings:
                w.rebuild_warning.display("\n".join(warnings[:3]), reopen=True)
            for history, view, catalog in copies:
                w.add_document(history, view, catalog)
            if after:
                after()

        self._run(publish, inspect_plan, plan)

    def _bind_saved(self, plan, results):
        """Apply the proposed file identities only after the last atomic replacement."""
        w = self.window
        copies, notices = [], []
        first = []
        for key, result in results.items():
            item = plan.entries[key]
            ws = w.documents.get(item.tab)
            if item.kind == "Sim":
                doc = item.source
                doc.path, doc.stamp = result.path, result.stamp
                doc.document_id, doc.save_revision = result.identity[0], result.stamp.save_revision
                if getattr(doc, "is_motion", False):
                    doc.session, doc.source = result.history.session, result.history.source
                    doc.view = result.history.view
                    ws.motion.source = doc.session.source
                    doc.mark_saved()
                    notices.extend(result.notices)
                    if scripts := vars(w).get("scripts"):
                        scripts.saved_links(doc)
                    continue
                doc.view["camera"] = result.history.view["camera"]
                if result.links:
                    doc.redirect_script_source(ws.history.session.document_id)
                    if scripts := vars(w).get("scripts"):
                        scripts.saved_links(doc)
                doc.bind(ws.history, relink=ws.history.session.document_id != doc.source["document_id"])
                doc.mark_saved()
                notices.extend(result.notices)
                if ws.analysis.active:
                    ws.analysis.tree.rebuild()
                continue

            if not item.path:
                first.append(result.history)
            if not ws or key in plan.preserve_tabs:
                continue
            history = ws.history
            if plan.fork(key) and ws.analysis and not any(
                    plan.entries[p].kind == "Sim" and (p, key) in plan.switches
                    for p in plan.graph.parents[key]):
                # Keep the original tab with its analysis. Give the independent
                # copy its own catalog, including any propagated subassemblies.
                catalog = None
                if item.kind == "Product":
                    catalog = Catalog()
                    for child in plan.graph.order([key])[:-1]:
                        entry = plan.entries[child]
                        catalog.register(Reference.capture(entry.source, entry.view))
                        if child in results:
                            catalog.register(Reference.capture(results[child].history, entry.view))
                copies.append((result.history, item.view, catalog))
                continue
            if item.kind == "Product":
                self._bind_product(ws, result, {c: results[c].routes for c in result.links})
                if scripts := vars(w).get("scripts"):
                    scripts.saved_links(history)
            else:
                mark_saved(history, result.path, result.record, result.stamp)
                ws.items["part", None].setText(0, history.document.name)
            ws.tree.schedule_mask()

        for history in first:
            self._first_save(history)
        # Nested external Products share the same reference catalog as the
        # root. Preserve earlier generations used by Undo and pending Update.
        for ws in w.documents.values():
            if not isinstance(ws.history, ProductHistory):
                continue
            catalog = ws.catalog
            for key, result in results.items():
                if plan.entries[key].kind == "Sim":
                    continue
                if key != result.identity:
                    for (source, revision), ref in list(catalog.versions.items()):
                        if source == key:
                            catalog.versions.setdefault((result.identity, revision), ref)
                if key[1] in catalog.current or key in catalog.current or any(
                        link_key(n) == result.identity for n in external_nodes(ws.history.document)):
                    catalog.register(Reference.capture(result.history, plan.entries[key].view))
            if ws == w.manager.active:
                ws.activated()
        if not w.active_product and not w.active_simulation and w.history and w.rebuild_warning.error:
            diagnostics = w.history.snapshot.get("rebuild_diagnostics", {})
            w.rebuild_warning.display(diagnostics[max(diagnostics)] if diagnostics else None)
        return copies, notices

    @staticmethod
    def _bind_product(ws, result, children):
        h = ws.history
        for doc in [h.document] + [doc for doc, _, _ in h.undo_stack + h.redo_stack]:
            ws.catalog.normalize(doc)
            redirect_product(doc, result.links, children)
        productfile.mark_saved(h, result.path, result.record, result.stamp)
        ws.items["node", "root"].setText(0, h.document.name)
