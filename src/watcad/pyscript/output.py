"""Bound the displayed tail even for scripts writing one very long line."""

from collections import deque

from PySide6.QtGui import QColor, QFontDatabase, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit


class Output(QPlainTextEdit):
    limit = 1 << 20
    max_lines = 10_000
    max_width = 4096

    def __init__(self):
        super().__init__(readOnly=True)
        self.setUndoRedoEnabled(False)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.setAccessibleName("Python output")
        self._chunks = deque()
        self.clear()

    def clear(self):
        self._chunks.clear()
        self._size = self._lines = self._column = 0
        self.truncated = False
        super().clear()

    def _break_long_lines(self, text):
        # QPlainTextEdit lays out an entire paragraph on each append. Split
        # pathological no-newline output into bounded display paragraphs.
        parts = []
        for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines(keepends=True):
            newline = line.endswith("\n")
            if newline:
                line = line[:-1]
            while self._column + len(line) > self.max_width:
                cut = self.max_width - self._column
                parts.extend((line[:cut], "\n"))
                line = line[cut:]
                self._column = 0
            parts.append(line)
            self._column += len(line)
            if newline:
                parts.append("\n")
                self._column = 0
        return "".join(parts)

    def write(self, text, error=False):
        text = self._break_long_lines(text)
        if not text:
            return
        # Account for Qt's UTF-16 positions separately from UTF-8 byte limits.
        size = len(text.encode("utf-8"))
        lines = text.count("\n") + text.count("\u2029")
        self._size += size
        self._lines += lines
        cursor = QTextCursor(self.document())
        remove = 0
        while self._chunks and (self._size > self.limit or self._lines >= self.max_lines):
            n, count, units = self._chunks.popleft()
            self._size -= n
            self._lines -= count
            remove += units
        if remove:
            self.truncated = True
            cursor.setPosition(remove, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
        cursor.movePosition(QTextCursor.End)
        start = cursor.position()
        fmt = QTextCharFormat()
        if error:
            fmt.setForeground(QColor("#cd4941"))
        cursor.insertText(text, fmt)
        self._chunks.append((size, lines, cursor.position() - start))
        scroll = self.verticalScrollBar()
        scroll.setValue(scroll.maximum())
