"""Isolated camera renders on shipped data. Needs offscreen OpenGL and Qt fonts."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
from PySide6.QtWidgets import QApplication
import pytest

from watcad.document import History, PartDocument, evaluate
from watcad.partfile import load_history
from watcad.samples import BEAM_SIMULATION
from watcad.sim.pair import open_sim
from watcad.video import scene
from watcad.video.model import CameraPath, CameraPose, Keyframe
from watcad.video.timeline import Timeline


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["video-scenes", "-platform", "offscreen"])


@pytest.fixture
def beam():
    doc, source = open_sim(BEAM_SIMULATION.path)
    doc.bind(load_history(source)[0])
    return SimpleNamespace(active_simulation=SimpleNamespace(doc=doc))


def test_simulation_layers_and_original_case_preserved(beam, app):
    doc = beam.active_simulation.doc
    case = doc.cases[0]
    uid = case["id"]
    result = doc.results[uid]
    doc.active_id = doc.cases[1]["id"]
    previous = doc.to_dict()
    nodes = result.arrays["nodes"].copy()
    camera = CameraPose((220, -380, 170), (100, 10, -5), (0, 0, 1), 77)
    keys = (Keyframe(0, camera, scale=0), Keyframe(1, camera, scale=20))
    frames = []
    for mode in ("setup", "mesh", "results"):
        display = {"show_setup": True, "labels": True}
        if mode == "results":
            display.update(field="Uz [mm]", reference=True, edges=True, transparency=65)
        path = CameraPath("film", "Film", mode, keys, case_id=uid, display=display,
                          mesh_id=case["mesh_id"] if mode != "setup" else "", width=640, height=360)
        scene_copy = scene.VideoScene(beam, path)
        try:
            scene_copy.start()
            scene_copy.seek(*Timeline(path).frame(0))
            image = scene_copy.frame(640, 360)
            assert (image.width(), image.height()) == (640, 360)
            assert all(image != other for other in frames)
            frames.append(image)
            static = scene_copy.static
            guides = static.overlay.guides
            assert {c["type"] for c, _ in guides} == {"clamp", "force"}
            force = next(c for c, _ in guides if c["type"] == "force")
            assert force["vector_N"][2] == -100
            if mode == "results":
                plot = static.plot
                assert plot.title == "Uz [mm]"
                assert plot.edges.visibility and plot.original.visibility
                assert len(scene_copy.view.scalar_bars) == 1
                assert plot.reference_actors[0].prop.opacity == pytest.approx(.35)
                scene_copy.seek(*Timeline(path).frame(path.frames-1))
                final = scene_copy.frame(640, 360)
                assert image != final
                np.testing.assert_allclose(plot.surface.points, plot.xyz + 20*plot.delta)
            elif mode == "mesh":
                assert static.current_mesh is doc.generated_mesh(path.mesh_id)
                assert len(static.condition_display.actors) == 1
        finally:
            scene_copy.restore()
            scene_copy.restore()
        assert doc.to_dict() == previous
        np.testing.assert_array_equal(result.arrays["nodes"], nodes)


def test_comparison_b_and_stale_sources(beam, app):
    doc = beam.active_simulation.doc
    a, b = doc.cases
    enabled = SimpleNamespace(isChecked=lambda: True)
    c = SimpleNamespace(field=SimpleNamespace(currentText=lambda: "Uz [mm]"),
                        transparency=SimpleNamespace(value=lambda: 60), scale=SimpleNamespace(value=lambda: 20),
                        show_setup=enabled, labels=enabled, reference=enabled, edges=enabled)
    contour = SimpleNamespace(mapper=SimpleNamespace(scalar_range=(-1., 1.)))
    controls = beam.active_simulation.scene = SimpleNamespace(
        controls=c, mode="results", results=[doc.results[x["id"]] for x in (a, b)],
        result_index=1, plot=SimpleNamespace(contour=contour),
        plane=(np.array([140., 0., 0.]), np.array([1., 0., 0.])))
    settings = scene.scene_settings(beam)
    assert settings["case_id"] == b["id"]
    assert settings["display"]["scale"] == 20
    assert settings["display"]["limits"] == [-1., 1.]
    path = CameraPath("b", "B", **settings, keys=(Keyframe(0, CameraPose(), scale=20),))
    renderer = scene.VideoScene(beam, path)
    try:
        renderer.start()
        renderer.seek(path.keys[0].camera, None, 20)
        assert renderer.static.plot.result is controls.results[1]
        assert renderer.static.plot.contour.mapper.scalar_range == (-1., 1.)
        assert renderer.static.plot.cap.mapper.dataset.bounds.x_max == pytest.approx(140.)
    finally:
        renderer.restore()
    b["loads"][0]["vector_N"][2] += 1.
    with pytest.raises(ValueError, match="Update Required"):
        renderer.start()
    assert renderer.view is None
    with pytest.raises(ValueError, match="Missing Reference"):
        scene.VideoScene(beam, replace(path, case_id="missing")).start()


def test_part_without_solid_respects_visibility_and_wire_bounds(app):
    doc = PartDocument()
    circle = doc.add_geometry("Circle", plane={"plane": "XY"}, center=[30, 10, 0], radius=20)
    pipe = doc.add_geometry("Extrude", profile={"geometry": circle["id"]}, direction={"global": "Z"}, length=35)
    point = doc.add_geometry("Point", x=20, y=10, z=60)
    line = doc.add_geometry("Line", points=[[5, 4, 2], [25, 4, 80]])
    history = History(doc, evaluate(doc))
    history.hidden_geometry.add(point["id"])
    w = SimpleNamespace(active_product=None, active_motion=None, active_simulation=None, history=history,
                        viewport=SimpleNamespace(snapshot=history.snapshot, datums={}, render_style="edges",
                                                 geometry_layer=SimpleNamespace(hidden_bodies=set()),
                                                 sketch_display=None))
    path = CameraPath("part", "Part", **scene.scene_settings(w))
    renderer = scene.VideoScene(w, path)
    try:
        renderer.start()
        assert not renderer.view.data
        assert set(renderer.view.geometry_layer.actors) == {pipe["id"], line["id"], circle["id"]}
        renderer.seek(CameraPose((100, -190, 175), (25, 10, 40), (0, 0, 1), 70), None, None)
        assert not renderer.frame(480, 270).isNull()
    finally:
        renderer.restore()


def test_loop_requires_equal_poses_and_velocities(monkeypatch):
    state = SimpleNamespace(position=np.zeros((2, 3)), velocity=np.zeros((2, 3)),
                            angular_velocity=np.zeros((2, 3)),
                            quaternion=np.array([[0, 0, 0, 1], [0, 0, 0, -1.]]))
    result = SimpleNamespace(bodies=["Rotor"], body=lambda _: state, time=np.arange(2))
    monkeypatch.setattr(scene, "_motion_result", lambda *args: result)
    path = CameraPath("motion", "Motion", "motion")
    assert scene.can_loop(None, path)
    assert scene.motion_times(None, path) is result.time
    for field in (state.position, state.velocity, state.angular_velocity, state.quaternion):
        field[0, 0] = 1.
        assert not scene.can_loop(None, path)
        field[0, 0] = 0.


@pytest.mark.parametrize("mode,display", [
    ("part", {"style": "invalid"}),
    ("motion", {"field": "Uz [mm]"}),
    ("mesh", {"plane": [[0, 0, 0], [0, 0, 0]]}),
    ("mesh", {"plane": [["x", 1, 1], [0, 0, 1]]}),
    ("setup", {"show_setup": 1}),
    ("results", {"labels": "true"}),
    ("results", {"scale": 1.e6 + 1}),
    ("results", {"field": ["Uz [mm]"]}),
    ("results", {"limits": [2., 1.]}),
    ("results", {"transparency": -1}),
    ("results", {"transparency": 101}),
    ("results", {"path": "/tmp/movie.mp4"}),
])
def test_movie_fields_checked_on_load(mode, display):
    path = CameraPath("test", "Camera", mode, keys=(Keyframe(0, CameraPose(), scale=1.),))
    with pytest.raises(ValueError):
        CameraPath.from_dict(dict(path.to_dict(), display=display))


def test_static_deformation_limits_match_view_controls():
    key = Keyframe(0, CameraPose(), scale=1.e6)
    for scale in (-1, 1.e6+1, float("inf"), True):
        with pytest.raises(ValueError):
            replace(key, scale=scale)
    path = CameraPath("a", "A", "results", keys=(key,), display=dict(
        scale=1.e6, transparency=0, edges=True, reference=True, field="σyy [MPa]",
        limits=(-70., 70.), plane=((5, 0, 4), (0, 1, 0))))
    assert CameraPath.from_dict(path.to_dict()) == path


def test_manual_capture_preserves_saved_result_warning_without_controls(app, monkeypatch):
    view = SimpleNamespace(width=lambda: 560, height=lambda: 240, children=lambda: [],
                           render_window=SimpleNamespace(GetSize=lambda: (560, 240)),
                           image=np.zeros((240, 560, 3), dtype=np.uint8))
    displayed = SimpleNamespace(mode="results", controls=SimpleNamespace(scale=SimpleNamespace(value=lambda: 20)))
    w = SimpleNamespace(viewport=view, active_simulation=SimpleNamespace(scene=displayed))
    labels = []
    monkeypatch.setattr(scene, "_badge", lambda painter, text: labels.append(text))
    for status in ("Up to date", "Out of date", "Missing Part"):
        displayed.result_status = status
        scene.manual_frame(w)
        scene.manual_frame(w, include_controls=True)
    assert labels == ["Deformation ×20", "Deformation ×20  ·  Out of date  ·  Last successful run",
                      "Deformation ×20  ·  Missing Part  ·  Last successful run"]
