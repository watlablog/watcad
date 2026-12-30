"""Qt offscreen integration with real report buffers. No WebEngine or render windows."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt, QEventLoop, QTimer
from PySide6.QtWidgets import QDialog, QInputDialog

from test_pyscript_controller import activate, add_part, add_product, app, window
from test_pyscript_workflow import beam
from test_report_captures import _design
from watcad.document import evaluate
from watcad.reports import capture_panel, clipboard, update
from watcad.reports.capture import capture_status
from watcad.reports.capture_panel import _render
from watcad.reports.controller import PopOut
from watcad.reports.editor import Editor, ReferenceDialog, _LINKED
from watcad.samples import BEAM_REPORT
from watcad.sim.workspace import SimulationTab


def test_report_body_gets_extra_height_in_every_mode(window, app):
    assert app.platformName() == "offscreen"
    page = Editor(window.reports, None)
    page.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        page.mode.setCurrentText("Preview")
        page.resize(1100, 640)
        page.show()
        page.refresh()
        for mode in ("Preview", "Split", "Editor", "Preview"):
            page.mode.setCurrentText(mode)
            for height in (640, 900):
                page.resize(1100, height)
                app.processEvents()
                assert page.status.height() == page.status.sizeHint().height()
                assert page.split.height() > height * .8
    finally:
        page.close()
        page.deleteLater()


def test_editor_apply_undo_close_and_reopen(window):
    w = window
    ws = add_part(w)
    owner, r = ws.history, w.reports
    target = ("feature", owner.document.features[0]["id"])
    ws.tree.setCurrentItem(ws.items[target])
    w.benches.set_active()
    r.actions[1].trigger()
    e = r.active_editor
    assert e and e.owner is owner and not e.pending
    e.mode.setCurrentText("Editor")
    e.mode.setCurrentText("Split")
    entry = owner.document.reports.items[e.uid]
    assert owner.document.reports.items[entry.parent[1]].parent == target
    assert ws.items["markdown_document", e.uid].parent().parent() is ws.items[target]
    e.code.insertPlainText("# 計算書\n\n$E=1$")
    assert e.timer.isActive() and e.timer.interval() == 300
    assert e.pending and r.pending(owner) == [e]
    assert e.apply()
    assert not e.pending and e.original.source.startswith("# 計算書")
    assert r.activate_owner(owner)
    w.undo()
    assert not e.code.toPlainText()
    w.redo()
    assert "$E=1$" in e.code.toPlainText()
    w._edit_item(ws.items["markdown_document", e.uid])
    assert r.active_editor is e and len(r.pages) == 1
    w.close_page(e.page_key)
    assert not r.pages and w.manager.active_document is owner
    assert r.open(e.uid).code.toPlainText() == e.original.source


def test_popout_roundtrip_and_cross_owner_paste(window, monkeypatch):
    w = window
    r = w.reports
    ws = add_part(w)
    e = r.new_document()
    e.code.insertPlainText("Shared instructions")
    # Never create a visible top-level window.
    monkeypatch.setattr(PopOut, "show", lambda p: p.setAttribute(Qt.WA_DontShowOnScreen))
    r.toggle_pop(e)
    assert r.popped(e) and r.owner is ws.history
    r.toggle_pop(e)
    assert r.active_editor is e and e.pending and not r.popped(e)
    r.activate_owner(ws.history)
    ws.tree.setCurrentItem(ws.items["markdown_document", e.uid])
    r.copy()
    assert not e.pending
    dest = add_product(w)
    dest.tree.setCurrentItem(dest.items["node", "root"])
    assert r.paste()
    lib = dest.history.document.reports
    item, = [obj for obj in lib.items.values() if obj.kind == "document"]
    assert item.uid != e.uid and item.source == "Shared instructions"
    assert r.open(item.uid).owner is dest.history
    assert r.open(e.uid, owner=ws.history) is e
    del w.documents[dest.key]
    r.sync()
    assert list(r.pages.values()) == [e]


def _sample(w):
    ws = add_part(w)
    ws.history, doc = beam(BEAM_REPORT)
    tab = ws.simulation = SimulationTab(ws, doc)
    tab.tree.rebuild()
    tab.active = True
    activate(w, ws)
    script, = [e.uid for e in doc.scripts.items.values() if e.kind == "script"]
    report, = [e.uid for e in doc.reports.items.values() if e.kind == "document"]
    return ws, doc, tab, script, report


def test_sample_bindings_clipboard_and_status(window, monkeypatch):
    w = window
    ws, doc, tab, script, report = _sample(w)
    tab.edit(("script_output", script, None))
    editor = w.scripts.active_editor
    value, figure = clipboard.data(editor, row=1), clipboard.data(editor, figure=0)
    assert not clipboard.read(value, ws.history)
    assert "fem" in clipboard.read(value, doc)[1]
    assert "deflection" in clipboard.read(figure, doc)[1]
    activate(w, ws)
    tab.edit(("markdown_document", report, None))
    page = w.reports.active_editor
    assert page.uid == report and not editor.runner.running
    dialog = ReferenceDialog(page)
    for i, b in enumerate(page.bindings):
        dialog.existing.setCurrentIndex(i + 1)
        assert dialog.target.currentData() == (b.kind, b.target)
        assert dialog.insert.isEnabled()
    dialog.deleteLater()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Reference", True))
    page.code.insertFromMimeData(value)
    page.code.insertFromMimeData(figure)
    assert not page.assets and page.pending
    assert page.code.toPlainText().count("deflection") > page.original.source.count("deflection")
    assert w.reports.resolver(page).status() == "Up to date"
    doc.cases[0]["loads"][0]["vector_N"][2] *= .75
    doc.commit()
    w.update_title()
    item = tab.tree.rows["markdown_document", report, None]
    assert "Update Required" in item.text(0) and "Unapplied" in item.text(0)
    assert w.reports.resolver(page).status() == "Update Required"
    assert not editor.runner.running


def test_live_image_properties_preserve_source_and_binding(window, monkeypatch):
    ws, doc, tab, _, uid = _sample(window)
    page = window.reports.open(uid, owner=doc)
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.Accepted)
    for expr in ('beam.figures["deflection"]', 'captures["displacement_z"]'):
        original = "📈 {{ " + expr + ' }}{width=80% align=center alt="試験用"}'
        page.code.setPlainText(original)
        match = _LINKED.search(original)
        linked = window.reports.resolver(page)(expr)
        assert linked.image and not linked.error
        page.code.edit_image(page.code.textCursor(), match, linked.image)
        assert page.code.toPlainText() == original and not page.assets


def test_apply_during_save(window, monkeypatch):
    ws = add_part(window)
    page = window.reports.new_document()
    page.code.insertPlainText("Draft for CAD save")
    monkeypatch.setattr(window, "can_switch", lambda: False)
    assert window.reports.flush(ws.history)
    assert not page.pending
    assert ws.history.document.reports.items[page.uid].source == "Draft for CAD save"


def test_sim_capture_after_part_change_before_entering_simulation(window, monkeypatch):
    ws, doc, tab, _, report = _sample(window)
    window.reports.open(report, owner=doc)
    tab.active = False
    h = ws.history
    draft = h.draft()
    draft.features[0]["length"] *= 2
    h.commit(draft, evaluate(draft))
    before = doc.source.copy()
    assert all(capture_status(doc, c, ws) == "Update Required" for c in doc.reports.captures.values())
    tasks = []
    monkeypatch.setattr(update._Selection, "choose", lambda self: tasks.extend(j for _, j in self.rows))
    window.reports.update.start()
    assert {"spec", "case", "capture", "script", "markdown_document"} <= {j.kind for j in tasks if j.pending}
    assert doc.source == before


def test_background_capture_commits_then_replaces_one_picture(window, monkeypatch):
    r = window.reports
    h = add_part(window).history
    outcomes = []
    loop = QEventLoop()

    def complete(error):
        outcomes.append(error)
        loop.quit()

    QTimer.singleShot(10000, loop, loop.quit)
    _render(r, h, None, "View", _design("part"), complete)
    loop.exec()
    assert outcomes == [None]
    old, = h.document.reports.captures.values()
    monkeypatch.setattr(capture_panel, "settings_for", lambda *args: _design("part"))
    panel = capture_panel.Settings(r, h, None, old)
    assert panel.fields.isHidden() and panel.settings() == _design("part")
    panel.keep.setChecked(False)
    panel.step.setCurrentIndex(1)
    assert not panel.fields.isHidden() and panel.settings()["feature"] == h.document.features[0]["id"]
    panel.deleteLater()
    r.recapture(h, old.uid, complete)
    loop.exec()
    assert outcomes == [None, None]
    item, = h.document.reports.captures.values()
    assert old.uid == item.uid and old.asset != item.asset
    assert list(h.document.reports.assets) == [item.asset]
