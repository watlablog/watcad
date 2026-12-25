"""Condition visibility must use the mesh and study actually on screen."""

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtTest import QTest

from test_documents_gui import window
from test_sim_scene import _result
from test_sim_workbench import _beam, _wait
from watcad.sim.conditions_display import CONDITION_COLORS, _result_conditions, _ResultBoundary, _support_nodes
from watcad.sim.scene import _guides


def test_quadratic_support_and_clipped_pressure():
    # Two adjacent faces share a corner pair and the node on their common edge.
    result = _result("P2", 1.)
    mesh = result.mesh
    mesh["face_ids"] = np.arange(4)
    nodes = _support_nodes(mesh["points"], mesh["triangles"][:2])
    assert set(map(tuple, nodes)) == set(map(tuple, np.delete(result.arrays["nodes"], 9, axis=0)))
    # Move just one midside node. The selected boundary subdivides to four facets,
    # with pressure directions still defined on the undeformed shape.
    result.arrays["displacement_mm"][:] = 0.
    result.arrays["displacement_mm"][4, 2] = -1.
    skin = _ResultBoundary(result)
    surface = skin.surface(3., None)
    selected = surface.triangles[surface.face_ids == 0]
    assert selected.shape == (4, 3)
    assert surface.points[selected, 2].min() == -3.
    pressure = dict(type="pressure", pressure_MPa=2.)
    guides = list(_guides(pressure, [0], surface))
    assert all(np.allclose(direction, [0, 0, 1]) for _, direction in guides)
    plane = (np.array([30., 0., 0.]), np.array([1., 0., 0.]))
    surface = skin.surface(3., plane)
    assert all(pt[0] <= 30. for pt, _ in _guides(pressure, [0], surface))


def test_mesh_only_boundary_nodes_and_tree_visibility(window):
    pytest.importorskip("gmsh")
    tab = _beam(window)
    scene, doc = tab.scene, tab.doc
    fixed = doc.active["restraints"][0]
    load = doc.active["loads"][0]
    tab.compute([doc.active_id], True)
    _wait(tab)
    controls = scene.controls
    assert scene.mode == "mesh" and controls.show_setup.isChecked() and not controls.labels.isChecked()
    actor, = scene.condition_display.actors
    points = actor.mapper.dataset.points
    assert (points[:, 0] == 0.).all()
    assert len(points) > np.count_nonzero(scene.current_mesh["points"][:, 0] == 0.)
    data = scene.actor.mapper.dataset
    loaded = scene.current_mesh["face_ids"] == doc.indices(load["faces"])[0]
    np.testing.assert_array_equal((data["colors"][:, 0] == 255), loaded)
    tab.tree.setCurrentItem(tab.tree.rows["clamp", fixed["id"], doc.active_id])
    assert scene.mode == "mesh" and scene.overlay.highlighted == fixed["id"]
    tab.toggle(fixed["id"])
    assert not scene.condition_display.actors and scene.mode == "mesh"
    tab.toggle(fixed["id"])
    controls.labels.click()
    assert scene.overlay.labels
    scene.set_plane((np.array([100., 0., 0.]), np.array([1., 0., 0.])))
    skin = scene.actor.mapper.dataset
    assert (skin["boundary"] < 0).any()
    assert not (skin["colors"][:, 0] == 255).any()
    assert not next(g for c, g in scene.overlay.guides if c["type"] == "force")
    controls.show_setup.click()
    assert not scene.overlay.guides and not scene.condition_display.actors
    tab.tree.clearSelection()
    tab.tree.setCurrentItem(tab.tree.rows["clamp", fixed["id"], doc.active_id])
    assert not controls.show_setup.isChecked()
    assert len(scene.condition_display.actors) == 1
    tab.escape()
    assert not scene.condition_display.actors
    controls.modes["setup"].click()
    assert scene.overlay.labels and scene.controls.show_setup.isChecked()
    assert not next(g for c, g in scene.overlay.guides if c["type"] == "force")
    scene.set_plane(None)
    QTest.qWait(50)
    assert any(uid == load["id"] for _, uid in scene.overlay.hits)

    # A shared mesh has no loads of its own. Adding a condition after Mesh
    # Only must use the current case and leave the original mesh reusable.
    top = next(f for f in doc.part.faces if f.center_mm[2] == 10.)
    doc.active["loads"].extend([
        dict(type="gravity", id="g", name="Gravity", visible=True, vector_m_s2=[0., 0., -9.81]),
        dict(type="pressure", id="p", name="Pressure", visible=True,
             pressure_MPa=3., faces=[top.record()]),
    ])
    doc.active["restraints"].append(dict(type="displacement", id="d", name="Slide", visible=True,
                                         vector_mm=[None, None, 0.], faces=[top.record()]))
    tab.commit()
    controls.modes["mesh"].click()
    controls.show_setup.setChecked(True)
    assert len(scene.condition_display.actors) == 2
    ids = scene.current_mesh["face_ids"]
    colors = scene.actor.mapper.dataset["colors"]
    assert np.all(colors[ids == top.index] == CONDITION_COLORS["pressure"])
    assert np.all(colors[loaded] == CONDITION_COLORS["force"])
    assert np.all(colors[(ids != top.index) & ~loaded] == (182, 163, 212))
    markers = {item["id"]: guides for item, guides in scene.overlay.guides}
    assert len(markers["g"]) == len(markers["d"]) == 1
    assert all(np.allclose(vector, [0, 0, -1]) for _, vector in markers["p"])


def test_result_setup_uses_solved_load_and_selected_comparison(window):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    tab = _beam(window)
    scene, doc = tab.scene, tab.doc
    first = doc.active_id
    tab.add_case(first)
    second = doc.active_id
    doc.active["loads"][0]["vector_N"][2] = -50.
    doc.commit()
    tab.compute([first, second], False)
    _wait(tab)
    tab.compare_pair(first, second)
    assert not scene.overlay.guides
    controls = scene.controls
    load = doc.active["loads"][0]
    tab.tree.setCurrentItem(tab.tree.rows["force", load["id"], second])
    assert not scene.overlay.guides  # A is on screen, but the selection belongs to B.
    controls.ab[1].click()
    assert len(scene.overlay.guides) == 1 and scene.overlay.guides[0][0]["id"] == load["id"]
    tab.escape()
    assert not scene.overlay.guides and not controls.show_setup.isChecked()
    controls.ab[0].click()
    controls.show_setup.click()
    assert not controls.labels.isChecked()
    assert scene.overlay.guides[-1][0]["vector_N"][2] == -100.
    controls.ab[1].click()
    assert scene.overlay.guides[-1][0]["vector_N"][2] == -50.
    tab.toggle(load["id"])
    assert len(scene.results) == 2 and scene.result_index == 1
    assert not any(c["type"] == "force" for c, g in scene.overlay.guides)
    tab.toggle(load["id"])
    load["vector_N"][2] = -20.
    doc.commit()
    tab.show_results()
    assert doc.status(doc.active) == "Out of date"
    assert scene.overlay.guides[-1][0]["vector_N"][2] == -50.
    controls.show_setup.click()
    tab.tree.setCurrentItem(tab.tree.rows["force", load["id"], second])
    assert not scene.overlay.guides
    # The saved study uses its own face table even without its original Part.
    doc.part = None
    description = list(_result_conditions(doc, doc.results[second]))
    assert description[-1][0]["name"] == load["name"] and description[-1][1]
