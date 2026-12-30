"""Headless Update selection, authorization and controller integration. No VTK windows."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEventLoop, QTimer, Qt

from test_pyscript_controller import add_part, add_product, app, window
from test_sim_document import _case, _history, _solved
from watcad.reports import update
from watcad.reports.library import Binding
from watcad.sim.document import SimulationDocument


def _scripts(doc, *texts, keep=True):
    folder = doc.scripts.add_folder()
    return tuple(doc.scripts.add_script(folder, f"S{i}", text, keep_results=keep) for i, text in enumerate(texts))


def _wait(w):
    timer = QTimer()
    timer.setInterval(20)
    loop = QEventLoop()
    timer.timeout.connect(lambda: None if w.reports.update.running else loop.quit())
    timer.start()
    QTimer.singleShot(10000, loop, loop.quit)
    loop.exec()
    timer.stop()
    assert not w.reports.update.running


def test_local_jobs_isolate_mesh_case_output_and_report():
    doc = SimulationDocument(_history())
    c = _case(doc)
    mid, uid = c["mesh_id"], c["id"]
    script, = _scripts(doc, "x=42")
    extra, = _scripts(doc, "ignored", keep=False)
    folder = doc.reports.add_folder()
    report = doc.reports.add_document(folder, "Test", "{{ beam.executed_at }}",
                                     bindings=(Binding("beam", "script", script),))
    tasks = list(update.jobs(doc, {}))
    assert [j.uid for j in tasks] == [mid, uid, script, report]
    assert all(j.pending for j in tasks)
    for key, target in ((("spec", mid, None), mid), (("mesh", None, uid), mid), (("case", uid, uid), uid),
                        (("results", None, uid), uid), (("script_output", script), script),
                        (("script", extra), extra), (("markdown_document", report, None), report)):
        assert [j.uid for j in update.jobs(doc, {}, key=key)] == [target]
    _solved(doc, c)
    assert [j.uid for j in update.jobs(doc, {}) if j.pending] == [script, report]


def test_review_scope_default_denial_and_one_use(app, tmp_path):
    owner = object()
    uid = str(uuid4())
    req = update._Request(owner, uid, "Review", "print('review')", tmp_path, (), True)
    dialog = update._Review(None, "Example", [req])
    assert not dialog.checked() and not dialog.run.isEnabled()
    assert req.source in dialog.viewer.toPlainText()
    dialog.list.topLevelItem(0).setCheckState(0, Qt.Checked)
    assert dialog.checked() == {uid: req} and dialog.run.isEnabled()
    editor = SimpleNamespace(binding=SimpleNamespace(uid=uid, owner=owner), keep=SimpleNamespace(isChecked=lambda: True))
    for changed in (dict(folder=tmp_path.parent), dict(owner=object()), dict(source="print(3)"),
                    dict(refs=("different",))):
        attempt = dict(editor=editor, source=req.source, folder=tmp_path, owner=owner, refs=())
        assert not replace(req).consume(**{**attempt, **changed})
    assert req.consume(editor, req.source, tmp_path, owner, ())
    assert not req.consume(editor, req.source, tmp_path, owner, ())
    dialog.deleteLater()


def _part(w, *texts):
    ws = add_part(w)
    draft = ws.history.draft()
    ids = _scripts(draft, *texts)
    ws.history.commit_scripts(draft.scripts)
    ws.part_tree.rebuild()
    return ws, ids


def test_cancel_does_not_run_or_apply_pending_buffer(window, monkeypatch):
    ws, (uid,) = _part(window, "print(1)")
    editor = window.scripts.open(uid)
    editor.code.setPlainText("print(2)")
    window.scripts.return_to_document(editor)
    deny = Mock(return_value={})
    monkeypatch.setattr(update._Selection, "choose", lambda self: [j for _, j in self.rows])
    monkeypatch.setattr(window.reports.update, "_review", deny)
    monkeypatch.setattr(editor, "run", Mock(side_effect=AssertionError))
    window.reports.update.sync()
    assert window.benches.update_action.isVisible() and window.assembly.update_button.isEnabled()
    window.assembly.update_button.click()
    assert deny.call_args[0][0][0].source == "print(2)"
    assert not editor.runner.running and editor.pending and not window.reports.update.running
    assert ws.history.document.scripts.items[uid].source == "print(1)"


def test_one_shot_update_retains_success_and_continues_after_failure(window, monkeypatch):
    ws, (bad, ok) = _part(window, "raise ValueError('expected failure')", "print(7)")
    previous = ws.history.session.model_revision
    other = add_part(window)
    window.activate_document(ws.key)
    monkeypatch.setattr(update._Selection, "choose", lambda self: [j for _, j in self.rows])
    monkeypatch.setattr(update._Review, "review", lambda self: {r.uid: r for _, r in self.rows})
    controller = window.reports.update
    controller.start()
    _wait(window)
    doc = ws.history.document
    assert not window.scripts.editors() and not window.scripts.running_editor
    assert doc.scripts.items[ok].result.output.strip() == "7", controller.messages
    assert doc.scripts.items[bad].result is None
    assert controller.failures(ws.history) == {bad: "Error"}
    assert "Error" in ws.items["script", bad].text(0)
    assert ws.history.session.model_revision == previous
    assert not other.history.document.scripts
    assert window.manager.active is ws
    good = doc.scripts.items[ok].result
    scripts = doc.scripts.copy()
    scripts.edit(ok, source="raise ValueError('error after success')")
    ws.history.commit_scripts(scripts)
    controller.local(("script_output", ok))
    _wait(window)
    assert ws.history.document.scripts.items[ok].result == good
    assert controller.failures(ws.history)[ok] == "Error"


def test_local_report_never_runs_or_captures_and_product_still_updates(window, monkeypatch):
    product = add_product(window)
    product.update_product = Mock()
    controller = window.reports.update
    controller.start()
    product.update_product.assert_called_once_with()
    book = product.history.document.reports.copy()
    uid = book.add_document(book.add_folder(), "Notes", "Hello")
    product.history.commit_reports(book)
    product.tree.rebuild()
    monkeypatch.setattr(controller, "_review", Mock(side_effect=AssertionError))
    monkeypatch.setattr(window.reports, "recapture", Mock(side_effect=AssertionError))
    controller.local(("markdown_document", uid))
    _wait(window)
    product.update_product.assert_called_once_with()
    assert not controller.messages


def test_changed_source_is_reviewed_again(window, monkeypatch):
    ws, (uid,) = _part(window, "print(1)")
    page = window.scripts.open(uid)
    window.scripts.return_to_document(page)
    approved = []

    def choose(requests):
        req, = requests
        approved.append(req.source)
        if len(approved) == 1:
            page.code.setPlainText("print(2)")
            return {req.uid: req}
        return {}

    controller = window.reports.update
    monkeypatch.setattr(controller, "_review", choose)
    monkeypatch.setattr(page, "run", Mock(side_effect=AssertionError))
    controller.local(("script", uid))
    _wait(window)
    assert approved == ["print(1)", "print(2)"]
    assert ws.history.document.scripts.items[uid].result is None and page.pending


def test_sequencing_shared_mesh_and_no_upstream_local_work(window, monkeypatch):
    from watcad.sim.workspace import SimulationTab

    part = add_part(window)
    tab = part.simulation = SimulationTab(part)
    first = _case(tab.doc)
    second = tab.doc.add_case(first["id"])
    tab.tree.rebuild()
    tab.active = True
    controller = window.reports.update
    calls = []

    def compute(ids, mesh, *, mesh_ids, done):
        calls.append(mesh_ids[0] if mesh else ids[0])
        if mesh:
            tab.doc.meshes[tab.doc.mesh_key(first)] = object()
        elif ids[0] == first["id"]:
            tab.doc.errors[first["id"]] = "Intentional test failure"
        else:
            _solved(tab.doc, second)
        tab.queue = SimpleNamespace(stop=Mock())
        QTimer.singleShot(0, lambda: done(False))
        return True

    monkeypatch.setattr(tab, "compute", compute)
    monkeypatch.setattr(update._Selection, "choose", lambda self: [j for _, j in self.rows])
    controller.local(("results", None, first["id"]))
    _wait(window)
    assert not calls and "mesh" in controller.messages[0]
    controller.start()
    _wait(window)
    assert calls == [first["mesh_id"], first["id"], second["id"]]
    assert first["id"] in controller.failed and second["id"] not in controller.failed
    assert not part.history.document.scripts


def test_stop_skips_remaining_jobs(window, monkeypatch):
    ws, (one, two) = _part(window, "import time; time.sleep(2)", "print(2)")
    monkeypatch.setattr(update._Selection, "choose", lambda self: [j for _, j in self.rows])
    monkeypatch.setattr(update._Review, "review", lambda self: {r.uid: r for _, r in self.rows})
    controller = window.reports.update
    controller.start()
    assert controller.running and window.scripts.running_editor
    controller.progress.stop.click()
    _wait(window)
    assert controller.finished == 1 and controller.stopped
    assert not window.scripts.running_editor
    assert not any(ws.history.document.scripts.items[uid].result for uid in (one, two))
