"""A single transactional entry point for the console and Model chat."""

from collections.abc import Callable
from dataclasses import dataclass, field
from html import escape
import re

from PySide6.QtCore import QObject, QSignalBlocker, Signal, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QComboBox, QPlainTextEdit, QToolButton, QVBoxLayout,
)

from .document import History, PartDocument
from .fileui import PART_FILTER
from .scriptmodel import shapeset_summary, summary
from . import scriptactions


def _selection(w):
    if w.part_selection.items:
        items = w.part_selection.capture()
        if len(items) != len(w.part_selection.items):
            raise ValueError("The selection contains an ambiguous reference. Select a different element.")
        return items
    return tuple((key, None, None) for key in w.part_tree.keys()
                 if key[0] in ("sketch", "body", "feature", "plane", "measure", "geometry", "group"))


def _stamp(w):
    if not w.history:
        return None
    return (w.active_key, tuple((p.key, p.history.session.document_id,
            p.history.session.save_revision, p.history.revision, p.history.active_body_id)
            for p in _tabs(w).values()))


def _tabs(w):
    # The manager never reuses a runtime handle. Closing d1 must not rename d2.
    return {f"d{part.key}": part for part in w.documents.values()
            if hasattr(part.history, "snapshot") and not (part.simulation and part.simulation.missing)}


def _tab_info(w, name, part):
    h = part.history
    doc = h.document
    bodies = []
    consumed, negative = doc.consumers(), doc.negative_bodies()
    for b in doc.bodies[:32]:
        info = {"id": f"b{b['id']}", "hidden": b["id"] in part.display_hidden}
        if re.fullmatch(r"PartBody|Body\.\d{1,9}", b["name"]):
            info["label"] = b["name"]
        if b["id"] in consumed:
            info["consumed_by"] = f"f{consumed[b['id']]['id']}"
        if b["id"] in negative:
            info["negative"] = True
        m = h.snapshot["bodies"].get(b["id"], {}).get("metrics")
        if m:
            info["bounds"] = [[round(float(v), 5) for v in p] for p in m["bounds"]]
        if "pending" in b:
            info["pending"] = [i.get("kind", "reference") for i in b["pending"]["issues"][:32]]
        bodies.append(info)
    result = dict(id=name, name=doc.name, active=w.active_key == part.key, bodies=bodies,
                  work=f"b{h.active_body_id}", modified=h.dirty,
                  measures=[[f"m{m['id']}", m["kind"]] for m in doc.measures[:16]])
    if doc.geometry_groups:
        result.update(shapeset_summary(doc))
        result["geometry"] = [[f"g{g['id']}", g["kind"], f"t{g['group_id']}"]
                              for g in doc.geometry_features[-32:]]
    if len(doc.bodies) > len(bodies):
        result["omitted_bodies"] = len(doc.bodies) - len(bodies)
    used = {f.get("sketch_id") for f in doc.features}
    profiles = [[f"k{s['id']}", f"b{s['body_id']}"] for s in doc.sketches if s["id"] not in used]
    if profiles:
        result["unused_sketches"] = profiles[-24:]
    result["tree"] = [[f"f{f['id']}", f["kind"], f"b{f['body_id']}",
                       *([f"k{f['sketch_id']}"] if "sketch_id" in f else [])]
                      for f in doc.features[-32:]]
    return result


def _model_error(document, message):
    """An error may be included in a later Fix request. Keep custom labels local."""
    if document is None:
        return message
    labels = {}
    for prefix, items in (("k", document.sketches), ("f", document.features), ("b", document.bodies),
                          ("g", document.geometry_features), ("t", document.geometry_groups)):
        for item in items:
            name = item["name"]
            if name and not re.fullmatch(r"(?:Sketch|Pad|Pocket|Shaft|Groove|EdgeFillet|Chamfer|Body)\.\d+", name):
                labels[name] = prefix + str(item["id"])
    for name in sorted(labels, key=len, reverse=True):
        message = message.replace(name, labels[name])
    return message


def _message(report):
    lines = ["Changes   " + ", ".join(report["affected"])] if report["affected"] else []
    lines.extend(_measurements(report))
    lines.extend("✓  " + check for check in report["checks"])
    if report.get("solved"):
        lines.append(f"Remaining sketch degrees of freedom   {report['dof']}")
    lines.extend("Assumption   " + s for s in report.get("defaults", ()))
    lines.extend("Check   " + s for s in report["unverified"])
    return "\n".join(lines)


def _measurements(report, *, compact=False):
    from .measureview import rows
    for target, kind, result in report.get("measurements", ()):
        yield f"{kind.title()} · {target}"
        if kind == "hole":
            yield f"Diameter {result['diameter']:g} mm · depth {result['depth']:g} mm"
            yield "Through" if result["through"] else "Blind"
            for key in ("center", "axis"):
                yield key.title() + "  " + ", ".join(f"{v:.6g}" for v in result[key])
        else:
            for label, value in rows(result):
                yield f"{label}  {value}"
            if not compact:
                yield from result.get("notes", ())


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
    part: object = None
    editing: bool = False
    overrides: dict = field(default_factory=dict)
    original_selection: tuple = ()
    actions: list = field(default_factory=list)
    request: dict = field(default_factory=dict)
    retry_pick: Callable[[str], None] | None = None


class _Preview(QDialog):
    def __init__(self, parent, draft, snapshot, owner, text, *, report=None, candidate=None):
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
        self.view.show_snapshot(assemble_snapshot(snapshot, set(snapshot.get("consumed", {})) - {owner}))
        self.view.set_graphics(self.view.snapshot, draft.appearance)
        if snapshot.get("geometries"):
            from .geometryview import GeometryLayer
            # Standalone previews do not install the sketch overlay, which
            # normally reserves a middle layer for wire geometry.
            window = self.view.render_window
            window.SetNumberOfLayers(max(3, window.GetNumberOfLayers()))
            self.view.renderer.axes_widget.GetRenderer().SetLayer(2)
            self.view.geometry_layer = GeometryLayer(self.view)
            self.view.geometry_layer.show(draft, snapshot)
        self.view.mode = "all"
        self.region_display = None
        if report and report.get("region_preview"):
            from .scriptfeatures import overlay_regions
            self.region_display = overlay_regions(self.view, draft, report["region_preview"])
        used = {f.get("sketch_id") for f in draft.features}
        paths = []
        for item in draft.sketches:
            sid = item["id"]
            if sid in used:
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
        if candidate is not None:
            from . import scriptdraft
            scriptdraft.draw(self.view, parent, candidate)
        row.addWidget(self.view, 3)
        self.details = QPlainTextEdit(readOnly=True)
        self.details.setPlainText(text)
        row.addWidget(self.details, 2)
        self.references = QComboBox()
        self.references.hide()
        layout.addWidget(self.references)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.finished.connect(lambda: self.view.dispose())

    def enable_retarget(self, choices, replace):
        from .viewdata import Selection
        if not choices:
            return
        self.references.addItem("Change target… Choose a reference, then click the replacement in 3D.", "")
        for alias, (key, _) in choices.items():
            self.references.addItem(f"Replace {alias} · {key[0]} on b{key[1]}", alias)
        self.references.show()

        def highlight():
            alias = self.references.currentData()
            self.view.mode = choices[alias][0][0] if alias else "all"
            selected = []
            for name, (key, _) in choices.items():
                keys = self.view.snapshot["topology_keys"][key[0]]
                if (not alias or name == alias) and key in keys:
                    selected.append(Selection(self.view.generation, key[0], keys.index(key)))
            with QSignalBlocker(self.view):
                self.view.select_many(selected)

        def pick(selection):
            alias = self.references.currentData()
            if not alias or selection is None:
                return
            key, candidates = choices[alias]
            new = self.view.snapshot["topology_keys"][selection.kind][selection.index]
            if not new or new[:2] != key[:2] or candidates and new not in candidates:
                self.references.setToolTip("Choose a matching element on the same body.")
                highlight()
                return
            if new != key:
                QTimer.singleShot(0, self, lambda: replace(alias, new))
        self.view.selection_changed.connect(pick)
        self.references.currentIndexChanged.connect(highlight)
        highlight()


class ModelBridge(QObject):
    changed = Signal()
    finished = Signal(bool, str)
    stop_requested = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.task = self.console = self.preview = None
        self._last_target = None
        self.review_code = self.review_target = ""
        self.review_actions = []
        self.result_summary = self.history_summary = ""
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
        return (_stamp(w), _selection(w), self._editing_context()) if w.history and not w.active_product and not w.active_simulation else None

    @property
    def tab_count(self):
        return len(_tabs(self.window))

    @property
    def reviewing(self):
        return bool(self.preview and self.task and self.task.console is None)

    @property
    def file_pending(self):
        return bool(self.window.files.active)

    def _editing_context(self):
        if self.window.panel:
            from . import scriptdraft
            if scriptdraft.supported(self.window):
                return scriptdraft.context(self.window)
        return None

    def revise(self):
        if not self.reviewing or self.task.stamp != _stamp(self.window):
            raise ValueError("The target changed. Start a new request.")
        preview, self.preview = self.preview, None
        preview.reject()
        self.window.statusBar().showMessage("Revising proposal…")

    def targets(self):
        if self.window.active_product or self.window.active_simulation:
            return []
        targets = [("new", "New Part")]
        if self.window.history:
            targets.append((self._key(), self.window.manager.active.name))
        return targets

    def context(self, key):
        w = self.window
        if w.active_product or w.active_simulation or not key or key not in ("new", self._key()):
            raise ValueError("Choose the active Part again.")
        try:
            data = (dict(target="new", units="mm, deg", body="b0", selection=[]) if key == "new" else
                    summary(w.history.document, w._work_snapshot(), w.active_body_id, _selection(w)))
            data["tabs"] = [_tab_info(w, alias, p) for alias, p in _tabs(w).items()]
            if key != "new" and (editing := self._editing_context()):
                data["editor"] = editing
            if self.task and self.task.overrides and self.task.part:
                h = self.task.part.history
                data["replacements"] = [
                    summary(h.document, h.snapshot, h.active_body_id,
                            ((ref, None, None),))["selection"][0] | {"id": alias}
                    for alias, ref in self.task.overrides.items()
                    if ref in h.snapshot["topology_keys"][ref[0]]]
            return data
        except (KeyError, IndexError, StopIteration, TypeError, ValueError) as exc:
            raise ValueError("Cannot identify the selection. Choose a unique element and retry.") from exc

    def begin(self, key, *, console=None, source=None):
        w = self.window
        editing = bool(w.panel and not console and not w.busy and not w.files.active and not w.kernel.callback
                       and key == self._key() and self._editing_context())
        if w.active_product or w.active_simulation:
            raise ValueError("Switch to Part Design to use Model or Python Console.")
        if self.task or not (w.can_switch() or editing):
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
            owner = next((s["body_id"] for s in (*doc.sketches, *doc.features) if s["id"] in members), owner)
        selection = () if key == "new" or source else _selection(w)
        self.result_summary = self.history_summary = ""
        self.task = _Task(key, _stamp(w), selection, owner, console, source,
                          original_selection=selection, editing=editing)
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
        if self.preview:
            preview, self.preview = self.preview, None
            preview.reject()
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
        if not ok and self.task.retry_pick:
            restore, self.task.retry_pick = self.task.retry_pick, None
            restore(message)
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
            self.task.running = False
            self._finish(False, "The modeling calculation timed out. The original Part was kept.")

    def run(self, code, requirements, defaults, *, prompt="", target="current", actions=()):
        task, w = self.task, self.window
        if not task or task.running or self.preview:
            raise ValueError("Start a new modeling request.")
        try:
            if task.stamp != _stamp(w):
                raise ValueError("The target changed. Review your selection and send a new instruction.")
            if task.target != "new" and not task.source and task.original_selection != _selection(w):
                raise ValueError("The selection changed. Review the target and try again.")
            tabs = _tabs(w)
            if target == "current":
                part = None if task.target == "new" else w.manager.active
            elif target == "new":
                part = None
            elif target in tabs:
                part = tabs[target]
            else:
                raise ValueError("The selected tab is unavailable.")
            if task.editing and part is not w.manager.active:
                raise ValueError("Finish or cancel the open command before changing tabs.")
            if task.part is not part:
                task.part = part
                if not task.source:
                    task.selection = _selection(part) if part else ()
                    task.owner = part.history.active_body_id if part else 0
            self.review_target, self.review_code, self.review_actions = target, code, list(actions)
            task.request = dict(code=code, requirements=requirements, defaults=defaults,
                                prompt=prompt, target=target, actions=actions)
            sketching = task.editing and w.viewport.sketch_editor is not None
            task.actions = scriptactions.validate(actions, with_code=bool(code.strip()), editing=task.editing,
                                                  sketching=sketching)
            if task.editing:
                from . import scriptdraft
                if code.strip() or any(c.name in ("set_field", "undo", "redo") for c in task.actions):
                    candidate, text = scriptdraft.prepare(w, code, task.actions)
                    def change():
                        scriptdraft.apply(w, candidate)
                        if candidate.history_action:
                            task.actions.clear()  # Already applied in the local Sketcher session.
                        self.history_summary = "Edited the open draft. Not committed."
                        self._after(task, "Draft updated. Confirm or cancel in the editor.")
                    self._review(task, w.history.document, w._work_snapshot(), text, change, candidate=candidate)
                    return
            if not code.strip():
                if not task.actions:
                    raise ValueError("The plan contains no operations.")
                first = task.actions[0]
                if first.name == "file" and first.args["name"] in ("sample", "new"):
                    self._new_part(task, sample=first.args["name"] == "sample")
                    return
                if not part and not (len(task.actions) == 1 and task.actions[0].name == "file"
                                     and task.actions[0].args["name"] in ("open", "close_all", "exit")):
                    raise ValueError("Choose an existing Part for this operation.")
                if part:
                    h = part.history
                    scriptactions.resolve(task.actions, h.document, task.owner, {}, task.selection, h.snapshot)
                    if task.actions[0].name in ("undo", "redo"):
                        action = task.actions[0].name
                        stack = h.undo_stack if action == "undo" else h.redo_stack
                        if not stack:
                            raise ValueError(f"Nothing to {action}.")
                        doc, snap, owner, *_ = stack[-1]
                        self._review(task, doc, snap,
                                     f"{action.title()} the last operation on {doc.name}, including manual edits.",
                                     lambda: self._after(task, action.title() + " completed."))
                        return
                self._after(task, "Workbench action completed.")
                return
            from .cadscript_api import parse
            from .scripthistory import sources
            calls = parse(code)
            documents = {}
            for ref in sources(calls):
                if ref not in tabs or tabs[ref] is part:
                    raise ValueError("Choose a different source tab or omit source for a local copy.")
                documents[ref] = tabs[ref].history.document
            picks = []
            if part and task.selection:
                picks = summary(part.history.document, part.history.snapshot, task.owner, task.selection)["selection"]
            intent = None if task.console else dict(prompt=prompt, requirements=requirements, selection=picks)
            task.document = part.history.draft() if part else PartDocument(name=w.manager.next_name())
            rebuild = {k: task.source[k] for k in ("code", "bindings")} if task.source else None
            task.running = True
            self.timeout.start()
            w.statusBar().showMessage("Building and verifying geometry…")
            snapshot = part.history.snapshot if part else {}
            generation = snapshot.get("_measure_token") or snapshot.get("_solid_token")
            w.kernel.script(task.document, code, lambda value, error: self._result(task, code, defaults, value, error),
                            new=not part, body_id=task.owner, selection=task.selection, rebuild=rebuild,
                            intent=intent, documents=documents, overrides=task.overrides, generation=generation)
        except (ValueError, KeyError, TypeError, RuntimeError, IndexError, StopIteration) as exc:
            self._finish(False, str(exc) or "Cannot resolve the operation.")

    def _new_part(self, task, *, sample):
        from .document import sample_document
        w = self.window
        task.part, task.owner = None, 0
        task.actions.clear()
        doc = task.document = sample_document() if sample else PartDocument()
        doc.name = w.manager.next_name()
        task.running = True
        self.timeout.start()

        def completed(snap, error):
            if self.task is not task:
                return
            task.running = False
            self.timeout.stop()
            if error or snap is None:
                self._finish(False, str(error or "Part creation failed."))
                return

            def create():
                self.history_summary = "Opened the four-hole sample." if sample else "Created an empty Part."
                self._after(task, self.history_summary, committed=History(doc, snap))

            self._review(task, doc, snap, "Open the four-hole sample." if sample else "Create an empty Part.", create)

        w.kernel.submit(doc, completed)

    def _review(self, task, draft, snapshot, text, apply, *, report=None, candidate=None):
        w = self.window
        original_text = text
        title = f"Target   {draft.name}"
        if task.part:
            title += " · " + next(k for k,p in _tabs(w).items() if p is task.part)
        if self.review_actions:
            text += "\n\nWorkbench\n" + "\n".join(self.review_actions)
        owner = report["owner"] if report else task.owner
        preview = self.preview = _Preview(w, draft, snapshot, owner, title + "\n\n" + text,
                                           report=report, candidate=candidate)
        if not task.console and report and task.part:
            choices = {name: (report["aliases"][name], keys)
                       for name, keys in report["candidates"].items() if len(keys) > 1}
            for i, (key, _, _) in enumerate(task.selection, 1):
                if key[0] in ("face", "edge", "point"):
                    choices[f"s{i}"] = key, None

            def replace(alias, key):
                if self.preview is not preview:
                    return
                saved = task.selection, task.overrides.copy()
                def restore(error):
                    task.selection, task.overrides = saved
                    self._review(task, draft, snapshot, original_text, apply, report=report)
                    details = self.preview.details
                    details.setPlainText(f"Target unchanged. {error}\n\n" + details.toPlainText())
                    self.preview.references.setCurrentIndex(self.preview.references.findData(alias))

                self.revise()
                task.retry_pick = restore
                task.overrides[alias] = key
                if re.fullmatch("s[0-9]+", alias):
                    picks = list(task.selection)
                    picks[int(alias[1:])-1] = key, None, None
                    task.selection = tuple(picks)
                self.run(**task.request)
            preview.enable_retarget(choices, replace)

        def complete(accepted):
            if self.task is not task or self.preview is not preview:
                return
            self.preview = None
            if not accepted:
                self._finish(False, "Preview canceled. The Part was not changed.")
            elif _stamp(w) != task.stamp or (task.target != "new" and not task.source
                                            and _selection(w) != task.original_selection):
                self._finish(False, "The target changed. Run again on the intended Part.")
            else:
                try:
                    apply()
                except (ValueError, KeyError, TypeError, RuntimeError, IndexError, StopIteration) as exc:
                    self._finish(False, f"Could not apply the proposal. {exc}")

        preview.finished.connect(complete)
        task.retry_pick = None
        if task.console:
            preview.open()
        else:
            preview.show()  # The AI composer remains accessible for revisions.
            w.statusBar().showMessage("Review the preview, send a revision, or choose Apply / Cancel.")
            self.changed.emit()

    def _result(self, task, code, defaults, value, error):
        if self.task is not task:
            return
        self.timeout.stop()
        task.running = False
        if error or value is None:
            self._finish(False, str(error or "No result from the modeling worker."))
            return
        try:
            draft, snapshot, bindings, report, initial = value
            report["defaults"].extend(defaults)
            owner = report["owner"]
            scriptactions.resolve(task.actions, draft, owner, report["aliases"], task.selection, snapshot)
            if report["measurements"]:
                self.result_summary = "\n".join(_measurements(report, compact=True))[:4000]
            elif report["query"] and {"parents_children", "find_element"}.intersection(report["calls"]):
                self.result_summary = _model_error(draft, "\n".join(report["checks"]))[:4000]
            result_text = _message(report)
            if report["query"]:
                if not task.part:
                    raise ValueError("Select a Part to inspect.")
                self.history_summary = "Measured locally." if report["measurements"] else "Inspected the Part."
                if "use_body" in report["calls"]:
                    result_text += f"\nWork object · b{owner}"
                self._after(task, result_text, owner=owner if "use_body" in report["calls"] else None)
                return
            source = dict(code=code, origin="python" if task.console else "ai", bindings=bindings,
                          source_id=None) if bindings else None
            if task.source:
                source.update(source_id=task.source["source_id"], version=task.source["version"],
                              changed=report.get("changed", []))
            w = self.window

            def apply():
                h = task.part.history if task.part else History(task.document, initial)
                h.commit(draft, snapshot, source=source, activate=owner)
                h.hidden_bodies.discard(owner)
                ids = dict.fromkeys({"body":"b", "feature":"f", "sketch":"k", "measure":"m", "geometry":"g", "group":"t"}[b["kind"]]
                                    + str(b["id"]) for b in bindings)
                self.history_summary = f"Work body b{owner}. " + (
                    "Updated " + ", ".join(ids) if ids else ", ".join(report["calls"]))
                self._after(task, result_text, committed=h)

            if not task.console or task.source or report["unverified"]:
                details = result_text
                if task.source:
                    details += "\n\n" + _diff(task.source, code, w.history.document, draft)
                if not task.console:
                    details += "\n\n" + code
                self._review(task, draft, snapshot, details, apply, report=report)
            else:
                apply()
        except (ValueError, RuntimeError, KeyError, TypeError, IndexError, StopIteration) as exc:
            self._finish(False, str(exc) or "Unable to review the result.")

    def _after(self, task, message, *, committed=None, owner=None):
        w = self.window
        self.release()
        try:
            if task.part and task.part is not w.manager.active:
                if not w.activate_document(task.part.key):
                    raise ValueError("The target window could not be activated.")
            if committed:
                if not task.part:
                    w.add_document(committed)
                else:
                    w._show_document()
                    if committed.undo_stack[-1][1]["mesh"] is None:
                        w.viewport.fit()
                alias = next(k for k,p in _tabs(w).items() if p is w.manager.active)
                self.history_summary = f"{alias} · " + self.history_summary
            if owner is not None:
                w.define_in_work_object(owner)
            scriptactions.perform(w, task.actions)
            if task.actions:
                last = task.actions[-1]
                if last.name == "file":
                    self._last_target = self._key()
                    self.file_action(last.args["name"], prefix=message if committed else "")
                    return
                if last.name == "undo":
                    w.undo()
                elif last.name == "redo":
                    w.redo()
        except (ValueError, RuntimeError, KeyError, TypeError, IndexError, StopIteration, AttributeError) as exc:
            # Never ask Fix with AI to rerun an already committed modeling batch.
            self.finished.emit(bool(committed), (message + "\nPart updated. " if committed else "") +
                               f"Workbench action failed. {exc}")
            return
        if task.console:
            task.console.completed(True, message)
        else:
            self.finished.emit(True, message)

    def file_action(self, action, name="", *, prefix=""):
        w = self.window
        def complete(ok):
            self.changed.emit()
            text = ("Part opened." if action == "open" else "Part saved.") if ok else (
                "File operation canceled or failed. Check the workbench for details.")
            if prefix:
                text = prefix + "\n" + text + ("" if ok else " The approved model was kept.")
            self.finished.emit(ok or bool(prefix), text)
        if not w.can_switch():
            complete(False)
        elif action == "open":
            paths, _ = QFileDialog.getOpenFileNames(w, "Open Parts", "", PART_FILTER)
            w.files.open_paths(paths, done=complete)
        elif action in ("close", "close_all", "exit"):
            buttons = QMessageBox.StandardButton
            label = {"close": "Close Part", "close_all": "Close All", "exit": "Exit WATCAD"}[action]
            if QMessageBox.question(w, label, label + "?", buttons.Yes | buttons.Cancel,
                                    buttons.Cancel) != buttons.Yes:
                self.finished.emit(False, "Canceled.")
                return
            keys = list(w.documents) if action != "close" else [w.active_key]
            if action == "exit":
                self.finished.emit(True, "Exit requested.")
                w.close()
            else:
                def closed():
                    if w.files.active:
                        QTimer.singleShot(50, self, closed)
                        return
                    ok = not set(keys).intersection(w.documents)
                    self.finished.emit(ok, "Closed." if ok else "Close canceled or failed.")
                if action == "close":
                    w.files.close_document(w.active_key)
                else:
                    w.files.close_all()
                closed()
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
    for a, b in zip(before.geometry_features, after.geometry_features):
        if a["id"] in ids:
            for key, value in a["params"].items():
                if type(value) in (int, float) and value != b["params"].get(key):
                    changes.append(f"{a['name']} {key}  {value:g} → {b['params'][key]:g}")
    lines = ["Model changes", *changes, ""] if changes else []
    if source.get("changes"):
        lines.extend(["Earlier edits to this model", *source["changes"], ""])
    lines.append("Code changes")
    diff = unified_diff(source["code"].splitlines(), code.splitlines(), lineterm="", n=0)
    for line in list(diff)[2:]:
        if line.startswith(("+", "-")):
            lines.append(f"{line[0]}  {line[1:]}")
    return "\n".join(lines)
