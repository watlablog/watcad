"""The interactive assembly document. Preview poses never mutate shared Part data."""

from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QSignalBlocker, Qt
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from .assemblyrefs import resolve_target
from .geometryview import GeometryLayer
from .productlinks import ProductClipboard, external_nodes, history_key, link_key
from .productscene import ProductScene
from .producttree import ProductTree, item_key
from .workspace import DocumentWorkspace


class ProductWorkspace(DocumentWorkspace):
    tree_class = ProductTree

    def __init__(self, window, key, history, catalog):
        super().__init__(window, key, history)
        self.catalog = catalog
        self.selection = []
        self.selected_constraint = None
        self.errors, self.warnings, self.dof = {}, {}, {}
        self.stale = set()
        self.parts = {}
        self.scene_doc = self.scene = None
        self._scene_key = None
        self._repair = False
        self._dragging = False
        self._hover = self._hover_actor = None
        self._hint = ""
        self.motion = None

    @property
    def active_motion(self):
        return self.motion if self.motion and self.motion.active else None

    @property
    def display_tree(self):
        return self.motion.tree if self.active_motion else self.tree

    def layout_tree(self):
        if self.active_motion:
            self.motion.layout()
        else:
            super().layout_tree()

    def enter_motion(self):
        if self.active_motion:
            return
        from .sim.mechanism.workbench import MotionTab
        from .sim.mechanism.product import ProductSource
        try:
            self.activated()
            source = ProductSource.from_workspace(self)
            if self.motion is None:
                self.motion = MotionTab(self, source)
            self.motion.enter(source)
        except ValueError as exc:
            self.error(exc)

    def bind(self):
        w, view = self.window, self.viewport
        self.tree.bind(self)
        view.installEventFilter(w)
        view.installEventFilter(self)
        view.installEventFilter(w.assembly.palette)
        self.preselection = view.preselection = self
        view.hidden_planes.update(("XY", "YZ", "ZX"))
        view.render_window.SetNumberOfLayers(max(3, view.render_window.GetNumberOfLayers()))
        view.geometry_layer = GeometryLayer(view)
        view.navigation_changed.connect(self._active(w._navigation_changed))
        view.navigation_mode_changed.connect(self._active(w._navigation_hint))
        view.standard_view_changed.connect(self._active(w._sync_standard_view))
        view.render_style_changed.connect(self._active(w.set_render_style))
        view.context_clicked.connect(self._active(self.context_menu))

    def suspend(self):
        if self.motion:
            self.motion.playback.close()
        self.viewport.cancel_navigation()
        self.clear()
        self.selection_text = self.window.selection_label.text()
        bar = self.window.rebuild_warning
        self.notice = bar.diagnostic, bar.error, not bar.isHidden()

    def dispose(self):
        if self.motion:
            self.motion.dispose()
        self.viewport.removeEventFilter(self.window.assembly.palette)
        self.viewport.removeEventFilter(self.window)
        self.viewport.dispose()
        self.viewport.deleteLater()

    def prompt(self):
        if self.active_motion:
            return self.motion.prompt()
        if self.window.assembly.busy and self._hint:
            return self._hint
        if self.errors:
            return "Review the marked components or constraints, then choose Update."
        if self.history.document.pending or self.stale:
            return "Update required. Click Update to solve the assembly."
        if not self.history.document.nodes:
            return "Paste a Part or Product, or choose Insert > Existing Component."
        return "Select a component or constraint. Double-click a Product to work inside it."

    def hint(self, text):
        self._hint = text
        self.window.statusBar().showMessage(text or self.prompt())

    def error(self, message):
        self.window.rebuild_warning.display(str(message), error=True, reopen=True)

    def _report(self):
        bar = self.window.rebuild_warning
        if self.errors or self.warnings:
            issues = self.errors or self.warnings
            labels = {item["id"]: item["name"] for item in
                      self.history.document.nodes + self.history.document.constraints}
            lines = list(dict.fromkeys(f"{labels.get(i, 'Product')} — {v}" for i, v in issues.items()))
            bar.display("\n".join(lines[:3]) + ("\nSee the marked tree items." if len(lines) > 3 else ""),
                        error=bool(self.errors), reopen=True)
        elif self.stale:
            bar.display("Referenced components changed. Choose Update to refresh all instances.", reopen=True)
        else:
            bar.display(None)

    def activated(self):
        if self.active_motion:
            self.motion.playback.close()
        self.catalog.watch(self.window.documents.values())
        current = self.catalog.resolve(self.history.document, self.history.session.document_id,
                                       latest=self._repair)
        self.stale = current.stale
        if current.errors != self.resolved.errors or (self.motion and current.labels != self.resolved.labels):
            self.errors = {}
            self.refresh()
        else:
            if self.motion and not current.stale:
                self.resolved = current
            selected = self.tree.order.copy()
            self.tree.rebuild()
            if selected:
                self.tree.select(selected)
            else:
                self.set_selection(self.selection, constraint=self.selected_constraint)
            self._report()
        self.update_work_label()
        if self.active_motion:
            self.motion.revalidate()

    def update_work_label(self):
        active = self.history.document.node(self.history.active_id)
        self.window.work_object.setText("Work product  " + active["name"])

    def refresh(self):
        w, h = self.window, self.history
        self.catalog.watch(w.documents.values())
        self.resolved = self.catalog.resolve(h.document, h.session.document_id, latest=self._repair)
        self.parts = self.resolved.parts
        self.stale = self.resolved.stale
        self.errors.update(self.resolved.errors)
        for c in h.document.constraints:
            if not c["enabled"]:
                continue
            for target in c["targets"]:
                if target.get("kind", "node") != "node":
                    try:
                        resolve_target(target, self.parts)
                    except (KeyError, ValueError, IndexError):
                        self.errors[c["id"]] = "Missing reference. Edit this constraint and select a replacement."
        self.tree.rebuild()
        self.update_work_label()
        self.preview(None)
        self.set_selection([], from_tree=True)
        w.update_title()
        w._set_busy(w.busy)
        self._report()
        w._prompt()
        w.manager.retain_geometry()

    def preview(self, doc):
        self.scene_doc = doc or self.history.document
        # Staging a constraint changes symbols, not meshes or pick indices.
        key = (tuple((n["id"], n["parent"], tuple(n["pose"])) for n in self.scene_doc.nodes),
               tuple((k, id(self.resolved.sources[k]), tuple(part[2]))
                     for k, part in self.resolved.parts.items() if k in self.resolved.visible))
        if self._scene_key != key:
            self.clear(render=False)
            self.scene = ProductScene(self.scene_doc, self.resolved)
            self.scene.render(self.viewport)
            self._scene_key = key
        else:
            self.scene.resolved = self.resolved
        self.scene.select(self.viewport, self.selection)
        self.window.assembly.draw(self, self.scene_doc)

    def changed(self, *, restored=False):
        if restored:
            self._repair = False
        self.selection = []
        self.selected_constraint = None
        self.errors, self.warnings, self.dof = {}, {}, {}
        self.refresh()

    def commit(self, doc, *, catalog=None):
        try:
            self.history.commit(doc)
        except ValueError as exc:
            self.error(exc)
            return False
        if catalog is not None:
            self.catalog = catalog
        self.changed()
        return True

    def set_selection(self, targets, *, from_tree=False, constraint=None):
        self.selection = list(targets)
        self.selected_constraint = constraint
        w = self.window
        if not from_tree:
            with QSignalBlocker(self.tree):
                self.tree.clearSelection()
            self.tree.order = []
        linked = [item_key(t["node"], t.get("path", ())) for t in targets]
        self.tree.set_linked([] if from_tree else linked)
        if constraint:
            c = self.history.document.constraint(constraint)
            targets = c["targets"]
            text = c["name"]
        elif len(targets) == 1:
            t = targets[0]
            node = self.history.document.node(t["node"])
            text = node["name"] + " · " + t.get("kind", "node").title()
            if t["node"] in self.dof:
                text += f" · {self.dof[t['node']]} DOF"
        else:
            text = f"{len(targets)} selected" if targets else "No selection"
        self.scene.select(self.viewport, targets)
        w.selection_label.setText(text)
        w.delete_action.setEnabled(self.deletable())
        w.body_commands.refresh()
        w.assembly.selection_changed()
        if not w.assembly.busy and not w.busy:
            w._prompt()

    def click(self, x, y, *, toggle=False):
        w = self.window
        if w.busy or w.active_product is not self:
            return
        if self.active_motion:
            return self.motion.pick(self.scene.hit(self.viewport, x, y))
        symbol = w.assembly.symbol_at(self, x, y)
        if symbol:
            self.tree.select([("constraint", symbol)])
            return
        self._pick(self.scene.hit(self.viewport, x, y), toggle)

    def _pick(self, target, toggle=False):
        if self.window.assembly.pick(target):
            return
        result = list(self.selection) if toggle else []
        if target:
            if target in result:
                result.remove(target)
            else:
                result.append(target)
        self.set_selection(result)

    def clear(self, *, render=True):
        if self._hover is None:
            return
        self._hover = None
        self.tree.set_preselection(None)
        view = self.viewport
        if self._hover_actor is not None:
            view.remove_actor(self._hover_actor, render=False, reset_camera=False)
            self._hover_actor = None
        if view.data is not None:
            view.hover_faces()
        if render:
            view.render()

    def _hover_at(self, x, y):
        if self.active_motion and (self.motion.playback.active or self.motion.source is None):
            return
        view = self.viewport
        hit = view.pick(x, y)
        if hit == self._hover:
            return
        self.clear(render=not hit)
        if not hit:
            return
        self._hover = hit
        color = "#51e9ec"
        key, _ = self.scene.lookup[hit.kind][hit.index]
        self.tree.set_preselection(item_key(*key), color)
        if hit.kind == "face":
            view.hover_faces([hit.index], [81, 233, 236])
        elif hit.kind == "edge":
            self._hover_actor = view.edge_highlight(hit.index, color, 4)
        else:
            self._hover_actor = view.point_highlight(hit.index, color, 10)
        view.render()

    def eventFilter(self, obj, event):
        w = self.window
        if w.active_product is self and self.scene and not w.busy:
            kind = event.type()
            if kind == QEvent.Type.Leave:
                self.clear()
            if kind == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                if self.active_motion:
                    if not event.isAutoRepeat():
                        self.motion.command("delete")
                else:
                    self.delete_selected()
                return True
            if (kind == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                    and w.assembly.panel is not None):
                if not event.isAutoRepeat():
                    w.assembly.panel.ok.click()
                return True
            if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                        QEvent.Type.MouseMove, QEvent.Type.MouseButtonDblClick):
                x, y = event.position().x(), event.position().y()
                left = event.button() == Qt.MouseButton.LeftButton
                if self.active_motion and kind == QEvent.Type.MouseButtonDblClick and left:
                    self.click(x, y)
                    return True
                if kind == QEvent.Type.MouseButtonDblClick and left and not w.assembly.busy:
                    symbol = w.assembly.symbol_at(self, x, y)
                    if symbol:
                        w.assembly.edit(symbol)
                    elif hit := self.scene.hit(self.viewport, x, y):
                        self.open_node(hit["node"])
                    return True
                if w.assembly.manipulating:
                    if (kind == QEvent.Type.MouseButtonPress and left and not self.viewport.pointer.buttons
                            and not event.modifiers() & Qt.KeyboardModifier.AltModifier):
                        self._dragging = w.assembly.drag("press", x, y, self.scene.hit(self.viewport, x, y))
                        if self._dragging:
                            return True
                    elif self._dragging:
                        if kind == QEvent.Type.MouseMove:
                            w.assembly.drag("move", x, y)
                        elif kind == QEvent.Type.MouseButtonRelease and left:
                            self._dragging = False
                            w.assembly.drag("release", x, y)
                        return True
                if kind == QEvent.Type.MouseMove and not event.buttons() and not self.viewport.navigating:
                    self._hover_at(x, y)
        return super().eventFilter(obj, event)

    def context_menu(self, x, y):
        if self.window.busy:
            return
        if self.active_motion:
            return self.motion.context_menu(x, y)
        if not self.window.assembly.busy and (hit := self.scene.hit(self.viewport, x, y)):
            self.set_selection([hit])
        menu = QMenu(self.viewport)
        other = menu.addMenu("Other Selection…")
        for mode in ("face", "edge", "point"):
            hit = self.viewport.pick(x, y, mode)
            if not hit:
                continue
            try:
                t = self.scene.target(hit)
                shape = resolve_target(t, self.parts)["kind"]
            except (ValueError, KeyError):
                continue
            name = self.history.document.node(t["node"])["name"]
            for choice in {"cylinder": ("axis", "surface"), "sphere": ("center", "surface"),
                           "line": ("line",), "plane": ("plane",)}.get(shape, ("point",)):
                try:
                    resolve_target(dict(t, mode=choice), self.parts)
                except ValueError:
                    continue
                other.addAction(f"{name} · {mode.title()} · {choice.title()}",
                                lambda checked=False, target=dict(t, mode=choice): self._pick(target))
            if shape == "line" and mode == "edge":
                try:
                    resolve_target(dict(t, mode="center"), self.parts)
                    other.addAction(name + " · Center", lambda checked=False, target=dict(t, mode="center"): self._pick(target))
                except ValueError:
                    pass
        if not self.window.assembly.busy:
            menu.addAction(self.window.properties_action)
        menu.exec(self.viewport.mapToGlobal(QPoint(round(x), round(y))))
        menu.deleteLater()

    def deletable(self):
        keys = self.tree.keys()
        return bool(self.window.can_switch() and keys and
                    all(kind in ("node", "constraint") and i != "root" for kind, i in keys))

    def delete_selected(self):
        if not self.deletable():
            return
        doc = self.history.draft()
        ids = [i for _, i in self.tree.keys()]
        doc.remove(ids)
        removed = {c["id"] for c in self.history.document.constraints} - {c["id"] for c in doc.constraints}
        affected = [c["name"] for c in self.history.document.constraints if c["id"] in removed - set(ids)]
        if affected and QMessageBox.question(self.window, "Delete Components",
                "Delete the dependent constraints too?\n" + "\n".join(affected),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            return
        self.commit(doc)

    def destination(self):
        keys = self.tree.keys()
        if len(keys) == 1 and keys[0][0] == "node":
            node = self.history.document.node(keys[0][1])
            return node["id"] if node["kind"] == "Internal" else node["parent"]
        return self.history.active_id

    def new_child(self):
        doc = self.history.draft()
        n = doc.add_node("Internal", self.destination())
        self.commit(doc)
        self.tree.select([("node", n["id"])])

    def copy_component(self):
        from .fileui import _capture_view
        return ProductClipboard.capture(self.history, self.catalog, _capture_view(self))

    def paste(self, ref):
        if isinstance(ref, ProductClipboard):
            try:
                catalog, product = ref.stage(self.catalog, self.history.session.document_id,
                                             self.window.documents.values())
                self._insert([product], catalog=catalog)
            except ValueError as exc:
                self.error(exc)
            return
        uid, path = history_key(ref.history)
        if not path and uid in self.catalog.saved_paths:
            path = self.catalog.saved_paths[uid]
        existing = self.catalog.current.get(path or (uid, path))
        if not existing or history_key(existing.history) != (uid, path):
            self.catalog.register(ref)
        self.catalog.watch(self.window.documents.values())
        self._insert([self.catalog.current.get(path or (uid, path), ref)])

    def _insert(self, references, *, catalog=None):
        draft = self.history.draft()
        parent = self.destination()
        ids = []
        for ref in references:
            h = ref.history
            uid, path = history_key(h)
            base = h.document.name
            names = {n["name"] for n in draft.children(parent)}
            i = 1
            while f"{base}.{i}" in names:
                i += 1
            node = draft.add_node("Product" if hasattr(h.document, "nodes") else "Part",
                                  parent, f"{base}.{i}", path=path, document_id=uid,
                                  revision=h.session.model_revision)
            ids.append(node["id"])
        self._apply_insert(draft, ids, catalog=catalog)

    def _apply_insert(self, draft, ids, *, catalog=None):
        try:
            candidate = (catalog or self.catalog).resolve(draft, self.history.session.document_id)
            for ident in ids:
                reason = candidate.errors.get(ident)
                if reason and (catalog is not None or reason == "Circular Product reference."):
                    raise ValueError(reason)
        except ValueError as exc:
            self.error(exc)
            return
        first = not self.parts
        if self.commit(draft, catalog=catalog):
            self.tree.select([("node", i) for i in ids])
            if first:
                self.viewport.fit()

    def _read(self, paths, callback, *, failed=None):
        w = self.window
        known = self.catalog.known(w.documents.values(), paths)
        w._set_busy(True)
        w.statusBar().showMessage("Reading assembly references…")

        def completed(result, error):
            if error:
                w._set_busy(False)
                self.error(error)
                if failed:
                    failed(str(error))
                return
            self.catalog.accept(*result)
            self.catalog.watch(w.documents.values())
            callback()
        w.kernel.read_components(paths, known, completed)

    def insert(self, paths=None):
        if paths is None:
            from .fileui import DOCUMENT_FILTER
            paths, _ = QFileDialog.getOpenFileNames(self.window, "Insert Existing Component", "", DOCUMENT_FILTER)
        names = [str(Path(path).absolute()) for path in paths]
        if not names:
            return

        def insert_loaded():
            self.window._set_busy(False)
            missing = [self.catalog.failed[p] for p in names if p in self.catalog.failed]
            if missing:
                self.error(missing[0])
                return
            self._insert([self.catalog.current[name] for name in names])
        self._read(names, insert_loaded)

    def relink(self, ident, path=None):
        node = self.history.document.node(ident)
        if path is None:
            from .fileui import PART_FILTER, PRODUCT_FILTER
            path, _ = QFileDialog.getOpenFileName(self.window, "Relink Component", node["path"],
                                                    PART_FILTER if node["kind"] == "Part" else PRODUCT_FILTER)
        if not path:
            return
        name = str(Path(path).absolute())

        def apply():
            self.window._set_busy(False)
            ref = self.catalog.current.get(name)
            if not ref or history_key(ref.history)[0] != node["document_id"]:
                self.error("Choose the original document. The selected file has a different document ID.")
                return
            draft = self.history.draft()
            ids = []
            for other in external_nodes(draft):
                if link_key(other) == link_key(node):
                    other["path"] = name
                    ids.append(other["id"])
            draft.pending = True
            self._apply_insert(draft, ids)
        self._read([name], apply)

    def open_selected_part(self):
        if len(self.selection) == 1:
            node = self.history.document.node(self.selection[0]["node"])
            if node["kind"] == "Part":
                self.open_node(node["id"])
                return True
        return False

    def open_node(self, ident):
        w, h = self.window, self.history
        if not w.can_switch():
            return
        node = h.document.node(ident)
        if node["kind"] == "Internal":
            h.active_id = ident
            self.tree.rebuild()
            self.set_selection([])
            self.update_work_label()
            return
        for key, part in w.documents.items():
            if history_key(part.history) == link_key(node):
                w.benches.callers[key] = self.key
                if w.activate_document(key) and w.active_simulation:
                    w.active_simulation.leave()
                return
        if node["path"]:
            if ident in self.resolved.errors and (ident, ()) not in self.resolved.sources:
                self.relink(ident)
                return
            def opened(ok):
                if ok:
                    w.benches.callers[w.active_key] = self.key
            w.files.open_paths([node["path"]], done=opened)
        elif (ref := self.resolved.sources.get((ident, ()))):
            catalog = self.catalog.branch(ref.history.document) if node["kind"] == "Product" else None
            key = w.add_document(ref.editable(), ref.view, catalog)
            w.benches.callers[key] = self.key

    def update_product(self, done=None):
        w, h = self.window, self.history
        if not w.can_switch():
            if done:
                done("Finish the active operation before updating.")
            return
        draft = h.draft()

        def loaded():
            try:
                result = self.catalog.resolve(draft, h.session.document_id, update=True)
            except ValueError as exc:
                w._set_busy(False)
                self.error(str(exc))
                if done:
                    done(str(exc))
                return
            errors = dict(result.errors)
            for key in result.stale:
                errors.setdefault(key, "Open and update the linked Product first.")
            if errors:
                completed((None, errors), None)
                return
            w.statusBar().showMessage("Solving assembly constraints…")
            w.kernel.solve_assembly(draft, result.parts, completed)

        def completed(result, error):
            w._set_busy(False)
            if error:
                self.error(error)
                if done:
                    done(str(error))
                return
            success, problems = result
            if problems:
                self.errors = problems
                # Keep all poses and applied revisions. Show the new faces at
                # those poses so a broken selection can be replaced in Edit.
                self._repair = True
                self.selection, self.selected_constraint = [], None
                self.warnings, self.dof = {}, {}
                self.refresh()
            else:
                solved, warnings, dof = success
                self._repair = False
                h.commit(solved)
                self.errors, self.warnings, self.dof = {}, warnings, dof
                self.selection, self.selected_constraint = [], None
                self.refresh()
            w._prompt()
            if done:
                done(str(next(iter(problems.values()))) if problems else None)

        self._read([n["path"] for n in external_nodes(draft) if n["path"]], loaded, failed=done)

    def properties(self):
        doc = self.history.document
        if self.selected_constraint:
            self.window.assembly.edit(self.selected_constraint)
            return
        keys = self.tree.keys()
        ident = self.selection[0]["node"] if self.selection else "root"
        if keys and keys[0][0] == "node":
            ident = keys[0][1]
        node = doc.node(ident)
        pose = node["pose"]
        details = [node["name"], node["path"] or "Internal Product" if node["kind"] == "Internal"
                   else node["path"] or "Unsaved component", node["document_id"],
                   "Position (mm)   " + ", ".join(f"{v:.5g}" for v in pose[:3]),
                   "Rotation (xyzw)   " + ", ".join(f"{v:.5g}" for v in pose[3:]),
                   "Visible" if node["visible"] else "Hidden"]
        if ident in self.dof:
            details.append(f"Degrees of freedom   {self.dof[ident]}")
        details.append(self.errors.get(ident) or self.warnings.get(ident) or
                       ("Update required" if ident in self.stale or doc.pending else "Updated"))
        box = QMessageBox(self.window)
        box.setWindowTitle("Properties")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("\n".join(filter(None, details)))
        box.exec()
