"""Local CAD scripting UI. No network or account access is needed here."""

import re

from PySide6.QtCore import QEvent, QSignalBlocker, Qt
from PySide6.QtGui import (
    QColor, QFontDatabase, QKeySequence, QPainter, QSyntaxHighlighter, QTextCharFormat,
    QTextCursor, QTextFormat,
)
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from .cadscript_api import COMMANDS, EXAMPLES, reference
from .codehistory import sources


class _Colors(QSyntaxHighlighter):
    tokens = re.compile(r"""#[^\n]*|'[^']*'|"[^"]*"|\b[A-Za-z_]\w*|\b\d+(?:\.\d*)?""")

    def highlightBlock(self, text):
        for match in self.tokens.finditer(text):
            token = match[0]
            fmt = QTextCharFormat()
            if token in COMMANDS:
                fmt.setForeground(QColor("#096c74"))
                fmt.setFontWeight(700)
            elif token[0] in "'\"":
                fmt.setForeground(QColor("#8d4a22"))
            elif token[0] == "#":
                fmt.setForeground(QColor("#667888"))
                fmt.setFontItalic(True)
            else:
                fmt.setForeground(QColor("#6042a3" if token[0].isdigit() else "#365789"))
            self.setFormat(match.start(), len(token), fmt)


class _Gutter(QWidget):
    def paintEvent(self, event):
        editor = self.parent()
        p = QPainter(self)
        p.fillRect(event.rect(), QColor("#e8eef2"))
        p.setPen(QColor("#5c7282"))
        p.setFont(editor.font())
        block = editor.firstVisibleBlock()
        while block.isValid():
            y = round(editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top())
            if y > event.rect().bottom():
                break
            p.drawText(0, y, self.width()-7, editor.fontMetrics().height(),
                       Qt.AlignmentFlag.AlignRight, str(block.blockNumber()+1))
            block = block.next()


class NumberedEditor(QPlainTextEdit):
    """Line numbers, local editing shortcuts and diagnostics shared by both editors."""

    def __init__(self, *, readonly=False):
        super().__init__()
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.setStyleSheet("QPlainTextEdit {background:#f8fbfd;color:#213447;border:1px solid #c0ccd4;}")
        self.setReadOnly(readonly)
        self.setViewportMargins(46, 0, 0, 0)
        self.gutter = _Gutter(self)
        self.updateRequest.connect(lambda *_: self.gutter.update())
        if not readonly:
            self.textChanged.connect(lambda: self.mark([]))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.gutter.setGeometry(1, 1, 45, self.height()-2)

    def event(self, event):
        if event.type() == QEvent.Type.ShortcutOverride and any(
                event.matches(k) for k in (QKeySequence.Copy, QKeySequence.Cut, QKeySequence.Paste,
                                           QKeySequence.Undo, QKeySequence.Redo, QKeySequence.Delete)):
            event.accept()
            return True
        return super().event(event)

    def mark(self, lines, *, error=False):
        spans = []
        for line in sorted(set(lines)):
            block = self.document().findBlockByNumber(line-1)
            if block.isValid():
                span = QTextEdit.ExtraSelection()
                span.cursor = QTextCursor(block)
                span.format.setBackground(QColor("#ffdcd6" if error else "#c4f2eb"))
                span.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                spans.append(span)
        self.setExtraSelections(spans)
        if spans:
            self.setTextCursor(spans[0].cursor)
            self.centerCursor()


class CodeEditor(NumberedEditor):
    def __init__(self, *, readonly=False):
        super().__init__(readonly=readonly)
        self.colors = _Colors(self.document())
        self.completer = QCompleter(sorted(COMMANDS), self)
        self.completer.setWidget(self)
        self.completer.activated.connect(self._insert)

    def _insert(self, name):
        cur = self.textCursor()
        cur.select(QTextCursor.SelectionType.WordUnderCursor)
        cur.insertText(name+"()")
        cur.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cur)

    def keyPressEvent(self, event):
        if self.completer.popup().isVisible() and event.key() in (
                Qt.Key.Key_Tab, Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Escape):
            event.ignore()
            return
        super().keyPressEvent(event)
        cur = self.textCursor()
        start = cur.block().text()[:cur.positionInBlock()]
        if not self.isReadOnly() and event.text().isalpha() and re.fullmatch(r"\s*\w{2,}", start):
            self.completer.setCompletionPrefix(start.strip())
            rect = self.cursorRect()
            rect.setWidth(235)
            self.completer.complete(rect)
        else:
            self.completer.popup().hide()


class PythonConsole(QDialog):
    def __init__(self, window, bridge):
        super().__init__(window)
        self.setWindowTitle("Python Console")
        self.resize(680, 528)
        self.bridge = bridge
        self.rebuild = self.bound_key = None
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Target"))
        self.target = QComboBox()
        row.addWidget(self.target, 1)
        self.examples = QComboBox()
        self.examples.addItems(["Insert example…", "Four-hole plate", "Pad and pocket",
                                "Stepped shaft", "Angle bracket", "Constrained line", "Plate with simple bolt",
                                "3D spline and surface"])
        self.examples.activated.connect(self.example)
        row.addWidget(self.examples)
        self.copy_new = QPushButton("Use as New Part")
        self.copy_new.clicked.connect(self.as_new)
        row.addWidget(self.copy_new)
        layout.addLayout(row)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setStyleSheet("color:#318986;")
        layout.addWidget(self.hint)
        split = QSplitter(Qt.Orientation.Vertical)
        self.editor = CodeEditor()
        self.editor.setPlaceholderText("Enter WATCAD functions, one call per line.\n\n" + EXAMPLES[0])
        self.editor.cursorPositionChanged.connect(self.signature)
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setPlainText("Ready. Local WATCAD functions only. No imports or arbitrary Python.")
        split.addWidget(self.editor)
        split.addWidget(self.output)
        split.setSizes([290, 125])
        layout.addWidget(split)
        buttons = QHBoxLayout()
        help_btn = QPushButton("API Reference")
        help_btn.clicked.connect(self.help)
        buttons.addWidget(help_btn)
        buttons.addStretch()
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(bridge.stop)
        self.run_button = QPushButton("Run")
        self.run_button.clicked.connect(self.run)
        buttons.addWidget(self.stop)
        buttons.addWidget(self.run_button)
        for b in (self.run_button, self.stop, help_btn, self.copy_new):
            b.setAutoDefault(False)
        layout.addLayout(buttons)
        self.signature()
        bridge.changed.connect(self.sync)
        self.sync()

    def sync(self):
        old = self.bound_key if self.rebuild else self.target.currentData()
        with QSignalBlocker(self.target):
            self.target.clear()
            for key, name in self.bridge.targets():
                self.target.addItem(name, key)
            idx = self.target.findData(old)
            if idx < 0 and old:
                self.target.addItem("Return to the original Part", "")
                idx = self.target.count()-1
            self.target.setCurrentIndex(max(idx, 0))
        active = self.bridge.task
        self.stop.setEnabled(bool(active and active.console is self))
        self.editor.setReadOnly(bool(active))
        self.copy_new.setVisible(bool(self.rebuild))
        self.copy_new.setEnabled(not active)
        self.target.setEnabled(not active and not self.rebuild)
        self.examples.setEnabled(not active and not self.rebuild)
        self.run_button.setEnabled(not active and bool(self.target.currentData()))
        self.run_button.setText("Preview Rebuild" if self.rebuild else "Run")

    def signature(self):
        line = self.editor.textCursor().block().text().strip()
        name = line.split("(", 1)[0].split("=")[-1].strip()
        if name in COMMANDS:
            cmd = COMMANDS[name]
            self.hint.setText(cmd.signature(name) + "   ·   " + cmd.summary)
        else:
            self.hint.setText("WATCAD Python  ·  mm and degrees  ·  One edit is one undo step.")

    def confirm_replace(self):
        if not self.editor.document().isModified():
            return True
        button = QMessageBox.StandardButton
        return QMessageBox.question(self, "Replace code", "Replace the code being edited in this console?",
                                    button.Discard | button.Cancel, button.Cancel) == button.Discard

    def example(self, index):
        self.examples.setCurrentIndex(0)
        if index and self.confirm_replace():
            self.editor.setPlainText(EXAMPLES[index-1])
            self.target.setCurrentIndex(0)

    def as_new(self):
        self.bound_key = self.rebuild = None
        self.target.setCurrentIndex(0)
        self.sync()
        self.output.setPlainText("Independent copy. Review the target and any selection references before running.")

    def load(self, source, rebuild):
        if self.bridge.task or not self.confirm_replace():
            return False
        self.editor.setPlainText(source["code"])
        if rebuild:
            self.bound_key = self.bridge.targets()[-1][0]
            self.rebuild = source
            self.output.setPlainText("Edit parameters only. Unchanged arguments preserve manual edits.\n"
                                     "Review all affected elements before applying.")
        else:
            self.as_new()
        return True

    def help(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("WATCAD Python API")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.resize(750, 540)
        layout = QVBoxLayout(dialog)
        content = QPlainTextEdit(readOnly=True)
        content.setPlainText(reference()+"\n\nExamples\n\n"+"\n\n".join(EXAMPLES))
        layout.addWidget(content)
        dialog.show()

    def run(self):
        try:
            self.bridge.begin(self.target.currentData(), console=self, source=self.rebuild)
        except ValueError as exc:
            self.completed(False, str(exc))
            return
        self.output.setPlainText("Computing…")
        self.sync()
        self.bridge.run(self.editor.toPlainText(), [], [])

    def completed(self, ok, message):
        self.sync()
        self.output.setPlainText(message)
        if ok:
            self.editor.document().setModified(False)
            if self.rebuild:
                self.rebuild = next(s for s in sources(self.bridge.window.history)
                                    if s["source_id"] == self.rebuild["source_id"])
        elif match := re.search(r"line\s+(\d+)", message, re.I):
            self.editor.mark([int(match[1])], error=True)


def _origin(source):
    return "WATCAD AI" if source["origin"] == "ai" else "Python Console"


def source_tabs(window, dialog, key, general):
    """Group shared source text once and emphasize only this element's lines."""
    h = window.history
    entries = sources(h, key)
    tabs = QTabWidget()
    tabs.addTab(general, "General")
    if not entries:
        return tabs
    target = window.active_key
    revision = h.revision
    doc = h.document
    if key[0] in ("feature", "sketch", "measure", "geometry", "group"):
        # Keep the creating program first when later scripts also edit the element.
        order = dict.fromkeys(s["source_id"] for s in doc.source_versions)
        positions = {ident: i for i, ident in enumerate(order)}
        entries.sort(key=lambda s: positions[s["source_id"]])
    objects = {i["id"]: i["name"] for i in (*doc.bodies, *doc.sketches, *doc.features, *doc.measures,
                                                       *doc.geometry_features, *doc.geometry_groups)}
    page = QWidget()
    layout = QVBoxLayout(page)
    versions = QComboBox()
    choices = []
    for source in entries:
        for entry in (source, *source["previous"]):
            label = f"{_origin(entry)}  ·  v{entry['version']}  ·  " + (
                source["status"] if entry is source else "Earlier version")
            versions.addItem(label + f"  ·  {entry['source_id'][:8]}")
            choices.append((source, entry))
    layout.addWidget(versions)
    text = CodeEditor(readonly=True)
    layout.addWidget(text, 1)
    info = QLabel()
    info.setWordWrap(True)
    info.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(info)
    actions = QHBoxLayout()
    copy = QPushButton("Copy to Console")
    edit = QPushButton("Edit && Rebuild")
    actions.addWidget(copy)
    actions.addWidget(edit)
    layout.addLayout(actions)
    log = QPlainTextEdit(readOnly=True)
    tabs.addTab(page, "Source Code")
    tabs.addTab(log, "History")

    def refresh():
        source, entry = choices[versions.currentIndex()]
        text.setPlainText(entry["code"])
        text.mark([b["line"] for b in entry["bindings"] if (b["kind"], b["id"]) == key])
        names = list(dict.fromkeys(objects.get(b["id"], "(deleted)") for b in entry["bindings"]))
        info.setText("Related elements    " + ", ".join(names) + "\n" + "\n".join(source["changes"]))
        has_dimensions = any(b["kind"] in ("sketch", "feature", "geometry") for b in entry["bindings"])
        edit.setEnabled(has_dimensions and entry is source and source["status"] != "Out of Sync")
        rows = [f"{_origin(s)}  ·  version {s['version']}" for s in (source, *source["previous"])]
        rows.extend(source["changes"])
        bound = {(b["kind"], b["id"]) for b in source["bindings"]}
        for op in reversed(h.session.operations):
            hits = [t for t in op["targets"] if (t["kind"], t.get("id")) in bound]
            if hits:
                change = op["action"].title()
                if change == "Commit":
                    change = "Code" if op.get("source_versions") else "Manual"
                rows.append(f"\n{op['at']}   {change}")
                for t in hits:
                    name = objects.get(t["id"], str(t["id"]))
                    before, after = t.get("before") or {}, t.get("after") or {}
                    diff = [f"{field} {before[field]} → {after[field]}" for field in before.keys() & after.keys()
                            if type(after[field]) in (float, int) and before[field] != after[field]]
                    rows.append(f"  {name}   {t['change']}   " + ", ".join(diff))
        log.setPlainText("\n".join(rows))

    def open_editor(rebuild):
        if window.model_bridge.task:
            return
        if rebuild and (target != window.active_key or revision != h.revision):
            info.setText("The current Part or its history changed. Reopen Properties for the intended element.")
            edit.setEnabled(False)
            return
        window.model_bridge.show_console(choices[versions.currentIndex()][1], rebuild=rebuild)
        dialog.close()

    edit.clicked.connect(lambda: open_editor(True))
    copy.clicked.connect(lambda: open_editor(False))
    versions.currentIndexChanged.connect(refresh)
    refresh()
    if key[0] in ("sketch", "feature", "measure", "geometry", "group"):
        tabs.setCurrentWidget(page)
    return tabs


def element_properties(window, key):
    doc = window.history.document
    items = {"measure": doc.measures, "feature": doc.features, "sketch": doc.sketches,
             "geometry": doc.geometry_features, "group": doc.geometry_groups}
    item = next(i for i in items[key[0]] if i["id"] == key[1])
    dialog = QDialog(window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle(f"{item['name']} Properties")
    dialog.resize(600, 420)
    general = QPlainTextEdit(readOnly=True)
    owner = doc.name
    if key[0] in ("feature", "sketch"):
        owner = doc.body(item["body_id"])["name"]
    elif key[0] == "geometry":
        owner = doc.group(item["group_id"])["name"]
    elif key[0] == "group" and item["parent_id"] is not None:
        owner = doc.group(item["parent_id"])["name"]
    elif key[0] == "group" and "body_id" in item:
        owner = doc.body(item["body_id"])["name"]
    fields = [f"{item['name']}   ·   {owner}"]
    if key[0] == "measure":
        from .measureview import rows
        if item["error"]:
            fields.append("Last known reading · " + item["error"])
        fields.extend(f"{name}    {value}" for name, value in rows(item["result"]))
    elif key[0] == "geometry":
        fields.extend(f"{k.replace('_', ' ').title()}    {v}" for k, v in item["params"].items()
                      if type(v) in (str, float, int, bool))
    elif key[0] == "group":
        fields.extend(g["name"] for g in doc.geometry_groups if g["parent_id"] == item["id"])
        fields.extend(g["name"] for g in doc.geometry_features if g["group_id"] == item["id"])
    elif key[0] == "sketch":
        fields += [f"Dimension {c['id']}    {c['kind']}   {c['value']:g}"
                   for c in item.get("constraints", []) if "value" in c]
    else:
        dimensions = {
            "Pad": ("length",), "Pocket": ("length",), "Shaft": ("angle",), "Groove": ("angle",),
            "EdgeFillet": ("radius",),
            "Chamfer": ("length1", "angle" if item.get("mode") == "angle" else "length2"),
        }
        if "second_limit" in item or "limit_plane" in item:
            from .limits import sides
            for side, limit in sides(item):
                label = ("To Plane" if "limit_plane" in limit else
                         "Through All" if limit["through_all"] else f"{limit['length']:g} mm")
                fields.append(f"{side.title()} Limit   {label}")
        elif item.get("through_all"):
            fields.append("Depth   Through All")
        else:
            for k in dimensions.get(item["kind"], ()):
                unit = "°" if k == "angle" else " mm"
                fields.append(f"{k.title()}   {item[k]:g}{unit}")
    general.setPlainText("\n".join(fields))
    layout = QVBoxLayout(dialog)
    layout.addWidget(source_tabs(window, dialog, key, general))
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialogs = window.manager.active.dialogs
    dialogs.append(dialog)
    dialog.finished.connect(lambda: dialogs.remove(dialog) if dialog in dialogs else None)
    dialog.show()
