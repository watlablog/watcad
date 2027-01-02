"""Render short video checks from the shipped studies, without solving or editing them."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from watcad.measurecache import MeasureCache
from watcad.partfile import load_history
from watcad.productlinks import Catalog, ReadComponents
from watcad.productscene import ProductScene
from watcad.samples import BEAM_SIMULATION, INCLINED_FAN, SLIDER_CRANK
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.pair import open_sim
from watcad.video.model import CameraPose, Keyframe, CameraPath

SAMPLES = ("fan", "crank", "setup", "mesh", "beam")


def sample_scene(name):
    """Return the same loaded model and path interface as the movie dialog."""
    w = SimpleNamespace(active_product=None, active_motion=None, active_simulation=None)
    if name in ("fan", "crank"):
        sample = INCLINED_FAN if name == "fan" else SLIDER_CRANK
        doc, product = open_sim(sample.path)
        loaded, failed = ReadComponents([product]).run(MeasureCache())
        if failed:
            raise ValueError(f"Could not open {sample.title}. {failed}")
        history = loaded.pop(str(product)).history
        catalog = Catalog()
        catalog.accept(loaded, failed)
        resolved = catalog.resolve(history.document, history.session.document_id)
        scene = ProductScene(history.document, resolved)
        ws = w.active_product = SimpleNamespace(scene=scene, history=history, resolved=resolved,
                                              stale=False, errors={})
        source = ProductSource.from_workspace(ws)
        doc.bind(source)
        w.active_motion = SimpleNamespace(doc=doc, ws=ws, source=source, session=doc.session)
        if name == "fan":
            a = CameraPose((97, 81, 158), (10, 16, -33), (0, 1, 0), 68, (10, 20, -30))
            b = CameraPose((3, 138, 127), (10, 20, -30), (0, 1, 0), 52, (10, 20, -30))
        else:
            # Frame the entire sweep, including the crank pin at its left dead centre.
            a = CameraPose((192, -315, 615), (118, 4, -17), (0, 1, 0), 122)
            b = CameraPose((81, -95, 615), (119, 5, -17), (0, 1, 0), 111)
        keys = (Keyframe(0., a), Keyframe(5., b))
        return w, CameraPath(name, sample.title, "motion", keys, case_id=doc.session.active_id,
                             speed=.6, loop=True, display={"style": "edges"})

    if name not in SAMPLES:
        raise ValueError(name)
    doc, part = open_sim(BEAM_SIMULATION.path)
    doc.bind(load_history(part)[0])
    w.active_simulation = SimpleNamespace(doc=doc)
    return w, beam_path(name, doc.cases[0])


def beam_path(name, case):
    """Share camera framing across the three videos and their editable example."""
    a = CameraPose((230, -370, 155), (100, 10, -6), (0, 0, 1), 74)
    b = CameraPose((125, -340, 42), (104, 10, -12), (0, 0, 1), 64)
    mode = "results" if name == "beam" else name
    keys = (Keyframe(0., a), Keyframe(5., b))
    display = {"show_setup": True, "labels": mode == "setup"}
    if mode == "results":
        keys = (Keyframe(0., a, scale=0.), Keyframe(4., b, scale=20.))
        display = {"field": "Uz [mm]", "reference": True, "scale": 20.}
    return CameraPath(name, BEAM_SIMULATION.title, mode, keys, case_id=case["id"],
                      mesh_id=case["mesh_id"] if mode != "setup" else "", display=display)


def main():
    import argparse
    from PySide6.QtWidgets import QApplication
    from watcad.video.recording import Recording

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", choices=SAMPLES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--codec", choices=("H.264", "MPEG-4"), default="H.264")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output path.")
    app = QApplication([])
    w, path = sample_scene(args.sample)
    job = Recording(w, app, replace(path, width=args.width, height=args.height, codec=args.codec))

    def finished(message, failed):
        print(message)
        app.exit(int(failed))

    from PySide6.QtCore import QTimer
    job.done.connect(finished)
    QTimer.singleShot(0, lambda: job.start(args.output))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
