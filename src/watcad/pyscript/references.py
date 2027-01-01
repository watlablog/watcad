"""UI for explicit, document-scoped bindings. No code is parsed or evaluated here."""

from dataclasses import replace
import json
import keyword
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QInputDialog, QLabel,
                               QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from .records import Reference, validate_references
from .snapshot import case_id, matches


def record_key(key):
    """Translate the three workbench tree key conventions to snapshot keys."""
    if not key:
        return None
    kind, uid, *extra = key
    if kind == "external":
        return "node:" + "/".join((uid[0], *uid[1]))
    if kind == "geometry" and isinstance(uid, tuple):
        node, path, geometry = uid
        return "node:" + "/".join((node, *path, f"geometry:{geometry}"))
    if kind == "node" and uid == "root":
        return "product"
    if kind == "part":
        return "part"
    if not extra and kind == "material":
        return "part"
    if extra:
        owner, = extra
        if kind == "root":
            return "sim"
        if kind == "reference":
            return "product" if uid == "product" else "part"
        if kind == "body":
            return "body:0" if uid is None else None
        if kind in ("results", "field"):
            return f"results:{owner}"
        if kind in ("force", "pressure", "traction", "gravity"):
            kind = "load"
        if kind in ("clamp", "displacement", "vertex_displacement"):
            kind = "restraint"
        if kind == "group":
            kind = "facegroup"
        if kind in ("global", "quality"):
            kind = "spec"
        if kind == "material":
            return f"case:{owner}"
    if kind in ("node", "body", "feature", "sketch", "measure", "geometry", "group", "case",
                "spec", "load", "restraint", "probe", "path", "facegroup"):
        return f"{kind}:{uid}"


def label(key, records):
    kind, _, uid = key.partition(":")
    record = records[key]
    parent = record.get("$case")
    if kind in ("load", "restraint"):
        parent = next((k.split(":")[1] for k, v in records.items() if k.startswith("case:")
                       and {"$ref": key} in v[kind + "s"]), None)
    prefix = records["case:" + parent]["name"] + " / " if parent else ""
    if "$owner" in record:
        prefix = records[record["$owner"]]["name"] + " / "
        kind = uid.rsplit("/", 1)[-1].partition(":")[0]
    suffix = "/".join(item[-6:] for item in uid.split("/"))
    return f"{prefix}{record['name']}  ·  {kind}" + (f"  [{suffix}]" if uid else "")


def _identifier(text):
    name = re.sub(r"\W+", "_", text.lower()).strip("_")
    return name if name.isidentifier() and not keyword.iskeyword(name) and name != "wcad" else "item"


def _properties(record, prefix=""):
    for key, value in record.items():
        if key.startswith("$") or not key.isidentifier() or keyword.iskeyword(key):
            continue
        if isinstance(value, dict):
            if "$error" in value:
                continue
            if not any(k.startswith("$") for k in value) and not prefix:
                yield from _properties(value, key + ".")
                continue
        yield prefix + key


class References(QWidget):
    changed = Signal()

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.items = ()
        self.records = {}
        self._owner = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 4, 0)
        heading = QHBoxLayout()
        heading.addWidget(QLabel("References"))
        heading.addStretch()
        layout.addLayout(heading)
        self.rows = QListWidget()
        self.rows.setAccessibleName("Python references")
        self.rows.setMinimumWidth(175)
        layout.addWidget(self.rows, 1)
        self.numerical = QCheckBox("Include Numerical Data")
        self.numerical.toggled.connect(self._toggle)
        layout.addWidget(self.numerical)
        self.rows.currentRowChanged.connect(self._selection)
        self.rows.itemDoubleClicked.connect(lambda *_: self.insert())
        self.tools = []
        for actions in ((("Add Reference…", self.choose), ("Remove", self.remove)),
                        (("Rebind…", self.rebind), ("Insert", self.insert)),
                        (("Insert Property…", lambda: self.insert("property")),
                         ("Insert Result…", lambda: self.insert("result")))):
            row = QHBoxLayout()
            for text, slot in actions:
                button = QPushButton(text, autoDefault=False)
                button.clicked.connect(lambda checked=False, f=slot: f())
                self.tools.append(button)
                row.addWidget(button)
            layout.addLayout(row)
        self._selection()

    def context(self):
        editor = self.editor
        return editor.binding.owner if editor.binding else editor.temp_owner

    def refresh(self, records=None):
        """Pin temporary references to their originating document across tab changes."""
        owner = self.context()
        if not self.items:
            self._owner = owner
        if self._owner is not owner:
            records = {}
        if records is None:
            records = self.editor.snapshot(numerical=False).records
        self.records = records
        self._render()

    def load(self, refs, records):
        self.items, self._owner = refs, self.context()
        self.refresh(records)

    def release_owner(self):
        """The old document may have been closed or replaced in the same tab."""
        self._owner = None
        self.records = {}

    def _render(self, index=None):
        if index is None:
            index = self.rows.currentRow()
        self.rows.clear()
        for ref in self.items:
            ok = matches(ref, self.records)
            name = label(ref.key, self.records) if ok else "Broken Reference"
            row = QListWidgetItem(f"{ref.alias}\n{name}")
            row.setToolTip(name + "\n" + ref.key)
            if not ok:
                row.setForeground(Qt.red)
            self.rows.addItem(row)
        self.rows.setCurrentRow(min(max(0, index), len(self.items) - 1))
        self._selection()

    @property
    def selected(self):
        i = self.rows.currentRow()
        return self.items[i] if 0 <= i < len(self.items) else None

    def _selection(self):
        ref = self.selected
        valid = bool(ref and matches(ref, self.records))
        uid = case_id(ref.key, self.records[ref.key]) if valid else None
        self.numerical.setEnabled(bool(uid))
        self.numerical.blockSignals(True)
        self.numerical.setChecked(bool(uid and ref.numerical))
        self.numerical.blockSignals(False)
        for button, enabled in zip(self.tools, (True, ref, ref, valid, valid, uid)):
            button.setEnabled(bool(enabled))

    def _change(self, refs, index):
        validate_references(refs)
        self.items = refs
        self._render(index)
        self.changed.emit()

    def _set_case_data(self, refs, index, enabled):
        ref = refs[index]
        uid = case_id(ref.key, self.records[ref.key])
        self._change(tuple(replace(r, numerical=enabled)
                           if matches(r, self.records) and case_id(r.key, self.records[r.key]) == uid
                           else r for r in refs), index)

    def _toggle(self, enabled):
        if self.selected:
            self._set_case_data(self.items, self.rows.currentRow(), enabled)

    def remove(self):
        i = self.rows.currentRow()
        if i >= 0:
            self._change(self.items[:i] + self.items[i+1:], i)

    def rebind(self):
        self.choose(rebind=True)

    def _motion_result(self, case):
        record = self.records["results:" + case["id"]]
        if "$error" in record:
            self.editor._warning(record["$error"])
            return None
        choices = {"Time [s]": ("time_s", ".time")}
        for attr, group in (("body", "bodies"), ("marker", "markers"), ("joint", "joints")):
            for obj in record[group]:
                fields = ("q", "v", "a") if attr == "joint" else (
                    "position", "quaternion", "displacement", "velocity", "acceleration",
                    "angular_velocity", "angular_acceleration")
                for field in fields:
                    label = f"{attr.title()} · {obj['name']} · {field} [{obj['id'][:8]}]"
                    target = json.dumps(obj["id"])
                    choices[label] = (field, f".{attr}({target}).{field}")
        key, ok = QInputDialog.getItem(self, "Insert Result", "Kinematics (SI)", list(choices), 0, False)
        return choices[key] if ok else None

    def choose(self, key=None, *, rebind=False, action=None):
        old = self.selected if rebind else None
        try:
            records = self.editor.snapshot(numerical=False, for_binding=True).records
            if not records:
                raise ValueError("Open a Part, Product or Simulation first.")
            if key is None:
                # Product trees also show the ShapeSet geometry of each occurrence.
                keys = [k for k, data in records.items() if "$owner" not in data or "/geometry:" in k]
                names = [label(k, records) for k in keys]
                name, ok = QInputDialog.getItem(self, "Rebind" if old else "Add Reference",
                                                "Model element", names, 0, False)
                if not ok:
                    return
                key = keys[names.index(name)]
            if key not in records:
                raise ValueError("Choose a reference in the script's own document.")
            if self.items and self._owner is not self.context() and not rebind:
                raise ValueError("Rebind or remove references from the previous document first.")
            if self.items and self._owner is not self.context():
                # Prevent accidental binding to the same integer ID in a different Part.
                self.items = tuple(replace(r, document="unresolved") for r in self.items)
                self.changed.emit()
            self._owner, self.records = self.context(), records
            existing = next((r for r in self.items if r.key == key and matches(r, records)), None)
            if existing and not old and action:
                self._render(self.items.index(existing))
            else:
                if old:
                    alias = old.alias
                else:
                    default = _identifier(records[key]["name"])
                    alias, ok = QInputDialog.getText(self, "Add Reference", "Python alias", text=default)
                    if not ok:
                        return
                    alias = alias.strip()
                record = records[key]
                uid = case_id(key, record)
                enabled = bool(uid and ((old and old.numerical) or "$evaluation" in record or
                               any(r.numerical and matches(r, records) and case_id(r.key, records[r.key]) == uid
                                   for r in self.items)))
                ref = Reference(alias, key, record.get("$document", ""), enabled)
                refs = list(self.items)
                idx = self.rows.currentRow() if old else len(refs)
                refs[idx:idx+1] = [ref]
                if uid:
                    self._set_case_data(refs, idx, enabled)
                else:
                    self._change(tuple(refs), idx)
            if action:
                self.insert(action)
        except (ValueError, RuntimeError) as error:
            self.editor._warning(str(error))

    def insert(self, action="reference"):
        ref = self.selected
        if not ref or not matches(ref, self.records):
            return
        expr = f"wcad.refs[{json.dumps(ref.alias, ensure_ascii=False)}]"
        record = self.records[ref.key]
        name = _identifier(ref.alias)
        if action == "copy":
            QApplication.clipboard().setText(expr)
            return
        if action == "property":
            choices = sorted(_properties(record))
            choice, ok = QInputDialog.getItem(self, "Insert Property", "Property", choices, 0, False)
            if not ok:
                return
            name = choice.split(".")[-1]
            expr += "." + choice
        elif action == "result":
            case = self.records["case:" + case_id(ref.key, record)]
            if ref.key.startswith("case:"):
                expr += ".result"
            if case.get("kind") == "Kinematics":
                choice = self._motion_result(case)
                if not choice:
                    return
                name, suffix = choice
                expr += suffix
                self.numerical.setChecked(True)
            elif "$evaluation" in record:
                expr += ".evaluate()"
                name = "samples"
                self.numerical.setChecked(True)
            else:
                order = self.records[case["mesh"]["$ref"]]["order"]
                options = ["max_displacement_mm", "max_von_mises_mpa", "reaction_N", "probe", "path",
                           "centroids", "nodes", "displacement_mm", "reaction_N (nodal)", "load_N",
                           "stress_MPa", "stress_xx_corners_MPa", "von_mises_MPa",
                           "tetra4" if order == 1 else "tetra10"]
                choice, ok = QInputDialog.getItem(self, "Insert Result", "Result", options, 0, False)
                if not ok:
                    return
                if choice not in options[:3]:
                    self.numerical.setChecked(True)
                name = choice.split()[0]
                if choice == "probe":
                    expr += ".probe((0, 0, 0))"
                elif choice == "path":
                    expr += '.path.line((0, 0, 0), (1, 0, 0), samples=101).evaluate("displacement_z")'
                elif choice == "centroids":
                    expr += ".centroids()"
                elif choice in options[:3]:
                    expr += "." + name
                else:
                    expr += f'.arrays["{name}"]'
        code = self.editor.code
        text = f"{name} = {expr}\n"
        if code.fits(len((code.toPlainText() + text).encode())):
            cursor = code.textCursor()
            cursor.movePosition(cursor.MoveOperation.StartOfBlock)
            cursor.insertText(text)
            code.setTextCursor(cursor)
            code.setFocus()
