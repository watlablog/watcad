"""Transport and actual VTK transforms with a hidden widget and no render window."""
from math import pi, sqrt
from types import SimpleNamespace

import numpy as np
import pytest
import pyvista as pv
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QWidget
from vtkmodules.vtkRenderingCore import vtkRenderer

from watcad.displaylayers import FaceLayers, set_cell_colors
from watcad.document import History, evaluate, sample_document
from watcad.hiddenlines import HiddenLines
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, Reference
from watcad.productscene import ProductScene
from watcad.sim.mechanism import playback
from watcad.sim.mechanism.display import FrameOverlay
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.mechanism.results import JointResult
from watcad.sim.mechanism.session import MechanismSession
from watcad.viewdata import DisplayData
from watcad.viewport import _edge_mesh


def noop(*args, **kwargs):
    pass


class View(QWidget):
    render_style_changed = Signal(str)
    render_style = "edges"
    region_bounds = None

    def __init__(self, scene):
        super().__init__()
        self.resize(1080, 740)
        self.renderer = vtkRenderer()
        self.hidden_lines = HiddenLines(self)
        self.data = data = DisplayData.from_snapshot(scene.snapshot)
        self.layers = FaceLayers(self, data)
        colors = np.tile(np.array([12, 33, 66, 255], np.uint8), (len(data.triangles), 1))
        colors[::3, 3] = 187
        self.layers.paint(colors, False)
        edges = _edge_mesh(data.edges)
        edges.cell_data["edge_id"] = np.arange(len(data.edges))
        self.edge_actor = pv.Actor(mapper=pv.DataSetMapper(edges))
        self._shown_points = range(len(data.corner_points))
        self.point_markers = pv.Actor(mapper=pv.DataSetMapper(pv.PolyData(data.corner_points)))
        for actor in (self.edge_actor, self.point_markers):
            set_cell_colors(actor, np.tile([70, 80, 90], (actor.mapper.dataset.n_cells, 1)).astype(np.uint8))
            self.add_actor(actor)
        self.geometry_layer = SimpleNamespace(actors={}, highlight=noop)

    def add_actor(self, actor, **kwargs):
        self.renderer.AddActor(actor)

    def remove_actor(self, actor, **kwargs):
        self.renderer.RemoveActor(actor)

    select_many = redraw = noop


def _insert(root, child, **options):
    kind = "Product" if isinstance(child, ProductHistory) else "Part"
    return root.document.add_node(kind, document_id=child.session.document_id,
                                  revision=child.session.model_revision, **options)


@pytest.fixture
def player():
    app = QApplication.instance() or QApplication(["playback", "-platform", "offscreen"])
    root, group = ProductHistory(), ProductHistory()
    part = sample_document()
    plate = History(part, evaluate(part))
    _insert(group, plate, pose=[0., 10., 0., 0., 0., 0., 1.])
    q = sqrt(.5)
    _insert(root, group, pose=[80., 0., 0., q, 0., 0., q])
    _insert(root, group)  # Stationary second instance shares geometry.
    _insert(root, group, visible=False)
    catalog = Catalog()
    for component in (group, plate):
        catalog.register(Reference.capture(component))
    resolved = catalog.resolve(root.document, root.session.document_id)
    scene = ProductScene(root.document, resolved)
    view = View(scene)
    errors, stops = [], []
    ws = SimpleNamespace(history=root, scene=scene, scene_doc=root.document, viewport=view, resolved=resolved,
                         errors={}, stale=set(), clear=noop, error=errors.append)
    source = ProductSource.from_workspace(ws)
    first, second, hidden = source.occurrences.values()
    session = MechanismSession(source)
    model = source.model(instance_ids=[first.instance_id, hidden.instance_id])
    _, rotor, invisible = model.bodies.values()
    model.rigid("Base", model.ground, invisible)
    model.add_marker("Tip", rotor, position_m=(.1, 0., 0.))
    spin = model.revolute("Spin", model.ground, rotor, axis=(0, 1, 0), origin_m=first.position_m)
    case = session.add_study(model)
    with session.edit_study(case) as draft:
        draft.drive(spin, rz=60)
        draft.time(start_s=1., end_s=1.6, output_step_s=.25, max_step_s=.02)
    session.solve(case)
    w = SimpleNamespace(selection_label=SimpleNamespace(setText=noop), _prompt=noop)
    tab = SimpleNamespace(active=True, session=session, ws=ws, w=w, source=source, overlay=FrameOverlay(view),
                          selection_changed=lambda: stops.append(True), errors=errors, stops=stops)
    control = playback.MotionPlayback(tab)
    try:
        yield control
    finally:
        control.dispose()
        view.deleteLater()
        app.processEvents()


def test_nested_shared_part_poses_are_visual_only_and_restore(player):
    tab, view = player.tab, player.view
    scene, doc = tab.ws.scene, tab.ws.history.document
    state = doc.clone()
    old_points = view.data.points.copy()
    # ShapeSet actors are already instance-specific and keep their mapper.
    key = next(iter(scene.poses))
    scene.shapes[4] = key, 7
    wire = pv.Actor(mapper=pv.DataSetMapper(pv.Line()))
    view.geometry_layer.actors[4] = [wire]
    player.open()
    assert player.active and not player.timer.isActive()
    actors = tuple(player.scene.temporary)
    assert len(actors) == 8  # opaque, translucent, edges, vertices x two visible instances
    assert all(a.visibility for a in actors)
    assert sorted(a.mapper.dataset.cell_data["colors"][0, 3] for a in actors[:4]) == [187, 187, 255, 255]
    assert set(player.scene.motions) == {key}
    assert not view.layers.opaque.visibility and not view.layers.translucent.visibility
    assert view.hidden_lines.paused and view.region_bounds is not None
    player.next.click()
    assert player.index == 1 and player.slider.value() == 1
    assert len([a for a in actors if a.GetUserMatrix()]) == 4
    for actor in [wire, *(a for a in actors if a.GetUserMatrix())]:
        # Input is in world mm. Rotate the offset around world Y, not local Y.
        transform = actor.GetUserMatrix()
        np.testing.assert_allclose(transform.MultiplyPoint([180, 0, 10, 1]), [80, 0, -90, 1], atol=1e-10)
    player.slider.setValue(3)
    assert player.time.text().startswith("1.6 s")
    assert not player.next.isEnabled()
    player.previous.click()
    assert player.index == 2 and tuple(player.scene.temporary) == actors
    player.stop.click()
    assert not player.active and tab.stops == [True] and player.panel.isHidden()
    assert view.layers.opaque.visibility and view.layers.translucent.visibility
    assert wire.GetUserMatrix() is None
    assert view.renderer.GetActors().GetNumberOfItems() == 4
    assert not view.hidden_lines.paused and view.region_bounds is None
    assert doc == state and tab.ws.history.document is doc
    np.testing.assert_array_equal(view.data.points, old_points)


def test_body_marker_joint_samples_and_collapse(player):
    player.open()
    player.seek(1)
    assert player.target.currentText().startswith("Body")
    assert float(player.table.item(4, 1).text()) == pytest.approx(2*pi, rel=1e-5)
    player.target.setCurrentIndex(player.target.findText("Marker · Tip"))
    assert not player.tab.overlay.isHidden()
    origin, _ = player.tab.overlay.frames[0]
    np.testing.assert_allclose(origin, [80, 0, -90], atol=1.e-12)
    assert float(player.table.item(0, 2).text()) == -90
    assert float(player.table.item(2, 0).text()) == pytest.approx(-.2*pi, rel=1e-5)
    assert float(player.table.item(3, 2).text()) == pytest.approx(.4*pi*pi, rel=1e-5)
    player.target.setCurrentIndex(player.target.findText("Joint · Spin"))
    assert float(player.table.item(0, 1).text()) == pytest.approx(pi/2, rel=1e-5)
    assert player.table.horizontalHeaderItem(1).text() == "Δq"
    height = player.panel.height()
    player.values.click()
    assert player.table.isHidden() and player.panel.height() < height and player.tab.overlay.isHidden()
    player.seek(2)
    player.values.click()
    assert float(player.table.item(0, 1).text()) == pytest.approx(pi, rel=1e-5)
    assert not player.tab.overlay.isHidden()
    player.close()
    assert player.tab.overlay.isHidden()


def test_style_change_keeps_new_rendering_and_restores_point_markers(player):
    player.open()
    view = player.view
    player.play.click()
    assert not view.point_markers.visibility
    view.render_style = "shading"
    view.layers.opaque.visibility = view.layers.translucent.visibility = True
    view.edge_actor.visibility = False
    view.render_style_changed.emit("shading")
    assert not player.active and not player.timer.isActive() and view.point_markers.visibility
    assert view.layers.opaque.visibility and not view.edge_actor.visibility
    assert not view.hidden_lines.paused


def test_failure_during_scene_split_restores_layers_and_stops_cleanly(player, monkeypatch):
    view = player.view
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise ValueError("Invalid geometry")

        patch.setattr(view, "add_actor", fail)
        with pytest.raises(ValueError, match="Invalid geometry"):
            player.open()
    assert not player.active and not player.timer.isActive()
    assert not view.hidden_lines.paused and view.layers.opaque.visibility
    assert view.renderer.GetActors().GetNumberOfItems() == 4
    player.open()
    assert player.active


def test_sample_clock_respects_nonzero_start_final_short_step_and_repeat(player, monkeypatch):
    now = 10.
    monkeypatch.setattr(playback, "monotonic", lambda: now)
    player.open()
    player.play.click()
    now += .26
    player._tick()
    assert player.timer.isActive() and player.index == 1
    player.play.click()
    assert not player.timer.isActive()
    player.speed.setCurrentIndex(player.speed.findData(2.))
    player.play.click()
    now += .14
    player._tick()
    assert player.index == 2  # t = 1.53
    now += .04
    player._tick()
    assert player.index == 3 and not player.timer.isActive()
    player.repeat.click()
    player.play.click()
    now += .46
    player._tick()
    assert player.timer.isActive() and player.index == 1
    player.previous.click()
    assert player.index == 0 and not player.timer.isActive()


def test_change_stops_and_stale_inputs_prevent_reopening(player):
    player.open()
    player.play.click()
    tab = player.tab
    with tab.session.edit_study(tab.session.active) as draft:
        draft.set_drive("Spin", rz=20)
    player.seek(2)
    assert tab.errors and not player.active and not player.timer.isActive()
    with pytest.raises(ValueError, match="current results"):
        player.open()
    tab.session.undo()
    player.open()
    player.close()
    tab.ws.history.document.pending = True
    with pytest.raises(ValueError, match="Update"):
        player.open()


def test_spatial_joint_uses_vector_units_and_quaternion_in_xyzw_order():
    q = np.array([[0., 0., 0., 0., 0., 0., 1.], [.1, .2, .3, .5, .5, .5, .5]])
    v = np.arange(12.).reshape(2, 6)
    rows = dict(playback._rows("joint", JointResult("free", q, v, -v), 1))
    np.testing.assert_allclose(rows["Position (mm)"], [100, 200, 300])
    np.testing.assert_array_equal(rows["Velocity (m/s)"], [6, 7, 8])
    np.testing.assert_array_equal(rows["ω (rad/s)"], [9, 10, 11])
    np.testing.assert_array_equal(rows["Quaternion"], [.5, .5, .5, .5])
