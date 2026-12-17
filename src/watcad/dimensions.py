"""Interactive Sketcher dimensions and screen-space constraint annotations."""

from copy import deepcopy
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF

from . import sketch as sk
from .sketchcanvas import ERROR, HOVER, SELECTED, SYMBOLS


DIMENSIONS = {
    "dimension": "Dimension", "length": "Length", "distance": "Distance",
    "dx": "Horizontal Distance", "dy": "Vertical Distance", "angle": "Angle",
    "radius": "Radius", "diameter": "Diameter",
}


def _point_dimension(a, b, label):
    """Between the witness points use true length, outside use a projection."""
    width, height = np.abs(b - a)
    if width < sk.EPS:
        return "dy"
    if height < sk.EPS:
        return "dx"
    x, y = 2 * np.abs(label - (a + b) / 2) - [width, height]
    if max(x, y) <= 0:
        return "distance"
    return "dx" if y >= x else "dy"


def _infer(sketch, refs, label):
    if len(refs) == 1:
        ref = refs[0]
        if sk.is_point(sketch, ref):
            refs = [sk.ORIGIN, ref]
        else:
            kind = sk.entity(sketch, ref)["kind"]
            return {"line": "length", "circle": "diameter", "arc": "radius"}[kind], refs

    # A circle used for a two-element dimension contributes its center.
    refs = list(refs)
    for i, ref in enumerate(refs):
        if ref[0] == "e" and sk.entity(sketch, ref)["kind"] in ("arc", "circle"):
            refs[i] = ("p", sk.entity(sketch, ref)["center"])
    points = [sk.is_point(sketch, ref) for ref in refs]
    if all(points):
        a, b = (sk.position(sketch, ref) for ref in refs)
        return _point_dimension(a, b, label), refs
    if not any(points):
        u, v = (sk._unit(sk.curve(sketch, ref)) for ref in refs)
        if abs(sk._cross(u, v)) > sk.ANGLE_TOL:
            return "angle", refs
    return "distance", refs


def _measure(sketch, kind, refs):
    # Distance and angle use the same signs and line directions as the solver.
    if kind == "angle":
        u, v = (sk._unit(sk.curve(sketch, ref)) for ref in refs)
        return math.degrees(math.atan2(sk._cross(u, v), np.dot(u, v)))
    value = sk.constraint_residual(sketch, {"kind": kind, "refs": refs, "value": 0})[-1]
    return abs(float(value)) if kind == "distance" else float(value)


def _text(c):
    kind = c["kind"]
    if "value" not in c:
        return SYMBOLS[kind]
    prefix = {"radius": "R ", "diameter": "Ø "}.get(kind, "")
    suffix = "°" if kind == "angle" else ""
    return f'{prefix}{c["value"]:.6g}{suffix}'


def _anchor(sketch, ref):
    if sk.is_point(sketch, ref):
        return sk.position(sketch, ref)
    e = sk.curve(sketch, ref)
    if e["kind"] == "line":
        return np.mean(e["points"], axis=0)
    angle = (e["start"] + e["end"]) / 2 if e["kind"] == "arc" else math.pi / 4
    return np.array(e["center"]) + e["radius"] * np.array([math.cos(angle), math.sin(angle)])


def _unit(v):
    return v / max(np.linalg.norm(v), 1e-12)


def _normal(v):
    return np.array([-v[1], v[0]])


def _witnesses(sketch, c):
    """Endpoints of a linear measurement in sketch coordinates."""
    refs = c["refs"]
    if c["kind"] == "length":
        return np.array(sk.curve(sketch, refs[0])["points"])
    if all(sk.is_point(sketch, r) for r in refs):
        return [sk.position(sketch, r) for r in refs]
    first, second = refs
    if sk.is_point(sketch, second):
        first, second = second, first
    p = _anchor(sketch, first)
    line = sk.curve(sketch, second)
    return p, p - _normal(sk._unit(line)) * sk._signed_distance(p, line)


def _line(painter, a, b):
    painter.drawLine(QPointF(*a), QPointF(*b))


def _arrow(painter, tip, direction):
    u = _unit(direction)
    for sign in (-1, 1):
        _line(painter, tip, tip + 7 * u + sign * 2.6 * _normal(u))


def _angle_lines(painter, lines, label):
    (a, b), (c, d) = lines
    u, v = _unit(b - a), _unit(d - c)
    cross = sk._cross(u, v)
    if abs(cross) < sk.ANGLE_TOL:
        _line(painter, (a + b) / 2, label)
        return
    vertex = a + u * sk._cross(c - a, v) / cross
    sweep = math.atan2(cross, np.dot(u, v))
    radius = max(12, np.linalg.norm(label - vertex))
    angles = np.linspace(0, sweep, 49)
    arc = vertex + radius * (np.outer(np.cos(angles), u) + np.outer(np.sin(angles), _normal(u)))
    painter.drawPolyline(QPolygonF([QPointF(*p) for p in arc]))
    for start, end, inside in ((a, arc[0], arc[1]), (c, arc[-1], arc[-2])):
        _line(painter, start, end)
        _arrow(painter, end, inside - end)
    closest = arc[np.argmin(np.linalg.norm(arc - label, axis=1))]
    _line(painter, closest, label)


def _dimension_lines(painter, sketch, screen, c, label):
    kind, refs = c["kind"], c["refs"]
    if kind == "angle":
        lines = [[screen(p) for p in sk.curve(sketch, ref)["points"]] for ref in refs]
        _angle_lines(painter, lines, label)
    elif kind in ("radius", "diameter"):
        e = sk.curve(sketch, refs[0])
        center = screen(e["center"])
        radius = screen(_anchor(sketch, refs[0])) - center
        if e["kind"] == "circle" and np.linalg.norm(label - center) > 1:
            radius = _unit(label - center) * np.linalg.norm(radius)
        tip = center + radius
        if kind == "diameter":
            _line(painter, center, center - radius)
            _arrow(painter, center - radius, radius)
        _line(painter, center, tip)
        _line(painter, tip, label)
        _arrow(painter, tip, -radius)
    else:
        a, b = (screen(p) for p in _witnesses(sketch, c))
        if kind in ("dx", "dy"):
            axis = [1, 0] if kind == "dx" else [0, 1]
            u = _unit(screen(axis) - screen([0, 0]))
        else:
            u = _unit(b - a)
        first, last = (label + np.dot(p - label, u) * u for p in (a, b))
        for p, q in ((a, first), (b, last)):
            extension = _unit(q - p)
            _line(painter, p + 3 * extension, q + 4 * extension)
        _line(painter, first, label)
        _line(painter, last, label)
        _arrow(painter, first, last - first)
        _arrow(painter, last, first - last)


def _auto_label(sketch, screen, c, center, lanes):
    refs = c["refs"]
    kind = c["kind"]
    if kind in ("length", "dx", "dy", "distance"):
        a, b = (screen(p) for p in _witnesses(sketch, c))
        middle = (a + b) / 2
        if kind not in ("dx", "dy"):
            normal = _normal(_unit(b - a))
            return middle + (40 if np.dot(normal, middle - center) >= 0 else -40) * normal
        # Keep projected dimensions outside the measured interval. Stack
        # overlapping spans in separate rows (dx) or columns (dy).
        axis = int(kind == "dy")
        side = 1 if b[1-axis] >= center[1-axis] else -1
        start, end = sorted((a[axis], b[axis]))
        level = max(side * a[1-axis], side * b[1-axis]) + 38
        for lo, hi, previous in sorted(lanes[kind], key=lambda entry: side * entry[2]):
            if start <= hi and end >= lo and abs(level - side * previous) < 26:
                level = side * previous + 26
        lanes[kind].append((start, end, side * level))
        middle[1-axis] = side * level
        return middle
    if kind in ("diameter", "radius"):
        e = sk.curve(sketch, refs[0])
        if e["kind"] == "circle":
            origin = screen(e["center"])
            direction = np.where(origin > center, -1, 1)
            radius = np.linalg.norm(screen(_anchor(sketch, refs[0])) - origin)
            return origin + (radius + 34) * _unit(direction)
    anchors = [screen(_anchor(sketch, ref)) for ref in refs]
    return np.mean(anchors, axis=0) + ([26, -26] if "value" in c else [13, -14])


def _sketch_center(sketch):
    points = list(sketch["points"].values())
    return np.mean(points, axis=0) if points else [0, 0]


def _label_rect(metrics, text, center, occupied):
    width = max(19, metrics.horizontalAdvance(text) + 10)
    height = max(19, metrics.height() + 4)
    rect = QRectF(0, 0, width, height)
    rect.moveCenter(QPointF(*center))
    for dx, dy in ((0, 0), (-1, 0), (0, 1), (0, -1), (1, 0), (-1, 1), (-1, -1), (1, 1), (1, -1)):
        trial = rect.translated(dx * (width + 4), dy * (height + 4))
        if not any(trial.intersects(other) for other, _ in occupied):
            return trial
    return rect


def _draw_label(painter, rect, text, color):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(19, 38, 56, 216))
    painter.drawRoundedRect(rect, 3, 3)
    painter.setPen(QColor(color))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class DimensionController:
    """Keep the provisional dimension out of the sketch until placement."""

    def __init__(self, editor):
        self.editor = editor
        self.preview = self.candidate = None
        self.tooltip = self.hover_error = ""

    @property
    def active(self):
        return self.preview is not None

    def clear_hover(self):
        self.candidate = None
        self.tooltip = self.hover_error = ""

    def cancel(self):
        self.preview = None
        self.clear_hover()

    def begin(self, tool):
        editor = self.editor
        refs = [r for r in editor.selection if r[0] != "c"]
        count = 1 if tool == "dimension" else sk.constraint_count(tool)
        limit = 2 if tool == "dimension" else count
        if len(refs) < count or (tool == "dimension" and len(refs) == 1 and
                                 refs[0] in (sk.ORIGIN, sk.H_AXIS, sk.V_AXIS)):
            return
        if len(refs) > limit:
            editor.show_error(f"Select at most {limit} element(s).")
            return
        self.tool, self.refs = tool, refs
        editor.preselection = None
        self.clear_hover()
        try:
            self.preview = self._measure_at(refs, _anchor(editor.sketch, refs[0]))
        except ValueError as error:
            editor.show_error(str(error))
            return
        # Place the first preview clear of the selected curve, even if numeric
        # input is accepted before the mouse has moved.
        center = editor.screen(_sketch_center(editor.sketch))
        label = _auto_label(editor.sketch, editor.screen, self.preview, center, {"dx": [], "dy": []})
        origin = editor.screen([0, 0])
        editor.hover = ((label - origin) / (editor.screen([1, 1]) - origin)).tolist()
        self.preview["label"] = editor.hover
        editor.draw()

    def _measure_at(self, refs, label):
        sketch = self.editor.sketch
        kind, refs = _infer(sketch, refs, label) if self.tool == "dimension" else (self.tool, refs)
        sk.check_selection(sketch, kind, refs)
        return {"kind": kind, "refs": refs, "label": list(label), "value": _measure(sketch, kind, refs)}

    def prompt(self):
        if self.hover_error:
            return self.hover_error
        if self.candidate:
            return f'Click to select the second element for {DIMENSIONS[self.candidate["kind"]]}.'
        prefix = "Select another element or click" if self.tool == "dimension" and len(self.refs) == 1 else "Click"
        return f'{prefix} to place {DIMENSIONS[self.preview["kind"]]}. Type a value or press N to edit. Esc cancels.'

    def _commit(self, value):
        c = self.preview
        candidate = deepcopy(self.editor.sketch)
        sk.add_constraint(candidate, c["kind"], c["refs"], value, label=c["label"])
        self.cancel()
        self.editor.apply(candidate, reject_redundant=True)

    def numeric(self):
        if not self.active:
            return False
        # Hover never adds an implicit reference to a numeric edit.
        self.clear_hover()
        self.editor.preselection = None
        self.editor.annotations.update()
        kind = self.preview["kind"]
        field = "Value (deg)" if kind == "angle" else "Value (mm)"
        self.editor.open_input([(field, self.preview["value"])], lambda v: self._commit(v[field]), DIMENSIONS[kind])
        return True

    def _tooltip(self, raw):
        editor = self.editor
        cursor = QPointF(*editor.screen(raw))
        cid = next((i for rect, i in reversed(editor.label_hits) if rect.contains(cursor)), None)
        text = ""
        if cid is not None:
            c = next((c for c in editor.sketch["constraints"] if c["id"] == cid), None)
            if c:
                name = DIMENSIONS.get(c["kind"], c["kind"].capitalize())
                text = f"{name}  ·  Drag to move"
                if "value" in c:
                    text += "  ·  Double-click to edit"
        self.tooltip = text

    def pointer(self, stage, raw, dragged):
        editor = self.editor
        if not self.active:
            if stage == "hover" and editor.tool == "Select":
                self._tooltip(raw)
            return False
        if editor.input is not None:
            return True
        editor.hover = list(raw)
        self.preview = self._measure_at(self.refs, raw)
        self.clear_hover()
        if self.tool == "dimension" and len(self.refs) == 1:
            # Dragging places the first measure even when released over a curve.
            hit = None if dragged else editor.hit(raw, include_labels=False)
            editor.preselection = hit if hit not in self.refs else None
            if editor.preselection:
                try:
                    self.candidate = self._measure_at([*self.refs, hit], raw)
                except ValueError as error:
                    editor.preselection = None
                    self.hover_error = str(error)
        if stage == "release" and not self.hover_error:
            if self.candidate:
                self.cancel()
                editor.selection.append(editor.preselection)
                self.begin("dimension")
                return True
            try:
                self._commit(self.preview["value"])
            except ValueError as error:
                editor.show_error(str(error))
        else:
            editor.annotations.update()
        return True

    def paint(self, painter, sketch=None):
        editor = self.editor
        if sketch is None:
            sketch = editor.sketch
        editor.label_hits = []
        painter.save()
        labels = []
        lanes = {"dx": [], "dy": []}
        sketch_center = editor.screen(_sketch_center(sketch))
        # Manual positions take priority. Reserve their rectangles before
        # placing automatic dimensions and finally the geometric symbols.
        for c in sorted(sketch["constraints"], key=lambda c: ("label" not in c, "value" not in c,
                                                               abs(c.get("value", 0)))):
            if not (editor.show_dimensions if "value" in c else editor.show_constraints):
                continue
            ref = ("c", c["id"])
            color = (ERROR if c["id"] in editor.problem else SELECTED if ref in editor.selection
                     else HOVER if ref == editor.preselection else "#a6f0b4")
            manual = "label" in c
            center = (editor.screen(c["label"]) if manual else
                      _auto_label(sketch, editor.screen, c, sketch_center, lanes))
            text = _text(c)
            rect = _label_rect(painter.fontMetrics(), text, center, [] if manual else editor.label_hits)
            editor.label_hits.append((rect, c["id"]))
            labels.append((rect, text, color))
            if "value" in c:
                painter.setPen(QPen(QColor(color), 1))
                _dimension_lines(painter, sketch, editor.screen, c, np.array(rect.center().toTuple()))
        for label in labels:
            _draw_label(painter, *label)
        painter.restore()

    def paint_preview(self, painter):
        if not self.active:
            return
        c, editor = self.candidate or self.preview, self.editor
        center = editor.screen(c["label"])
        if self.candidate:
            center += [28, -24]
        painter.save()
        painter.setPen(QPen(QColor(HOVER), 1.3))
        _dimension_lines(painter, editor.sketch, editor.screen, c, center)
        text = _text(c)
        _draw_label(painter, _label_rect(painter.fontMetrics(), text, center, []), text, HOVER)
        painter.restore()
