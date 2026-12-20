"""A single transactional entry point for the console and Model chat."""

from dataclasses import dataclass
from html import escape
import re

from PySide6.QtCore import QObject, Signal, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QToolButton, QVBoxLayout,
)

from .document import History, PartDocument
from .fileui import PART_FILTER
from .scriptmodel import summary


def _selection(w):
    if w.part_selection.items:
        items = w.part_selection.capture()
        if len(items) != len(w.part_selection.items):
            raise ValueError("The selection contains an ambiguous reference. Select a different element.")
        return items
    return tuple((key, None, None) for key in w.part_tree.keys()
                 if key[0] in ("sketch", "body", "feature", "plane"))


def _stamp(w):
    if not w.history:
        return None
    h = w.history
    return (w.active_key, h.session.document_id, h.session.save_revision, h.revision, w.active_body_id)


def _model_error(document, message):
    """An error may be included in a later Fix request. Keep custom labels local."""
    if document is None:
        return message
    labels = {}
    for prefix, items in (("k", document.sketches), ("f", document.features), ("b", document.bodies)):
        for item in items:
            name = item["name"]
            if name and not re.fullmatch(r"(?:Sketch|Pad|Pocket|Shaft|Groove|EdgeFillet|Chamfer|Body)\.\d+", name):
                labels[name] = prefix + str(item["id"])
    for name in sorted(labels, key=len, reverse=True):
        message = message.replace(name, labels[name])
    return message


def _message(report):
    lines = ["Updated   " + ", ".join(report["affected"])]
    lines.extend("✓  " + check for check in report["checks"])
    if report.get("solved"):
        lines.append(f"Remaining sketch degrees of freedom   {report['dof']}")
    lines.extend("Assumption   " + s for s in report.get("defaults", ()))
    lines.extend("Check   " + s for s in report["unverified"])
    return "\n".join(lines)


@dataclass
class _Task:
    target: str
    stamp: tuple | None
    selection: tuple
    owner: int
    console: object = None
    source: dict | None = None
    document: object = None
    running: bool = False


class _Preview(QDialog):
    def __init__(self, parent, draft, snapshot, owner, text):
        super().__init__(parent)
        from .cadview import CADViewport, to_world
        from .sketch import materialize, samples
        from .viewdata import assemble_snapshot
        import numpy as np
        self.setWindowTitle("Review model changes")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(880, 530)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Rotate the preview to check the changes before applying them."))
        row = QHBoxLayout()
        layout.addLayout(row, 1)
        self.view = CADViewport(self)
        self.view.show_snapshot(assemble_snapshot(snapshot, set(snapshot["bodies"]) - {owner}))
        used = {f.get("sketch_id") for f in draft.features}
        paths = []
        for item in draft.sketches:
            sid = item["id"]
            if sid in used or item["body_id"] != owner:
                continue
            frame = snapshot["frames"][sid]
            for e in materialize(snapshot.get("resolved_sketches", {}).get(sid, item)):
                path = to_world(frame, samples(e))
                paths.append(path)
                self.view.polyline(path)
        if paths:
            if self.view.data is not None:
                paths.append(self.view.data.points)
            points = np.vstack(paths)
            self.view.region_bounds = np.stack([points.min(axis=0), points.max(axis=0)], axis=1).ravel()
        self.view.set_view("iso")
        row.addWidget(self.view, 3)
        self.details = QPlainTextEdit(readOnly=True)
        self.details.setPlainText(text)
        row.addWidget(self.details, 2)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.finished.connect(lambda: self.view.dispose())


class ModelBridge(QObject):
    changed = Signal()
    finished = Signal(bool, str)
    stop_requested = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.task = self.console = self.preview = None
        self._last_target = None
        self.stop_button = QToolButton(window)
        self.stop_button.setText("Stop")
        self.stop_button.setToolTip("Stop modeling")
        self.stop_button.clicked.connect(self.request_stop)
        window.statusBar().addPermanentWidget(self.stop_button)
        self.stop_button.hide()
        self.timeout = QTimer(self, singleShot=True, interval=120000)
        self.timeout.timeout.connect(self._timeout)

    def _key(self):
        w = self.window
        return f"{w.active_key}-{w.history.session.document_id}" if w.history else None

    def revision(self):
        w = self.window
        return (_stamp(w), _selection(w)) if w.history else None

    def targets(self):
        targets = [("new", "New Part")]
        if self.window.history:
            targets.append((self._key(), self.window.manager.active.name))
        return targets

    def context(self, key):
        if key == "new":
            return dict(target="new", units="mm, deg", body="b0", selection=[])
        w = self.window
        if not key or key != self._key():
            raise ValueError("Choose the active Part again.")
        try:
            return summary(w.history.document, w._work_snapshot(), w.active_body_id, _selection(w))
        except (KeyError, IndexError, StopIteration, TypeError, ValueError) as exc:
            raise ValueError("Cannot identify the selection. Choose a unique element and retry.") from exc

    def begin(self, key, *, console=None, source=None):
        w = self.window
        if self.task or not w.can_switch():
            raise ValueError("Finish the current command before starting a modeling operation.")
        if key != "new" and (not key or key != self._key()):
            raise ValueError("Choose the current Part or New Part.")
        owner = 0 if key == "new" else w.active_body_id
        if source:
            from .codehistory import sources
            current = next((s for s in sources(w.history) if s["source_id"] == source["source_id"]), None)
            if not current or current["version"] != source["version"] or current["status"] == "Out of Sync":
                raise ValueError("The source has changed. Reopen it from Properties or copy to a new Part.")
            source = current
            members = {b["id"] for b in source["bindings"]}
            doc = w.history.document
            owners = {s["body_id"] for s in (*doc.sketches, *doc.features) if s["id"] in members}
            if len(owners) != 1:
                raise ValueError("This source no longer belongs to one body.")
            owner = owners.pop()
        selection = () if key == "new" or source else _selection(w)
        self.task = _Task(key, _stamp(w), selection, owner, console, source)
        self._last_target = key
        if w.history:
            w.tree.setEnabled(False)
        w._set_busy(True)
        self.stop_button.show()
        w.statusBar().showMessage("Checking code…" if console else "Waiting for WATCAD AI…")

    def release(self):
        if not self.task:
            return
        w = self.window
        self.timeout.stop()
        stamp = self.task.stamp
        self.task = None
        self.stop_button.hide()
        # Creating a new Part switches workspaces before releasing the command.
        if stamp and stamp[0] in w.documents:
            w.documents[stamp[0]].tree.setEnabled(True)
        if w.busy and not w.files.active and w.kernel.callback is None:
            w._set_busy(False)
            w._prompt()
        self.changed.emit()

    def _finish(self, ok, message):
        if not self.task:
            return
        console = self.task.console
        if not ok and not console:
            message = _model_error(self.task.document, message)
        self.release()
        if console:
            console.completed(ok, message)
        else:
            self.finished.emit(ok, message)

    def request_stop(self):
        if self.task and not self.task.console:
            self.stop_requested.emit()
        if self.task:
            self.stop()

    def stop(self):
        task = self.task
        if not task:
            return
        if task.running:
            # Stop a long native computation as well as dropping its callback.
            # The worker restarts lazily, with geometry restored on demand.
            self.window.kernel.close()
        self.release()
        if self.preview:
            preview, self.preview = self.preview, None
            preview.reject()
        if task.console:
            task.console.completed(False, "Stopped. The part was not changed.")

    def _timeout(self):
        if self.task and self.task.running:
            self.window.kernel.close()
            self._finish(False, "The modeling calculation timed out. The original Part was kept.")

    def run(self, code, requirements, defaults, *, prompt=""):
        task = self.task
        if not task or task.running or self.preview:
            raise ValueError("Start a new modeling request.")
        w = self.window
        if task.stamp != _stamp(w):
            self._finish(False, "The target changed. Review your selection and send a new instruction.")
            return
        new = task.target == "new"
        try:
            if not new and not task.source and task.selection != _selection(w):
                raise ValueError("The selection changed. Review the target and try again.")
            intent = None if task.console else dict(prompt=prompt, requirements=requirements,
                                                    selection=self.context(task.target)["selection"])
            task.document = PartDocument(name=w.manager.next_name()) if new else w.history.draft()
            rebuild = None
            if task.source:
                rebuild = {k: task.source[k] for k in ("code", "bindings")}
            task.running = True
            self.timeout.start()
            w.statusBar().showMessage("Building and verifying geometry…")
            w.kernel.script(task.document, code, lambda value, error: self._result(task, code, defaults, value, error),
                            new=new, body_id=task.owner, selection=task.selection, rebuild=rebuild, intent=intent)
        except (ValueError, KeyError, TypeError) as exc:
            self._finish(False, str(exc))

    def _result(self, task, code, defaults, value, error):
        if self.task is not task:
            return
        self.timeout.stop()
        task.running = False
        if error or value is None:
            self._finish(False, str(error or "No result from the modeling worker."))
            return
        draft, snapshot, bindings, report, initial = value
        report["defaults"] = defaults
        source = dict(code=code, origin="python" if task.console else "ai", bindings=bindings, source_id=None)
        if task.source:
            source.update(source_id=task.source["source_id"], version=task.source["version"],
                          changed=report.get("changed", []))
        result_text = _message(report)
        w = self.window

        def apply():
            if self.task is not task:
                return
            if task.stamp != _stamp(w) or (task.target != "new" and task.target != self._key()):
                self._finish(False, "The target changed. Run again on the intended Part.")
                return
            try:
                new = task.target == "new"
                h = History(task.document, initial) if new else w.history
                h.commit(draft, snapshot, source=source)
            except (KeyError, ValueError, TypeError, RuntimeError) as exc:
                self._finish(False, f"Could not commit the result. {exc}")
                return
            if new:
                w.add_document(h)
            else:
                h.hidden_bodies.discard(task.owner)
                w._show_document()
                if h.undo_stack[-1][1]["mesh"] is None:
                    w.viewport.fit()
            self._finish(True, result_text)

        if task.source or report["unverified"]:
            details = result_text
            if task.source:
                details += "\n\n" + _diff(task.source, code, w.history.document, draft)
            if not task.console:
                details += "\n\n" + code
            self.preview = _Preview(w, draft, snapshot, task.owner, details)

            def complete(accepted):
                if self.task is task:
                    self.preview = None
                    if accepted:
                        apply()
                    else:
                        self._finish(False, "Preview canceled. The Part was not changed.")
            self.preview.finished.connect(complete)
            self.preview.open()
        else:
            apply()

    def file_action(self, action, name=""):
        w = self.window
        def complete(ok):
            self.changed.emit()
            self.finished.emit(ok, ("Part opened." if action == "open" else "Part saved.") if ok
                               else "File operation canceled or failed. Check the workbench for details.")
        if not w.can_switch():
            complete(False)
        elif action == "open":
            path, _ = QFileDialog.getOpenFileName(w, "Open Part", "", PART_FILTER)
            w.files.open_paths([path] if path else [], done=complete)
        elif action not in ("save", "save_as") or not w.history or self._last_target != self._key():
            self.finished.emit(False, "Select the current Part before saving.")
        else:
            session = w.history.session
            if action == "save" and session.path:
                buttons = QMessageBox.StandardButton
                answer = QMessageBox.question(w, "Overwrite Part",
                                              f"Save changes to “{escape(session.path.name)}”?",
                                              buttons.Save | buttons.Cancel, buttons.Cancel)
                if answer != buttons.Save:
                    complete(False)
                    return
            suggested = None
            if name and re.fullmatch(r"[\w][\w .()-]{0,95}", name):
                suggested = name if name.lower().endswith(".watpart") else name + ".watPart"
            w.files.save(save_as=action == "save_as", suggested_name=suggested, done=complete)

    def show_console(self, source=None, *, rebuild=False):
        from .codeconsole import PythonConsole
        if not self.console:
            self.console = PythonConsole(self.window, self)
        if source and not self.console.load(source, rebuild):
            return
        self.console.sync()
        self.console.show()
        self.console.raise_()
        self.console.activateWindow()


def _diff(source, code, before, after):
    from difflib import unified_diff
    ids = {b["id"] for b in source["bindings"]}
    changes = []
    for a, b in zip(before.features + before.sketches, after.features + after.sketches):
        if a["id"] in ids:
            for field in ("length", "radius", "angle", "length1", "length2"):
                if a.get(field) != b.get(field):
                    changes.append(f"{a['name']} {field}  {a[field]:g} → {b[field]:g}")
            dims = {c["id"]: c.get("value") for c in a.get("constraints", ())}
            for c in b.get("constraints", ()):
                if c["id"] in dims and dims[c["id"]] != c.get("value"):
                    changes.append(f"{a['name']} {c['kind']}  {dims[c['id']]:g} → {c['value']:g}")
    lines = ["Model changes", *changes, ""] if changes else []
    if source.get("changes"):
        lines.extend(["Earlier edits to this model", *source["changes"], ""])
    lines.append("Code changes")
    diff = unified_diff(source["code"].splitlines(), code.splitlines(), lineterm="", n=0)
    for line in list(diff)[2:]:
        if line.startswith(("+", "-")):
            lines.append(f"{line[0]}  {line[1:]}")
    return "\n".join(lines)
