"""Engineering scripts with real documents and a worker, only Qt offscreen widgets."""
from dataclasses import replace
import json

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtWidgets import QInputDialog, QMenu

from watcad import partfile, samples
from watcad.pyscript.api import ScriptAPI
from watcad.pyscript.records import Reference
from watcad.pyscript.snapshot import Snapshot, read_report
from watcad.sim.storage import read_sim
from watcad.sim.workspace import SimulationTab
from test_pyscript_controller import app, window, add_part, activate
from test_pyscript_editor import until


def beam():
    doc, path = read_sim(samples.SIMULATIONS[0].path)
    h, _ = partfile.load_history(path)
    samples.detach_simulation(doc, h)
    doc.bind(h)
    return h, doc


def test_freshness_is_field_specific_and_stale_solution_not_read(tmp_path):
    h, doc = beam()
    first, other = doc.cases
    refs = (Reference("a", "case:" + first["id"]), Reference("b", "case:" + other["id"]))

    def snap():
        return Snapshot.capture(doc, refs, history=h)

    now = snap()
    now.prepare(tmp_path)
    code = 'wcad.publish("maximum", wcad.refs["a"].result.max_displacement_mm, "mm")'
    api = ScriptAPI(tmp_path)
    result = api.refs["a"].result
    api.publish("maximum", result.max_displacement_mm, "mm")
    api._finish()
    with pytest.raises(RuntimeError, match="Numerical Data"):
        result.arrays
    saved = now.saved(code, read_report(tmp_path), "", (), .5)
    assert saved.values[0][1] == pytest.approx(.776224, abs=1.e-6)
    assert snap().status(code, saved) == "Up to date"
    first["name"] = "Renamed"
    other["loads"][0]["vector_N"][2] *= .5
    doc.commit()
    assert snap().status(code, saved) == "Up to date"
    assert snap().status(code + "\n", saved) == "Update Required"
    meta = json.loads(saved.metadata)
    meta["environment"]["python"] = "0.0"
    assert snap().status(code, replace(saved, metadata=json.dumps(meta))) == "Environment Mismatch"
    first["loads"][0]["vector_N"][2] *= .5
    doc.commit()
    assert snap().status(code, saved) == "Update Required"
    snap().prepare(tmp_path)
    with pytest.raises(RuntimeError, match="run the study"):
        ScriptAPI(tmp_path).refs["a"].result
    assert doc.undo() and snap().status(code, saved) == "Up to date"
    doc.delete_case(first["id"])
    assert snap().status(code, saved) == "Broken Reference"
    assert doc.undo() and snap().status(code, saved) == "Up to date"


def test_editor_tree_references_and_transfer_success(window, monkeypatch):
    w = window
    ws = add_part(w)
    w.show_script_editor()
    e = w.script_editor
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *a: True)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("plate", True))
    menu = QMenu()
    w.scripts.menu(menu, [("body", 0)])
    next(a for a in menu.actions() if a.text() == "Insert Python Reference").trigger()
    assert e.code.toPlainText() == 'plate = wcad.refs["plate"]\n'
    e.code.insertPlainText("wcad.publish('v', plate.volume_mm3, 'mm³')\nprint(42)")
    e.run()
    until(lambda: not e.runner.running)
    assert e.state == "Completed", e.output.toPlainText()
    assert e.values.item(0, 2).text() == "mm³"
    saved = e.last_success
    e.keep.setChecked(True)
    assert e.add_to_tree()
    uid = e.binding.uid
    assert saved and ws.history.document.scripts.items[uid].result is saved
    assert ("script_values", uid) in ws.items
    assert "Up to date" in ws.items["script", uid].text(0)
    w._edit_item(ws.items["script_values", uid])
    assert e.tabs.currentWidget() is e.values
    assert e.output.toPlainText() == "42\n"
    e.code.setPlainText("raise RuntimeError('a failure')")
    e.run()
    until(lambda: not e.runner.running)
    assert e.state == "Failed" and ws.history.document.scripts.items[uid].result is saved
    assert e.freshness.text() == "Update Required"
    e.code.setPlainText("wcad.publish('foo', 100, 'mm')")
    e.code.selectAll()
    e.run(selected=True)
    until(lambda: not e.runner.running)
    assert e.values.item(0, 0).text() == "foo"
    assert ws.history.document.scripts.items[uid].result is saved
    e.keep.setChecked(False)
    assert e.apply()
    assert not ws.history.document.scripts.items[uid].result and ("script_values", uid) not in ws.items
    w.undo()
    assert e.keep.isChecked() and e.values.item(0, 0).text() == "v"


def test_sample_result_child_opens_inert_then_run_and_invalidate(window, monkeypatch):
    w = window
    ws = add_part(w)
    ws.history, doc = beam()
    tab = ws.simulation = SimulationTab(ws, doc)
    tab.tree.rebuild()
    tab.active = True
    activate(w, ws)
    uid, = [k for k, e in doc.scripts.items.items() if e.kind == "script"]
    row = tab.tree.rows["script", uid, None]
    assert "Up to date" in row.text(0) or "Environment Mismatch" in row.text(0)
    assert [row.child(i).text(0) for i in range(3)] == ["Output", "Plots", "Values"]
    tab.edit(("script_plots", uid, None))
    e = w.script_editor
    assert e.tabs.currentWidget() is e.plots and len(e.plots.images) == 1
    assert not e.runner.running and e.policy.external and e.keep.isChecked()
    assert e.values.rowCount() == 6 and e.references.rows.count() == 3
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *a: True)
    before = doc.scripts.items[uid].result
    e.run()
    until(lambda: not e.runner.running, timeout=30)
    assert e.state == "Completed", e.output.toPlainText()
    assert e.freshness.text() == "Up to date"
    after = doc.scripts.items[uid].result
    assert after is not before and after.values[1][1] == pytest.approx(-.775671, abs=1e-6)
    assert e.binding.result is after and len(after.plots) == 1
    doc.active["loads"][0]["vector_N"][2] = -80.
    doc.commit()
    tab.tree.rebuild()
    w.update_title()
    assert "Update Required" in tab.tree.rows["script", uid, None].text(0)
    assert e.freshness.text() == "Update Required"
    e.run()
    until(lambda: not e.runner.running, timeout=30)
    assert e.state == "Failed" and doc.scripts.items[uid].result is after
    assert "run the study" in e.output.toPlainText()
    assert e.plots.images and e.freshness.text() == "Update Required"


def test_insert_result_and_cross_document_rebind(window, monkeypatch):
    w = window
    ws = add_part(w)
    ws.history, doc = beam()
    tab = ws.simulation = SimulationTab(ws, doc)
    tab.tree.rebuild()
    tab.active = True
    activate(w, ws)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("study", True))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **kw: ("displacement_mm", True))
    w.scripts.insert_reference("case:" + doc.active_id, "result")
    e = w.script_editor
    assert e.references.items[0].numerical
    assert '.result.arrays["displacement_mm"]' in e.code.toPlainText()
    e.references.numerical.setChecked(False)
    assert not e.references.items[0].numerical
    assert e.add_to_tree()
    w.body_commands.copy()
    ws2 = add_part(w)
    ws2.tree.setCurrentItem(ws2.items["body", 0])
    w.body_commands.paste()
    _, uid = w.scripts.keys()[0]
    w.scripts.open(uid)
    assert e.freshness.text() == "Broken Reference"
    e.references.choose("body:0", rebind=True)
    assert e.pending and e.references.items == (Reference("study", "body:0"),)
    assert e.apply() and e.freshness.text() == ""


def test_refresh_other_tabs_and_pending_assembly_during_run(window):
    from watcad.document import evaluate
    from watcad.productlinks import Catalog, Reference as Component
    from watcad.pyscript.references import label, record_key
    from test_pyscript_controller import add_product

    p = add_part(window)
    draft = p.history.draft()
    line = draft.add_geometry("Line", method="two_points", points=[[0, 0, 0], [3, 4, 0]])
    p.history.commit(draft, evaluate(draft))
    assembly = add_product(window)
    assembly.catalog = Catalog()
    assembly.catalog.register(Component.capture(p.history))
    node = assembly.history.document.add_node("Part", document_id=p.history.session.document_id,
                                              revision=p.history.session.model_revision)
    other = assembly.history.document.add_node("Part", document_id=p.history.session.document_id,
                                               revision=p.history.session.model_revision)
    assembly.history.document.pending = False
    key = "node:" + node["id"]
    records = window.scripts.snapshot(assembly.history).records
    for occurrence in (node, other):
        geom = record_key(("geometry", (occurrence["id"], (), line["id"])))
        assert records[geom]["length_mm"] == 5
        assert records[geom]["$owner"] == "node:" + occurrence["id"]
        assert label(geom, records).startswith(occurrence["name"] + " / ")
    target = records[key]
    assert target["mass_kg"] > 0
    binding = Reference("part", key, target["$document"])
    activate(window, p)
    d = p.history.draft()
    d.features[0]["length"] = 12.
    p.history.commit(d, evaluate(d))
    snap = window.scripts.snapshot(assembly.history, (binding,))
    assert snap.records[key]["stale"] and not snap.broken
    assert "$error" in snap.records["product"]["mass_kg"]
    assert "$error" in snap.records[key]["part"]
    assert Snapshot.capture(assembly.history, (binding,)).broken == ["part"]


def test_moving_references_while_running_preserves_owner(window, monkeypatch):
    from uuid import uuid4

    ws = add_part(window)
    ws.history, doc = beam()
    tab = ws.simulation = SimulationTab(ws, doc)
    tab.tree.rebuild()
    tab.active = True
    activate(window, ws)
    uid, = [k for k, e in doc.scripts.items.items() if e.kind == "script"]
    window.scripts.open(uid)
    e = window.script_editor
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *a: True)
    e.code.setPlainText('wcad.publish("volume", wcad.refs["beam"].volume_mm3, "mm³")')
    e.run()
    assert e.runner.running
    ws.history.session.document_id = new_id = str(uuid4())
    doc.redirect_script_source(new_id)
    window.scripts.saved_links(doc)
    doc.bind(ws.history, relink=True)
    window.update_title()
    until(lambda: not e.runner.running)
    assert e.binding.owner is doc and e.binding.uid == uid
    assert e.references.items[0].document == new_id
    assert not e.pending and e.policy.needs_confirmation
    assert doc.scripts.items[uid].result.values[0][1] == pytest.approx(40000)
    assert e.freshness.text() == "Up to date"


def test_drop_tree_reference_is_copy_only_and_ignores_other_tabs(window, monkeypatch):
    from PySide6.QtCore import Qt, QPointF
    from PySide6.QtGui import QDrag, QDropEvent
    from unittest.mock import Mock

    ws = add_part(window)
    window.show_script_editor()
    e = window.script_editor
    tree = ws.tree
    row = ws.items["feature", ws.history.document.features[0]["id"]]
    tree.setCurrentItem(row)
    monkeypatch.setattr(e, "isVisible", lambda: True)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("pad", True))
    class Drop(QDropEvent):
        def source(self):
            return tree

    class Drag(QDrag):
        def exec(self, actions):
            assert actions == Qt.CopyAction
            drop = Drop(QPointF(0, 0), actions, self.mimeData(), Qt.LeftButton, Qt.NoModifier)
            e.code.dropEvent(drop)
            assert drop.isAccepted() and drop.dropAction() == Qt.CopyAction
            return drop.dropAction()

    monkeypatch.setattr("watcad.chrome.QDrag", Drag)
    tree.startDrag(Qt.MoveAction | Qt.CopyAction)
    monkeypatch.setattr(e, "isVisible", lambda: False)
    assert e.code.toPlainText() == 'pad = wcad.refs["pad"]\n'
    assert not ws.history.document.scripts
    add_part(window)
    assert e.freshness.text() == "Broken Reference"
    start = Mock()
    monkeypatch.setattr(e.runner, "start", start)
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *args: True)
    e.run()
    assert e.state == "Failed" and not start.called
    activate(window, ws)
    assert e.freshness.text() == ""


def test_stop_during_preparation_does_not_execute(window, monkeypatch, tmp_path):
    import time
    add_part(window)
    window.show_script_editor()
    e = window.script_editor
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *args: True)
    def slow(self, folder, cancelled, progress):
        for _ in range(300):
            if cancelled():
                raise InterruptedError
            time.sleep(.01)
    monkeypatch.setattr(Snapshot, "prepare", slow)
    marker = tmp_path / "started"
    e.code.setPlainText(f"print(wcad.part.name)\nopen({str(marker)!r}, 'w').close()")
    e.run()
    assert e.runner.running
    e.runner.stop()
    until(lambda: not e.runner.running)
    assert e.state == "Cancelled" and not e.last_success and not marker.exists()
