"""Local editing actions for Python scripts. This widget never evaluates its text."""

import builtins
import keyword
import re
from textwrap import dedent

from PySide6.QtCore import QEvent, QRegularExpression, Qt, Signal
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QWidget,
)

from ..codeconsole import NumberedEditor
from .security import MAX_SOURCE_BYTES


class _PythonColors(QSyntaxHighlighter):
    # Qt matches use the same UTF-16 offsets as QTextCursor, including after emoji.
    token = QRegularExpression(
        r"""#[^\n]*|'{3}|"{3}|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|"""
        r"""\b(?:0[xob][\da-fA-F_]+|\d[\d_]*(?:\.[\d_]*)?(?:[eE][+-]?\d+)?j?)|\b\w+"""
    )
    quotes = {1: "'''", 2: '"""'}

    def highlightBlock(self, text):
        self.setCurrentBlockState(0)
        if len(text) > 16384:
            return
        position = 0
        state = self.previousBlockState()
        while True:
            if state in self.quotes:
                close = QRegularExpression(self.quotes[state]).match(text, position)
                if not close.hasMatch():
                    self.setCurrentBlockState(state)
                    self.setFormat(position, self.currentBlock().length() - position, QColor("#8d4a22"))
                    return
                self.setFormat(position, close.capturedEnd() - position, QColor("#8d4a22"))
                position = close.capturedEnd()
                state = 0
            found = self.token.match(text, position)
            if not found.hasMatch():
                return
            word = found.captured()
            if word in self.quotes.values():
                state = 1 if word[0] == "'" else 2
            if word.startswith("#"):
                color = "#637984"
            elif word[0] in "'\"":
                color = "#8d4a22"
            elif word[0].isdigit():
                color = "#6042a3"
            elif keyword.iskeyword(word) or keyword.issoftkeyword(word):
                color = "#164db1"
            elif word in vars(builtins):
                color = "#096c74"
            else:
                color = "#213447"
            self.setFormat(found.capturedStart(), found.capturedLength(), QColor(color))
            position = found.capturedEnd()


def _selection(cursor):
    return cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n")


def _size(text):
    return len(text.encode("utf-8"))


class ScriptCode(NumberedEditor):
    referenceDropped = Signal(str)
    externalInput = Signal()
    inputRejected = Signal(str)

    def __init__(self):
        super().__init__()
        self.colors = _PythonColors(self.document())
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)

    def event(self, event):
        # QPlainTextEdit normally claims Shift+Return for a line separator.
        if (event.type() == QEvent.ShortcutOverride and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier)):
            event.ignore()
            return False
        return super().event(event)

    def selected_source(self):
        cursor = self.textCursor()
        text = _selection(cursor)
        if not text.strip():
            return ""
        # A selection beginning at the first word may omit just its indentation.
        cursor.setPosition(cursor.selectionStart())
        line = cursor.blockNumber()
        cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
        prefix = cursor.selectedText()
        if prefix.isspace():
            text = prefix + text
        return "\n" * line + dedent(text)

    def fits(self, size):
        if size <= MAX_SOURCE_BYTES:
            return True
        self.inputRejected.emit("The edited script would exceed 1 MiB.")
        return False

    def _reference_drag(self, event):
        mime = "application/x-watcad-python-reference"
        source = event.source()
        commands = getattr(source, "script_commands", None)
        if (not self.isReadOnly() and event.mimeData().hasFormat(mime) and commands
                and commands.owner and commands.widgets(commands.owner)[0] is source
                and any(e.code is self and not e.in_output for e in commands.candidates(commands.owner))):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            return bytes(event.mimeData().data(mime)).decode()

    def dragEnterEvent(self, event):
        if not self._reference_drag(event):
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if not self._reference_drag(event):
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if key := self._reference_drag(event):
            self.setTextCursor(self.cursorForPosition(event.position().toPoint()))
            self.referenceDropped.emit(key)
        else:
            super().dropEvent(event)

    def insertFromMimeData(self, source):
        if self.isReadOnly() or not source.hasText():
            return
        text = source.text()
        if text and self.fits(_size(self.toPlainText()) - _size(_selection(self.textCursor())) + _size(text)):
            self.externalInput.emit()
            self.insertPlainText(text)

    def _edit_lines(self, operation):
        cursor = self.textCursor()
        selected = cursor.hasSelection()
        column = cursor.positionInBlock()
        start = self.document().findBlock(cursor.selectionStart()).position()
        # A trailing newline belongs to the selected lines, not the following line.
        end = self.document().findBlock(max(start, cursor.selectionEnd() - 1))
        cursor.setPosition(start)
        cursor.setPosition(end.position() + end.length() - 1, QTextCursor.KeepAnchor)
        before = _selection(cursor)
        lines = before.split("\n")
        if operation == "comment":
            if not before.strip():
                lines[0] += "# "
            elif all(s.lstrip().startswith("#") for s in lines if s.strip()):
                lines = [re.sub(r"^(\s*)# ?", r"\1", s) for s in lines]
            else:
                lines = [re.sub(r"^(\s*)", r"\1# ", s) if s.strip() else s for s in lines]
        elif operation == "indent":
            lines = ["    " + s for s in lines]
        else:
            lines = [re.sub(r"^(?:\t| {1,4})", "", s) for s in lines]
        after = "\n".join(lines)
        if after == before or not self.fits(_size(self.toPlainText()) - _size(before) + _size(after)):
            return
        cursor.insertText(after)
        if selected:
            cursor.setPosition(start, QTextCursor.KeepAnchor)
        else:
            cursor.setPosition(start + max(0, column + len(after) - len(before)))
        self.setTextCursor(cursor)

    def keyPressEvent(self, event):
        if self.isReadOnly():
            return super().keyPressEvent(event)
        key, mods = event.key(), event.modifiers() & ~Qt.KeypadModifier
        if key == Qt.Key_Slash and mods == Qt.ControlModifier:
            self._edit_lines("comment")
        elif key == Qt.Key_Backtab or (key == Qt.Key_Tab and mods == Qt.ShiftModifier):
            self._edit_lines("unindent")
        elif key == Qt.Key_Tab and not mods:
            cursor = self.textCursor()
            if cursor.hasSelection():
                self._edit_lines("indent")
            else:
                self.insertPlainText(" " * (4 - cursor.positionInBlock() % 4))
        elif key in (Qt.Key_Return, Qt.Key_Enter) and not mods:
            cursor = self.textCursor()
            cursor.setPosition(cursor.selectionStart())
            cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
            line = cursor.selectedText()
            indent = line[:len(line) - len(line.lstrip())]
            if line.rstrip().endswith((":", "(", "[", "{")):
                indent += "    "
            self.insertPlainText("\n" + indent)
        else:
            super().keyPressEvent(event)


class _Replacement(QPlainTextEdit):
    """Use the same paste hook for keyboard, context-menu and drag input."""
    submitted = Signal()

    def __init__(self):
        super().__init__()
        self.external = False
        self.setPlaceholderText("Replace with")
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedHeight(self.fontMetrics().height() + 2 * self.frameWidth() +
                            int(2 * self.document().documentMargin()))

    def insertFromMimeData(self, source):
        if source.hasText() and source.text():
            self.external = True
            self.insertPlainText(source.text().splitlines()[0])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Enter, Qt.Key_Return):
            self.submitted.emit()
        else:
            super().keyPressEvent(event)


class FindBar(QWidget):
    """Case-sensitive literal search with wrapping. Replace All is a single undo step."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.query = QLineEdit(placeholderText="Find")
        self.replacement = _Replacement()
        self.message = QLabel()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.query, 1)
        row.addWidget(self.replacement, 1)
        row.addWidget(self.message)
        for name, slot in (("Previous", lambda: self.find(True)), ("Next", self.find),
                           ("Replace", self.replace), ("Replace All", self.replace_all),
                           ("Close", self.close_find)):
            button = QPushButton(name)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            row.addWidget(button)
        self.query.returnPressed.connect(self.find)
        self.query.textChanged.connect(self.message.clear)
        self.replacement.submitted.connect(self.replace)
        self.hide()

    def open_find(self):
        selected = _selection(self.editor.textCursor())
        if selected and "\n" not in selected:
            self.query.setText(selected)
        self.show()
        self.query.setFocus()
        self.query.selectAll()

    def close_find(self):
        self.hide()
        self.editor.setFocus()

    def reset(self):
        self.query.clear()
        self.replacement.clear()
        self.replacement.external = False
        self.message.clear()
        self.hide()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close_find()
        else:
            super().keyPressEvent(event)

    def find(self, backward=False):
        text = self.query.text()
        if not text:
            return False
        flags = QTextDocument.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindBackward
        doc, cursor = self.editor.document(), self.editor.textCursor()
        found = doc.find(text, cursor, flags)
        if found.isNull():
            found = doc.find(text, doc.characterCount() - 1 if backward else 0, flags)
        self.message.setText("No match" if found.isNull() else "")
        if found.isNull():
            return False
        self.editor.setTextCursor(found)
        return True

    def _change(self, all_matches):
        text, old = self.query.text(), self.editor.toPlainText()
        if not text or self.editor.isReadOnly():
            return False
        count = old.count(text) if all_matches else 1
        if not count:
            self.message.setText("No match")
            return False
        new = self.replacement.toPlainText()
        if not self.editor.fits(_size(old) + count * (_size(new) - _size(text))):
            return False
        cursor = self.editor.textCursor()
        if all_matches:
            cursor.select(QTextCursor.Document)
            new = old.replace(text, new)
        if self.replacement.external:
            self.editor.externalInput.emit()
        cursor.insertText(new)
        self.editor.setTextCursor(cursor)
        self.message.setText(f"Replaced {count}")
        return True

    def replace(self):
        if _selection(self.editor.textCursor()) == self.query.text() or self.find():
            if self._change(False):
                self.find()

    def replace_all(self):
        self._change(True)
