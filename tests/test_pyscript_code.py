"""Editing only. Keep all widgets under a hidden parent and use synthetic events."""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent, QKeyEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from watcad.codeconsole import CodeEditor
from watcad.pyscript.code import FindBar, ScriptCode
from watcad.pyscript.security import MAX_SOURCE_BYTES


@pytest.fixture
def widgets():
    app = QApplication.instance() or QApplication(["watcad-script-editing"])
    parent = QWidget()
    row = QVBoxLayout(parent)
    code = ScriptCode()
    bar = FindBar(code)
    row.addWidget(code)
    row.addWidget(bar)
    yield code, bar
    assert not parent.isVisible()
    parent.deleteLater()
    app.processEvents()


def paste(widget, text):
    data = QMimeData()
    data.setText(text)
    widget.insertFromMimeData(data)


def press(widget, key, mods=Qt.NoModifier):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.KeyPress, key, mods))


def test_selection_includes_original_line_numbers_and_preserves_internal_indent(widgets):
    code, _ = widgets
    code.setPlainText("ignored\nif True:\n    for n in range(2):\n        print(n)\n    print('done')")
    assert code.selected_source() == ""
    cursor = code.document().find("for n")
    cursor.setPosition(cursor.selectionStart())
    cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
    code.setTextCursor(cursor)
    assert code.selected_source() == "\n\nfor n in range(2):\n    print(n)\nprint('done')"
    code.setTextCursor(code.document().find("    "))
    assert code.selected_source() == ""


def test_run_shortcuts_bypass_plaintext_separator(widgets):
    code, _ = widgets
    for mod in (Qt.ShiftModifier, Qt.ControlModifier):
        for key in (Qt.Key_Enter, Qt.Key_Return):
            event = QKeyEvent(QEvent.ShortcutOverride, key, mod)
            QApplication.sendEvent(code, event)
            assert not event.isAccepted()


def test_python_indentation_comments_and_undo(widgets):
    code, _ = widgets
    code.insertPlainText("if True:")
    press(code, Qt.Key_Return)
    code.insertPlainText("print('計算')")
    press(code, Qt.Key_Return)
    assert code.toPlainText() == "if True:\n    print('計算')\n    "
    press(code, Qt.Key_Backtab, Qt.ShiftModifier)
    assert not code.textCursor().hasSelection()
    assert code.toPlainText().endswith("\n")
    code.insertPlainText("pass")
    original = code.toPlainText()
    code.selectAll()
    press(code, Qt.Key_Slash, Qt.ControlModifier)
    assert code.toPlainText() == "# if True:\n    # print('計算')\n# pass"
    press(code, Qt.Key_Slash, Qt.ControlModifier)
    assert code.toPlainText() == original
    press(code, Qt.Key_Tab)
    assert code.toPlainText() == "    if True:\n        print('計算')\n    pass"
    code.undo()
    assert code.toPlainText() == original
    code.redo()
    assert code.toPlainText().startswith("    if True:")


def test_traceback_highlight_and_cad_completion_are_independent(widgets):
    code, _ = widgets
    cad = CodeEditor()
    assert "plate" in cad.completer.model().stringList()
    assert not hasattr(code, "completer")
    for edit in (code, cad):
        edit.setPlainText("first\nsecond")
        edit.mark([2], error=True)
        assert edit.extraSelections()[0].cursor.blockNumber() == 1
        edit.insertPlainText("changed")
        assert not edit.extraSelections()


def test_highlight_tracks_multiline_strings_and_utf16_offsets(widgets):
    code, _ = widgets
    code.setPlainText("def mean():\n    '''計算\n    x'''\n    print('😀') # done")
    code.colors.rehighlight()
    lines = [code.document().findBlockByNumber(i).layout().formats() for i in range(4)]
    assert lines[0][0].length == len("def")
    assert lines[1][0].format == lines[2][0].format
    assert lines[3][-1].start == len("    print('😀') ".encode("utf-16-le")) // 2


def test_external_code_paste_and_rejected_size(widgets):
    code, _ = widgets
    inputs, rejected = [], []
    code.externalInput.connect(lambda: inputs.append(True))
    code.inputRejected.connect(rejected.append)
    code.insertPlainText("x = ")
    paste(code, "漢" * (MAX_SOURCE_BYTES // 3))
    assert rejected and not inputs and code.toPlainText() == "x = "
    paste(code, "1")
    assert inputs == [True] and code.toPlainText() == "x = 1"
    code.setReadOnly(True)
    paste(code, "2")
    assert inputs == [True] and code.toPlainText() == "x = 1"


def test_text_drop_is_an_external_input(widgets):
    code, _ = widgets
    inputs = []
    code.externalInput.connect(lambda: inputs.append(True))
    text = QMimeData()
    text.setText("print('drop')")
    drop = QDropEvent(QPointF(1, 1), Qt.CopyAction, text, Qt.LeftButton, Qt.NoModifier)
    code.dropEvent(drop)
    assert inputs == [True] and code.toPlainText() == text.text()


def test_find_wrap_replace_and_pasted_replacement_provenance(widgets):
    code, bar = widgets
    inputs = []
    code.externalInput.connect(lambda: inputs.append(True))
    code.setPlainText("kinetic\nKinetic\nkinetic")
    assert bar.isHidden()
    bar.open_find()
    assert not bar.isHidden()
    bar.query.setText("kinetic")
    assert bar.find(True) and code.textCursor().blockNumber() == 2
    assert bar.find() and code.textCursor().blockNumber() == 0
    bar.replacement.insertPlainText("mass")
    bar.replace()
    assert not inputs
    assert code.toPlainText() == "mass\nKinetic\nkinetic"
    code.undo()
    bar.replacement.selectAll()
    paste(bar.replacement, "energy")
    assert not inputs
    bar.replace_all()
    assert code.toPlainText() == "energy\nKinetic\nenergy"
    assert inputs == [True]
    code.undo()
    assert code.toPlainText() == "kinetic\nKinetic\nkinetic"
    press(bar, Qt.Key_Escape)
    assert bar.isHidden()
    bar.reset()
    assert not bar.replacement.external
    assert not bar.replacement.toPlainText()
    assert not bar.query.text()


def test_replace_all_bounds_and_readonly(widgets):
    code, bar = widgets
    rejected = []
    code.inputRejected.connect(rejected.append)
    code.setPlainText("a" * 1024)
    bar.query.setText("a")
    bar.replacement.insertPlainText("b" * 1025)
    bar.replace_all()
    assert rejected and code.toPlainText() == "a" * 1024
    bar.replacement.setPlainText("b")
    code.setReadOnly(True)
    bar.replace_all()
    assert code.toPlainText() == "a" * 1024
