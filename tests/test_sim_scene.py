"""Desktop tests for the shared Simulation viewport, independent of the solver."""

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.cadview import CADViewport
from watcad.partfile import load_history
from watcad.samples import PARTS
from watcad.sim.document import SimulationDocument
from watcad.sim.result import Result
from watcad.sim.scene import SimulationScene


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["watcad-scene-test"])


@pytest.fixture
def viewport(app):
    view = CADViewport()
    view.resize(1120, 720)
    history, _ = load_history(next(s.path for s in PARTS if s.title == "Cantilever Beam"))
    view.show_snapshot(history.snapshot)
    view.set_view("top")
    view.show()
    QTest.qWait(100)
    doc = SimulationDocument(history)
    yield view, doc
    view.dispose()
    view.deleteLater()
    app.processEvents()


def _result(name, factor):
    xyz = np.array([[0., 0., 0.], [200., 0., 0.], [0., 20., 0.], [0., 0., 10.]])
    mid = xyz[[[0, 1], [1, 2], [2, 0], [0, 3], [1, 3], [2, 3]]].mean(axis=1)
    mesh = dict(points=xyz, triangles=np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [2, 3, 1]]),
                regions=np.array([0]), tets=np.array([[0, 1, 2, 3]]))
    arrays = dict(nodes=np.vstack((xyz, mid)), tetra10=np.arange(10).reshape(1, 10),
                  displacement_mm=np.eye(10, 3) * factor, reaction_N=np.zeros((10, 3)),
                  stress_MPa=np.array([[1., 2., 3., 0., 0., 0.]]), von_mises_MPa=np.array([factor]))
    return Result({"name": name}, {}, mesh, arrays)


def test_setup_selection_guides_and_restore(viewport):
    view, doc = viewport
    old_picker, old_data = view.surface_picker, view.data
    view.pan(-5, 16)
    view.zoom(.1)
    pivot = view.rotation_center.copy()
    actions, edits = [], []
    scene = SimulationScene(view, doc, actions.append, edits.append)
    scene.setup()
    app = QApplication.instance()
    app.processEvents()
    point = QPoint(*map(round, view.qt_position((100., 10., 10.))))
    top = next(f.index for f in doc.part.faces if f.center_mm[2] == 10.)
    QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=point)
    assert actions == [[top]]
    scene.set_busy(True)
    QTest.mouseClick(view.interactor, Qt.MouseButton.LeftButton, pos=point)
    assert actions == [[top]]
    scene.set_busy(False)
    scene.symbols([(dict(type="clamp", id="fixed", name="Clamp.1"), [top]),
                   (dict(type="gravity", id="g", vector_m_s2=(0., 0., -9.81)), []),
                   (dict(type="force", id="f", vector_N=(0., 100., 0.)), [top]),
                   (dict(type="displacement", id="d", vector_mm=(0., None, 1.)), [top]),
                   (dict(type="pressure", id="p", pressure_MPa=10., visible=False), [top])])
    QTest.qWait(100)
    assert {uid for rect, uid in scene.overlay.hits} == {"fixed", "g", "f", "d"}
    rect, uid = scene.overlay.hits[-1]
    QTest.mouseDClick(view.interactor, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert edits == [uid]
    scene.clear()
    assert view.sim_scene is None and view.data is old_data and view.surface_picker is old_picker
    np.testing.assert_allclose(view.rotation_center, pivot)
    assert view.pick_surface(point.x(), point.y()) is not None


def test_shared_face_parallel_forces_and_prescribed_axes(viewport):
    view, doc = viewport
    scene = SimulationScene(view, doc, list.append, list.append)
    scene.setup()
    top = next(f.index for f in doc.part.faces if f.center_mm[2] == 10.)
    scene.symbols([(dict(type="force", id="f", name="Long name " * 50, vector_N=(0., 200., 0.)), [top]),
                   (dict(type="displacement", id="d", vector_mm=(0., None, -2.)), [top])])
    QTest.qWait(80)
    (_, forces), (_, limits) = scene.overlay.guides
    assert len({tuple(p) for p, _ in forces}) == 3
    assert all(tuple(v) == (0., 200., 0.) for _, v in forces)
    assert [tuple(v) for _, v in limits] == [(1., 0., 0.), (0., 0., -1.)]
    assert sum(key == "f" for _, key in scene.overlay.hits) >= 3  # two arrows and a label
    view.resize(440, 360)
    QTest.qWait(80)
    boxes = [box for box, _ in scene.overlay.hits[-2:]]
    assert len(boxes) == 2 and not boxes[0].intersects(boxes[1])
    assert all(scene.overlay.rect().contains(b.toAlignedRect()) for b in boxes)
    scene.clear()


def test_modes_and_shared_result_scale(viewport):
    view, doc = viewport
    case = doc.add_case()
    a, b = _result("A", 1.), _result("B", 3.)
    doc.meshes[doc.mesh_key(case)] = a.mesh
    doc.results[case["id"]] = a
    scene = SimulationScene(view, doc, list.append, list.append)
    scene.setup()
    view.rotate(33, 90)
    view.pan(2., -5.)
    pivot = view.rotation_center.copy()
    direction = view.camera.direction
    controls = scene.controls
    controls.modes["mesh"].click()
    scene.highlight_region(0)
    assert scene.mode == "mesh"
    assert np.all(scene.actor.mapper.dataset.cell_data["colors"][:, 0] == 255)
    controls.modes["results"].click()
    assert scene.mode == "results" and len(view.scalar_bars) == 1
    scene.compare(a, b)
    controls.field.setCurrentText("Von Mises [MPa]")
    assert view.renderer.actors["contour"].mapper.scalar_range == (0., 3.)
    scale = controls.scale.value()
    controls.ab[1].click()
    assert np.all(scene.plot.surface.active_scalars == 3.)
    assert view.renderer.actors["contour"].mapper.scalar_range == (0., 3.)
    assert scale == controls.scale.value()
    controls.scale.setValue(1.)
    assert doc.view["scale"] == 1.
    assert np.allclose(view.rotation_center, pivot) and np.allclose(direction, view.camera.direction)
    controls.modes["setup"].click()
    assert scene.mode == "setup" and not view.scalar_bars
    doc.part = None
    scene.setup()
    assert scene.data is None and controls.modes["results"].isEnabled()
    controls.modes["results"].click()
    view.fit()
    assert view.pick_surface(*view.qt_position((50., 5., 2.))) is not None
    scene.clear()
    assert not view.scalar_bars
