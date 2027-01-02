"""TET history rows and routing, using a hidden tree without a CAD viewer."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QWidget

from watcad.chrome import UPDATE_ROLE
from watcad.sim import StaticStudy
from watcad.sim.icons import sim_icon
from watcad.sim.workspace import SimulationTab
from test_sim_document import _history


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["tet-history", "-platform", "offscreen"])


@pytest.fixture
def tab(app):
    ws = SimpleNamespace(history=_history(), viewport=QWidget(), window=SimpleNamespace(can_switch=lambda: True))
    tab = SimulationTab(ws)
    ws.window.active_simulation = tab
    tab.compute, tab.open_mesh = Mock(), Mock()
    study = StaticStudy(tab.doc.part)
    study.mesh.local_size(body=True, size_mm=4.)
    study.mesh.local_refinement("P1", distance_mm=2.)
    settings = study.mesh.settings
    settings["local"][1]["enabled"] = False
    tab.doc.add_mesh(settings=settings)
    tab.tree.rebuild()
    yield tab
    ws.viewport.deleteLater()
    app.processEvents()


def test_history_structure_and_double_click_do_not_generate(tab):
    mesh, = tab.doc.specs
    uid = mesh["id"]
    rows = tab.tree.rows
    root = rows["spec", uid, None]
    assert [root.child(i).text(0) for i in range(root.childCount())] == [
        "Global Specification · 2.5 mm · TET10", "Mesh History", "Interfaces · Not applicable", "Mesh Quality"]
    assert rows["interfaces", uid, None].isDisabled()
    folder = rows["locals", uid, None]
    assert [folder.child(i).text(0) for i in range(folder.childCount())] == [
        "Local Size.1", "Local Refinement.1 · Disabled", "Generate Mesh.1"]
    tab.tree.itemDoubleClicked.emit(folder.child(0), 0)
    tab.open_mesh.assert_called_once_with(uid, "local", mesh["settings"]["local"][0]["id"])
    tab.tree.itemDoubleClicked.emit(folder.child(2), 0)
    tab.open_mesh.assert_called_with(uid, "quality", None)
    tab.compute.assert_not_called()


def test_history_badges_follow_mesh_and_ignore_disabled_steps(tab):
    doc, tree = tab.doc, tab.tree
    mesh, = doc.specs
    uid = mesh["id"]
    key = doc.mesh_key(doc.mesh_case(uid))
    doc.meshes[key] = object()
    doc.last_mesh[uid] = key
    settings = deepcopy(mesh["settings"])
    settings.update(order=1, geometry="straight")
    doc.edit_mesh(uid, settings)
    tree.rebuild()
    assert tree.rows["global", uid, None].text(0).endswith("TET4")
    active, disabled = [("local", r["id"], uid) for r in settings["local"]]
    for kind in ("spec", "global", "locals", "generate", "quality"):
        assert tree.rows[kind, uid, None].data(0, UPDATE_ROLE) == "Update Required"
    assert tree.rows[active].data(0, UPDATE_ROLE) == "Update Required"
    assert tree.rows[disabled].data(0, UPDATE_ROLE) is None
    assert tree.rows[active].icon(0).cacheKey() == sim_icon("mesh", False, pending=True).cacheKey()
    assert tree.rows[disabled].icon(0).cacheKey() == sim_icon("mesh", False, pending=False).cacheKey()
    assert doc.undo()
    tree.rebuild()
    assert tree.rows[active].data(0, UPDATE_ROLE) == "Up to Date"
    assert tree.rows["generate", uid, None].data(0, UPDATE_ROLE) == "Up to Date"
    doc.bind(None)
    tree.rebuild()
    assert tree.rows["spec", uid, None].data(0, UPDATE_ROLE) == "Broken Reference"
    assert "Broken Reference" in tree.rows[active].text(0)
    assert "Relink the Part" in tree.rows[active].toolTip(0)
    tab.compute.assert_not_called()


@pytest.mark.parametrize("kind", ["spec", "generate"])
def test_remesh_is_explicit_and_targets_one_mesh_only(tab, monkeypatch, kind):
    doc, tree = tab.doc, tab.tree
    uid = doc.specs[0]["id"]
    actions = {}
    # Collect callbacks directly. No menu, event loop or native window is opened.
    menu = Mock()
    menu.addAction.side_effect = lambda label, callback: actions.update({label: callback})
    monkeypatch.setattr("watcad.sim.tree.QMenu", lambda parent: menu)
    monkeypatch.setattr(tree, "itemAt", lambda _: tree.rows[kind, uid, None])
    for status in ("Not Generated", "Update Required", "Failed"):
        actions.clear()
        if status == "Update Required":
            doc.last_mesh[uid] = "old"
        elif status == "Failed":
            doc.mesh_errors[uid] = "Invalid mesh"
        tree.rebuild()
        assert doc.mesh_status(uid) == status
        if status == "Failed":
            assert tree.rows["generate", uid, None].toolTip(0) == doc.mesh_errors[uid]
        tree.context(QPoint())
        tab.compute.assert_not_called()
        actions["Generate Mesh" if status == "Not Generated" else "Run Remesh"]()
        tab.compute.assert_called_once_with([], True, mesh_ids=[uid])
        tab.compute.reset_mock()
