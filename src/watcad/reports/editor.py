"""A Markdown buffer, with independent source and presentation panes."""
from dataclasses import replace
import json
from pathlib import Path
import re

from PySide6.QtCore import QEvent, QRegularExpression, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut, QSyntaxHighlighter, QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog,
    QLabel, QLineEdit, QMenu, QMessageBox, QSplitter, QToolBar, QToolButton, QVBoxLayout, QWidget,
)

from ..codeconsole import NumberedEditor
from ..pyscript.code import FindBar, ScriptCode
from . import clipboard, images
from .library import Binding, Entry, Library, ROOT, occurrences, unique_id
from .references import outputs
from .tree import icon

_PROPERTIES = r'(\{(?!\{)(?:[^}"\n]|"(?:\\.|[^"\\\n])*")*\})?'
_IMAGE = re.compile(r'!\[((?:\\.|[^\]\\])*)\]\(asset://([\w-]+)\)' + _PROPERTIES)
_LINKED = re.compile(r'(\{\{((?:[^}"\n]|"(?:\\.|[^"\\\n])*")*)\}\})' + _PROPERTIES)


def _alt(text):
    return text.replace("\\", "\\\\").replace("]", "\\]").replace("[", "\\[")


class Highlighter(QSyntaxHighlighter):
    tokens = QRegularExpression(r'^#{1,6}\s.*|^\s*([-*+>]|\d+\.)\s|\{\{.+?\}\}|!?\[.*?\]\(.+?\)|'
                                r'\$.*?\$|[*][*].+?[*][*]|`[^`]*`')

    def highlightBlock(self, text):
        block = self.previousBlockState() == 1
        fence = text.lstrip().startswith(("```", "~~~"))
        self.setCurrentBlockState(int(block != fence))
        if block or fence:
            self.setFormat(0, self.currentBlock().length(), QColor("#6d4890"))
        elif len(text) < 8192:
            matches = self.tokens.globalMatch(text)
            while matches.hasNext():
                m = matches.next()
                color = {"#": "#0367b2", "$": "#985216", "{": "#067776"}.get(m.captured().strip()[0], "#7953a2")
                self.setFormat(m.capturedStart(), m.capturedLength(), QColor(color))


class Source(ScriptCode):
    def __init__(self, page):
        NumberedEditor.__init__(self)
        self.page = page
        self.colors = Highlighter(self.document())
        self.setLineWrapMode(self.LineWrapMode.WidgetWidth)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setPlaceholderText("# Report title\n\nWrite Markdown, paste an image or insert a reference…")
        self.setAcceptDrops(True)

    def fits(self, size):
        if size > 8 << 20:
            self.page.warning("Limit Markdown to 8 MiB per document.")
            return False
        return True

    def event(self, event):
        return NumberedEditor.event(self, event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            return super().keyPressEvent(event)
        NumberedEditor.keyPressEvent(self, event)

    def canInsertFromMimeData(self, data):
        return bool(data.hasFormat(clipboard.MIME) or data.hasImage() or data.hasUrls() or data.hasText())

    def dragEnterEvent(self, event):
        if self.canInsertFromMimeData(event.mimeData()):
            event.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        if event.source() is self:
            return NumberedEditor.dropEvent(self, event)
        self.setTextCursor(self.cursorForPosition(event.position().toPoint()))
        self.insertFromMimeData(event.mimeData())
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def insertFromMimeData(self, data):
        try:
            if data.hasFormat(clipboard.MIME):
                ref = clipboard.read(data, self.page.owner)
                if ref:
                    if not data.hasImage():
                        return self.page.insert_reference(*ref)
                    choice, ok = QInputDialog.getItem(self, "Paste Python Output", "Insert as",
                                                     ["Reference", "Embedded Image"], editable=False)
                    if not ok:
                        return
                    if choice == "Reference":
                        return self.page.insert_reference(*ref)
                elif not data.hasImage():
                    self.page.warning("Choose a saved output in this document.")
                    return
            if data.hasImage():
                return self.page.insert_images([("Pasted image", images.from_qimage(data.imageData()))],
                                               source="Clipboard")
            paths = [u.toLocalFile() for u in data.urls() if u.isLocalFile()]
            if paths:
                return self.page.import_files(paths)
            if data.hasText():
                selected = self.textCursor().selectedText().replace("\u2029", "\n")
                size = len(self.toPlainText().encode()) - len(selected.encode()) + len(data.text().encode())
                if self.fits(size):
                    self.insertPlainText(data.text())
        except (OSError, ValueError) as exc:
            self.page.warning(exc)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        cur = self.cursorForPosition(event.pos())
        line = cur.block().text()
        pos = len(line.encode("utf-16-le")[:2 * cur.positionInBlock()].decode("utf-16-le", "ignore"))
        match = next((m for pattern in (_IMAGE, _LINKED) for m in pattern.finditer(line)
                      if m.start() <= pos < m.end()), None)
        if match:
            image = (self.page.host.resolver(self.page)(match[2].strip()).image if match.re is _LINKED
                     else self.page.library().assets.get(match[2]))
            if image:
                menu.addAction("Image Properties…", lambda: self.edit_image(cur, match, image))
        menu.exec(event.globalPos())
        menu.deleteLater()

    def edit_image(self, cur, match, image):
        from .image_dialogs import image_properties
        linked = match.re is _LINKED
        if linked:
            # Only materialize on demand. The report retains the live binding.
            try:
                temporary = Library()
                uid = temporary.add_asset("Figure", *images.decode(image()))
                image = temporary.assets[uid]
            except (ValueError, OSError) as exc:
                return self.page.warning(exc)
        edited = image_properties(self.page, image, match[2].strip() if linked else match[1],
                                  match[3] or "", linked=linked)
        if not edited or cur.block().text() != match.string:
            return
        start = cur.block().position()
        cur.setPosition(start + len(match.string[:match.start()].encode("utf-16-le")) // 2)
        cur.setPosition(start + len(match.string[:match.end()].encode("utf-16-le")) // 2, QTextCursor.KeepAnchor)
        cur.insertText((match[1] if linked else f"![{edited[0]}](asset://{match[2]})") + edited[1])


class ReferenceDialog(QDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setWindowTitle("Report References")
        self.setMinimumWidth(490)
        form = QFormLayout(self)
        self.existing = QComboBox()
        self.existing.addItem("New reference")
        for b in page.bindings:
            self.existing.addItem(f"{b.alias}   ·   {b.kind}   ·   {b.target or 'Broken Reference'}", b)
        form.addRow("Binding", self.existing)
        self.alias, self.target, self.item = QLineEdit(), QComboBox(), QComboBox()
        doc = page.host.document(page.owner)
        for e in doc.scripts.items.values():
            if e.kind == "script" and e.keep_results and e.result:
                self.target.addItem(f"Python   ·   {e.name}   ·   {e.uid[:8]}", ("script", e.uid))
        for c in doc.reports.captures.values():
            self.target.addItem(f"Capture   ·   {c.name}   ·   {c.uid[:8]}", ("capture", c.uid))
        form.addRow("Source", self.target)
        form.addRow("Alias", self.alias)
        form.addRow("Output", self.item)
        self.fmt = QLineEdit(placeholderText="Optional   .3f   .4g   .2e   ,.2f   .2%   .3f unit")
        form.addRow("Number format", self.fmt)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.insert = self.buttons.addButton("Insert", QDialogButtonBox.AcceptRole)
        self.rebind = self.buttons.addButton("Rebind", QDialogButtonBox.ActionRole)
        self.rebind.clicked.connect(lambda: self.finish(False))
        self.insert.clicked.connect(lambda: self.finish(True))
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.target.currentIndexChanged.connect(self.populate)
        self.existing.currentIndexChanged.connect(self.reset)
        self.item.currentIndexChanged.connect(self.changed)
        self.reset()

    def reset(self):
        old = self.existing.currentData()
        self.alias.setReadOnly(bool(old))
        if old:
            self.alias.setText(old.alias)
            index = next((i for i in range(self.target.count())
                          if self.target.itemData(i) == (old.kind, old.target)), -1)
            self.target.setCurrentIndex(index)
        self.populate()

    def populate(self):
        self.item.clear()
        binding = self.existing.currentData()
        target = self.target.currentData()
        if target:
            kind, uid = target
            doc = self.page.host.document(self.page.owner)
            if not binding:
                self.alias.setText(self.page.suggest(kind, uid))
            if kind == "capture":
                self.item.addItem("Image", "")
            else:
                for label, suffix in outputs(doc.scripts.items[uid]):
                    self.item.addItem(label, suffix)
        self.rebind.setEnabled(bool(target and binding and target[0] == binding.kind))
        self.insert.setEnabled(bool(self.item.count()) and (not binding or binding.target == target[1]))
        self.changed()

    def changed(self):
        suffix = self.item.currentData() or ""
        self.fmt.setEnabled(suffix.startswith((".values[", ".values.", ".elapsed_s")))

    def finish(self, insert):
        name = self.alias.text().strip()
        kind, uid = self.target.currentData()
        suffix = self.item.currentData()
        spec = self.fmt.text().strip() if self.fmt.isEnabled() else ""
        if spec and not re.fullmatch(r",?(?:\.\d{1,2})?[efgEFG%](?: unit)?", spec):
            return self.page.warning("Use a format such as .3f or .2e unit.")
        if not name.isidentifier() or len(name) > 128:
            return self.page.warning("Enter a short identifier for the alias.")
        if insert and any(b.alias == name and b.target != uid for b in self.page.bindings):
            return self.page.warning("Choose a unique alias or rebind the existing one.")
        if insert:
            self.page.insert_reference(uid, suffix + (":" + spec if spec else ""), name, kind)
        else:
            self.page.bind(name, kind, uid)
        self.accept()


class Editor(QWidget):
    def __init__(self, host, owner, entry=None):
        super().__init__()
        self.host, self.owner = host, owner
        self.uid = entry.uid if entry else None
        self.original = entry or Entry(unique_id(), "document", ROOT, 0, "Untitled Report")
        self.bindings, self.usages = self.original.bindings, self.original.usages
        self.assets = {}
        self._undo_images = {}
        self.preview = None
        self.zoom = 1.
        self._syncing = False
        self.timer = QTimer(self, interval=300, singleShot=True)
        self.timer.timeout.connect(self.refresh)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(3, 2, 3, 2)
        self.bar = QToolBar()
        layout.addWidget(self.bar)
        self.apply_action = self.bar.addAction("Apply" if entry else "Add to Tree", self.apply)
        self.return_action = self.bar.addAction("Return to Document", lambda: host.activate_owner(self.owner))
        self.bar.addSeparator()
        self.mode = QComboBox()
        self.mode.addItems(["Editor", "Split", "Preview"])
        self.mode.setCurrentText(host.mode if not entry or not entry.source else "Preview")
        self.bar.addWidget(self.mode)
        button = QToolButton()
        button.setText("Insert")
        button.setPopupMode(QToolButton.InstantPopup)
        self.insert = menu = QMenu(button)
        button.setMenu(menu)
        self.bar.addWidget(button)
        for title, left, right, sample, key in (
            ("Heading", "## ", "", "Heading", ""), ("Bold", "**", "**", "text", "Ctrl+B"),
            ("Italic", "*", "*", "text", "Ctrl+I"), ("Bullet List", "- ", "", "item", ""),
            ("Numbered List", "1. ", "", "item", ""), ("Link", "[", "](https://)", "text", ""),
            ("Table", "\n| Name | Value |\n| --- | ---: |\n| ", " | 0 |\n", "Parameter", ""),
            ("Code", "\n```python\n", "\n```\n", "# code", ""),
            ("Inline Equation", "$", "$", "x", ""), ("Equation", "\n$$\n", "\n$$\n", r"\frac{a}{b}", "")):
            callback = lambda checked=False, a=left, b=right, c=sample: self.wrap(a, b, c)
            menu.addAction(title, callback)
            if key:
                self.shortcut(key, callback)
        menu.addSeparator()
        menu.addAction("Image…", self.choose_images)
        self.reference = self.bar.addAction("References…", self.choose_reference)
        self.camera = self.bar.addAction(icon("capture"), "Capture View", lambda: host.capture(self))
        self.asset_action = self.bar.addAction(icon("assets"), "Asset Manager", lambda: host.assets(self))
        self.bar.addAction("Export HTML…", self.export)
        self.pop = self.bar.addAction("Pop Out", lambda: host.toggle_pop(self))
        view = QToolButton()
        view.setText("View")
        view.setPopupMode(QToolButton.InstantPopup)
        view_menu = QMenu(view)
        view.setMenu(view_menu)
        self.bar.addWidget(view)
        for title, key, delta in (("Zoom In", "Ctrl++", 1), ("Zoom Out", "Ctrl+-", -1), ("100%", "Ctrl+0", 0)):
            callback = lambda checked=False, step=delta: self.resize_text(step)
            view_menu.addAction(title, callback)
            self.shortcut(key, callback)
        self.dark = view_menu.addAction("Dark Preview")
        self.dark.setCheckable(True)
        self.dark.toggled.connect(self.refresh)
        self.link_scroll = view_menu.addAction("Synchronize Scrolling")
        self.link_scroll.setCheckable(True)
        self.link_scroll.setChecked(True)
        view_menu.addAction("Full Screen", self.fullscreen)
        view_menu.addAction("Find and Replace", self.find_text)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.code = Source(self)
        self.find = FindBar(self.code)
        layout.addWidget(self.find)
        self.split = QSplitter()
        # In Preview mode the source editor is hidden. Keep spare height in
        # the document pane even when none of the visible widgets expands.
        layout.addWidget(self.split, 1)
        self.split.addWidget(self.code)
        self.code.setPlainText(self.original.source)
        self.code.document().setModified(False)
        self.code.textChanged.connect(self.changed)
        self.code.verticalScrollBar().valueChanged.connect(self.scroll_preview)
        self.mode.currentTextChanged.connect(self.change_mode)
        self.shortcut(QKeySequence.Find, self.find_text)
        self.shortcut("F11", self.fullscreen)
        self.change_mode()

    def shortcut(self, key, callback):
        QShortcut(QKeySequence(key), self, activated=callback, context=Qt.WidgetWithChildrenShortcut)

    def fullscreen(self):
        target = self.window()
        target.showNormal() if target.isFullScreen() else target.showFullScreen()

    def resize_text(self, delta):
        self.zoom = max(.5, min(3., self.zoom + delta * .1)) if delta else 1.
        font = self.code.font()
        font.setPointSizeF(self.zoom * 13)
        self.code.setFont(font)
        if self.preview:
            self.preview.set_zoom(self.zoom)

    def scroll_preview(self):
        if self.preview and self.link_scroll.isChecked() and not self._syncing and self.mode.currentText() == "Split":
            bar = self.code.verticalScrollBar()
            self.preview.set_scroll(bar.value() / max(bar.maximum(), 1))

    def scroll_source(self, fraction):
        if self.link_scroll.isChecked() and self.mode.currentText() == "Split":
            self._syncing = True
            bar = self.code.verticalScrollBar()
            bar.setValue(round(bar.maximum() * fraction))
            self._syncing = False

    def change_mode(self, *_):
        mode = self.mode.currentText()
        if mode != "Preview":
            self.host.mode = mode
        self.code.setVisible(mode != "Preview")
        if self.preview:
            self.preview.setVisible(mode != "Editor")
        if mode == "Preview":
            self.find.hide()
        self.timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def find_text(self):
        self.edit_mode()
        self.find.open_find()

    def edit_mode(self):
        if self.mode.currentText() == "Preview":
            self.mode.setCurrentText("Split")

    def warning(self, reason):
        QMessageBox.warning(self, "Markdown", str(reason))

    def library(self):
        library = self.host.document(self.owner).reports.copy() if self.owner else Library()
        library.assets.update(self.assets)
        return library

    @property
    def pending(self):
        return (self.code.toPlainText() != self.original.source or self.bindings != self.original.bindings
                or bool(self.assets))

    def draft(self):
        source = self.code.toPlainText()
        if source != getattr(self, "_last_source", self.original.source):
            self.usages = occurrences(source, self.usages, getattr(self, "_last_source", self.original.source))
            self._last_source = source
        return replace(self.original, source=source, bindings=self.bindings, usages=self.usages)

    def load(self, entry):
        if self.code.toPlainText() != entry.source:
            self._undo_images.clear()
            pos = self.code.textCursor().position()
            with QSignalBlocker(self.code):
                self.code.setPlainText(entry.source)
                cursor = self.code.textCursor()
                cursor.setPosition(min(pos, self.code.document().characterCount()-1))
                self.code.setTextCursor(cursor)
        self.uid, self.original, self._last_source = entry.uid, entry, entry.source
        self.bindings, self.usages = entry.bindings, entry.usages
        self.assets.clear()
        self.code.document().setModified(False)
        self.apply_action.setText("Apply")
        self.timer.start()

    def retain_deleted_images(self, deleted):
        # A deleted Markdown link may still be in Qt's local Undo/Redo stack.
        # Hold immutable handles, never copies of the pixels, until it expires.
        doc = self.code.document()
        if doc.isUndoAvailable() or doc.isRedoAvailable():
            self._undo_images.update(deleted)

    def changed(self):
        if self._undo_images:
            doc = self.code.document()
            if not doc.isUndoAvailable() and not doc.isRedoAvailable():
                self._undo_images.clear()
            else:
                # A manual cleanup must not turn restored links into broken images.
                restored = self._undo_images.keys() & {u.asset for u in self.draft().usages}
                existing = self.host.document(self.owner).reports.assets if self.owner else {}
                for key in restored:
                    image = self._undo_images.pop(key)
                    if key not in existing:
                        self.assets.setdefault(key, image)
        self.timer.start()
        self.host.changed(self)

    def refresh(self):
        self.timer.stop()
        self.reference.setEnabled(bool(self.owner))
        self.camera.setEnabled(bool(self.owner) and not getattr(self.owner, "is_motion", False))
        self.return_action.setEnabled(bool(self.owner))
        self.apply_action.setEnabled(not self.uid or self.host.editable(self.owner))
        resolver = self.host.resolver(self)
        state = resolver.status()
        self.status.setText(self.host.title(self.owner) + "   /   " + self.original.name + "   ·   " + state)
        self.status.setStyleSheet("padding: 3px; color:" + ("#b15132" if state != "Up to date" else "#268a8c"))
        if self.owner:
            self.host.refresh_status(self.owner, resolver.states)
            self.host.update.sync()
        if self.mode.currentText() != "Editor" and self.isVisible():
            if not self.preview:
                from .preview import Preview
                self.preview = Preview(self)
                self.split.addWidget(self.preview)
                self.split.setSizes([500, 500])
                self.preview.scrolled.connect(self.scroll_source)
            self.preview.show()
            self.preview.set_zoom(self.zoom)
            self.preview.refresh(self.code.toPlainText(), resolver, self.dark.isChecked())

    def wrap(self, left, right, sample):
        self.edit_mode()
        cursor = self.code.textCursor()
        chosen = cursor.selectedText().replace("\u2029", "\n") or sample
        cursor.insertText(left + chosen + right)
        self.code.setTextCursor(cursor)
        self.code.setFocus()

    def import_files(self, paths):
        try:
            self.insert_images(((Path(p).name, images.read_image(p)) for p in paths), source="File")
        except (ValueError, OSError) as exc:
            self.warning(exc)

    def choose_images(self):
        from .image_dialogs import IMAGE_FILTER
        paths, _ = QFileDialog.getOpenFileNames(self, "Insert Images", "", IMAGE_FILTER)
        if paths:
            self.import_files(paths)

    def insert_images(self, pairs, source="Embedded"):
        library = self.library()
        self.insert_assets([library.add_asset(name, *image, source=source) for name, image in pairs], library)

    def insert_assets(self, uids, library):
        text = "\n\n".join(f"![{_alt(library.assets[uid].name)}](asset://{uid}){{width=100% align=center}}"
                           for uid in uids)
        if not text or not self.code.fits(len(self.code.toPlainText().encode()) + len(text.encode())):
            return
        self.edit_mode()
        existing = self.host.document(self.owner).reports.assets if self.owner else {}
        self.assets.update({uid: library.assets[uid] for uid in uids if uid not in existing})
        before = self.draft()
        # Qt counts UTF-16 code units. Preserve the real insertion position
        # when repeatedly inserting the same picture above/below itself.
        end = self.code.textCursor().selectionEnd()
        suffix = len(before.source.encode("utf-16-le")[2 * end:].decode("utf-16-le"))
        self.code.insertPlainText(text)
        self._last_source = self.code.toPlainText()
        self.usages = occurrences(self._last_source, before.usages, before.source, suffix_length=suffix)

    def suggest(self, kind, uid):
        for b in self.bindings:
            if b.target == uid and b.kind == kind:
                return b.alias
        base = "view" if kind == "capture" else "output"
        names = {b.alias for b in self.bindings}
        i = 1
        while (candidate := base if i == 1 else base + str(i)) in names:
            i += 1
        return candidate

    def bind(self, name, kind, uid):
        self.bindings = tuple(b for b in self.bindings if b.alias != name) + (Binding(name, kind, uid),)
        self.changed()

    def insert_reference(self, uid, suffix="", alias=None, kind="script"):
        self.edit_mode()
        name = alias or self.suggest(kind, uid)
        self.bind(name, kind, uid)
        expr = f'captures["{name}"]' if kind == "capture" else name + suffix
        self.code.insertPlainText("{{ " + expr + " }}")

    def choose_reference(self):
        doc = self.host.document(self.owner)
        if not doc.reports.captures and not any(e.result for e in doc.scripts.items.values()):
            if getattr(doc, "is_motion", False):
                return self.warning("Run a script with Keep Results in this Simulation first.")
            return self.warning("Create a Capture View or run a script with Keep Results in this document first.")
        dialog = ReferenceDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def export(self):
        from .export import export_dialog
        return export_dialog(self, self.code.toPlainText(), self.host.resolver(self), self.original.name)

    def apply(self):
        return self.host.apply(self) if self.uid else self.host.new_document(self)

    def save(self):
        if self.apply() and self.owner:
            self.host.w.files.save(workspace=self.host.workspace(self.owner))

    def resolve_changes(self):
        if not self.pending:
            return True
        box = QMessageBox(QMessageBox.Question, "Markdown Document", "Keep changes to this report?", parent=self)
        keep = box.addButton("Apply" if self.uid else "Add to Tree", QMessageBox.AcceptRole)
        export = box.addButton("Export HTML…", QMessageBox.ActionRole) if not self.uid else None
        discard = box.addButton("Discard", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        choice = box.clickedButton()
        if choice == keep:
            return self.apply()
        if choice == discard:
            if self.uid:
                self.load(self.original)
            return True
        return bool(export and choice == export and self.export())
