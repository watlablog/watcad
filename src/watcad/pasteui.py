"""Clipboard commands shared by Part Design and Assembly Design."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QMessageBox, QRadioButton, QVBoxLayout,
)

from .repairui import RepairDialog

_CURRENT_SELECTION = object()


def _label(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class PasteSpecial(QDialog):
    def __init__(self, window, clipboard):
        super().__init__(window)
        self.setWindowTitle("Paste Special")
        self.setMinimumWidth(360)
        layout = QVBoxLayout(self)
        layout.addWidget(_label("Source   " + ", ".join(b["name"] for b in clipboard.bodies)))
        layout.addWidget(_label("Destination   " + window.history.document.name))
        self.history = QRadioButton("With History")
        self.history.setChecked(True)
        self.result = QRadioButton("As Result")
        self.result.setEnabled(clipboard.can_result)
        for button, detail in (
            (self.history, "Keep the sketches, constraints and editable features."),
            (self.result, "Create independent solids without the original history."
             if clipboard.can_result else "Every copied body needs a valid result solid."),
        ):
            layout.addSpacing(8)
            layout.addWidget(button)
            label = _label(detail)
            label.setIndent(22)
            label.setEnabled(button.isEnabled())
            layout.addWidget(label)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        paste = actions.addButton("Paste", QDialogButtonBox.ButtonRole.AcceptRole)
        paste.setDefault(True)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)


class BodyCommands:
    def __init__(self, window, menu):
        self.window = window
        self.clipboard = self.source = self.component = None
        self.script_clip = None
        self.dialog = None
        self.elements = self.workflow = None
        self.copy_action = window._action("Copy", self.copy, QKeySequence.StandardKey.Copy)
        self.paste_action = window._action("Paste", self.paste, QKeySequence.StandardKey.Paste)
        self.special_action = window._action("Paste Special...", lambda: self.paste(special=True))
        menu.addSeparator()
        for action in (self.copy_action, self.paste_action, self.special_action):
            action.setAutoRepeat(False)
            menu.addAction(action)
        menu.addSeparator()

    def _selection(self):
        w = self.window
        if not w.can_switch() or not w.history or w.active_product or w.part_tree.linked:
            return ()
        keys = w.part_tree.keys()
        if not keys or any(k != "body" for k, i in keys):
            return ()
        ids = {i for k, i in keys}
        selected = tuple(b["id"] for b in w.history.document.bodies if b["id"] in ids and "pending" not in b)
        return selected if len(selected) == len(ids) else ()

    def _root(self):
        w = self.window
        if w.active_product:
            return w.can_switch() and w.active_product.tree.keys() == [("node", "root")]
        return (w.history and w.can_switch() and not w.part_tree.linked
                and list(w.part_tree.keys()) == [("part", None)])

    def _element_keys(self):
        w = self.window
        if not w.history or not w.can_switch() or w.active_product or w.part_tree.linked:
            return ()
        keys = w.part_tree.keys()
        allowed = {"feature", "sketch", "group", "geometry", "plane", "measure", "measures", "body"}
        if (not keys or all(k == "body" for k, _ in keys)
                or any(k not in allowed or k == "body" and "pending" in w.history.document.body(i)
                       for k, i in keys)):
            return ()
        if ("measures", None) in keys:
            keys.remove(("measures", None))
            keys.extend(("measure", m["id"]) for m in w.history.document.measures)
        return tuple(dict.fromkeys(keys))

    def refresh(self):
        if self.window.active_motion:
            for action in (self.copy_action, self.paste_action, self.special_action):
                action.setEnabled(False)
            return
        self._refresh_cad()
        if scripts := vars(self.window).get("scripts"):
            scripts.refresh_clipboard(self)
        if reports := vars(self.window).get("reports"):
            reports.refresh_clipboard(self)

    def _refresh_cad(self):
        if self.window.active_simulation:
            for action in (self.copy_action, self.paste_action, self.special_action):
                action.setEnabled(False)
            return
        if self.window.active_product:
            self.copy_action.setEnabled(self._root())
            self.paste_action.setEnabled(bool(self.component and self.window.can_switch()))
            self.special_action.setEnabled(False)
            return
        self.copy_action.setEnabled(bool(self._selection() or self._root() or self._element_keys()))
        available = bool((self.clipboard or self.elements) and self.window.history and self.window.can_switch())
        self.paste_action.setEnabled(available)
        self.special_action.setEnabled(available and self.clipboard is not None)

    def _source_key(self):
        # A Finder duplicate can share a document UUID. A Save As can also
        # keep the same workspace while changing the part identity.
        return self.window.active_key, self.window.history.session.document_id

    def _run(self, action, message, done, **options):
        w = self.window
        source = self._source_key()
        w.preselection.clear()
        w.viewport.cancel_navigation()
        w._set_busy(True)
        w.statusBar().showMessage(message)

        def completed(result, error):
            if not w.history or self._source_key() != source:
                return
            w._set_busy(False)
            if error:
                w.rebuild_warning.display(str(error), error=True, reopen=True)
                w._prompt()
                return
            done(*result)

        w.kernel.body_job(action, w.history.draft(), completed, **options)

    def copy(self):
        if self.window.active_motion:
            return
        if reports := vars(self.window).get("reports"):
            if reports.selected():
                return reports.copy()
            reports.clip = None
        if (scripts := vars(self.window).get("scripts")) and scripts.selected():
            return scripts.copy(self)
        if self._root():
            product = self.window.active_product
            if product:
                try:
                    self.component = product.copy_component()
                except ValueError as exc:
                    product.error(str(exc))
                    return
            else:
                from .productlinks import Reference
                self.component = Reference.capture(self.window.history)
            self.script_clip = self.clipboard = self.source = self.elements = None
            self.refresh()
            message = ("Product copied. Paste into another Product to place an instance." if product
                       else "Part copied. Paste into a Product to place an instance.")
            self.window.statusBar().showMessage(message)
            return
        if keys := self._element_keys():
            from .elementcopy import capture
            w = self.window
            try:
                clip = capture(w.history.document, w.history.snapshot, keys)
            except (ValueError, RuntimeError) as error:
                w.rebuild_warning.display(str(error), error=True, reopen=True)
                return
            if clip.keys and all(k == "body" for k, i in clip.keys):
                self._copy_bodies(tuple(i for k, i in clip.keys))
                return
            self.script_clip = self.clipboard = self.component = None
            self.elements, self.source = clip, self._source_key()
            self.refresh()
            count = len(clip.keys)
            w.statusBar().showMessage(f"Copied {count} element{'s' if count != 1 else ''}. Select a destination and paste.")
            return
        self._copy_bodies(self._selection())

    def _copy_bodies(self, ids):
        if not ids:
            return
        w = self.window
        solids = tuple(i for i in ids if w.history.snapshot["bodies"][i]["metrics"])

        def copied(clipboard, warning):
            self.script_clip = self.component = self.elements = None
            self.clipboard, self.source = clipboard, self._source_key()
            self.refresh()
            if warning:
                w.rebuild_warning.display(f"Only With History is available. {warning}", reopen=True)
            w.statusBar().showMessage(f"Copied {len(ids)} {'body' if len(ids) == 1 else 'bodies'}. "
                                      "Paste with history or right-click a destination for Paste...")

        self._run("copy", "Copying bodies…", copied, ids=ids, solids=solids)

    def _anchor(self):
        w = self.window
        item = w.tree.currentItem()
        if w.part_tree.linked or not item or not item.isSelected():
            return None
        while item:
            kind, key = item.data(0, Qt.ItemDataRole.UserRole)
            if kind == "body":
                return key
            item = item.parent()
        return None

    def _confirm(self, same_part):
        details = "<br>".join(escape(s) for s in self.clipboard.issues[:10])
        if len(self.clipboard.issues) > 10:
            details += f"<br>… and {len(self.clipboard.issues) - 10} more"
        reason = ("Some references are outside the copied bodies." if same_part else
                  "The copied history is missing references from another part.")
        choice = ("No keeps available links and marks missing references as errors." if same_part else
                  "No pastes the affected bodies with errors for manual repair.")
        buttons = QMessageBox.StandardButton
        return QMessageBox.question(
            self.window, "Repair References",
            f"<p>{reason}</p><p>{details}</p><p>Automatically repair these references?</p>"
            f"<p>Yes fixes them at their copied positions. {choice}</p>",
            buttons.Yes | buttons.No | buttons.Cancel, buttons.Yes)

    def paste(self, *, special=False, anchor=_CURRENT_SELECTION):
        w = self.window
        if w.active_motion:
            return
        if (reports := vars(w).get("reports")) and reports.clip:
            if not special:
                reports.paste()
            return
        if self.script_clip:
            if not special:
                w.scripts.paste(self.script_clip)
            return
        if w.active_product:
            if not special and w.can_switch() and self.component:
                w.active_product.paste(self.component)
            return
        if not w.history or not w.can_switch():
            return
        if self.elements:
            from .elementpaste import paste_elements
            try:
                paste_elements(w, self.elements, self.source == self._source_key())
            except (ValueError, RuntimeError, StopIteration) as exc:
                w.rebuild_warning.display(str(exc) or "Select a compatible destination.", error=True, reopen=True)
            return
        if not self.clipboard:
            return
        after = self._anchor() if anchor is _CURRENT_SELECTION else anchor
        mode = "history"
        if special:
            dialog = PasteSpecial(w, self.clipboard)
            accepted = dialog.exec()
            mode = "result" if dialog.result.isChecked() else "history"
            dialog.deleteLater()
            if not accepted:
                return
        same = self.source == self._source_key()
        isolate = False
        if mode == "history" and self.clipboard.issues:
            answer = self._confirm(same)
            if answer not in (QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No):
                return
            isolate = answer == QMessageBox.StandardButton.Yes

        def pasted(draft, snapshot, ids):
            failed = [draft.body(i)["name"] for i in ids if "pending" in draft.body(i)]
            usable = [i for i in ids if "pending" not in draft.body(i)]
            first_solid = not w.visible_snapshot["mesh"] and not w.history.document.sketches
            w.history.commit(draft, snapshot, activate=usable[-1] if usable else None)
            w._show_document()
            if first_solid and w.visible_snapshot["mesh"]:
                w.viewport.fit()
            self.select(ids)
            if failed:
                w.rebuild_warning.display(f"{', '.join(failed)} — Unresolved history. "
                                          "Open Repair References to review the errors.", error=True, reopen=True)
            elif isolate:
                count = len(self.clipboard.issues)
                w.rebuild_warning.display(f"Isolated {count} external reference{'s' if count != 1 else ''}. "
                                          "The copied bodies are independent.", reopen=True)

        self._run("paste", "Pasting bodies…", pasted, clipboard=self.clipboard, after=after,
                  mode=mode, isolate=isolate, same_part=same)

    def select(self, ids):
        self.window.part_tree.select_keys([("body", i) for i in ids])

    def repair(self, body_id, slot=None):
        w = self.window
        if not w.history or not w.can_switch():
            return
        w.preselection.clear()
        w.viewport.cancel_navigation()
        dialog = RepairDialog(w, body_id, slot)
        self.dialog = dialog
        w.state = "Repairing"
        w._set_busy(False)

        def finished(accepted):
            if self.dialog is not dialog:
                return
            if w.busy:
                w.kernel.cancel()
            self.dialog = None
            w.state = "Idle"
            w.busy = False
            w._show_document()
            self.select([body_id])
            dialog.deleteLater()

        dialog.finished.connect(finished)
        w._place_panel(dialog)
        dialog.start()
