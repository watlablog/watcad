"""Offscreen specification trees with real history and menu commands, no CAD renderer."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMenu

from watcad.chrome import UPDATE_ROLE
from watcad.sim.workspace import SimulationTab
from watcad.video.model import CameraPath, CameraPose, Keyframe
from watcad.video.tree import status
from test_mechanism_workbench import View, empty_window, noop, window
from test_sim_document import _case, _history, _solved


@pytest.fixture
def part_window(empty_window, monkeypatch):
    class PartView(View):
        selection_changed = Signal(object)
        plane_selected = Signal(str)
        sketch_pointer = Signal(object)
        show_snapshot = select = noop
        _disposed = navigating = False
        selection = None

    w = empty_window
    monkeypatch.setattr("watcad.workspace.CADViewport", PartView)
    monkeypatch.setattr("watcad.geometryview.GeometryLayer", lambda _: SimpleNamespace(highlight=noop, show=noop))
    monkeypatch.setattr("watcad.workspace.SketchDisplay", lambda w: SimpleNamespace(
        visible={}, refresh=noop, preserve_visibility=noop, tree_selected=noop))
    monkeypatch.setattr("watcad.workspace.Preselection", lambda _: SimpleNamespace(clear=noop))
    monkeypatch.setattr(w.appearance, "render", noop)
    w.add_document(_history())
    return w


def actions(tree, item, monkeypatch):
    """Trigger the actual context menu callback but collect its actions without opening it."""
    menu = []

    class Menu(QMenu):
        def exec(self, *_):
            menu.append(self)

        popup = exec

    tree.setCurrentItem(item)
    with monkeypatch.context() as patch:
        patch.setattr(tree, "itemAt", lambda _: item)
        for module in ("parttree", "producttree", "sim.tree", "sim.mechanism.tree"):
            patch.setattr("watcad." + module + ".QMenu", Menu)
        tree.customContextMenuRequested.emit(QPoint())
    assert len(menu) == 1
    return {a.text(): a for a in menu[0].actions()}


@pytest.mark.parametrize("source,mode", [("part_window", "part"), ("window", "product")])
def test_design_paths_and_context_actions(request, monkeypatch, source, mode):
    w = request.getfixturevalue(source)
    video = w.video
    assert video.action.isEnabled() and video.action in w.menus["View"].actions()
    assert video.action in w.view_toolbar.actions()
    path = CameraPath(id="one", name="Around", mode=mode)
    key = "camera_path", path.id
    root = "camera_paths", None
    revision = w.history.session.model_revision
    video.commit(None, path)
    assert w.history.dirty and w.undo_action.isEnabled()
    tree, rows = w.tree, w.items
    assert rows[key].parent() is rows[root]
    assert rows[root].parent() is tree.topLevelItem(0)
    assert set(actions(tree, rows[root], monkeypatch)) == {"New Camera Path…"}
    menu = actions(tree, rows[key], monkeypatch)
    assert set(menu) == {"Run…", "Edit…", "Rename", "Duplicate", "Delete"}
    opened = []
    monkeypatch.setattr(video, "open", lambda path, run=False: opened.append((path, run)))
    menu["Run…"].trigger()
    menu["Edit…"].trigger()
    tree.itemDoubleClicked.emit(rows[key], 0)
    assert opened == [(path, True), (path, False), (path, False)]

    menu["Duplicate"].trigger()
    original, copy = video.doc.camera_paths
    assert original == path and copy.id != path.id and copy.name == "Around (2)"
    duplicate = "camera_path", copy.id
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Approach", True))
    actions(tree, rows[duplicate], monkeypatch)["Rename"].trigger()
    assert rows[duplicate].text(0) == "Approach"
    assert rows[key].text(0) == path.name
    actions(tree, rows[duplicate], monkeypatch)["Delete"].trigger()
    assert duplicate not in rows
    w.undo()
    assert rows[duplicate].text(0) == "Approach"
    w.redo()
    assert duplicate not in rows and video.doc.camera_paths == (path,)
    tree.setCurrentItem(rows[key])
    QTest.keyClick(tree, Qt.Key.Key_Delete)
    assert root not in rows and not video.doc.camera_paths
    w.undo()
    assert rows[key].text(0) == path.name
    assert revision == w.history.session.model_revision


def test_motion_path_ownership_refresh_and_missing_reference(window, monkeypatch):
    w = window
    product = CameraPath(id="shared-id", name="Assembly", mode="product")
    w.video.commit(None, product)
    w.benches.actions["Simulation"].trigger()
    tab = w.active_motion
    rotor = next(o for o in tab.source.occurrences.values() if o.name.startswith("Impeller"))
    model = tab.source.model(instance_ids=[rotor.instance_id])
    joint = model.revolute("Spin", model.ground, rotor.name)
    uid = tab.session.add_study(model).id
    with tab.session.edit_study(uid) as draft:
        draft.drive(joint, rz=60)
        draft.time(end_s=.25, output_step_s=.05)
    tab.session.solve(uid)
    tab.refresh(("case", uid, uid))
    path = CameraPath(id=product.id, name="Spinning", mode="motion", case_id=uid)
    w.video.commit(None, path)
    key = "camera_path", path.id, None
    tree = tab.tree
    assert tree.rows[key].text(0) == path.name
    assert w.items[key[:2]].text(0) == product.name
    actions(tree, tree.rows[key], monkeypatch)["Duplicate"].trigger()
    assert len(tab.doc.camera_paths) == 2
    w.undo()
    assert tab.doc.camera_paths == (path,)
    opened = []
    monkeypatch.setattr(w.video, "open", opened.append)
    tree.setCurrentItem(tree.rows[key])
    tree.itemDoubleClicked.emit(tree.rows[key], 0)
    assert opened == [path] and not tree.isHidden()
    with tab.session.edit_study(uid) as draft:
        draft.set_drive(joint, rz=180)
    tab.refresh()
    assert tree.rows[key].data(0, UPDATE_ROLE) == "Update Required"
    tab.session.delete_study(uid)
    tab.refresh()
    assert tree.rows[key].data(0, UPDATE_ROLE) == "Missing Reference"
    assert tab.doc.camera_paths == (path,)
    w.undo()
    assert tree.rows[key].data(0, UPDATE_ROLE) == "Update Required"
    w.undo()
    assert tree.rows[key].text(0) == path.name
    w.benches.actions["Assembly Design"].trigger()
    assert w.video.doc.camera_paths == (product,)


def test_static_tree_result_and_mesh_references(part_window, monkeypatch):
    w = part_window
    ws = w.manager.active
    ws.simulation = tab = SimulationTab(ws)
    tab.scene = SimpleNamespace(mode="setup", clear=noop, section=SimpleNamespace(active=False),
                                condition_display=SimpleNamespace(highlight=noop), targets=SimpleNamespace(targets=[]))
    monkeypatch.setattr(w.simulation_tools, "_sync_section", noop)
    doc = tab.doc
    case = _case(doc)
    case_id, mesh_id = case["id"], case["mesh_id"]
    tab.active = True
    tab.tree.rebuild()
    values = CameraPath(id="curved", name="Deflected", mode="results", case_id=case_id, mesh_id=mesh_id,
                        keys=(Keyframe(0., CameraPose(), scale=10.),))
    mesh = replace(values, id="grid", name="Grid", mode="mesh")
    w.video.commit(None, values)
    w.video.commit(None, mesh)
    assert doc.camera_paths == (values, mesh)
    key = "camera_path", values.id, None
    assert tab.tree.rows[key].data(0, UPDATE_ROLE) == "Update Required"
    assert status(doc, mesh) == "Update Required"
    _solved(doc, case)
    tab.tree.rebuild()
    assert tab.tree.rows[key].text(0) == values.name and status(doc, mesh) == ""
    assert "Run…" in actions(tab.tree, tab.tree.rows[key], monkeypatch)
    opened = []
    monkeypatch.setattr(w.video, "open", opened.append)
    tab.tree.itemDoubleClicked.emit(tab.tree.rows[key], 0)
    assert opened == [values]
    assert status(doc, replace(values, mesh_id="unknown")) == "Missing Reference"
    doc.add_case(case_id)
    doc.delete_case(case_id)
    tab.tree.rebuild()
    assert tab.tree.rows[key].data(0, UPDATE_ROLE) == "Missing Reference"
