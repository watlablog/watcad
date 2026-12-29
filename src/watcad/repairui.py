"""Inspect fixed inputs and rebind missing or isolated references on a draft."""

from contextlib import contextmanager
from copy import deepcopy

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .cadview import to_world
from .external import external_candidate, support_frame
from .partcodec import decode_pending
from .preselection import support_error
from .limits import SIDES, planes, set_plane
from .references import PLANES
from .sketch import materialize, samples


def isolated_inputs(obj):
    """Tree slots are derived from the owning definition, never separate build steps."""
    owner, target = obj.get("body_id", 0), obj["id"]
    if "isolated" in obj.get("support", {}):
        yield (owner, "support", target, None), "Isolated Plane.1", obj["support"]
    for side, ref in planes(obj):
        if "isolated" in ref:
            yield (owner, side, target, None), f"Isolated Plane · {side.title()} Limit", ref
    for kind in ("axis", "direction"):
        ref = obj.get(kind + "_ref")
        if ref and ref["kind"] == "isolated":
            yield (owner, kind, target, None), f"Isolated {kind.title()}.1", ref
    for i, record in obj.get("external_refs", {}).items():
        if record.get("isolated"):
            yield (owner, "projection", target, i), f"Isolated Projection.{i}", record


def describe(value):
    def xyz(point):
        return "(" + ", ".join(f"{v:.6g}" for v in point) + ")"
    if "isolated" in value and "geometry" not in value:
        f = value["isolated"]
        return f"Origin {xyz(f['o'])} mm   H {xyz(f['u'])}   V {xyz(f['v'])}"
    if "geometry" in value:
        g = value["geometry"]
        if "center" in g:
            return f"{g['kind'].title()}   Center {xyz(g['center'])}   R{g['radius']:.6g} mm"
        return g["kind"].title() + "   " + " – ".join(map(xyz, g["points"])) + " mm"
    return f"Origin {xyz(value['o'])} mm   Direction {xyz(value['d'])}"


def _draw(view, issue, document):
    view.clear_overlays()
    value, frame = issue["fallback"], issue["frame"]
    if not value or ("geometry" in value and frame is None):
        view.redraw()
        return
    half = view.camera.parallel_scale * .3
    if "geometry" in value:
        points = to_world(frame, samples(value["geometry"]))
        if len(points) == 1:
            for axis in ("u", "v"):
                delta = np.asarray(frame[axis]) * half / 7
                view.polyline([points[0] - delta, points[0] + delta], width=3)
        else:
            view.polyline(points, width=3)
    elif "isolated" in value:
        square = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]])
        curves = []
        if issue["kind"] == "support":
            sketch = document.sketch(issue["target"])
            curves = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
        center = np.zeros(2)
        if curves:
            points = np.vstack([samples(e) for e in curves])
            low, high = points.min(axis=0), points.max(axis=0)
            center = (high + low) / 2
            half = (high - low) / 2 + half * .25
        view.polyline(to_world(value["isolated"], center + square * half), width=3)
    else:
        p, offset = np.asarray(value["o"]), np.asarray(value["d"]) * half
        view.polyline([p - offset, p + offset], width=3)
    view.redraw()


def _fixed(window, slot):
    owner, kind, target, rid = slot
    doc = window.history.document
    obj = (doc.sketch(target) if kind in ("support", "projection") else
           next(f for f in doc.features if f["id"] == target))
    _, label, value = next(row for row in isolated_inputs(obj) if row[0] == slot)
    return dict(id="fixed", kind=kind, target=target, projection=rid, fallback=value,
                frame=window.history.snapshot["frames"].get(target), label=obj["name"] + " · " + label)


def highlight_isolated(window, slot):
    issue = _fixed(window, slot)
    _draw(window.viewport, issue, window.history.document)


class ReferencePicker(QDialog):
    """Shared typed picks for sketch supports, projections, axes and directions."""

    def _options(self):
        self.choices.clear()
        self.options = [None]
        self.choices.addItem("Select in the 3D view…")

        def add(name, value):
            self.choices.addItem(name)
            self.options.append(value)

        kind = self.issue["kind"]
        if kind in ("support", "direction", *SIDES):
            for plane in PLANES:
                add(plane + " plane", self._plane(plane))
        if kind in ("direction", "axis"):
            for axis in "XYZ":
                add(axis + " Axis", {"kind": "global", "axis": axis})
            for s in self.owner.history.document.sketches:
                if s["id"] in self.owner.visible_snapshot["frames"]:
                    for e in s["entities"]:
                        if e["kind"] == "line":
                            add(f"{s['name']} / Line.{e['id']}",
                                dict(kind="line", sketch_id=s["id"], entity_id=e["id"]))
        # The snapshot is the prefix immediately before the edited step.
        # Hidden inputs are available by name. Later elements are not.
        for ident in self.owner.visible_snapshot.get("geometries", {}):
            try:
                ref = self._geometry_reference(ident)
            except ValueError:
                continue
            add(self.owner.history.document.geometry(ident)["name"], ref)
        self.choices.setVisible(len(self.options) > 1)

    def _choose(self, index):
        if self.picking and index > 0:
            self.assign(self.options[index], self.choices.itemText(index))

    def _plane(self, plane):
        return {"plane": plane} if self.issue["kind"] in ("support", *SIDES) else {"kind": "plane", "plane": plane}

    def pick_plane(self, plane):
        if self.picking and self.issue["kind"] in ("support", "direction", *SIDES):
            self.assign(self._plane(plane), plane + " plane")

    def _projection_inputs(self):
        issue = self.issue
        sketch = self.document.sketch(issue["target"])
        original = issue["fallback"] or sketch["external_refs"][issue["projection"]]
        frame = issue["frame"]
        for other in self.issues:
            if other["target"] == issue["target"] and other["kind"] == "support":
                support = self.replacements.get(other["id"], other["fallback"])
                if support:
                    frame = support_frame(self.owner.visible_snapshot, support)
        if frame is None:
            support = sketch["support"]
            if "feature" in support or self.pending and "geometry" in support:
                raise ValueError("Choose a sketch support before replacing the projection.")
            frame = support_frame(self.owner.visible_snapshot, support)
        return frame, original["geometry"]["kind"], original["center"]

    def _geometry_reference(self, ident):
        snap = self.owner.visible_snapshot
        value = snap.get("geometries", {}).get(ident)
        if not value:
            raise ValueError("Choose geometry created earlier in the history.")
        kind = self.issue["kind"]
        if kind == "projection":
            frame, shape, center = self._projection_inputs()
            ref = external_candidate(snap, frame, "geometry", ident, center=center)
            if ref["geometry"]["kind"] != shape:
                raise ValueError(f"Choose another {shape} projection.")
            return ref
        if kind in ("support", *SIDES) or kind == "direction" and value["kind"] != "Line":
            support = {"geometry": ident}
            support_frame(snap, support)
            if kind in ("support", *SIDES):
                return support
        elif value["kind"] != "Line":
            raise ValueError("Choose a straight line for the rotation axis.")
        return {"kind": "geometry", "geometry": ident}

    def pick_geometry(self, ident):
        """Tree and viewport replacements share the same compatibility checks."""
        if not self.picking or self.owner.busy:
            return False
        try:
            ref = self._geometry_reference(ident)
        except ValueError as exc:
            self.message.setText(str(exc))
            return False
        self.assign(ref, self.owner.history.document.geometry(ident)["name"])
        return True

    def _line(self, x, y):
        w = self.owner
        frames = w.visible_snapshot["frames"]
        cursor = np.array([x, y])
        nearest, distance = None, 7.
        for s in w.history.document.sketches:
            if s["id"] not in frames or s["id"] not in w.sketch_display.actors:
                continue
            for e in (materialize(s) if s.get("version") == 2 else s["entities"]):
                if e["kind"] != "line":
                    continue
                a, b = map(w.viewport.qt_position, to_world(frames[s["id"]], e["points"]))
                d = np.subtract(b, a)
                t = np.clip((cursor - a) @ d / max(d @ d, 1e-15), 0., 1.)
                gap = np.linalg.norm(cursor - a - t * d)
                if gap < distance:
                    nearest, distance = (s, e), gap
        return nearest

    def pick(self, x, y):
        if not self.picking or self.owner.busy:
            return
        w = self.owner
        view, snap = w.viewport, w.visible_snapshot
        kind = self.issue["kind"]
        try:
            if kind == "projection":
                frame, shape, center = self._projection_inputs()
                mode = "point" if shape == "point" and not center else "edge"
            else:
                mode = {"direction": "all", "axis": "edge"}.get(kind, "face")
            if snap.get("geometries") and (hit := view.geometry_layer.pick(x, y, mode)):
                if self.pick_geometry(hit[0]):
                    return
            if kind in ("axis", "direction"):
                if line := self._line(x, y):
                    sketch, entity = line
                    self.assign(dict(kind="line", sketch_id=sketch["id"], entity_id=entity["id"]),
                                f"{sketch['name']} / Line.{entity['id']}")
                    return
                if edge := view.pick(x, y, "edge"):
                    ref = snap["edge_refs"][edge.index]
                    if not ref:
                        raise ValueError("Choose a straight edge with a unique reference.")
                    self.assign(dict(kind="edge", faces=ref["faces"]), f"Edge {edge.index + 1}")
                    return
            if kind in ("support", "direction", *SIDES):
                if plane := view.pick_datum(x, y):
                    self.pick_plane(plane)
                    return
                if hit := view.pick(x, y, "face"):
                    face = snap["faces"][hit.index]
                    if error := support_error(snap, face):
                        raise ValueError(error)
                    ref = dict(feature=face["feature"], role=face["role"])
                    if kind == "direction":
                        ref["kind"] = "face"
                    self.assign(ref, f"Face {hit.index + 1}")
                    return
            if kind == "projection":
                hit = view.pick(x, y, "point") if shape == "point" and not center else None
                hit = hit or view.pick(x, y, "edge")
                if hit:
                    ref = external_candidate(snap, frame, hit.kind, hit.index, center=center)
                    if ref["geometry"]["kind"] != shape:
                        raise ValueError(f"Choose another {shape} projection.")
                    self.assign(ref, f"{hit.kind.title()} {hit.index + 1}")
                    return
            self.message.setText(self.prompt())
        except ValueError as exc:
            self.message.setText(str(exc))


class RepairDialog(ReferencePicker):
    """Remain modeless for 3D picking. Only OK can commit a validated result."""

    def __init__(self, window, body_id, slot):
        super().__init__(window, Qt.WindowType.Tool)
        self.owner, self.body_id = window, body_id
        body = window.history.document.body(body_id)
        self.pending = body.get("pending")
        self.document = (decode_pending(self.pending["model"], self.pending["appearance"])
                         if self.pending else window.history.document)
        self.issues = self.pending["issues"] if self.pending else [_fixed(window, slot)]
        self.replacements = {}
        self.preview = None
        self.picking = self.result = self.auto = False
        self.setWindowTitle("Repair References" if self.pending else "Replace Reference")
        self.setMinimumWidth(395)
        layout = QVBoxLayout(self)
        title = QLabel(body["name"])
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setStyleSheet("font-weight: bold;")
        layout.addWidget(title)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Element", "Reference", "Status"])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 110)
        self.tree.setColumnWidth(1, 100)
        self.tree.setMaximumHeight(155)
        names = {}
        grouped = self.pending and len(self.document.bodies) > 2
        if grouped:
            self.setMinimumWidth(455)
            self.tree.setColumnWidth(0, 178)
        for obj in self.document.features + self.document.sketches:
            prefix = self.document.body(obj["body_id"])["name"] + " / " if grouped else ""
            names[obj["id"]] = prefix + obj["name"]
        for issue in self.issues:
            name = names.get(issue["target"], issue["label"].split(" · ")[0])
            row = QTreeWidgetItem(self.tree, [name, issue["kind"].title(), "Missing" if self.pending else "Isolated"])
            row.setToolTip(0, issue["label"])
            row.setToolTip(1, issue["label"])
            if self.pending:
                row.setForeground(2, QColor("#d64036"))
        self.tree.setCurrentItem(self.tree.topLevelItem(0))
        layout.addWidget(self.tree)
        self.detail = QLabel()
        self.message = QLabel()
        for label in (self.detail, self.message):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(label)
        self.message.setStyleSheet("color: #c13326;")
        self.message.setText(self.pending["message"] if self.pending else "")
        self.choices = QComboBox()
        self.choices.activated.connect(self._choose)
        layout.addWidget(self.choices)

        def line():
            row = QHBoxLayout()
            layout.addLayout(row)
            return row

        def button(row, title, action):
            b = QPushButton(title)
            b.setAutoDefault(False)
            b.clicked.connect(action)
            row.addWidget(b)
            return b

        row = line()
        self.replace = button(row, "Replace Reference", self.begin_pick)
        self.isolate = button(row, "Isolate", self._isolate)
        row = line()
        self.retry = button(row, "Auto Repair", self._auto)
        self.convert = button(row, "Convert to Result", self._result)
        for b in (self.isolate, self.retry, self.convert):
            b.setVisible(bool(self.pending))
        self.convert.setEnabled(bool(self.pending and self.pending["result"]))
        row = line()
        self.show_preview = button(row, "Preview", lambda: self.evaluate(False))
        self.ok = button(row, "OK", lambda: self.evaluate(True))
        self.ok.setDefault(True)
        self.cancel = button(row, "Cancel", self.reject)
        self.tree.currentItemChanged.connect(self._row)
        self._buttons()

    @property
    def issue(self):
        return self.issues[self.tree.indexOfTopLevelItem(self.tree.currentItem())]

    def start(self):
        self._row()
        if not self.pending:
            self.begin_pick()

    def _buttons(self):
        busy = self.owner.busy
        ready = self.result or all(i["kind"] == "rebuild" or i["id"] in self.replacements
                                   or self.auto and i["fallback"] is not None for i in self.issues)
        self.tree.setEnabled(not busy)
        self.replace.setEnabled(not busy and self.issue["kind"] != "rebuild")
        self.isolate.setEnabled(not busy and self.issue["fallback"] is not None)
        self.retry.setEnabled(not busy)
        self.convert.setEnabled(not busy and bool(self.pending and self.pending["result"]))
        self.choices.setEnabled(not busy and self.picking)
        self.ok.setEnabled(ready and not busy)
        self.show_preview.setEnabled(ready and not busy)

    def _busy(self, busy):
        self.owner._set_busy(busy)
        self._buttons()

    def _show(self, snapshot):
        w = self.owner
        with _sync(w):
            w._show_snapshot(snapshot)
            w.sketch_display.refresh()

    def _row(self, *_):
        self.picking = False
        issue = self.issue
        self.choices.hide()
        if not self.result:
            self.detail.setText(issue["label"])
        self.detail.setToolTip(describe(issue["fallback"]) if issue["fallback"] else "")
        if self.preview is None:
            _draw(self.owner.viewport, issue, self.document)
        self._buttons()
        self.owner._prompt()

    def prompt(self):
        if not self.picking:
            return "Select a reference to replace or isolate. Preview the result and choose OK."
        return {
            **dict.fromkeys(("support", *SIDES), "Pick a planar face or a reference plane."),
            "direction": "Pick a plane, planar face, line or straight edge, or choose an axis.",
            "axis": "Pick a line or straight edge, or choose an axis from the list.",
            "projection": "Pick a compatible point, vertex, curve or edge. For a center, select a circle or arc.",
        }[self.issue["kind"]]

    def begin_pick(self):
        if self.owner.busy or self.issue["kind"] == "rebuild":
            return
        self.preview = None
        self.result = False
        self.picking = True
        self.message.clear()
        w = self.owner

        def ready(snapshot, error):
            self._busy(False)
            if error:
                self.message.setText(str(error))
                self.picking = False
                self._buttons()
                return
            self._show(snapshot)
            self._options()
            self._buttons()
            self.detail.setText(self.prompt())
            w._prompt()
        if self.pending:
            ready(w.history.snapshot, None)
        else:
            # An isolated input in a live feature may only bind to its prefix.
            self._busy(True)
            w.kernel.submit(w.history.document.before_feature(self.issue["target"]), ready)

    def _isolate(self):
        self.assign(self.issue["fallback"], "Isolated")

    def assign(self, ref, text):
        self.preview = None
        self.picking = self.result = False
        self.replacements[self.issue["id"]] = deepcopy(ref)
        row = self.tree.currentItem()
        row.setText(2, text)
        row.setForeground(2, QColor("#168555"))
        self.message.clear()
        self.choices.hide()
        self.detail.setText(self.issue["label"])
        self._buttons()
        self.owner._prompt()

    def _auto(self):
        self.auto = True
        self.result = False
        for i, issue in enumerate(self.issues):
            if issue["fallback"] and issue["id"] not in self.replacements:
                row = self.tree.topLevelItem(i)
                row.setText(2, "Isolated")
                row.setForeground(2, QColor("#168555"))
        self.evaluate(False)

    def _result(self):
        self.result = True
        self.detail.setText("As Result replaces the failed history with one solid.")
        self.evaluate(False)

    def _commit(self):
        draft, snapshot, _ = self.preview
        self.owner.history.commit(draft, snapshot)
        self.accept()

    def evaluate(self, commit):
        if self.owner.busy:
            return
        if commit and self.preview is not None:
            self._commit()
            return
        self.picking = False
        self.choices.hide()
        w = self.owner
        self.preview = None
        self._busy(True)
        self.message.clear()
        draft = w.history.draft()

        def completed(result, error):
            self._busy(False)
            if error:
                self.message.setText(str(error))
                self._show(w.history.snapshot)
                w.rebuild_warning.display(str(error), error=True, reopen=True)
                return
            self.preview = result
            if commit:
                self._commit()
                return
            self._show(result[1])
            w.appearance.render(result[0].appearance)
            if self.result:
                self.detail.setText("As Result preview. OK replaces the failed history with one solid.")
            else:
                self.detail.setText("Preview ready. Choose OK to accept the repaired references.")
            self._buttons()

        if self.pending:
            w.kernel.body_job("repair", draft, completed, body_id=self.body_id,
                              replacements=self.replacements, auto=self.auto, as_result=self.result)
        else:
            issue = self.issue
            ref = self.replacements[issue["id"]]
            target = issue["target"]
            kind = issue["kind"]
            if kind == "support":
                draft.sketch(target)["support"] = ref
            elif kind == "projection":
                draft.sketch(target)["external_refs"][issue["projection"]] = ref
            else:
                feature = next(f for f in draft.features if f["id"] == target)
                if kind in SIDES:
                    set_plane(feature, kind, ref)
                else:
                    feature[kind + "_ref"] = ref
            w.kernel.submit(draft, lambda snapshot, error: completed((draft, snapshot, [self.body_id]), error))


@contextmanager
def _sync(window):
    original, window._syncing = window._syncing, True
    try:
        yield
    finally:
        window._syncing = original
