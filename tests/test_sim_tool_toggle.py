"""Exercise Simulation's command dispatch on hidden widgets without a renderer."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QToolBar

from watcad.materials import preset
from watcad.sim.controls import SimulationTools
from watcad.sim.scene_controls import ViewControls
from watcad.sim.workspace import SimulationTab


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["sim-tool-toggle"])


@pytest.fixture
def tab(app):
    w = QMainWindow()
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    tab = w.active_simulation = SimulationTab.__new__(SimulationTab)
    tab.w, tab.editor, tab.scene, tab.queue = w, None, None, None
    tab.doc = SimpleNamespace(part=object(), active=True, active_id="study", cases=[], results={},
                              can_undo=False, can_redo=False, view={})
    tab.command, tab.evaluate = Mock(), Mock()
    tab.missing = w.busy = False
    tab.deletable = lambda: False
    w.can_switch = lambda: not (w.busy or tab.editor or tab.queue)
    w.menus = {key: QMenu(w) for key in ("View", "Tools")}
    w.view_toolbar, w.part_toolbar = QToolBar(w), QToolBar(w)
    w.material_action = w.view_toolbar.addAction("Material")
    for key in ("undo", "redo", "delete", "properties"):
        setattr(w, key + "_action", QAction(w))
    w.simulation_tools = SimulationTools(w)
    w.simulation_tools.refresh()
    yield tab
    assert not w.isVisible()
    w.deleteLater()


@pytest.mark.parametrize("kind", ["mesh", "group", "clamp", "vertex_displacement",
                                  "displacement", "pressure", "gravity", "force"])
def test_only_current_setup_icon_can_cancel(tab, kind):
    tools = tab.w.simulation_tools
    action = tools.actions[kind]
    action.trigger()
    tab.command.assert_called_once_with(kind)
    tab.editor = Mock(kind=kind)
    tools.refresh()
    button = next((p.opener for p in tools.palettes if kind in p.buttons),
                  tools.toolbar.widgetForAction(action))
    assert action.isEnabled() and button.isEnabled() and button.property("activeTool")
    assert not tools.actions["compute"].isEnabled()
    assert not tools.actions["pressure" if kind != "pressure" else "clamp"].isEnabled()
    tab.trigger_tool("compute")
    tab.editor.reject.assert_not_called()
    button.click()
    tab.editor.reject.assert_called_once_with()
    tab.command.assert_called_once_with(kind)
    tab.editor = None
    tools.refresh()
    assert not button.property("activeTool") and tools.actions["compute"].isEnabled()


@pytest.mark.parametrize("kind,other", [("probe", "path"), ("path", "probe")])
def test_inspector_preserves_disabled_controls_and_does_not_start_a_second_edit(tab, kind, other):
    scene = Mock(view=tab.w, doc=tab.doc, evaluate_requested=Mock(emit=tab.trigger_tool))
    controls = ViewControls(scene)
    controls.modes["setup"].setEnabled(False)
    button = controls.inspection[kind]
    button.click()
    tab.evaluate.assert_called_once_with(kind)
    tab.editor = Mock(kind=kind)
    controls.set_inspection(kind)
    assert button.isChecked() and button.isEnabled() and controls.fold.isEnabled()
    assert not controls.inspection[other].isEnabled() and not controls.field.isEnabled()
    button.click()
    tab.editor.reject.assert_called_once_with()
    tab.evaluate.assert_called_once_with(kind)
    controls.set_inspection(None)
    assert not button.isChecked()
    assert controls.inspection[other].isEnabled() and controls.field.isEnabled()
    assert not controls.modes["setup"].isEnabled()


def test_compute_is_not_cancelled_by_a_toolbar_click(tab):
    tab.queue = Mock()
    tab.w.busy = True
    tab.w.simulation_tools.refresh()
    assert not tab.w.simulation_tools.actions["compute"].isEnabled()
    tab.trigger_tool("compute")
    tab.queue.stop.assert_not_called()
    tab.command.assert_not_called()


@pytest.mark.parametrize("kind", ["compute", "compare", "material"])
def test_modeless_settings_cancel_preserves_case_and_ok_applies_once(tab, kind):
    w, tools = tab.w, tab.w.simulation_tools
    del tab.command  # Exercise the real settings dialogs while replacing the solver and renderer.
    tab.doc.cases = [dict(id=key, name=key, material="from_part") for key in ("study", "other")]
    tab.doc.active = tab.doc.cases[0]
    tab.doc.status = lambda case: "Up to date"
    tab.doc.part = SimpleNamespace(material=preset("SS400"))
    tab.scene, tab.tree = Mock(), Mock()
    tab.scene.section.active = False
    tab.selected_cases = lambda: []
    tab.commit, tab.compute, tab.compare_pair = Mock(), Mock(), Mock()
    w.rebuild_warning, w._prompt = Mock(), Mock()
    w._set_busy = lambda busy: tools.refresh()
    w._place_panel = lambda dlg: dlg.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    tools.refresh()
    button = tools.toolbar.widgetForAction(tools.actions[kind])
    for confirm in (False, True):
        button.click()
        editor = tab.editor
        assert editor.kind == kind and editor.ok.isEnabled()
        assert not editor.isModal() and not w.can_switch()
        assert button.property("activeTool") and button.isEnabled()
        tab.scene.set_busy.assert_called_with(True)
        tab.tree.setEnabled.assert_called_with(False)
        if kind == "material":
            editor.use_part.setChecked(False)
            editor.metals.setCurrentRow(2)
        elif kind == "compute":
            editor.all.click()
        if confirm:
            editor.ok.click()
        else:
            button.click()
            assert tab.doc.active["material"] == "from_part"
            tab.commit.assert_not_called()
            tab.compute.assert_not_called()
            tab.compare_pair.assert_not_called()
        assert tab.editor is None and w.can_switch() and not button.property("activeTool")
        tab.scene.set_busy.assert_called_with(False)
        tab.tree.setEnabled.assert_called_with(True)
    if kind == "material":
        tab.commit.assert_called_once_with()
        assert tab.doc.active["material"]["name"] == "A5052"
        assert tab.doc.part.material.name == "SS400"
    elif kind == "compute":
        tab.compute.assert_called_once_with(["study", "other"], False)
    else:
        tab.compare_pair.assert_called_once_with("study", "other")
