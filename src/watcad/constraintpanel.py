"""A non-modal, single-transaction constraint editor inside the viewport."""

from copy import deepcopy

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import sketch as sk
from .constraintchoices import CONSTRAINTS, applicable, matches


def element_name(sketch, ref):
    kind, key = ref
    if ref in (sk.ORIGIN, sk.H_AXIS, sk.V_AXIS):
        return {"o": "Origin", "h": "H axis", "v": "V axis"}[kind]
    if kind == "external":
        record = sketch["external_refs"][key]
        source = record.get("key")
        name = "Center" if record["center"] else record["geometry"]["kind"].title()
        return f"3D {name} · Feature {source[-1][0][0]}" if source else f"Isolated {name}"
    if kind == "e":
        return f'{sk.entity(sketch, ref)["kind"].title()}.{key}'
    return f'{"Point" if kind == "p" else kind.title()}.{key}'


class ConstraintPanel(QFrame):
    def __init__(self, editor):
        super().__init__(editor.view)
        self.editor = editor
        self.preview = None
        self.pending = False
        self.axis_ref = None
        self.wanted = self.existing = self.enabled = set()
        self.setObjectName("ConstraintDefinition")
        self.setStyleSheet("""
            QFrame#ConstraintDefinition { background: #e2e7ed; border: 1px solid #8093a9; }
            QLabel, QCheckBox { color: #1e3852; font-size: 12px; }
            QCheckBox:disabled { color: #8894a0; }
            QLabel#SelectionList { background: #f6f9fc; padding: 4px; }
        """)
        box = QVBoxLayout(self)
        box.setSpacing(5)
        box.addWidget(QLabel("<b>Constraint Definition</b>"))
        self.elements = QLabel()
        self.elements.setObjectName("SelectionList")
        self.elements.setMinimumHeight(58)
        box.addWidget(self.elements)
        self.checks = {}
        for kind, label in CONSTRAINTS.items():
            check = self.checks[kind] = QCheckBox(label)
            check.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            check.toggled.connect(lambda on, k=kind: self.toggle(k, on))
            box.addWidget(check)
        row = QHBoxLayout()
        self.ok, cancel = QPushButton("OK"), QPushButton("Cancel")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        cancel.clicked.connect(editor.escape)
        for button in (self.ok, cancel):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            row.addWidget(button)
        box.addLayout(row)
        self.setFixedWidth(218)

    def place(self):
        self.adjustSize()
        view = self.editor.view
        self.move(max(0, view.width()-self.width()-14),
                  max(0, min(100, view.height()-self.height()-8)))

    def close_preview(self):
        if self.pending:
            self.editor.worker.cancel()
        self.accept_pending = False
        self.pending = False
        self.preview = None
        self.axis_ref = None
        self.hide()

    def refresh(self):
        editor = self.editor
        self.close_preview()
        self.draft = deepcopy(editor.sketch)
        # Keep the current order, including after a deselection. Only the
        # third pick can be the axis. The viewport uses temporary 3D IDs.
        self.refs = editor.relations.materialize(self.draft, editor.selection)
        possible = applicable(self.draft, self.refs)
        if "symmetry" in possible:
            self.axis_ref = editor.selection[2]
        labels = []
        for index, ref in enumerate(self.refs[:4], 1):
            role = "Axis · " if index == 3 and self.axis_ref else ""
            labels.append(f"{index}.  {role}{element_name(self.draft, ref)}")
        if len(self.refs) > 4:
            labels.append(f"+{len(self.refs) - 4} more")
        self.elements.setText("\n".join(labels) or "Select elements")
        self.existing = {c["kind"] for c in self.draft["constraints"] if matches(c, self.refs)}
        self.wanted = self.existing.copy()
        self.enabled = set()
        self.place()
        self.show()
        self.raise_()
        self._sync()
        editor.draw()
        if possible:
            self._request(self.wanted)

    def _sync(self):
        for kind, box in self.checks.items():
            with QSignalBlocker(box):
                box.setChecked(kind in self.wanted)
            box.setEnabled(not self.pending and kind in self.enabled)
        self.ok.setEnabled(not self.pending and self.preview is not None and self.wanted != self.existing)

    def toggle(self, kind, checked):
        requested = self.wanted | {kind} if checked else self.wanted - {kind}
        self._request(requested)

    def _request(self, requested):
        self.pending = True
        self._sync()
        for kind, box in self.checks.items():
            with QSignalBlocker(box):
                box.setChecked(kind in requested)
        self.editor.feedback()

        def complete(result, error):
            if self.editor.closed or self.editor.tool != "constraints":
                return
            self.pending = False
            accept, self.accept_pending = self.accept_pending, False
            if error:
                self._sync()
                self.editor.window.statusBar().showMessage(error)
                return
            self.preview, self.enabled = result
            self.wanted = requested
            self._sync()
            self.editor.draw(self.preview.sketch)
            if accept:
                self.accept()

        self.editor.worker.check_relations(self.draft, self.refs, requested, complete)

    def accept(self):
        if self.pending:
            self.accept_pending = True
            return
        if not self.ok.isEnabled():
            return
        editor = self.editor
        editor.session.commit(self.preview.sketch, self.preview)
        editor.selection.clear()
        editor.set_tool("constraints" if editor.repeat else "Select", repeat=editor.repeat)

    def prompt(self):
        if self.pending:
            return "Checking constraints…"
        if self.ok.isEnabled():
            return "Preview · Press Enter to apply these changes or Esc to cancel."
        if len(self.refs) > 3:
            return "Ctrl/Command-click to remove elements. For symmetry, keep the axis third."
        if len(self.refs) == 3:
            if not self.axis_ref:
                return "Symmetry needs two matching elements and a straight axis as the third pick."
            if "symmetry" not in self.enabled:
                return "Symmetry is unavailable with the current constraints."
            if "symmetry" in self.existing:
                return "The third element is the axis. Uncheck Symmetry to remove it."
            return "Check Symmetry to mirror the first pick across the third (cyan) axis."
        if len(self.refs) == 2:
            return "First pick is preferred. Check a constraint or Ctrl/Command-click a symmetry axis."
        return "Select one or more (Ctrl/Command), then check a constraint."
