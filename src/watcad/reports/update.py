"""Explicit, sequential owner updates. Neither opening nor rendering a report runs code."""
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from weakref import WeakKeyDictionary

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHeaderView, QLabel, QPlainTextEdit, QProgressBar,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from ..assemblyicons import icon
from ..chrome import UPDATE_ROLE
from ..pyscript.environment import WorkingFolder
from ..pyscript.snapshot import case_id
from .references import Resolver


@dataclass(frozen=True)
class Job:
    kind: str
    uid: str
    name: str
    status: str

    @property
    def pending(self):
        return self.status.lower() != "up to date"


def _target(doc, key):
    """Normalize tree aliases. A local request never traverses to an upstream job."""
    kind, uid = key[:2]
    if kind == "mesh":
        return "spec", next(c["mesh_id"] for c in doc.cases if c["id"] == key[2])
    if kind in ("results", "field"):
        return "case", key[2]
    return {"quality": "spec", "script_output": "script"}.get(kind, kind), uid


def jobs(doc, states, *, key=None, assembly_status=None, editors=(), pages=()):
    target = _target(doc, key) if key else None
    scripts = {e.binding.uid: e.keep.isChecked() for e in editors}
    reports = {p.uid: p for p in pages if p.uid and p.pending}

    def include(kind, uid):
        return not target or target == (kind, uid)

    if assembly_status and not target:
        yield Job("product", "", doc.name, assembly_status)
    for spec in getattr(doc, "specs", ()):
        if include("spec", spec["id"]):
            yield Job("spec", spec["id"], spec["name"], doc.mesh_status(spec["id"]))
    if not getattr(doc, "is_motion", False):
        for c in getattr(doc, "cases", ()):
            if include("case", c["id"]):
                yield Job("case", c["id"], c["name"], doc.status(c))
    for item in doc.scripts.items.values():
        if (item.kind == "script" and include("script", item.uid)
                and (target or scripts.get(item.uid, item.keep_results))):
            yield Job("script", item.uid, item.name, states.get(item.uid, "Not Executed"))
    for view in doc.reports.captures.values():
        if include("capture", view.uid):
            yield Job("capture", view.uid, view.name, states.get(view.uid, "Update Required"))
    for item in doc.reports.items.values():
        if item.kind == "document" and include("markdown_document", item.uid):
            page = reports.get(item.uid)
            library = page.library() if page else doc.reports
            state = Resolver(library, page.draft() if page else item, doc.scripts, states).status()
            yield Job("markdown_document", item.uid, item.name, state)


_LABELS = dict(product="Assembly", spec="Mesh", case="Study", script="Python Script",
               capture="Capture View", markdown_document="Markdown")


def _label(text):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setText(text)
    return label


class _Selection(QDialog):
    """First select work, then ask separately about Python execution."""
    def __init__(self, parent, title, tasks):
        super().__init__(parent)
        self.setWindowTitle("Global Update")
        self.resize(630, 400)
        layout = QVBoxLayout(self)
        layout.addWidget(_label(title + "\nChoose what to update. Python requires a separate Run Once review."))
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(["Item", "Type", "Status"])
        self.list.header().setSectionResizeMode(0, QHeaderView.Stretch)
        layout.addWidget(self.list)
        self.rows = []
        for job in tasks:
            row = QTreeWidgetItem(self.list, [job.name, _LABELS[job.kind], job.status])
            row.setCheckState(0, Qt.Checked if job.pending else Qt.Unchecked)
            self.rows.append((row, job))
        self.list.resizeColumnToContents(1)
        self.list.setColumnWidth(2, 165)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.addButton("Update Selected", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose(self):
        return [job for row, job in self.rows if row.checkState(0) == Qt.Checked] if self.exec() else []


@dataclass
class _Request:
    owner: object
    uid: str
    name: str
    source: str
    folder: Path
    refs: tuple
    keep: bool
    used: bool = False

    def consume(self, editor, source, folder, owner, refs):
        """One use only, including refused attempts. Never authorize a different buffer."""
        if self.used:
            return False
        self.used = True
        return bool(owner is self.owner and editor.binding and editor.binding.owner is owner
                    and editor.binding.uid == self.uid and source == self.source and refs == self.refs
                    and folder == self.folder and editor.keep.isChecked() == self.keep)


class _Review(QDialog):
    def __init__(self, parent, title, requests):
        super().__init__(parent)
        self.setWindowTitle("Run Python Scripts?")
        self.resize(720, 650)
        layout = QVBoxLayout(self)
        layout.addWidget(_label(
            f"{title}  ·  Python {sys.version.split()[0]}\n{sys.executable}\n\n"
            "Check only scripts you trust. Each full run applies the reviewed code to its owner. "
            "Python runs with your permissions. It can overwrite files, access the network or "
            "start other programs. Stop cannot undo those actions."))
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setHeaderLabels(["Run Once", "Working Folder"])
        self.list.setColumnWidth(0, 200)
        layout.addWidget(self.list, 1)
        self.viewer = QPlainTextEdit(readOnly=True)
        self.viewer.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(self.viewer, 3)
        self.rows = []
        for req in requests:
            row = QTreeWidgetItem(self.list, [req.name, str(req.folder)])
            row.setCheckState(0, Qt.Unchecked)
            self.rows.append((row, req))
        self.list.currentItemChanged.connect(self._show)
        self.list.setCurrentItem(self.rows[0][0])
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.run = buttons.addButton("Run Once", QDialogButtonBox.AcceptRole)
        self.run.setEnabled(False)
        self.list.itemChanged.connect(lambda: self.run.setEnabled(bool(self.checked())))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _show(self, row):
        if row:
            req = self.rows[self.list.indexOfTopLevelItem(row)][1]
            lines = [f"# {req.name}", f"# Working Folder: {req.folder}"]
            lines.extend(f"# {r.alias} → {r.key}" + (f" @ {r.document}" if r.document else "")
                         + (" (numerical)" if r.numerical else "") for r in req.refs)
            self.viewer.setPlainText("\n".join(lines) + "\n\n" + req.source)

    def checked(self):
        return {req.uid: req for row, req in self.rows if row.checkState(0) == Qt.Checked}

    def review(self):
        return self.checked() if self.exec() else {}


class _Progress(QDialog):
    def __init__(self, controller, size):
        super().__init__(controller.w)
        self.controller = controller
        self.setWindowTitle("Update")
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumWidth(390)
        layout = QVBoxLayout(self)
        self.label = _label("Preparing…")
        self.progress = QProgressBar()
        self.progress.setRange(0, size)
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(self.reject)
        for widget in (self.label, self.progress, self.stop):
            layout.addWidget(widget)

    def reject(self):
        self.stop.setEnabled(False)
        self.label.setText("Stopping…")
        self.controller.stop()


def _assembly_status(doc, ws):
    if hasattr(doc, "nodes"):
        return "Error" if ws.errors else "Update Required" if doc.pending or ws.stale else "Up to date"


class UpdateController:
    def __init__(self, reports):
        self.r, self.w = reports, reports.w
        self.running = False
        self._errors = WeakKeyDictionary()

    def failures(self, owner):
        errors = self._errors.get(owner, {})
        doc = self.r.document(owner)
        for uid, previous in list(errors.items()):
            if previous is not (doc.scripts.items.get(uid) or doc.reports.captures.get(uid)):
                errors.pop(uid)
        states = dict.fromkeys(errors, "Error")
        if self.running and owner is self.owner and self.current and self.current.kind in ("capture", "script"):
            states[self.current.uid] = "Running"
        return states

    def failures_for(self, doc):
        if self.running and self.r.document(self.owner) is doc:
            return self.failures(self.owner)
        for owner in self._errors:
            if self.r.document(owner) is doc:
                return self.failures(owner)
        return {}

    def script_finished(self, page, status):
        binding = page.binding
        owner, uid = binding.owner, binding.uid
        if not self.r.workspace(owner):
            return
        if status in ("Failed", "Crashed"):
            self._errors.setdefault(owner, {})[uid] = self.r.document(owner).scripts.items.get(uid)
        elif status == "Completed":
            self._errors.get(owner, {}).pop(uid, None)
        self.r.debounce.start()

    def sync(self):
        """Reuse existing tree badges. No report rendering or FEM data loading on UI refresh."""
        w, owner = self.w, self.r.owner
        if not getattr(w, "benches", None):
            return
        action, button = w.benches.update_action, w.assembly.update_button
        visible = self.r.editable(owner) and not getattr(w, "active_motion", None)
        action.setVisible(visible)
        button.setVisible(visible)
        if not visible:
            return
        enabled = not self.running and w.can_switch() and not w.scripts.running_editor
        action.setEnabled(enabled)
        button.setEnabled(enabled)
        doc, ws = self.r.document(owner), self.r.workspace(owner)
        status = _assembly_status(doc, ws)
        pending = status == "Update Required"
        error = status == "Error"
        _, rows = w.scripts.widgets(owner)
        for key, row in rows.items():
            if key[0] not in ("spec", "case", "capture", "markdown_document", "script"):
                continue
            if state := row.data(0, UPDATE_ROLE):
                pending |= state.lower() != "up to date"
                error |= state in ("Failed", "Error", "Missing Asset", "Broken Reference")
        button.setIcon(icon("Pending" if pending or error else "Update", error=error))
        button.setAccessibleName("Global Update")
        button.setToolTip("Global Update")
        button.setStatusTip("Update the active document. Python requires explicit Run Once approval.")

    def start(self):
        self._begin(None)

    def local(self, key):
        self._begin(key)

    def _begin(self, key):
        owner = self.r.owner
        w = self.w
        if self.running or not self.r.editable(owner) or not w.can_switch() or w.scripts.running_editor:
            w.statusBar().showMessage("Finish the current operation before updating.", 5000)
            return
        doc, ws = self.r.document(owner), self.r.workspace(owner)
        # A report tab can be opened while its Part is still in Design. Plan
        # the same mesh and study changes that entering Simulation will expose.
        if hasattr(doc, "cases") and ws.simulation and not ws.simulation.active:
            from ..pyscript.simulation import _current
            doc = _current(doc, ws.history)
        tasks = list(jobs(doc, self.r.states(owner), key=key, assembly_status=_assembly_status(doc, ws),
                          editors=w.scripts.editors_for(owner), pages=self.r.editors(owner)))
        if not tasks:
            w.statusBar().showMessage("Nothing to update in this document.", 5000)
            return
        assembly_only = len(tasks) == 1 and tasks[0].kind == "product"
        if not key and not assembly_only:
            selection = _Selection(w, self.r.title(owner), tasks)
            tasks = selection.choose()
            selection.deleteLater()
            if not tasks:
                return
        self.owner = owner
        self.ws = ws
        self.local_only = bool(key)
        self.folders = {}
        self.approved = {}
        self.pending = tasks
        self.finished = 0
        self.failed = set()
        self.messages = []
        self.interrupt = self.current = None
        self.stopped = False
        self.previous = self.r.active_editor
        self.running = True
        try:
            if not self._authorize():
                self._finish(cancelled=True)
                return
            if (self.stopped or self.r.owner is not owner or not w.can_switch()
                    or self.previous and not self.r.activate_owner(owner)):
                self._finish(cancelled=True)
                return
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            self.messages.append(str(exc))
            self._finish(cancelled=True)
            return
        if assembly_only and not self.previous:
            # Preserve the original one-click Assembly workflow and diagnostics.
            self.running = False
            self.owner = self.ws = self.previous = None
            ws.update_product()
            return
        self.progress = _Progress(self, len(self.pending))
        self.progress.show()
        self.sync()
        self._next()

    def _request(self, uid):
        editor = next((e for e in self.w.scripts.editors_for(self.owner) if e.binding.uid == uid), None)
        if editor:
            editor.refresh_folder()
            return _Request(self.owner, uid, editor.script_name, editor.code.toPlainText(),
                            editor.folder, editor.references.items, editor.keep.isChecked())
        b = self.w.scripts._binding(self.owner, uid)
        if uid not in self.folders:
            self.folders[uid] = WorkingFolder()
        return _Request(self.owner, uid, b.name, b.source, self.folders[uid].current(b.path),
                        b.references, b.keep_results)

    def _review(self, requests):
        review = _Review(self.w, self.r.title(self.owner), requests)
        try:
            return review.review()
        finally:
            review.deleteLater()

    def _authorize(self):
        requests = [self._request(job.uid) for job in self.pending if job.kind == "script"]
        if requests:
            self.approved = self._review(requests)
            if not self.approved:
                return False
            self.pending = [job for job in self.pending if job.kind != "script" or job.uid in self.approved]
        return True

    def stop(self):
        self.stopped = True
        if self.interrupt:
            self.interrupt()

    def _next(self):
        if self.stopped or not self.pending or self.r.owner is not self.owner:
            self._finish()
            return
        job = self.current = self.pending.pop(0)
        self.progress.progress.setValue(self.finished)
        self.progress.label.setText(f"{_LABELS[job.kind]} · {job.name}")
        if job.kind in ("script", "capture"):
            self.r.debounce.start()
        try:
            if job.kind == "product":
                self.ws.update_product(done=self._done)
            elif job.kind in ("case", "spec"):
                self._compute(job)
            elif job.kind == "script":
                self._script(job)
            elif job.kind == "capture":
                self._capture(job)
            else:
                for page in self.r.editors(self.owner):
                    if page.uid == job.uid:
                        page.refresh()
                item = next(jobs(self.r.document(self.owner), self.r.states(self.owner),
                                 key=(job.kind, job.uid), pages=self.r.editors(self.owner)))
                self._done(item.status if item.pending else None)
        except (KeyError, IndexError, TypeError, OSError, RuntimeError, ValueError, StopIteration) as exc:
            self._done(str(exc) or "Missing update target.")

    def _compute(self, job):
        tab = self.ws.simulation
        mesh = job.kind == "spec"
        if not mesh:
            mid = tab.lookup(job.uid)["mesh_id"]
            if mid in self.failed or self.owner.mesh_status(mid).lower() != "up to date":
                self._done("Skipped. Update its mesh first.")
                return

        def finished(stopped):
            if stopped:
                self.stopped = True
                self._done("Stopped.")
                return
            errors = self.owner.mesh_errors if mesh else self.owner.errors
            state = self.owner.mesh_status(job.uid) if mesh else self.owner.status(tab.lookup(job.uid))
            self._done(errors.get(job.uid) or (state if state.lower() != "up to date" else None))

        if tab.compute([] if mesh else [job.uid], mesh, mesh_ids=[job.uid] if mesh else None, done=finished):
            self.interrupt = tab.queue.stop
        else:
            if tab.editor:
                self.stopped = True
            self._done("Could not start the calculation.")

    def _script(self, job):
        req = self._request(job.uid)
        approved = self.approved.pop(job.uid)
        if approved != req:
            self.progress.hide()
            reviewed = self._review([req])
            self.progress.show()
            if self.stopped or job.uid not in reviewed:
                self._done("Skipped. The script or its working folder changed.")
                return
            approved = reviewed[job.uid]
        if not req.source.strip():
            self._done("Enter some Python code first.")
            return
        snapshot = self.w.scripts.snapshot(self.owner, req.refs)
        if snapshot.broken:
            self._done("Broken Reference · " + ", ".join(snapshot.broken))
            return
        for ref in req.refs:
            uid = case_id(ref.key, snapshot.records[ref.key])
            if ref.key.startswith("spec:") and ref.key[5:] in self.failed:
                self._done("Skipped. Update the referenced mesh first.")
                return
            if uid in self.failed or (ref.numerical and uid and "$revision" not in snapshot.records.get("results:" + uid, {})):
                self._done("Skipped. Update the referenced study first.")
                return
        if "" in self.failed and req.refs:
            self._done("Skipped. The assembly could not be updated.")
            return
        scripts = self.w.scripts
        editor = next((e for e in scripts.editors_for(self.owner) if e.binding.uid == job.uid), None)
        if not editor:
            from ..pyscript.editor import ScriptEditor
            editor = ScriptEditor(self.w, folders=self.folders[job.uid])
            scripts._update_editor = editor
            editor.open_binding(scripts._binding(self.owner, job.uid))
            if self.local_only and not req.keep:
                scripts.adopt(editor)
                scripts._update_editor = None
                self.folders.pop(job.uid)
        before = editor.last_success
        editor.run(approval=approved)
        if not editor.runner.running:
            self._done(editor.output.toPlainText()[-500:] or "The full script could not be started.")
            return
        self.interrupt = editor.runner.stop

        def finished(status, *_):
            if status == "Cancelled":
                self.stopped = True
            if status != "Completed":
                self._done(status + " · " + editor.output.toPlainText()[-500:])
            elif req.keep and (editor.last_success is before or editor.binding is None
                               or editor.binding.result is not editor.last_success):
                self._done("The result could not be retained.")
            else:
                self._done()

        editor.runner.finished.connect(finished, Qt.SingleShotConnection)

    def _capture(self, job):
        if "" in self.failed:
            self._done("Skipped. The assembly could not be updated.")
            return
        settings = json.loads(self.r.document(self.owner).reports.captures[job.uid].settings)
        if (settings.get("mode") == "results" and
                any(uid in self.failed for uid in [settings.get("case"), *settings.get("compare", ())]) or
                settings.get("mode") == "mesh" and settings.get("mesh") in self.failed):
            self._done("Skipped. Update the referenced analysis first.")
            return
        self.r.recapture(self.owner, job.uid, self._done)

    def _done(self, error=None):
        self.interrupt = None
        job = self.current
        if error:
            self.failed.add(job.uid)
            self.messages.append(f"{job.name} · {error}")
            if job.kind == "capture" and not self.stopped:
                self._errors.setdefault(self.owner, {})[job.uid] = self.r.document(self.owner).reports.captures.get(job.uid)
        if editor := getattr(self.w.scripts, "_update_editor", None):
            self.w.scripts._update_editor = None
            editor.dispose()
            editor.deleteLater()
        self.current = None
        self.finished += 1
        QTimer.singleShot(0, self.w, self._next)

    def _finish(self, *, cancelled=False):
        if getattr(self, "progress", None):
            self.progress.hide()
            self.progress.deleteLater()
            self.progress = None
        for folder in self.folders.values():
            try:
                if not folder.has_outputs():
                    folder.cleanup()
                    continue
            except (OSError, ValueError):
                pass
            self.w.scripts._folders.append(folder)
        self.running = False
        if self.previous and self.previous in self.r.pages.values() and not self.r.active_editor:
            self.r.activate(self.previous.page_key)
        self.owner = self.ws = self.previous = None
        self.approved.clear()
        self.folders.clear()
        self.w.scripts.sync()
        self.sync()
        if not cancelled or self.messages:
            state = "Stopped" if self.stopped else "Update"
            text = f"{state} · {self.finished - len(self.failed)} completed"
            if self.messages:
                text += f" · {len(self.messages)} failed or skipped"
                self.w.rebuild_warning.display(text + "\n" + "\n".join(self.messages), error=True, reopen=True)
            self.w.statusBar().showMessage(text, 8000)
