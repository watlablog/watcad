"""Modeless definition panel shared by datum, curve and surface commands."""

from copy import deepcopy

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QListWidget, QMenu, QSpinBox, QVBoxLayout, QWidget,
)

from .geometrydefs import METHODS, SINGLE as _SINGLE
from .geometryicons import geometry_icon
from .geometryresults import GeometryResults
from .panels import SelectionField, number, panel_button


_TYPES = {
    "origin": "point", "center": "point", "point": "point", "points": "point",
    "planes": "plane face surface", "plane": "plane face surface",
    "axis": "line edge global", "line": "line edge global", "lines": "line edge global",
    "direction": "line edge global plane face", "surface": "surface face plane",
    "curve": "curve edge line circle arc spline", "upto": "plane face surface point",
    "start_tangent": "line edge global", "end_tangent": "line edge global",
    "profile": "curve edge sketch line circle arc spline",
    "source": "face surface edge line arc circle curve spline",
    "projected": "point curve edge sketch line circle arc spline",
    "support": "plane face surface",
    "first": "solid plane face surface edge line circle arc curve spline sketch",
    "second": "solid plane face surface edge line circle arc curve spline sketch",
    "elements": "point curve edge line circle arc spline face surface",
    "target": "curve edge line circle arc spline face surface",
    "cutter": "point plane curve edge line circle arc spline face surface sketch",
}
_OPTIONAL = ("origin", "start_tangent", "end_tangent", "upto")
_LISTS = ("points", "lines", "planes", "profile", "projected", "elements")
_OPERATIONS = {
    "Projection": "projected support nearest",
    "Intersection": "first second",
    "Boundary": "source mode",
    "Join": "elements tolerance connectivity manifold tangency keep_inputs",
    "Split": "target cutter other both keep_inputs",
    "Trim": "target cutter other other2 keep_inputs",
}
_OPTIONS = {
    "mode": (("all", "All boundaries"), ("outer", "Outer boundary"), ("inner", "Inner boundaries"),
             ("complete", "Complete boundary"), ("point", "Point continuity"),
             ("tangent", "Tangent continuity"), ("none", "No propagation")),
    "propagation": (("none", "No propagation"), ("tangent", "Tangent continuity")),
}
_BOOL = ("reverse", "closed", "symmetric", "project", "nearest", "connectivity", "manifold",
         "tangency", "keep_inputs", "other", "other2", "both")
_LABELS = {
    "project": "Project axis onto plane", "origin": "Relative to", "upto": "Up to", "reverse": "Reverse direction",
    "start_strength": "Start strength", "end_strength": "End strength",
    "first": "Element 1", "second": "Element 2", "source": "Boundary of", "mode": "Propagation",
    "nearest": "Nearest solution", "tolerance": "Merging distance",
    "connectivity": "Check connectivity", "manifold": "Check manifold", "tangency": "Check tangency",
    "keep_inputs": "Keep inputs visible", "cutter": "Cutting element",
    "other": "Other side", "other2": "Other side of second element", "both": "Keep both sides",
}
_DEFAULTS = {"ratio": .5, "u": .5, "length": 20., "end": 20., "angle": 90.,
             "radius": 10., "offset": 10., "c": 1., "start_strength": 1., "end_strength": 1.,
             "tolerance": .001}


def _label(key):
    return _LABELS.get(key, key.replace("_", " ").capitalize())


def _matching_row(refs, picked):
    # The stored topology check is absent from a fresh viewport pick.
    for row, stored in enumerate(refs):
        if isinstance(stored, dict) and "signature" in stored:
            stored = {k: v for k, v in stored.items() if k != "signature"}
        if stored == picked:
            return row


def _reference_type(ref, kind, document):
    if isinstance(ref, (list, tuple)):
        return "point"
    if isinstance(ref, str):
        return "global" if ref in ("X", "Y", "Z") else "plane"
    if "geometry" in ref and (not kind or kind.lower() == "geometry"):
        kind = next((g["kind"] for g in getattr(document, "geometry_features", ())
                     if g["id"] == ref["geometry"]), None)
    if not kind:
        kind = ref.get("kind") or next((k for k in ("plane", "global", "sketch") if k in ref), "")
    kind = kind.lower()
    if kind in ("extrude", "revolve", "fill", "extract", "sheet"):
        return "surface"
    if kind in ("composite", "projection", "intersection", "boundary"):
        return "curve"
    return kind


def accepts_reference(command, method, key, kind):
    if key == "curve" and command == "Point" and method == "center":
        return kind in ("circle", "arc", "edge", "face", "surface", "sketch")
    if key == "surface" and command == "Extract":
        return kind in ("face", "surface")
    if key == "elements" and command == "Join" and kind == "point":
        return False
    if key == "cutter" and command == "Trim" and kind in ("point", "plane"):
        return False
    return kind in _TYPES.get(key, "").split() or (kind == "sketch" and key == "curve")


class GeometryPanel(QDialog):
    """Edit a disposable feature, leaving history and nested drafts to the controller."""

    parameters_changed = Signal()
    target_changed = Signal()
    evaluate_requested = Signal(bool)
    cancel_requested = Signal()
    create_requested = Signal(str)

    def __init__(self, feature, parent=None, *, document=None, editing=False):
        super().__init__(parent, Qt.WindowType.Tool)
        self.document = document
        self.feature = feature
        self.kind = feature["kind"]
        self.params = feature.setdefault("params", {})
        self.editing = editing
        self.target = ""
        self._busy = False
        self._insert_row = None
        self._names = {}
        self.setWindowTitle(f"{self.kind} Definition")
        self.setWindowIcon(geometry_icon(self.kind))
        self.setStyleSheet("""
            QComboBox[armed="true"] {background: #2163a9; color: white;
                border: 1px solid #134780; border-radius: 3px; padding: 3px;}
            QListWidget[armed="true"] {border: 1px solid #2163a9;}
        """)
        layout = QVBoxLayout(self)
        self.inputs = QWidget()
        self.rows = QVBoxLayout(self.inputs)
        self.rows.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.inputs)
        self.method = QComboBox()
        self.method.setAccessibleName("Type")
        methods = METHODS.get(self.kind, {})
        if self.kind == "Projection":
            methods = {"normal": ("Normal", ""), "direction": ("Along a direction", "")}
        elif self.kind == "Extract":
            methods = {"single": ("Single face", ""), "multiple": ("Multiple elements", "")}
        if methods:
            for method, (label, _) in methods.items():
                self.method.addItem(label, method)
            current = self.params.get("method")
            if self.kind == "Projection" and "direction" in self.params:
                current = "direction"
            elif self.kind == "Extract" and "elements" in self.params:
                current = "multiple"
            self.method.setCurrentIndex(max(0, self.method.findData(current)))
            self.method.currentIndexChanged.connect(self._switch)
            top = QFormLayout()
            top.addRow("Type", self.method)
            self.rows.addLayout(top)
        self.body = None
        self.results = None
        if self.kind in ("Projection", "Intersection", "Boundary", "Split", "Trim"):
            self.results = GeometryResults(self)
            self.rows.addWidget(self.results)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b43628")
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.ok = panel_button(actions, "OK", lambda: self.evaluate_requested.emit(True), primary=True)
        self.preview = panel_button(actions, "Preview", lambda: self.evaluate_requested.emit(False))
        self.cancel = panel_button(actions, "Cancel", self.reject)
        self.setFixedWidth(386)
        self._build()

    def _keys(self):
        if self.kind == "Extract":
            return ["surface"] if self.method.currentData() == "single" else ["elements", "propagation"]
        if self.kind == "Projection" and self.method.currentData() == "direction":
            return ["projected", "support", "direction", "nearest"]
        if self.kind in _OPERATIONS:
            return _OPERATIONS[self.kind].split()
        if self.kind in _SINGLE:
            return _SINGLE[self.kind].split()
        keys = METHODS[self.kind][self.method.currentData()][1].split()
        if self.kind == "Line":
            keys.extend(("start", "end", "upto", "symmetric", "reverse"))
        if self.kind == "Arc" and self.method.currentData() not in ("three_points", "two_points_radius"):
            keys.extend(("start", "end"))
        return keys

    def _optional(self, key):
        return key in _OPTIONAL or (key == "point" and self.kind == "Plane"
                                    and self.method.currentData() == "normal")

    def _count(self, key):
        if key in ("profile", "projected"):
            return 1, None
        if key == "elements":
            return (2 if self.kind == "Join" else 1), None
        if key == "points":
            if self.kind == "Spline":
                return 3, None
            if self.method.currentData() == "mean":
                return 3, None
            if self.method.currentData() == "three_points":
                return 3, 3
        return 2, 2

    def _switch(self):
        # Avoid keeping unrelated references after switching definition types.
        # For example, a point-axis definition must not retain a plane support.
        old = self.params.copy()
        self.params.clear()
        if self.kind == "Extract" and "surface" in old:
            first = deepcopy(old["surface"])
            if "face" in old:
                first["face"] = old["face"]
            old["elements"] = [first]
        for key in self._keys():
            if key not in old or key == "v" or (key == "end" and self.method.currentData() == "two_points"):
                continue
            if key in _LISTS:
                limit = self._count(key)[1]
                if limit and len(old[key]) > limit:
                    continue
            self.params[key] = old[key]
        self._build()
        self._changed()

    def _build(self):
        if self.body is not None:
            self.rows.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.body = QWidget()
        self.rows.insertWidget(self.rows.count() - int(self.results is not None), self.body)
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.fields = {}
        self.references = []
        self._insert_row = None
        self.repeat = self.quantity = self.end_limit = self.face_number = None
        method = self.method.currentData()
        if method and self.kind not in ("Projection", "Extract"):
            self.params["method"] = method
        for key in self._keys():
            if key in _TYPES:
                self.references.append(key)
                if key in _LISTS:
                    self._list(key)
                else:
                    self._field(key)
            elif key in _OPTIONS:
                box = QComboBox()
                for value, title in _OPTIONS[key]:
                    box.addItem(title, value)
                box.setCurrentIndex(box.findData(self.params.setdefault(key, _OPTIONS[key][0][0])))
                box.currentIndexChanged.connect(lambda _, k=key, b=box: self._set(k, b.currentData()))
                self.fields[key] = box
                self.form.addRow(_label(key), box)
            elif key in _BOOL:
                check = QCheckBox(_label(key))
                check.setChecked(self.params.setdefault(key, key in ("connectivity", "manifold")))
                check.toggled.connect(lambda checked, k=key: self._set(k, checked))
                self.fields[key] = check
                self.form.addRow("", check)
            elif key == "solution":
                widget = QSpinBox()
                widget.setRange(1, 100 if self.kind == "Point" else 2)
                widget.setValue(self.params.setdefault(key, 1))
                widget.valueChanged.connect(lambda value: self._set("solution", value))
                self.fields[key] = widget
                self.form.addRow("Solution", widget)
            else:
                self._number(key)
        if "surface" in self.references:
            self.face_number = QSpinBox()
            self.face_number.setRange(1, 100000)
            self.face_number.setValue(self.params.get("face", 0) + 1)
            self.face_number.valueChanged.connect(lambda n: self._set("face", n - 1))
            self.form.addRow("Face number", self.face_number)
        if not self.editing and self.kind == "Plane" and method in ("offset", "angle"):
            self.repeat = QCheckBox("Repeat")
            self.quantity = QSpinBox()
            self.quantity.setAccessibleName("Instances")
            self.quantity.setRange(2, 100)
            self.quantity.setSuffix(" instances")
            self.quantity.setEnabled(False)
            self.repeat.toggled.connect(self.quantity.setEnabled)
            self.repeat.toggled.connect(self._changed)
            self.quantity.valueChanged.connect(self._changed)
            self.form.addRow(self.repeat, self.quantity)
        if self.kind == "Point" and method in ("on_plane", "on_surface"):
            self.use_pick = QCheckBox("Use picked position")
            self.use_pick.setChecked("picked_xyz" in self.params)
            self.use_pick.setEnabled(self.use_pick.isChecked())
            self.use_pick.toggled.connect(self._pick_position)
            self.form.addRow("", self.use_pick)
        # A complete operation opens in result-picking mode on re-edit.
        self.set_target(self._next() or ("" if self.results else next(iter(self.references), "")))
        self._sync()
        self.adjustSize()

    def _number(self, key):
        method = self.method.currentData()
        is_angle = key == "angle" or self.kind == "Arc" and key in ("start", "end")
        uv = method == "on_surface" and key in ("u", "v")
        along_curve = key == "ratio" and method in ("on_curve", "normal")
        using_distance = along_curve and "distance" in self.params
        actual = "distance" if using_distance else key
        label = _label(key)
        default = _DEFAULTS.get(actual, 0.)
        if key == "angle" and self.kind == "Revolve":
            default = 360.
        if key == "end" and self.kind == "Arc":
            default = 90.
        if uv:
            default = .5
        widget = number(self.params.get(actual, default), positive=key in ("radius", "length", "tolerance"))
        widget.setAccessibleName(label)
        if uv:
            widget.setRange(0., 1.)
        if is_angle:
            widget.setSuffix("°")
        elif not uv and actual not in ("ratio", "a", "b", "c", "start_strength", "end_strength"):
            widget.setSuffix(" mm")
        self.fields[key] = widget
        if key == "end" and method == "two_points":
            self.end_limit = limit = QCheckBox("End")
            limit.setChecked("end" in self.params)
            widget.setEnabled(limit.isChecked())
            limit.toggled.connect(widget.setEnabled)
            limit.toggled.connect(lambda checked: self._set("end", widget.value() if checked else None))
            label = limit
        else:
            self.params.setdefault(actual, widget.value())
        if actual == "radius" or along_curve:
            label = QComboBox()
            label.addItems(("Radius", "Diameter") if actual == "radius" else ("Ratio", "Distance"))
            label.setCurrentIndex(int(using_distance))

            def change_unit(index):
                if actual == "radius":
                    with QSignalBlocker(widget):
                        widget.setValue(self.params["radius"] * (2 if index else 1))
                else:
                    widget.setSuffix(" mm" if index else "")
                    self.params.pop("ratio" if index else "distance", None)
                    self._set("distance" if index else "ratio", widget.value())

            def change_number(value):
                if actual == "radius":
                    self._set("radius", value / (2 if label.currentIndex() else 1))
                else:
                    self._set("distance" if label.currentIndex() else "ratio", value)

            label.currentIndexChanged.connect(change_unit)
            widget.valueChanged.connect(change_number)
        else:
            widget.valueChanged.connect(lambda value: self._set(key, value))
        self.form.addRow(label, widget)

    def _pick_position(self, checked):
        if not checked:
            self.params.pop("picked_xyz", None)
            self.use_pick.setEnabled(False)
            self._changed()

    def _name(self, ref):
        if repr(ref) in self._names:
            return self._names[repr(ref)]
        if isinstance(ref, str):
            return ref + (" Axis" if len(ref) == 1 else " plane")
        if isinstance(ref, (list, tuple)):
            return "(" + ", ".join(f"{n:g}" for n in ref) + ")"
        for key, collection in (("geometry", "geometry_features"), ("sketch", "sketches")):
            if key in ref:
                name = next((item["name"] for item in getattr(self.document, collection, ())
                             if item["id"] == ref[key]), f"{key.title()} #{ref[key]}")
                if "entity" in ref:
                    return f"{name} · Entity.{ref['entity']}"
                if "component" in ref:
                    from .geometryview import subpart_label
                    viewport = getattr(self.parent(), "viewport", None)
                    value = viewport.geometry_layer.values.get(ref["geometry"]) if viewport else None
                    return name + " · " + subpart_label(("component", ref["component"]), value)
                if "edge" in ref:
                    name += f" · Edge {ref['edge']+1}"
                if "face" in ref:
                    name += f" · Face {ref['face']+1}"
                return name + (" · " + ref["role"].title() if isinstance(ref.get("role"), str) else "")
        if "solid" in ref:
            return next((b["name"] for b in getattr(self.document, "bodies", ())
                         if b["id"] == ref["solid"]), "Solid")
        if "picked_xyz" in ref:
            return self._name(ref["picked_xyz"])
        if "surface" in ref and "u" in ref and "v" in ref:
            return f"{self._name(ref['surface'])} · U {ref['u']:.4g}, V {ref['v']:.4g}"
        if "plane" in ref and "h" in ref and "v" in ref:
            return f"{self._name(ref['plane'])} · H {ref['h']:.4g}, V {ref['v']:.4g}"
        if "plane" in ref:
            return f"{ref['plane']} plane"
        if "global" in ref:
            return f"{ref['global']} Axis"
        if "isolated" in ref:
            return "Isolated " + ref["isolated"].get("kind", "reference")
        if "key" in ref:
            shape, faces = ref["key"]
            return shape.title() + " · " + ", ".join(f"{fid}.{role}" for fid, role in faces)
        return str(ref.get("kind", "Reference")).title()

    def _field(self, key):
        field = SelectionField(self, reference=True)
        field.setAccessibleName(_label(key))
        field.pick_requested.connect(lambda: self.set_target(key))
        self.fields[key] = field
        self._menu(field.menu, key)
        self.form.addRow(_label(key), field)

    def _menu(self, menu, key):
        options = [kind for kind in _TYPES[key].split() if self._accepts(key, kind)]
        menu.aboutToShow.connect(lambda: self.set_target(key) if self.target != key else None)
        if "global" in options:
            for axis in "XYZ":
                menu.addAction(axis + " Axis", lambda axis=axis: self.pick({"global": axis}))
        if "plane" in options:
            for plane in ("XY", "YZ", "ZX"):
                menu.addAction(plane + " plane", lambda p=plane: self.pick({"plane": p}))
        if menu.actions():
            menu.addSeparator()
        for name in ("Point", "Line", "Plane"):
            if name.lower() in options:
                menu.addAction(geometry_icon(name), "Create " + name,
                               lambda k=name: self.create_requested.emit(k))
        if ("point" in options and key not in ("upto", "elements", "projected", "cutter")) or key == "direction":
            menu.addAction("Enter XYZ…", lambda: self._xyz(key))
        menu.addAction("Select in 3D", lambda: self.set_target(key))
        menu.addAction("Clear", lambda: self._set(key, [] if key in _LISTS else None))

    def _list(self, key):
        refs = self.params.setdefault(key, [])
        if not isinstance(refs, list):
            self.params[key] = [refs]
        listing = QListWidget()
        listing.setAccessibleName(_label(key))
        listing.setFixedHeight(86)
        listing.setAlternatingRowColors(True)
        self.fields[key] = listing
        listing.itemClicked.connect(lambda: self.set_target(key))
        listing.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        menu = QMenu(listing)
        self._menu(menu, key)
        listing.customContextMenuRequested.connect(lambda point: menu.popup(listing.mapToGlobal(point)))
        self.form.addRow(_label(key), listing)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.form.addRow(row)
        if key == "points":
            panel_button(row, "XYZ…", lambda: self._xyz(key))
            listing.itemDoubleClicked.connect(lambda: self._xyz(key, replace=True))
        panel_button(row, "Insert", lambda: self._arm_row(key, False))
        panel_button(row, "Replace", lambda: self._arm_row(key, True))
        panel_button(row, "Remove", lambda: self._move(key, 0))
        panel_button(row, "↑", lambda: self._move(key, -1))
        panel_button(row, "↓", lambda: self._move(key, 1))
        for index in range(row.count()):
            button = row.itemAt(index).widget()
            button.setMinimumWidth(0)
            button.setMaximumWidth(32 if index >= row.count() - 2 else 70)

    def replace_reference(self):
        """Arm the first populated field. A list must replace, not append."""
        for key in self.references:
            if key in _LISTS and self.params.get(key):
                self.fields[key].setCurrentRow(0)
                self._arm_row(key, True)
                return
            if key in self.params and self.params[key] is not None:
                self.set_target(key)
                return

    def _arm_row(self, key, replace):
        self.set_target(key)
        row = self.fields[key].currentRow()
        if row >= 0:
            self._insert_row = (row, replace)
        self.target_changed.emit()

    def _move(self, key, delta):
        refs = self.params[key]
        row = self.fields[key].currentRow()
        if row >= 0 and 0 <= row + delta < len(refs):
            ref = refs.pop(row)
            if delta:
                refs.insert(row + delta, ref)
            self.set_target(key)
            self._changed()
            self.fields[key].setCurrentRow(min(row + delta, len(refs) - 1))

    def _xyz(self, key, replace=False):
        if key != self.target or replace:
            self.set_target(key)
        value = self.params.get(key)
        xyz = value if key not in _LISTS and isinstance(value, (list, tuple)) else (0., 0., 0.)
        if replace and self.fields[key].currentRow() >= 0:
            row = self.fields[key].currentRow()
            ref = self.params[key][row]
            if not isinstance(ref, (list, tuple)):
                self.set_error("Edit the source point, or use Replace to select another point.")
                return
            xyz = ref
        dialog = QDialog(self)
        dialog.setWindowTitle("Direction Vector" if key == "direction" else "Point Coordinates")
        form = QFormLayout(dialog)
        boxes = []
        for label, value in zip("XYZ", xyz):
            field = number(value)
            if key != "direction":
                field.setSuffix(" mm")
            form.addRow(label, field)
            boxes.append(field)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            if replace:
                self._arm_row(key, True)
            value = [box.value() for box in boxes]
            if key == "direction":
                self._set(key, value)
            else:
                self.pick(value)
        dialog.deleteLater()

    def _missing(self, key):
        if key in _LISTS:
            count, limit = self._count(key)
            return len(self.params[key]) < count or limit is not None and len(self.params[key]) > limit
        return not self._optional(key) and self.params.get(key) is None

    def _next(self):
        return next((k for k in self.references if self._missing(k)), "")

    def set_target(self, key):
        self.target = key
        self._insert_row = None
        for field in self.references:
            widget = self.fields[field]
            widget.setProperty("armed", key == field)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.target_changed.emit()

    def hint(self):
        if self._busy:
            return f"Computing {self.kind}…"
        if self.results and self.results.active:
            return self.results.hint()
        if self.target == "origin":
            return "Enter XYZ coordinates. Optionally pick a reference point for relative coordinates."
        if not self.target:
            return "Adjust the definition, then select Preview or OK."
        label = _label(self.target)
        if self.target in _LISTS:
            n = len(self.params[self.target])
            prompt = f"{label} · {n} selected. "
            if self._insert_row is not None:
                row, replace = self._insert_row
                prompt += ("Replace" if replace else "Insert before") + f" item {row + 1}."
            else:
                prompt += "Pick in 3D or in the tree."
            return prompt
        return f"Select {_label(self.target).lower()} in 3D or in the tree. Right-click the field for options."

    def is_point_target(self):
        return self.target in ("center", "origin", "point", "points")

    def _accepts(self, key, kind):
        return accepts_reference(self.kind, self.method.currentData(), key, kind)

    def preselect(self, selections):
        """Infer common definition types once, before the user chooses a Type."""
        kinds = [_reference_type(r, k, self.document) for r, k, _ in selections]
        if not kinds or self.editing:
            return
        n = kinds.count("point")
        lines = kinds.count("line") + kinds.count("edge")
        planes = sum(kinds.count(k) for k in ("plane", "face", "surface"))
        circles = any(k in ("arc", "circle") for k in kinds)
        method = None
        if self.kind == "Extract" and (len(kinds) > 1 or not planes):
            method = "multiple"
        elif self.kind == "Projection" and "global" in kinds:
            method = "direction"
        if self.kind == "Plane":
            if n >= 3:
                method = "mean" if n > 3 else "three_points"
            elif n and planes:
                method = "tangent" if "surface" in kinds else "parallel"
            elif n and lines:
                method = "point_line"
            elif lines >= 2:
                method = "two_lines"
            elif planes and lines:
                method = "angle"
            elif planes >= 2:
                method = "between"
            elif circles or "spline" in kinds:
                method = "planar_curve"
        elif self.kind == "Point":
            if n >= 2:
                method = "between"
            elif circles:
                method = "center"
            elif planes:
                method = "on_plane" if "plane" in kinds else "on_surface"
            elif not n:
                method = "on_curve"
        elif self.kind == "Line":
            if lines >= 2:
                method = "bisector"
            elif planes:
                method = "normal"
            elif lines:
                method = "point_direction"
            elif circles or "spline" in kinds:
                method = "tangent"
        elif self.kind in ("Circle", "Arc"):
            if n >= 3:
                method = "three_points"
            elif lines:
                method = "center_axis"
            elif n == 2:
                method = "center_point"
        if method:
            self.method.setCurrentIndex(self.method.findData(method))
        for ref, kind, label in selections:
            if self.target == "profile" and self.params["profile"] and self._next():
                self.set_target(self._next())
            self.pick(ref, kind, label)

    def pick(self, ref, kind=None, label="", *, xyz=None, face=None):
        """Assign a stable reference, never a renderer's cell identifier."""
        if self._busy:
            return False
        ref = deepcopy(ref)
        kind = _reference_type(ref, kind, self.document)
        if self.kind == "Extract" and self.method.currentData() == "single" and kind not in ("face", "surface"):
            self.method.setCurrentIndex(1)
        if isinstance(ref, dict):
            hit = ref.pop("hit", None)
            if ("geometry" in ref and self.kind not in _OPERATIONS
                    and not (self.kind == "Extract" and self.method.currentData() == "multiple")):
                face = ref.pop("face", face)
            if xyz is None:
                xyz = hit
        if self.kind == "Spline" and kind in ("plane", "face", "surface") and xyz is not None:
            ref = {"plane" if kind == "plane" else "surface": ref, "picked_xyz": list(xyz)}
            if face is not None:
                ref["face"] = int(face)
            kind, label = "point", ""
        key = self.target
        if not key or not self._accepts(key, kind):
            choices = [k for k in self.references if self._accepts(k, kind)]
            if not choices:
                self.set_error("This selection does not match the current definition.")
                return False
            key = next((k for k in choices if self._missing(k)), choices[0])
            self.set_target(key)
        if key == "surface":
            self.params.pop("face", None)
            if face is not None and "geometry" in ref:
                self.params["face"] = int(face)
            with QSignalBlocker(self.face_number):
                self.face_number.setValue(self.params.get("face", 0) + 1)
        if key == "source" and isinstance(ref, dict) and ("edge" in ref or ref.get("kind") == "edge"):
            if self.params["mode"] in ("all", "outer", "inner"):
                self.fields["mode"].setCurrentIndex(self.fields["mode"].findData("complete"))
        elif key == "source" and self.params["mode"] in ("complete", "point", "tangent", "none"):
            self.fields["mode"].setCurrentIndex(0)
        if label:
            self._names[repr(ref)] = label
        row = None
        multi = key in _LISTS
        if multi:
            refs = self.params[key]
            limit = self._count(key)[1]
            if self._insert_row:
                row, replace = self._insert_row
                if replace:
                    refs[row] = ref
                elif limit is not None and len(refs) == limit:
                    self.set_error("Remove a reference or use Replace.")
                    return False
                else:
                    refs.insert(row, ref)
            elif key in ("projected", "elements") and (existing := _matching_row(refs, ref)) is not None:
                refs.pop(existing)
            elif limit is not None and len(refs) == limit:
                row = self.fields[key].currentRow()
                if row < 0:
                    self.set_error("Choose a row to replace.")
                    return False
                refs[row] = ref
            else:
                row = len(refs)
                refs.append(ref)
        else:
            self.params[key] = ref
        if self.kind == "Point" and self.method.currentData() in ("on_plane", "on_surface"):
            self.params.pop("picked_xyz", None)
            if xyz is not None:
                self.params["picked_xyz"] = list(xyz)
            with QSignalBlocker(self.use_pick):
                self.use_pick.setChecked(xyz is not None)
                self.use_pick.setEnabled(xyz is not None)
        self.set_target(key if multi and limit is None and key not in ("profile", "projected") else self._next())
        self._changed()
        if row is not None:
            self.fields[key].setCurrentRow(row)
        return True

    def _set(self, key, value):
        if self.kind == "Projection" and key == "nearest":
            self.params.pop("selected", None)
        if key in ("other", "other2", "both"):
            for name in ("keep", "remove"):
                self.params.pop(name, None)
        if value is None:
            self.params.pop(key, None)
            if key == "surface":
                self.params.pop("face", None)
            if key in ("surface", "plane") and self.kind == "Point" and "picked_xyz" in self.params:
                self.params.pop("picked_xyz")
                with QSignalBlocker(self.use_pick):
                    self.use_pick.setChecked(False)
                    self.use_pick.setEnabled(False)
        else:
            self.params[key] = value
        if key in self.references:
            self.set_target(key)
        self._changed(results_changed=key == "keep_inputs")

    def _changed(self, *, results_changed=False):
        if self.results and not results_changed:
            self.results.clear()
        self.set_error("")
        self._sync()
        self.parameters_changed.emit()

    def _sync(self):
        for key in self.references:
            field = self.fields[key]
            if key in _LISTS:
                refs = self.params[key]
                row = field.currentRow()
                field.clear()
                field.addItems([f"{i}    {self._name(r)}" for i, r in enumerate(refs, 1)])
                field.setCurrentRow(row)
            else:
                field.clear()
                value = self.params.get(key)
                label = self._name(value) if value is not None else ("Optional" if self._optional(key) else "Select…")
                field.addItem(label)
                field.setToolTip(label)
        if self.face_number is not None:
            ref = self.params.get("surface")
            self.form.setRowVisible(self.face_number, isinstance(ref, dict) and "geometry" in ref)
        if self.kind == "Point" and self.method.currentData() in ("on_plane", "on_surface"):
            for key in ("h", "u", "v"):
                if key in self.fields:
                    self.fields[key].setEnabled("picked_xyz" not in self.params)
        if self.kind == "Spline":
            for end in ("start", "end"):
                self.fields[end+"_strength"].setEnabled(end+"_tangent" in self.params)
        if self.kind == "Line":
            self.fields["start"].setEnabled(not self.params["symmetric"])
            if self.end_limit is not None:
                self.end_limit.setEnabled("upto" not in self.params)
            self.fields["end"].setEnabled("upto" not in self.params and "end" in self.params)
        if self.kind == "Split":
            self.fields["other"].setEnabled(not self.params["both"])
        if self.kind == "Plane" and self.method.currentData() == "normal":
            self.fields["ratio"].setEnabled("point" not in self.params)
            self.form.labelForField(self.fields["ratio"]).setEnabled("point" not in self.params)
        ready = not self._busy and not self._next()
        self.ok.setEnabled(ready)
        self.preview.setEnabled(ready)

    @property
    def instances(self):
        return self.quantity.value() if self.repeat and self.repeat.isChecked() else 1

    def repeated_params(self):
        copies = [deepcopy(self.params) for _ in range(self.instances)]
        for i, p in enumerate(copies[1:], 2):
            p[p["method"]] *= i
        return copies

    def set_busy(self, busy):
        self._busy = busy
        self.inputs.setEnabled(not busy)
        self._sync()

    def set_error(self, message):
        self.error.setText(message)
        self.error.setVisible(bool(message))
        self.adjustSize()

    def closeEvent(self, event):
        event.ignore()
        self.cancel_requested.emit()

    def reject(self):
        self.cancel_requested.emit()
