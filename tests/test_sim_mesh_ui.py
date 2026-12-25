"""Exercise the modeless mesh editor, real CAD picking and independent mesh jobs."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QMessageBox

from test_documents_gui import window
from test_file_gui import ready
from test_samples_gui import open_sample
from test_sim_files_gui import choose_pair, open_files
from test_sim_workbench import _wait
from watcad.samples import PARTS
from watcad.sim import specification as spec


def start(w):
    w.resize(1200, 840)
    open_sample(w, next(s for s in PARTS if s.title == "Four-Hole Plate"))
    w.viewport.set_view("top")
    w.benches.switch("Simulation")
    QTest.qWait(100)
    return w.active_simulation


def click(tab, point):
    view = tab.ws.viewport
    pos = QPoint(*map(round, view.qt_position(point)))
    QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=pos)


def test_mesh_draft_fork_and_assign(window):
    tab = start(window)
    doc = tab.doc
    window.simulation_tools.actions["new_mesh"].trigger()
    dlg = tab.editor
    assert dlg.settings == spec.defaults(doc.part)
    dlg.size_spin.setValue(6)
    dlg.reject()
    assert not doc.specs
    tab.command("mesh")
    dlg = tab.editor
    dlg.order.setCurrentIndex(0)
    dlg.size_spin.setValue(6)
    assert dlg.settings["geometry"] == "straight"
    dlg.restore()
    assert dlg.settings == spec.defaults(doc.part)
    dlg.ok.click()
    assert len(doc.specs) == 1 and not doc.cases
    uid = doc.specs[0]["id"]
    tab.add_case()
    tab.add_case(doc.active_id)
    assert [case["mesh_id"] for case in doc.cases] == [uid, uid]
    tab.edit(("mesh", None, doc.active_id))
    dlg = tab.editor
    assert dlg.scope.count() == 3
    dlg.scope.setCurrentIndex(2)
    dlg.size_spin.setValue(3.)
    dlg.ok.click()
    assert len(doc.specs) == 2 and doc.active["mesh_id"] != uid
    assert doc.active["mesh"]["size_mm"] == 3.
    assert doc.cases[0]["mesh"]["size_mm"] != 3.
    tab.tree.mesh_command("assign", "mesh", uid, doc.active_id)
    assert doc.cases[0]["mesh"] == doc.active["mesh"]
    tab.delete(("spec", doc.specs[1]["id"], None))
    assert len(doc.specs) == 1
    window.undo_action.trigger()
    assert len(doc.specs) == 2


def test_local_targets_and_counts(window):
    tab = start(window)
    tab.command("case")
    uid = tab.doc.active["mesh_id"]
    tab.edit(("locals", uid, None))
    dlg = tab.editor
    dlg.add_rule("edge")
    click(tab, (50, 0, 10))
    assert dlg.list.count() == 1 and tab.scene.targets.actors
    dlg.corners.setValue(17)
    assert dlg.divisions.value() == 16 and "33 nodes" in dlg.nodes.text()
    dlg.order.setCurrentIndex(0)
    assert "17 nodes" in dlg.nodes.text()
    dlg.order.setCurrentIndex(1)
    dlg.add_rule("refinement")
    dlg.filter.setCurrentIndex(dlg.filter.findData("point"))
    click(tab, (0, 0, 10))
    assert dlg.list.count() == 1 and tab.scene.targets.actors
    dlg.add_rule("size")
    click(tab, (50, 30, 10))
    assert dlg.list.count() == 1 and tab.scene.selected
    dlg.ok.click()
    assert tab.editor is None, dlg.error.text()
    rules = tab.doc.active["mesh"]["local"]
    assert [r["targets"][0]["kind"] for r in rules] == ["edge", "point", "face"]
    key = ("local", rules[0]["id"], uid)
    tab.tree.setCurrentItem(tab.tree.rows[key])
    assert tab.scene.targets.actors
    tab.tree.mesh_command("toggle", *key)
    assert not tab.doc.active["mesh"]["local"][0]["enabled"]
    tab.delete(key)
    assert len(tab.doc.active["mesh"]["local"]) == 2


def test_hole_sag_conflict(window, monkeypatch):
    tab = start(window)
    hole = next(f.index for f in tab.doc.part.faces if f.kind == "cylinder")
    tab.pick([hole])
    tab.command("mesh")
    dlg = tab.editor
    next(box for box in dlg.findChildren(QCheckBox) if box.text() == "Absolute Sag").setChecked(True)
    dlg.sag.setValue(.01)
    dlg.tabs.setCurrentIndex(1)
    dlg.add_rule("hole")
    assert "64 nodes" in dlg.nodes.text() and dlg.list.count() == 1
    answers = iter(("Edit Settings", "Meet Sag"))
    def choose(msg):
        assert "39" in msg.text()
        answer = next(answers)
        next(b for b in msg.buttons() if b.text() == answer).click()
    monkeypatch.setattr(QMessageBox, "exec", choose)
    dlg.ok.click()
    assert tab.editor is dlg and not tab.doc.specs
    dlg.ok.click()
    assert tab.doc.specs[0]["settings"]["local"][0]["priority"] == "sag"


def test_generate_independent_and_highlight(window, tmp_path, monkeypatch):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    tab = start(window)
    tab.command("new_mesh")
    dlg = tab.editor
    dlg.size_spin.setValue(5.)
    dlg.tabs.setCurrentIndex(1)
    dlg.add_rule("hole")
    for f in tab.doc.part.faces:
        if f.kind == "cylinder":
            dlg.toggle_target("face", f.index)
    assert dlg.list.count() == 4
    dlg.accept(generate=True)
    assert tab.queue and not tab.doc.cases
    _wait(tab)
    uid = tab.doc.specs[0]["id"]
    assert tab.doc.mesh_status(uid) == "Up to Date", tab.doc.mesh_errors
    assert tab.scene.mode == "mesh"
    tab.edit(("quality", uid, None))
    dlg = tab.editor
    dlg.worst.setCurrentIndex(3)
    assert len(tab.scene.highlighted_cells) == 10
    assert tab.scene.actor.GetProperty().GetOpacity() < 1.
    dlg.reject()
    assert tab.scene.highlighted_cells is None and tab.scene.mode == "mesh"
    part, sim = tmp_path / "Holes.watPart", tmp_path / "Plate.watSim"
    choose_pair(monkeypatch, part, sim)
    window.save_action.trigger()
    ready(window)
    assert sim.exists()
    window.close_action.trigger()
    ready(window)
    open_files(window, sim)
    restored = window.active_simulation
    assert restored.scene.mesh_id == uid and restored.scene.mode == "mesh"
    mesh = restored.doc.generated_mesh(uid)
    assert len(mesh["quality"]["distributions"]) == 4
    assert all(item["nodes"] == 64 for item in mesh["quality"]["distributions"])
    restored.command("case")
    assert restored.doc.active["mesh_id"] == uid
