"""Document identity, dirty notices and in-place workbench navigation."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")

from test_documents_gui import window
from test_file_gui import ready
from test_samples_gui import open_sample
from test_sim_files_gui import choose_pair
from watcad.samples import PRODUCTS, SIMULATIONS


def test_active_label_and_hidden_change_are_independent(window, tmp_path, monkeypatch):
    w = window
    tabs = w.workspace.tabs
    open_sample(w, SIMULATIONS[0])
    sim = w.active_simulation
    part, analysis = tmp_path / "Beam.watPart", tmp_path / "Bending.watSim"
    choose_pair(monkeypatch, part, analysis)
    w.save_action.trigger()
    ready(w)
    assert tabs.tabText(0) == analysis.name
    assert str(analysis) in tabs.tabToolTip(0) and part.name in tabs.tabToolTip(0)
    assert w.manager.active_document is sim.doc
    sim.command("case")
    assert tabs.tabText(0) == analysis.name + "*" and tabs.tabIcon(0).isNull()
    w.files.open_paths([part])
    ready(w)
    assert tabs.tabText(0) == part.name and not tabs.tabIcon(0).isNull()
    assert w.manager.active_document is w.history
    assert "Modified" in tabs.tabToolTip(0) and analysis.name in tabs.tabToolTip(0)
    assert w.workspace.windows[w.active_key].windowTitle() == part.name
    assert w.workspace.documents[w.active_key].text().endswith(part.name)
    w.insert_body()
    assert tabs.tabText(0) == part.name + "*" and not tabs.tabIcon(0).isNull()
    w.files.open_paths([analysis])
    ready(w)
    assert tabs.count() == 1 and w.active_simulation is sim
    w.undo_action.trigger()
    assert tabs.tabText(0) == analysis.name and not tabs.tabIcon(0).isNull()
    w.benches.switch("Part Design")
    w.undo_action.trigger()
    assert tabs.tabText(0) == part.name and tabs.tabIcon(0).isNull()


def test_restores_comparison_and_only_transfers_new_faces(window):
    w = window
    open_sample(w, SIMULATIONS[0])
    sim = w.active_simulation
    uid = sim.doc.active_id
    sim.tree.rows["case", uid, uid].setExpanded(False)
    sim.compare_pair(*(case["id"] for case in sim.doc.cases))
    sim.scene.choose(1)
    sim.scene.controls.field.setCurrentIndex(1)
    field = sim.scene.controls.field.currentText()
    w.benches.switch("Part Design")
    w.benches.switch("Simulation")
    assert sim.scene.mode == "results" and sim.scene.result_index == 1
    assert sim.scene.controls.field.currentText() == field
    assert not sim.tree.rows["case", uid, uid].isExpanded()
    w.benches.switch("Part Design")
    w.part_selection.pick(("face", 0))
    w.benches.switch("Simulation")
    assert sim.scene.mode == "setup" and sim.selected == [0]
    sim.scene.switch("mesh")
    w.benches.switch("Part Design")
    w.benches.switch("Simulation")
    assert sim.scene.mode == "mesh" and not sim.doc.dirty


def test_product_repeated_links_and_dirty_badge(window):
    w = window
    open_sample(w, PRODUCTS[1])
    product = w.active_product
    product.open_node(product.history.document.nodes[1]["id"])
    ready(w)
    w.insert_body()
    tabs = w.workspace.tabs
    assert tabs.tabToolTip(0).count("References") == 2
    assert not tabs.tabIcon(0).isNull() and "Referenced by" in tabs.tabToolTip(1)
    w.undo()
    assert tabs.tabIcon(0).isNull()
