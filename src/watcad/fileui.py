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

from .partfile import save_candidate
from . import productfile, samples
from .product import ProductHistory
from .productlinks import Catalog, Reference, external_nodes, history_key, link_key
from .session import mark_saved
from .storage import inspect_path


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
        name = ws.label.rstrip(" *") if ws.simulation else w.history.session.path or w.history.document.name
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
            if self.window.documents[key].simulation:
                label = self.window.documents[key].label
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
        return self._close(list(w.documents), exiting=exiting)

    def _close(self, keys, *, exiting):
        """Do not remove any view until every requested save has succeeded."""
        w = self.window
        if not keys:
            return True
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
        else:
            to_save = []
        if not to_save:
            w.remove_documents(keys)
            return True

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
                w.remove_documents(list(w.documents) if closing_all else keys)
                if exiting:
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
                current = part.simulation.doc.path if part.simulation else None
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
                    if path.suffix.lower() == ".watsim":
                        try:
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
                w.add_document(history, view, catalog)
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

    def save(self, *, save_as=False, after=None, suggested_name=None, done=None):
        w = self.window
        if w.active_key is None or not w.can_switch():
            if done:
                done(False)
            return
        key = w.active_key
        part = w.documents[key]
        history = part.history
        product = isinstance(history, ProductHistory)
        if part.simulation:
            from .sim.files import save_analysis
            save_analysis(self, part, save_as, after, suggested_name, done)
            return
        if product and self._save_references(part, save_as, after, done):
            return
        if product and self._bundle(part):
            self._save_bundle(part, after, suggested_name, done)
            return
        suffix = ".watProduct" if product else ".watPart"
        current = history.session.path
        path = current
        if save_as or not current:
            suggested = current or Path(history.document.name + suffix)
            if suggested_name:
                suggested = suggested.with_name(suggested_name)
            name, _ = QFileDialog.getSaveFileName(
                w, "Save Product As" if product else "Save Part As", str(suggested), PRODUCT_FILTER if product else PART_FILTER,
                options=QFileDialog.Option.DontConfirmOverwrite)
            if not name:
                if done:
                    done(False)
                return
            self._script_done = done
            try:
                path = _save_path(Path(name).absolute(), current, suffix)
                if samples.bundled(path):
                    raise ValueError("Choose a location outside the bundled samples.")
                if done and path == current and QMessageBox.question(
                        w, "Overwrite Part", f"Replace the current file “{escape(path.name)}”?",
                        BUTTON.Save | BUTTON.Cancel, BUTTON.Cancel) != BUTTON.Save:
                    self._finish()
                    return
                if self._existing(path, exclude=key) is not None:
                    raise ValueError(f"{path.name} is already open. Choose a different file name or location.")
            except (OSError, ValueError) as error:
                self._error(error)
                return
        self._script_done = done
        self._begin("Save", f"Saving {path.name}…")
        view = _capture_view(part)

        def saved(result):
            record, stamp = result
            if product:
                productfile.mark_saved(history, path, record, stamp)
                part.items["node", "root"].setText(0, history.document.name)
                part.update_work_label()
            else:
                mark_saved(history, path, record, stamp)
                part.items["part", None].setText(0, history.document.name)
            if not current:
                self._first_save(history)
            part.tree.schedule_mask()
            w.update_title()
            if not product and (w.rebuild_warning.error or (path != current and isinstance(w.rebuild_warning.diagnostic, str))):
                diagnostics = history.snapshot.get("rebuild_diagnostics", {})
                w.rebuild_warning.display(diagnostics[max(diagnostics)] if diagnostics else None)
            self._finish(f"Saved {path.name}", success=True)
            if after:
                after()

        def write(expected):
            if path != current and expected is not None and not self.confirm_replace(path):
                self._finish()
                return
            self._run(saved, productfile.save_candidate if product else save_candidate, history, path, view, expected)

        if path == current:
            write(history.session.stamp)
        else:
            self._run(write, productfile.inspect_path if product else inspect_path, path)

    @staticmethod
    def _bundle(ws):
        return not ws.history.session.path and isinstance(ws.catalog, samples.SampleCatalog)

    def _save_bundle(self, ws, after, suggested_name, done):
        w = self.window
        history = ws.history
        name, _ = QFileDialog.getSaveFileName(
            w, "Save Sample Product and Parts in a New Folder",
            suggested_name or history.document.name + ".watProduct", PRODUCT_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not name:
            if done:
                done(False)
            return
        self._script_done = done
        folder = Path(name).absolute()
        if folder.suffix.lower() == ".watproduct":
            folder = folder.with_suffix("")
        self._begin("Save", f"Saving {folder.name} and its Parts…")
        opened = {history_key(tab.history): tab for tab in w.documents.values()}
        sources = {}
        for node in external_nodes(history.document):
            key = link_key(node)
            if key in sources or key[0] not in ws.catalog.templates:
                continue
            tab = opened.get(key)
            ref = ws.catalog.current.get(key[1] or key)
            if tab:
                source = Reference.capture(tab.history, _capture_view(tab))
            elif ref and history_key(ref.history) == key:
                source = Reference.capture(ref.history, ref.view)
            else:
                self._error("Missing sample Part. Use Relink first.")
                return
            source.history.document.name = ws.catalog.templates[key[0]].history.document.name
            sources[key] = source
        bundle = samples.SampleBundle(folder, Reference.capture(history, _capture_view(ws)), sources)

        def verified(result, error):
            if error:
                bundle.cleanup()
                self._error(error)
                return
            try:
                bundle.publish(*result)
            except (OSError, ValueError, KeyError) as exc:
                self._error(exc)
                return
            bundle.bind(history, ws.catalog)
            for key, (path, record, stamp) in bundle.parts.items():
                if key[1]:  # A previously saved Part was forked. Keep its tab on the original.
                    continue
                if tab := opened.get(key):
                    mark_saved(tab.history, path, record, stamp)
                    tab.items["part", None].setText(0, tab.history.document.name)
                    tab.tree.schedule_mask()
                self._first_save(sources[key].history)
            self._first_save(history)
            ws.refresh()
            self._finish(f"Saved {bundle.path}", success=True)
            if after:
                after()

        def verify(path):
            w.kernel.read_components([path], {}, verified)

        self._run(verify, bundle.stage)

    def _first_save(self, history):
        # A new Part keeps its identity on first save. Save As on a previously
        # saved document deliberately does not redirect any references.
        uid, name = history_key(history)
        w = self.window
        for ws in w.documents.values():
            if isinstance(ws.history, ProductHistory):
                ws.catalog.saved_paths[uid] = name
                if any(n["document_id"] == uid and not n["path"] for n in external_nodes(ws.history.document)):
                    ws.catalog.register(Reference.capture(history))
                    ws.catalog.normalize(ws.history.document)
        clip = w.body_commands.component
        if clip and history_key(clip.history) == (uid, ""):
            w.body_commands.component = Reference.capture(history)

    def _save_references(self, product, save_as, after, done):
        w = self.window
        doc = product.history.document
        product.catalog.normalize(doc)
        opened = {history_key(ws.history): ws for ws in w.documents.values()}
        pending = {}
        for node in external_nodes(doc):
            key = link_key(node)
            if self._bundle(product) and key[0] in product.catalog.templates:
                continue
            ws = opened.get(key)
            if not node["path"] or ws and ws.history.dirty:
                pending[key] = node
        if not pending:
            return False
        if any("Circular Product" in s for s in product.errors.values()):
            product.error("Remove the circular reference before saving linked documents.")
            return True
        labels = [node["path"] or node["name"] for node in pending.values()]
        if QMessageBox.question(w, "Save Referenced Documents",
                "Save these references before saving the Product?\n" + "\n".join(map(escape, labels)),
                BUTTON.Save | BUTTON.Cancel, BUTTON.Save) != BUTTON.Save:
            if done:
                done(False)
            return True
        queue = iter(pending.items())

        def save_next():
            entry = next(queue, None)
            if entry is None:
                if w.activate_document(product.key):
                    self.save(save_as=save_as, after=after, done=done)
                return
            key, node = entry
            if key in opened:
                if not w.activate_document(opened[key].key):
                    return
            else:
                ref = product.catalog.current.get(key)
                if not ref:
                    product.error("Unable to recover " + node["name"] + ". Use Relink.")
                    return
                w.add_document(ref.editable(), ref.view)
            self.save(after=save_next)

        save_next()
        return True

    def confirm_replace(self, path):
        box = QMessageBox(self.window)
        kind = "Simulation" if path.suffix.lower() == ".watsim" else "Product" if self.window.active_product else "Part"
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
