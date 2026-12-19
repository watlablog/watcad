"""Interactive Sketcher dimensions and screen-space constraint annotations."""

from copy import deepcopy
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF, QRegion

from . import sketch as sk
from .sketch import measure as _measure
from .sketchdrag import connected
from .sketchcanvas import ERROR, HOVER, SELECTED, SYMBOLS, draw_text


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
            kind = sk.curve(sketch, ref)["kind"]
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


def _text(c):
    kind = c["kind"]
    if "value" not in c:
        return SYMBOLS[kind]
    prefix = {"radius": "R ", "diameter": "Ø "}.get(kind, "")
    suffix = "°" if kind == "angle" else ""
    text = f'{prefix}{c["value"]:.6g}{suffix}'
    return f"({text})" if c.get("reference") else text


def reference_measurement(sketch, kind, refs, measured):
    """Test the current measured value, never an edited target or a failed solve."""
    if not any(r[0] in ("p", "start", "end", "e") for r in refs):
        return True
    component = connected(sketch, refs)
    if not component["constraints"]:
        return False
    for old in component["constraints"]:
        if old["refs"] == refs and (old["kind"] == kind or
                                   {old["kind"], kind} == {"diameter", "radius"}):
            return True
    # A constraint implied indirectly (e.g. a fixed radius or rectangle
    # width via two corners) has no independent row at the current value.
    before = sk.solve(component)
    if not before.success:
        return False
    sk.add_constraint(component, kind, refs, measured)
    trial = sk.solve(component)
    return trial.success and trial.dof == before.dof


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


def _angle_lines(painter, screen, lines, label):
    (a, b), (c, d) = lines
    u, v = _unit(b - a), _unit(d - c)
    cross = sk._cross(u, v)
    if abs(cross) < sk.ANGLE_TOL:
        _line(painter, screen((a + b) / 2), screen(label))
        return
    vertex = a + u * sk._cross(c - a, v) / cross
    sweep = math.atan2(cross, np.dot(u, v))
    pixels_per_mm = math.dist(screen(vertex + u), screen(vertex))
    radius = max(math.dist(label, vertex), 12 / max(pixels_per_mm, 1e-9))
    angles = np.linspace(0, sweep, 49)
    # Project the two radial vectors once. A circular arc becomes an ellipse
    # under an oblique view, while arrowheads keep their pixel size.
    origin = screen(vertex)
    x = screen(vertex + radius * u) - origin
    y = screen(vertex + radius * _normal(u)) - origin
    arc = origin + np.outer(np.cos(angles), x) + np.outer(np.sin(angles), y)
    painter.drawPolyline(QPolygonF([QPointF(*p) for p in arc]))
    for start, end, inside in ((a, arc[0], arc[1]), (c, arc[-1], arc[-2])):
        _line(painter, screen(start), end)
        _arrow(painter, end, inside - end)
    label = screen(label)
    closest = arc[np.argmin(np.linalg.norm(arc - label, axis=1))]
    _line(painter, closest, label)


def _linear_axis(kind, a, b):
    if kind == "dx":
        return np.array([1., 0.])
    if kind == "dy":
        return np.array([0., 1.])
    return _unit(b - a)


def _span(painter, a, b, text_width):
    """Keep the arrowheads outside when the text cannot fit between them."""
    _line(painter, a, b)
    outside = math.dist(a, b) < text_width + 22
    for tip, opposite in ((a, b), (b, a)):
        direction = _unit(opposite - tip)
        if outside:
            direction = -direction
            _line(painter, tip, tip + 12 * direction)
        _arrow(painter, tip, direction)


def _dimension_lines(painter, sketch, editor, c, rect):
    screen = editor.screen
    center = np.array(rect.center().toTuple())
    label = editor.unproject(center)
    if label is None:
        return
    kind, refs = c["kind"], c["refs"]
    if kind == "angle":
        lines = [np.array(sk.curve(sketch, ref)["points"]) for ref in refs]
        _angle_lines(painter, screen, lines, label)
    elif kind in ("radius", "diameter"):
        e = sk.curve(sketch, refs[0])
        origin = np.array(e["center"])
        point = _anchor(sketch, refs[0])
        if e["kind"] == "circle" and math.dist(label, origin) > sk.EPS:
            point = origin + _unit(label - origin) * e["radius"]
        tip = screen(point)
        if kind == "diameter":
            _span(painter, screen(2 * origin - point), tip, rect.width())
            if e["kind"] == "arc" or math.dist(label, origin) > e["radius"]:
                _line(painter, tip, center)
        else:
            _line(painter, screen(origin), tip)
            _line(painter, tip, center)
            _arrow(painter, tip, screen(origin) - tip)
    else:
        a, b = _witnesses(sketch, c)
        u = _linear_axis(kind, a, b)
        first, last = (screen(label + np.dot(p - label, u) * u) for p in (a, b))
        for p, q in ((screen(a), first), (screen(b), last)):
            extension = _unit(q - p)
            _line(painter, p + 3 * extension, q + 4 * extension)
        _span(painter, first, last, rect.width())
        if np.dot(first - center, last - center) > 0:
            _line(painter, min((first, last), key=lambda p: math.dist(p, center)), center)


def _auto_label(sketch, editor, c, center, lanes, text_width=24):
    screen = editor.screen
    refs = c["refs"]
    kind = c["kind"]
    if kind in ("length", "dx", "dy", "distance"):
        p, q = _witnesses(sketch, c)
        a, b = screen(p), screen(q)
        middle = (a + b) / 2
        axis = _linear_axis(kind, p, q)
        zero = screen([0, 0])
        direction = screen(axis) - zero
        tangent = _unit(direction)
        normal = _normal(tangent)
        # Lanes follow the projected H/V directions, including a rolled camera.
        reference = b if kind in lanes else middle
        side = 1 if np.dot(reference - center, normal) >= 0 else -1
        level = max(side * np.dot(a, normal), side * np.dot(b, normal)) + 38
        if kind in lanes:
            start, end = sorted((np.dot(a, tangent), np.dot(b, tangent)))
            for lo, hi, previous in sorted(lanes[kind], key=lambda entry: side * entry[2]):
                if start <= hi and end >= lo and abs(level - side * previous) < 26:
                    level = side * previous + 26
            lanes[kind].append((start, end, side * level))
        # The extension lines need not be perpendicular on screen.
        extension = screen(_normal(axis)) - zero
        height = np.dot(extension, normal)
        if abs(height) < 1e-9:
            return middle + [26, -26]
        middle += extension * ((side * level - np.dot(middle, normal)) / height)
        span = abs(np.dot(q - p, axis)) * np.linalg.norm(direction)
        if span < text_width + 22:
            middle += tangent * ((span + text_width) / 2 + 18)
        return middle
    if kind in ("diameter", "radius"):
        e = sk.curve(sketch, refs[0])
        if e["kind"] == "circle":
            origin = screen(e["center"])
            direction = _unit(np.where(origin > center, -1, 1))
            hv = editor.unproject(origin + direction)
            if hv is None:
                return origin
            tip = screen(e["center"] + e["radius"] * _unit(hv - e["center"]))
            return tip + 34 * direction
    anchors = [screen(_anchor(sketch, ref)) for ref in refs]
    if kind in ("horizontal", "vertical") and len(refs) == 1:
        # Keep the glyph off its own segment even on a rolled plane.
        a, b = map(screen, sk.curve(sketch, refs[0])["points"])
        normal = _normal(_unit(b - a))
        side = 1 if np.dot(center - anchors[0], normal) >= 0 else -1
        return anchors[0] + side * 16 * normal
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
        if occupied is None or not occupied.intersects(trial.toAlignedRect()):
            return trial
    return rect


def _gap(metrics, rect, text):
    # Hit boxes stay large enough to drag, independently of the line break.
    gap = QRectF(0, 0, metrics.horizontalAdvance(text) + 6, metrics.height() + 4)
    gap.moveCenter(rect.center())
    return QRegion(gap.toAlignedRect())


def _clip(painter, holes):
    if not holes.isEmpty():
        painter.setClipRegion(QRegion(painter.window()).subtracted(holes), Qt.ClipOperation.IntersectClip)


class DimensionController:
    """Keep the provisional dimension out of the sketch until placement."""

    def __init__(self, editor):
        self.editor = editor
        self.preview = self.candidate = None
        self.tooltip = self.hover_error = ""
        self._gaps = QRegion()
        self._occupied = QRegion()
        self.use_radius = False
        self._measurements = {}

    @property
    def circle_mode(self):
        if not self.active or self.tool != "dimension" or len(self.refs) != 1:
            return False
        ref = self.refs[0]
        return ref[0] == "e" and sk.entity(self.editor.sketch, ref)["kind"] == "circle"

    def set_radius(self, enabled):
        self.use_radius = enabled
        if self.circle_mode:
            if self.editor.input:
                self.editor.close_input()
            self.clear_hover()
            self.preview = self._measure_at(self.refs, self.preview["label"])
            self.editor.draw()

    def _source(self, refs):
        return self.editor.selection_sketch if any(r[0] == "external" for r in refs) else self.editor.sketch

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
        self._measurements.clear()
        self.tool, self.refs = tool, refs
        editor.preselection = None
        self.clear_hover()
        if len(refs) == 1 and refs[0][0] == "external":
            return  # wait for a local witness
        source = self._source(refs)
        try:
            self.preview = self._measure_at(refs, _anchor(source, refs[0]))
        except ValueError as error:
            if tool == "dimension" and len(refs) > 1:
                editor.selection[:] = refs[:1]
            editor.show_error(str(error))
            return
        # Place the first preview clear of the selected curve, even if numeric
        # input is accepted before the mouse has moved.
        center = editor.screen(_sketch_center(editor.sketch))
        label = _auto_label(source, editor, self.preview, center, {"dx": [], "dy": []})
        hv = editor.unproject(label)
        if hv is None:
            return
        editor.hover = hv.tolist()
        self.preview["label"] = editor.hover
        editor.draw()

    def _measure_at(self, refs, label):
        sketch = self._source(refs)
        if len(refs) == 2 and self.tool == "dimension":
            if all(r[0] in ("external", "o", "h", "v") for r in refs):
                raise sk.SketchError("Select an element in the current sketch.")
            if any(r[0] == "external" for r in refs):
                refs = [self.editor.relations.center(r) if r[0] == "external" else r for r in refs]
                sketch = self._source(refs)
        kind, refs = _infer(sketch, refs, label) if self.tool == "dimension" else (self.tool, refs)
        if self.use_radius and self.tool == "dimension" and kind == "diameter":
            kind = "radius"
        sk.check_selection(sketch, kind, refs)
        key = kind, tuple(refs)
        if key not in self._measurements:
            value = _measure(sketch, kind, refs)
            self._measurements[key] = value, reference_measurement(sketch, kind, refs, value)
        value, reference = self._measurements[key]
        c = {"kind": kind, "refs": refs, "label": list(label), "value": value}
        if reference:
            c["reference"] = True
        return c

    def prompt(self):
        if self.hover_error:
            return self.hover_error
        if self.candidate:
            return f'Click to select the second element for {DIMENSIONS[self.candidate["kind"]]}.'
        if self.preview.get("reference"):
            return "Reference dimension · Click to place the measured value. Esc cancels."
        prefix = "Select another element or click" if self.tool == "dimension" and len(self.refs) == 1 else "Click"
        return f'{prefix} to place {DIMENSIONS[self.preview["kind"]]}. Type a value or press N to edit. Esc cancels.'

    def _commit(self, value):
        c = self.preview
        candidate = deepcopy(self.editor.sketch)
        refs = c["refs"]
        if any(r[0] == "external" for r in refs):
            refs = self.editor.relations.materialize(candidate, refs)
        reference = c.get("reference", False)
        dimension = sk.add_constraint(candidate, c["kind"], refs, c["value"] if reference else value,
                                      label=c["label"], reference=reference)
        self.cancel()
        self.editor.apply(candidate, reject_redundant=not reference, dimension=dimension)

    def numeric(self):
        if not self.active:
            return False
        # Hover never adds an implicit reference to a numeric edit.
        self.clear_hover()
        self.editor.preselection = None
        self.editor.annotations.update()
        if self.preview.get("reference"):
            self.editor.feedback()
            return True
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
                if c.get("reference"):
                    text = "Reference dimension · Read-only · Drag to move"
                elif "value" in c:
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
            if not dragged and not hit and editor.relations.reason:
                self.hover_error = editor.relations.reason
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

    def paint(self, painter, sketch=None, *, reserved=()):
        """Lay out all static labels before drawing any extension or leader."""
        editor = self.editor
        if sketch is None:
            sketch = editor.sketch
        editor.label_hits = []
        metrics = painter.fontMetrics()
        self._gaps = QRegion()
        for rect in reserved:
            self._gaps |= QRegion(rect.toAlignedRect())
        self._occupied = QRegion(self._gaps)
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
            if c.get("reference"):
                c = dict(c, value=_measure(sketch, c["kind"], c["refs"]))
                if ref not in editor.selection and ref != editor.preselection:
                    color = ERROR
            manual = "label" in c
            text = _text(c)
            center = (editor.screen(c["label"]) if manual else
                      _auto_label(sketch, editor, c, sketch_center, lanes, metrics.horizontalAdvance(text) + 10))
            rect = _label_rect(metrics, text, center, None if manual else self._occupied)
            self._occupied |= QRegion(rect.toAlignedRect())
            editor.label_hits.append((rect, c["id"]))
            self._gaps |= _gap(metrics, rect, text)
            labels.append((rect, text, color, c))
        painter.save()
        _clip(painter, self._gaps)
        for rect, _, color, c in labels:
            if "value" in c:
                painter.setPen(QPen(QColor(color), 1))
                _dimension_lines(painter, sketch, editor, c, rect)
        painter.restore()
        for rect, text, color, _ in labels:
            draw_text(painter, rect, text, color)

    def paint_overlay(self, painter, cached, *, preview=True, reserved=()):
        """Also break cached lines under a moving annotation, without a full redraw."""
        editor = self.editor
        live = QRegion()
        for area in reserved:
            live |= QRegion(area.toAlignedRect())
        if preview and self.active:
            c = self.candidate or self.preview
            center = editor.screen(c["label"])
            if self.candidate:
                center += [28, -24]
            text = _text(c)
            metrics = painter.fontMetrics()
            rect = _label_rect(metrics, text, center, self._occupied if self.candidate else None)
            live |= _gap(metrics, rect, text)
        painter.save()
        _clip(painter, live)
        painter.drawPixmap(0, 0, cached)
        painter.restore()
        if not preview or not self.active:
            return
        painter.save()
        _clip(painter, self._gaps | live)
        color = ERROR if c.get("reference") else HOVER
        painter.setPen(QPen(QColor(color), 1.3))
        _dimension_lines(painter, self._source(c["refs"]), editor, c, rect)
        painter.restore()
        draw_text(painter, rect, text, color)
