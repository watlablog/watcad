"""Internal reference payloads carry no file paths or executable code."""
from json import dumps, loads
from weakref import ref, WeakKeyDictionary
from uuid import uuid4

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QMenu

from .references import outputs

MIME = "application/x-watcad-report-reference"


_sessions = WeakKeyDictionary()


def data(editor, *, row=None, figure=None):
    b = editor.binding
    view = editor.output_view
    if (not b or not b.keep_results or not b.result or view.choice.currentIndex() != 0 or
            not view._full or view._full.saved != b.result):
        return None
    entry = getattr(b.owner, "document", b.owner).scripts.items.get(b.uid)
    if not entry or entry.result != b.result:
        return None
    mime = QMimeData()
    if figure is not None:
        if figure >= len(b.result.plots) or view._full.previous:
            return None
        mime.setImageData(view.plots.images[figure])
        names = loads(b.result.metadata).get("outputs", {}).get("figures", {})
        key = next((k for k, i in names.items() if i == figure), figure)
        suffix = f".figures[{dumps(key, ensure_ascii=False)}]"
    else:
        if not 0 <= row < len(b.result.values):
            return None
        suffix = list(outputs(entry))[row][1]
    mime.setData(MIME, dumps([_sessions.setdefault(b.owner, str(uuid4())), b.uid, suffix]).encode())
    mime.setText("{{ output" + suffix + " }}")
    return mime


def read(mime, owner):
    if owner is None:
        return None
    try:
        payload = bytes(mime.data(MIME))
        if len(payload) > 4096:
            return None
        session, uid, suffix = loads(payload)
        if not session or session != _sessions.get(owner):
            return None
        entry = getattr(owner, "document", owner).scripts.items[uid]
        if any(s == suffix for _, s in outputs(entry)):
            return uid, suffix
    except (KeyError, TypeError, ValueError, RecursionError):
        pass
    return None


def install(editor):
    view = editor.output_view
    weak = ref(editor)

    def popup(target, pos, **indices):
        if weak() and (mime := data(weak(), **indices)):
            menu = QMenu(target)
            action = menu.addAction("Copy Markdown Reference")
            if menu.exec(target.mapToGlobal(pos)) == action:
                QApplication.clipboard().setMimeData(mime)
            menu.deleteLater()

    def drag(canvas, index):
        if weak() and (mime := data(weak(), figure=index)):
            action = QDrag(canvas)
            action.setMimeData(mime)
            action.exec(Qt.CopyAction)

    view.values.setContextMenuPolicy(Qt.CustomContextMenu)
    view.values.customContextMenuRequested.connect(lambda p: popup(view.values, p, row=view.values.rowAt(p.y())))
    view.plots.report_menu = lambda widget, pos, i: popup(widget, pos, figure=i)
    view.plots.report_drag = drag
