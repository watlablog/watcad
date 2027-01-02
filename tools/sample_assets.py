"""Capture the sample browser, README and card previews from the WATCAD renderer."""

import argparse
from pathlib import Path
import time

import numpy as np
from PySide6.QtCore import QLocale, QRect, QSize
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea

from watcad.chrome import tool_icon
from watcad.samples import BEAM_CAMERA, BEAM_SIMULATION, PARTS, PRODUCTS, STATIC_SIMULATIONS, UTILITIES
from watcad.sampleui import SampleGallery
from watcad.sim.icons import sim_icon
from watcad.ui import ViewerWindow

ASSETS = Path(__file__).resolve().parents[1] / "docs/assets"


def ready(w):
    deadline = time.monotonic() + 90
    while w.busy or w.files.active:
        if time.monotonic() > deadline:
            raise TimeoutError(w.statusBar().currentMessage())
        QTest.qWait(15)
    QTest.qWait(180)
    if w.rebuild_warning.error:
        raise ValueError(w.statusBar().currentMessage())


def thumbnail(view, item):
    view.renderer.axes_widget.SetEnabled(0)
    for actor in view.datums.values():
        actor.visibility = False
    view.preselection.clear()
    if item == PARTS[1]:
        view.set_background("#47617e", top="#708da7")
    # Size the orthographic frame from actual mesh vertices. A long screw needs
    # a different amount of space than a flat plate at the same viewing angle.
    camera = view.camera
    if item in STATIC_SIMULATIONS:
        view.remove_scalar_bar(render=False)
        plot = view.sim_scene.plot
        if item == BEAM_SIMULATION:
            view.camera_position = ((255, -420, 145), (100, 10, 5), (0, 0, 1))
            plot.redraw(48., True, False)
        else:
            # Keep the plate's saved view, with the bore and stress field unobscured.
            plot.redraw(1., False, False)
        points = np.vstack((plot.xyz, plot.surface.points))
    else:
        points = np.asarray(view.surface.points)
    forward = np.array(camera.direction)
    right = np.cross(forward, camera.up)
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    if item in (PARTS[3], PARTS[5]):
        camera.roll = -20 if item == PARTS[3] else -58
        right = np.cross(forward, camera.up)
        right /= np.linalg.norm(right)
        up = np.cross(right, forward)
    bounds = (points - camera.focal_point) @ np.column_stack((right, up))
    dx, dy = (bounds.max(axis=0) + bounds.min(axis=0)) / 2
    shift = dx * right + dy * up
    eye = np.array(camera.position) + shift
    camera.focal_point = np.array(camera.focal_point) + shift
    camera.position = eye
    width, height = np.ptp(bounds, axis=0)
    ratio = view.width() / view.height()
    target = 2.65 if item in PRODUCTS else 2.3
    camera.parallel_scale = max(height, width / min(target, ratio)) * .60 * max(1, target / ratio)
    view.render()
    view.screenshot(str(item.thumbnail), return_img=False)
    print(item.thumbnail.name, flush=True)


def camera_previews(w):
    """Render a frame from each saved path, with no new calculation or encoding."""
    from watcad.video.recording import make_timeline
    from watcad.video.scene import VideoScene, manual_frame

    destination = ASSETS / "tutorials/video"
    w.resize(1160, 750)
    for sample in UTILITIES:
        w.files.open_paths([sample.path])
        ready(w)
        paths = w.video.doc.camera_paths
        path = paths[-1] if sample == BEAM_CAMERA else paths[0]
        if sample == BEAM_CAMERA:
            assert manual_frame(w, include_controls=True).save(str(destination / "camera-tree.png"))
        scene = VideoScene(w, path)
        try:
            scene.start()
            index = round(path.frames * (.88 if sample == BEAM_CAMERA else .73))
            scene.seek(*make_timeline(w, path).frame(index))
            assert scene.frame(792, 330).save(str(sample.thumbnail))
        finally:
            scene.restore()
        w.close_action.trigger()
        ready(w)

    w.samples_action.trigger()
    QTest.qWait(180)
    gallery = w.findChild(SampleGallery)
    grid = gallery.findChild(QScrollArea).widget()
    top = next(label.y() for label in grid.findChildren(QLabel, "heading") if label.text() == "Markdown") - 12
    area = QRect(0, top, grid.width(), grid.height()-top)
    assert grid.grab(area).save(str(destination / "utilities.png"))
    gallery.reject()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--simulation-only", action="store_true",
                        help="Update the static analysis thumbnails and the gallery screenshot only.")
    subset.add_argument("--kirsch-only", action="store_true",
                        help="Update the Kirsch cards and the gallery screenshot only.")
    subset.add_argument("--utilities-only", action="store_true",
                        help="Update the camera examples and V01 screenshots only.")
    args = parser.parse_args()
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
    app = QApplication(["WATCAD"])
    app.setApplicationName("WATCAD")
    if not args.kirsch_only and not args.utilities_only:
        section = sim_icon("section")
        assert section.pixmap(max(section.availableSizes(), key=QSize.width), 1.0).save(
            str(ASSETS / "icons/section-view.png"))
    if not args.simulation_only and not args.kirsch_only and not args.utilities_only:
        icon = tool_icon("CircularPattern")
        size = max(icon.availableSizes(), key=QSize.width)
        assert icon.pixmap(size, 1.0).save(str(ASSETS / "icons/circularpattern.png"))
    w = ViewerWindow()
    w.show()
    try:
        if args.utilities_only:
            return camera_previews(w)
        # Python Scripts and Markdown cards illustrate the saved output, not a 3D viewport.
        # Mechanism cards are generated alongside the kinematics examples.
        items = STATIC_SIMULATIONS if args.simulation_only else (*PARTS, *PRODUCTS, *STATIC_SIMULATIONS)
        if args.kirsch_only:
            items = [item for item in items if item.title.startswith("Kirsch Plate")]
        for item in items:
            w.resize(1160, 750)
            w.files.open_paths([item.path])
            ready(w)
            assert w.history
            if item == PRODUCTS[0]:
                assert w.grab().save(str(ASSETS / "screenshots/cooling-fan.jpg"), quality=94)
            w.resize(720, 414 if item in PRODUCTS else 452)
            QTest.qWait(150)
            thumbnail(w.viewport, item)
            w.close_action.trigger()
            ready(w)
        w.samples_action.trigger()
        QTest.qWait(180)
        gallery = w.findChild(SampleGallery)
        grid = gallery.findChild(QScrollArea).widget()
        assert grid.grab().save(str(ASSETS / "screenshots/samples.png"))
        gallery.reject()
    finally:
        w.confirm_discard = lambda: True
        w.files.confirm_modified = lambda keys: []
        w.close()
        app.processEvents()


if __name__ == "__main__":
    main()
