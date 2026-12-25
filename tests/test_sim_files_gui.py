"""Exercise paired saves, a detached reference and immediate reuse in the original tab."""
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtWidgets import QFileDialog, QMessageBox
from PySide6.QtCore import QTimer

from test_documents_gui import window
from test_file_gui import ready
from test_sim_workbench import _beam, _wait, _start
from watcad.sim.pair import open_sim
from watcad.storage import read_part


def choose_pair(monkeypatch, part, sim):
    paths = iter([part, sim])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(next(paths)), ""))


def open_files(w, *paths):
    w.files.open_paths(paths)
    ready(w)


def test_paired_save_close_open_and_save_as(window, tmp_path, monkeypatch):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    w = window
    tab = _beam(w)
    tab.compute([tab.doc.active_id], False)
    _wait(tab)
    part, sim = tmp_path / "Beam.watPart", tmp_path / "Beam.watSim"
    choose_pair(monkeypatch, part, sim)
    w.save_action.trigger()
    ready(w)
    assert part.exists() and sim.exists(), w.statusBar().currentMessage()
    assert not tab.ws.dirty
    assert read_part(part)[0]["document"]["document_id"] == tab.doc.source["document_id"]
    assert "watSim" not in str(read_part(part)[0])
    w.close_action.trigger()
    ready(w)
    assert not w.documents
    open_files(w, part)
    assert w.manager.active.simulation is None
    key = w.active_key
    open_files(w, sim)
    assert list(w.documents) == [key]
    tab = w.active_simulation
    assert tab.doc.status(tab.doc.active) == "Up to date"
    assert tab.scene.mode == "results"
    tab.command("case")
    assert tab.ws.dirty and not w.history.dirty
    w.close_action.trigger()  # fixture answers Cancel
    assert w.active_key == key
    w.benches.switch("Part Design")
    w.save_action.trigger()
    ready(w)
    stored, ref = open_sim(sim)
    assert len(stored.cases) == 2 and ref == part
    new_part, new_sim = tmp_path / "Copy.watPart", tmp_path / "Copy.watSim"
    choose_pair(monkeypatch, new_part, new_sim)
    w.save_as_action.trigger()
    ready(w)
    fork, ref = open_sim(new_sim)
    assert ref == new_part
    assert fork.document_id != stored.document_id
    assert fork.source["document_id"] != stored.source["document_id"]
    assert fork.source["document_id"] == read_part(new_part)[0]["document"]["document_id"]
    assert open_sim(sim)[1] == part
    w.close_action.trigger()
    ready(w)
    open_files(w, new_sim)
    assert w.active_simulation and len(w.documents) == 1


def test_missing_part_view_and_relink(window, tmp_path, monkeypatch):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    w = window
    tab = _beam(w)
    tab.compute([tab.doc.active_id], False)
    _wait(tab)
    part, sim = tmp_path / "Beam.watPart", tmp_path / "Beam.watSim"
    choose_pair(monkeypatch, part, sim)
    w.save_action.trigger()
    ready(w)
    w.close_action.trigger()
    path = part.rename(tmp_path / "Moved.watPart")
    open_files(w, sim)
    tab = w.active_simulation
    assert tab.missing and tab.scene.mode == "results"
    tab.scene.controls.reference.setChecked(True)
    assert tab.scene.controls.fallback.isVisible() and tab.scene.plot.cad is None
    assert "saved mesh surface" in tab.scene.controls.fallback.text()
    assert not w.save_action.isEnabled() and not w.save_as_action.isEnabled()
    assert not w.simulation_tools.actions["compute"].isEnabled()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(path), ""))
    tab.relink()
    ready(w)
    assert not tab.missing and tab.doc.dirty
    assert tab.doc.status(tab.doc.active) == "Up to date"
    w.save_action.trigger()
    ready(w)
    assert open_sim(sim)[1] == path
    w.benches.switch("Part Design")
    assert w.history.session.path == path


def test_cancel_pair_then_undo_without_part_changes(window, tmp_path, monkeypatch):
    w = window
    tab = _start(w)
    part = tmp_path / "Unsaved.watPart"
    choose_pair(monkeypatch, part, "")
    w.save_action.trigger()
    ready(w)
    assert not part.exists() and tab.ws.dirty and w.history.session.path is None
    w.undo()
    assert not tab.doc.cases and not tab.ws.dirty
    w.redo()
    assert tab.doc.active


def test_named_faces_and_conditions_survive_tab_switch(window, monkeypatch):
    w = window
    tab = _start(w)
    pick = [tab.doc.part.faces[0].index]
    tab.pick(pick)
    tab.command("group")
    tab.editor.name.setText("Shared")
    tab.editor.ok.click()
    tab.command("displacement")
    dialog = tab.editor
    dialog.group.setCurrentIndex(1)
    dialog.axes[0].setChecked(False)
    dialog.ok.click()
    condition = tab.doc.active["restraints"][0]
    assert condition["vector_mm"] == [None, 0., 0.]
    assert condition["faces"] == tab.doc.groups[0]["id"]
    tab.command("pressure")
    tab.pick(pick)
    tab.editor.ok.click()
    tab.command("gravity")
    tab.editor.ok.click()
    assert len(tab.doc.active["loads"]) == 2
    tab.add_case(tab.doc.active_id)
    tab.command("group", tab.doc.groups[0])
    tab.pick([tab.doc.part.faces[1].index])
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    tab.editor.ok.click()
    assert tab.doc.indices(condition["faces"]) != pick
    key = w.active_key
    w.new_part()
    ready(w)
    assert not w.active_simulation and w.part_toolbar.isVisible()
    w.activate_document(key)
    assert w.active_simulation is tab
    assert w.work_object.text() == tab.doc.active["name"]
    assert not w.sketch_action.isEnabled()
    w.benches.switch("Part Design")
    assert not w.history.dirty
    assert w.sketch_action.isEnabled()


def test_case_material_compute_selection_and_geometry_rebind(window):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    from PySide6.QtWidgets import QApplication
    from watcad.document import evaluate
    w = window
    tab = _beam(w)
    doc = tab.doc
    first = doc.active
    tab.add_case(first["id"])

    def aluminum():
        material = QApplication.activeModalWidget()
        material.use_part.setChecked(False)
        material.metals.setCurrentRow(2)
        material.ok.click()
    QTimer.singleShot(0, aluminum)
    tab.command("material")
    assert doc.active["material"]["name"] == "A5052"
    assert first["material"] == "from_part" and w.history.document.material.name == "SS400"

    def run_all():
        compute = QApplication.activeModalWidget()
        compute.all.setChecked(True)
        compute.check_all(True)
        compute.run.click()
    QTimer.singleShot(0, run_all)
    tab.command("compute")
    _wait(tab)
    assert not doc.errors
    assert len(doc.meshes) == 1 and len(doc.results) == 2
    assert doc.results[doc.active_id].max_displacement_mm > 2.9 * doc.results[first["id"]].max_displacement_mm
    w.benches.switch("Part Design")
    draft = w.history.draft()
    draft.features[0]["length"] = 15.
    w.history.commit(draft, evaluate(draft))
    w._show_document()
    w.benches.switch("Simulation")
    assert all(doc.status(c) == "Out of date" for c in doc.cases)
    assert len(doc.study(doc.active).conditions()) == 2
    assert "Area" in w.rebuild_warning.message.text()
    tab.compute([doc.active_id], False)
    _wait(tab)
    assert not doc.errors and doc.status(doc.active) == "Up to date"
    assert doc.status(first) == "Out of date"
    assert not w.simulation_tools.actions["compare"].isEnabled()


def test_empty_partbody_can_still_save_a_paired_document(window, tmp_path, monkeypatch):
    from watcad.document import PartDocument, evaluate
    w = window
    tab = _beam(w)
    part, sim = tmp_path / "Part.watPart", tmp_path / "Analysis.watSim"
    w.benches.switch("Part Design")
    draft = PartDocument(name=w.history.document.name)
    w.history.commit(draft, evaluate(draft))
    w._show_document()
    choose_pair(monkeypatch, part, sim)
    w.save_action.trigger()
    ready(w)
    assert part.exists() and sim.exists()
    w.close_action.trigger()
    ready(w)
    open_files(w, sim)
    tab = w.active_simulation
    assert tab.doc.empty_body
    assert tab.doc.status(tab.doc.active) == "Empty PartBody"
    assert not w.simulation_tools.actions["compute"].isEnabled()
    w.benches.switch("Part Design")
    assert w.active_simulation is None
    assert w.sketch_action.isEnabled()


def test_preselect_face_then_apply_to_case_and_share_group(window):
    w = window
    w.open_sample()
    ready(w)
    w.part_selection.pick(("face", 0))
    w.benches.switch("Simulation")
    tab = w.active_simulation
    assert tab.selected == [0]
    tab.command("case")
    tab.command("clamp")
    assert tab.editor.selection == [0]
    tab.editor.ok.click()
    tab.pick([1])
    key = "clamp", tab.doc.active["restraints"][0]["id"], tab.doc.active_id
    tab.tree.setCurrentItem(tab.tree.rows[key])
    tab.command("pressure")
    assert tab.editor.selection == [0]
    tab.editor.reject()
    w.benches.switch("Part Design")
    assert w.part_selection.items[0].index == 0


def test_switch_simulations_on_one_part_and_save_changes(window, tmp_path, monkeypatch):
    from shutil import copyfile
    w = window
    tab = _start(w)
    part, sim = tmp_path / "Beam.watPart", tmp_path / "Design.watSim"
    choose_pair(monkeypatch, part, sim)
    w.save_action.trigger()
    ready(w)
    variant = tmp_path / "Variant.watSim"
    copyfile(sim, variant)
    tab.command("case")
    assert len(tab.doc.cases) == 2
    for choice in ("Cancel", "Save"):
        monkeypatch.setattr(QMessageBox, "question", lambda *a: getattr(QMessageBox.StandardButton, choice))
        open_files(w, variant)
        assert len(w.documents) == 1
        if choice == "Cancel":
            assert w.active_simulation is tab and tab.doc.dirty
    assert w.active_simulation.doc.path == variant and len(w.active_simulation.doc.cases) == 1
    assert len(open_sim(sim)[0].cases) == 2
    assert len(open_sim(variant)[0].cases) == 1


def test_duplicate_case_is_default_compute_target(window):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from watcad.sim.panels import ComputeDialog
    tab = _start(window)
    first = tab.doc.active_id
    tab.tree.setCurrentItem(tab.tree.rows["case", first, first])
    surface = tab.scene.actor
    tab.add_case(first)
    assert tab.scene.actor is surface
    compute = ComputeDialog(tab)
    assert compute.checked() == [tab.doc.active_id]
    compute.reject()
    tab.pick([tab.doc.part.faces[0].index])
    tab.command("clamp")
    QTest.keyClick(window.viewport, Qt.Key.Key_Return)
    assert tab.editor is None and len(tab.doc.active["restraints"]) == 1


def test_open_component_for_editing_returns_to_part_design(window):
    from test_product_gui import copy_part
    w = window
    w.open_sample()
    ready(w)
    copy_part(w)
    w.benches.switch("Simulation")
    w.active_simulation.add_case()
    tab = w.active_simulation
    w.new_product_action.trigger()
    assembly = w.active_product
    assert assembly
    w.body_commands.paste_action.trigger()
    node = assembly.history.document.nodes[0]["id"]
    assembly.open_node(node)
    assert w.manager.active is tab.ws
    assert w.benches.current == "Part Design" and w.sketch_action.isEnabled()
    w.benches.switch("Simulation")
    assert w.active_simulation is tab and len(tab.doc.cases) == 1


def test_missing_part_keeps_a_mesh_only_preview(window, tmp_path, monkeypatch):
    pytest.importorskip("gmsh")
    w = window
    tab = _start(w)
    tab.compute([tab.doc.active_id], mesh_only=True)
    _wait(tab)
    assert tab.scene.mode == "mesh" and not tab.doc.results
    part, sim = tmp_path / "Mesh.watPart", tmp_path / "Mesh.watSim"
    choose_pair(monkeypatch, part, sim)
    w.save_action.trigger()
    ready(w)
    w.close_action.trigger()
    ready(w)
    part.rename(tmp_path / "Moved.watPart")
    open_files(w, sim)
    tab = w.active_simulation
    assert tab.missing and tab.scene.mode == "mesh"
    assert len(tab.scene.current_mesh["tets"]) > 0
    assert "Saved mesh" in tab.scene.controls.note.text()
    assert not w.simulation_tools.actions["compute"].isEnabled()
