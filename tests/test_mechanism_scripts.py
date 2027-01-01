"""Kinematics → detached script → kept output → Markdown, with no CAD renderer."""
from math import tau

import numpy as np
import pytest

from watcad.document import History, evaluate, sample_document
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, Reference as Component
from watcad.pyscript.api import ScriptAPI
from watcad.pyscript.binding import Binding as Owner
from watcad.pyscript.figures import read_figures
from watcad.pyscript.records import Reference
from watcad.pyscript.snapshot import Snapshot, plot_bytes, read_report
from watcad.reports.library import Binding
from watcad.reports.references import Resolver
from watcad.sim.mechanism.document import MotionDocument
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.storage import read_sim, write_sim
from test_mechanism_workbench import empty_window, window
from test_pyscript_editor import until


@pytest.fixture
def rotor():
    part = sample_document()
    plate = History(part, evaluate(part))
    history, catalog = ProductHistory(), Catalog()
    catalog.register(Component.capture(plate))
    for name in ("Rotor", "Housing"):
        history.document.add_node("Part", name=name, document_id=plate.session.document_id,
                                  revision=plate.session.model_revision)
    uid = history.session.document_id
    source = ProductSource(history.document, catalog.resolve(history.document, uid), uid)
    doc = MotionDocument.create(history, source)
    model = source.model(instance_ids=[next(iter(source.occurrences))])
    hinge = model.revolute("Spin", model.ground, "Rotor")
    model.add_marker("Tip", "Rotor", position_m=(.05, 0, 0))
    study = doc.session.add_study(model)
    with doc.session.edit_study(study) as draft:
        draft.drive(hinge, rz=60)
        draft.time(end_s=.25, output_step_s=.05)
    doc.session.solve(study.id)
    return doc, history, catalog, study.id


def snap(rotor, *, numerical=True, result=False):
    doc, history, catalog, uid = rotor
    ref = Reference("spin", ("results:" if result else "case:") + uid, numerical=numerical)
    return Snapshot.capture(doc, (ref,), history=history, catalog=catalog)


@pytest.mark.parametrize("result", [False, True])
def test_opt_in_time_body_marker_joint_and_stale_results(rotor, tmp_path, result):
    doc, history, _, uid = rotor
    assert Owner(doc, None, ("root", None), "").title == history.document.name + ".watSim"
    session = doc.session
    other = session.duplicate_study(uid)
    session.solve(other)
    summary = snap(rotor, numerical=False)
    assert not summary.results
    summary.prepare(tmp_path)
    meta = ScriptAPI(tmp_path)
    assert len(meta.sim.studies) == 2
    assert meta.product.name == history.document.name
    assert meta.refs["spin"].result.samples == 6
    with pytest.raises(RuntimeError, match="Include Numerical Data"):
        meta.refs["spin"].result.time
    snapshot = snap(rotor, result=result)
    assert list(snapshot.results) == [uid]
    with pytest.raises(InterruptedError):
        (tmp_path / "stop").mkdir()
        snapshot.prepare(tmp_path / "stop", cancelled=lambda: True)
    snapshot.prepare(tmp_path)
    api = ScriptAPI(tmp_path)
    data = api.refs["spin"] if result else api.refs["spin"].result
    assert data.time == pytest.approx(np.linspace(0, .25, 6))
    assert data.body("Rotor").angular_velocity[:, 2] == pytest.approx([tau] * 6)
    assert data.joint(data.joints[0].id).angle == pytest.approx(tau * data.time)
    assert data.marker("Tip").position[-1] == pytest.approx([0, .05, 0])
    assert data.marker("Tip", relative_to="Rotor").velocity == pytest.approx(np.zeros((6, 3)))
    with pytest.raises(ValueError):
        data.time[0] = 1
    api._finish()
    saved = snapshot.saved("test", read_report(tmp_path), "", (), .01)
    status = lambda: snap(rotor, result=result).status("test", saved)
    assert status() == "Up to date"
    with session.edit_study(other.id) as draft:
        draft.set_drive("Spin", rz=180)
    history.document.nodes[1]["pose"][0] = 10
    assert status() == "Up to date"
    history.document.nodes[0]["pose"][0] = 20
    assert status() == "Update Required"
    history.document.nodes[0]["pose"][0] = 0
    assert status() == "Up to date"
    with session.edit_study(uid) as draft:
        draft.set_drive("Spin", rz=120)
    assert status() == "Update Required"
    stale = snap(rotor)
    assert not stale.results
    stale.prepare(tmp_path)
    with pytest.raises(RuntimeError, match="run Kinematics"):
        ScriptAPI(tmp_path).refs["spin"].result
    assert session.undo() and status() == "Up to date"
    session.solve(uid)
    assert status() == "Update Required"
    session.delete_study(uid)
    assert status() == "Broken Reference"


def test_kept_script_and_markdown_survive_reload_and_case_edits(rotor, tmp_path):
    doc, history, catalog, uid = rotor
    snapshot = snap(rotor)
    snapshot.prepare(tmp_path)
    api = ScriptAPI(tmp_path)
    api.publish("Tip", api.refs["spin"].result.marker("Tip").position[-1, 1] * 1000, "mm", key="tip")
    api.publish_image(np.zeros((3, 2, 3), dtype=np.uint8), name="trajectory")
    api._finish()
    source = 'raise AssertionError("Opening a report must never run a script.")'
    saved = snapshot.saved(source, read_report(tmp_path), "", plot_bytes(read_figures(tmp_path)), .01)
    scripts = doc.scripts.copy()
    script = scripts.add_script(scripts.add_folder(("results", uid)), "Motion", source,
                                references=snapshot.references, keep_results=True, result=saved)
    assert doc.commit_scripts(scripts)
    book = doc.reports.copy()
    report = book.add_document(book.add_folder(("case", uid)), "Motion Report",
                               "{{ run.values.tip }} mm\n\n{{ run.figures.trajectory }}",
                               bindings=(Binding("run", "script", script),))
    assert doc.commit_reports(book)
    path = tmp_path / "spin.watSim"
    write_sim(path, doc, tmp_path / "rotor.watProduct", doc.source, doc.document_id)
    restored, _ = read_sim(path)
    restored.bind(doc.session.source)
    entry = restored.scripts.items[script]
    assert saved == entry.result

    def resolver():
        state = Snapshot.capture(restored, entry.references, history=history, catalog=catalog,
                                 numerical=False).status(entry.source, entry.result)
        return Resolver(restored.reports, restored.reports.items[report], restored.scripts, {script: state})

    assert resolver().status() == "Up to date"
    assert float(resolver()("run.values.tip").text) == pytest.approx(50.)
    assert resolver()("run.figures.trajectory").image().startswith(b"\x89PNG")
    with restored.session.edit_study(uid) as draft:
        draft.set_drive("Spin", rz=120)
    assert resolver().status() == "Update Required"
    assert restored.undo() and resolver().status() == "Up to date"
    copied = restored.session.duplicate_study(uid)
    other, = [obj for obj in restored.scripts.items.values() if obj.kind == "script" and obj.uid != script]
    assert other.references[0].key == "case:" + copied.id and not other.result
    restored.session.delete_study(uid)
    assert resolver().status() == "Broken Reference"
    assert restored.undo() and resolver().status() == "Up to date"


def test_hidden_workbench_owns_editor_kept_plots_and_report(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from watcad.pyscript.tree import MetadataDialog
    w = window
    w.benches.actions["Simulation"].trigger()
    tab = w.active_motion
    rotor = next(o for o in tab.source.occurrences.values() if o.name.startswith("Impeller"))
    model = tab.source.model(instance_ids=[rotor.instance_id])
    spin = model.revolute("Spin", model.ground, rotor.name)
    case = tab.session.add_study(model)
    with tab.session.edit_study(case) as draft:
        draft.drive(spin, rz=60)
        draft.time(end_s=.25, output_step_s=.05)
    tab.session.solve(case.id)
    tab.refresh(("case", case.id, case.id))
    assert w.manager.active_document is tab.doc
    assert w.scripts.actions[1] in w.benches.insert.actions()
    assert not w.reports.camera.isEnabled()
    monkeypatch.setattr(MetadataDialog, "exec", lambda dialog: 1)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("spin", True))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **kw: (a[3][0], True))
    monkeypatch.setattr("watcad.pyscript.editor._choice", lambda *a: True)
    w.scripts.actions[1].trigger()
    editor = w.scripts.active_editor
    assert editor.binding.owner is tab.doc
    uid = editor.binding.uid
    editor.references.choose("case:" + case.id, action="result")
    assert editor.references.numerical.isChecked()
    assert editor.code.toPlainText() == 'time_s = wcad.refs["spin"].result.time\n'
    editor.code.insertPlainText(
        'import matplotlib.pyplot as plt\n'
        'angle = wcad.refs["spin"].result.joint("Spin").angle\n'
        'fig, ax = plt.subplots(figsize=(2, 1))\n'
        'ax.plot(time_s, angle)\n'
        'wcad.publish_figure(fig, name="angle")\n'
        'wcad.publish("Angle", angle[-1], "rad", key="angle")')
    editor.keep.setChecked(True)
    editor.run()
    until(lambda: not editor.runner.running)
    assert editor.state == "Completed", editor.output.toPlainText()
    entry = tab.doc.scripts.items[uid]
    assert entry.result.values[0][1] == pytest.approx(tau/4) and len(entry.result.plots) == 1
    w.scripts.return_to_document(editor)
    assert w.active_motion is tab
    row = tab.tree.rows["script_output", uid, None]
    assert row.parent().parent().parent() == tab.tree.rows["case", case.id, case.id]
    tab.tree.setCurrentItem(row)
    tab.tree.itemDoubleClicked.emit(row, 0)
    assert w.scripts.active_editor is editor and editor.in_output
    w.scripts.return_to_document(editor)
    tab.tree.setCurrentItem(tab.tree.rows["results", case.id, case.id])
    w.reports.actions[1].trigger()
    page = w.reports.active_editor
    assert page.owner is tab.doc
    report = page.uid
    page.mode.setCurrentText("Editor")
    page.insert_reference(uid, ".values.angle", "spin", "script")
    page.code.insertPlainText("\n\n")
    page.insert_reference(uid, ".figures.angle", "spin", "script")
    assert page.apply()
    page.refresh()
    assert not page.camera.isEnabled()
    assert w.reports.activate_owner(tab.doc)
    assert w.reports.states(tab.doc)[uid] == "Up to date"
    report_row = tab.tree.rows["markdown_document", report, None]
    assert report_row.parent().parent() == tab.tree.rows["results", case.id, case.id]
    tab.tree.setCurrentItem(report_row)
    tab.tree.itemDoubleClicked.emit(report_row, 0)
    assert w.reports.active_editor is page
    assert w.reports.activate_owner(tab.doc)
    with tab.session.edit_study(case.id) as draft:
        draft.set_drive(spin, rz=180)
    tab.refresh()
    assert w.reports.states(tab.doc)[uid] == "Update Required"
    assert "Update Required" in tab.tree.rows["script", uid, None].text(0)
    assert "Update Required" in tab.tree.rows["markdown_document", report, None].text(0)
