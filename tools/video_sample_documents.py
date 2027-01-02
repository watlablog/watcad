"""Check the V01 camera studies, or regenerate just those three files with --write."""
import argparse
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid5

from watcad.samples import BEAM_CAMERA, CRANK_CAMERA, FAN_CAMERA
from watcad.sim.pair import open_sim, stage_sim
from watcad.video.recording import make_timeline
from watcad.video.tree import status

from video_samples import beam_path, sample_scene


def lesson(name):
    window, first = sample_scene(name)
    if window.active_motion:
        doc = window.active_motion.doc
        source = window.active_product.history.session.path
        if name == "fan":
            paths = [replace(first, name="Fan spin"),
                     replace(first, name="Fan real time", speed=1., fps=50)]
        else:
            paths = [replace(first, name="Piston travel")]
    else:
        doc = window.active_simulation.doc
        source = doc.part.path
        paths = [replace(first, name="Beam setup"),
                 replace(beam_path("mesh", doc.active), name="Beam mesh"),
                 replace(beam_path("beam", doc.active), name="Beam deflection")]
        doc.view["mode"] = "setup"
    # Keep each lesson's identity stable across rebuilds of the same source.
    uid = uuid5(UUID(doc.document_id), "V01")
    doc.commit_camera_paths(tuple(replace(p, id=str(uuid5(uid, p.name))) for p in paths))
    camera = first.to_dict()["keys"][0]["camera"]
    if name == "setup":
        # Leave room for the tree beside the fixed-end label in the live
        # workspace. The MP4 paths still use the entire 16:9 viewport.
        camera["parallel_scale"] = 96.
        for point in ("position", "focal_point"):
            camera[point][0] -= 18.
    doc.view["camera"] = camera
    return window, doc, source, str(uid)


def check(path, window, doc, source, uid):
    saved, link = open_sim(path)
    if (saved.document_id != uid or saved.source != doc.source or link != source
            or saved.view != doc.view or saved.camera_paths != doc.camera_paths):
        raise ValueError(f"Unexpected simulation reference, view or camera paths in {path.name}.")
    if window.active_motion:
        saved.bind(window.active_motion.source)
        window.active_motion.doc = saved
        window.active_motion.session = saved.session
    else:
        saved.bind(doc.part.history)
        window.active_simulation.doc = saved
    for camera in saved.camera_paths:
        if error := status(saved, camera):
            raise ValueError(f"{camera.name}: {error}")
        timeline = make_timeline(window, camera)
        for frame in range(camera.frames):
            timeline.frame(frame)
        print(f"{camera.name}: {camera.frames} frames at {camera.fps} fps")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace the bundled V01 studies")
    args = parser.parse_args()
    staged = {}
    with ExitStack() as stack:
        for sample, name in ((FAN_CAMERA, "fan"), (CRANK_CAMERA, "crank"), (BEAM_CAMERA, "setup")):
            window, doc, source, uid = lesson(name)
            target = sample.path
            if args.write:
                if target.resolve() == doc.path or target.parent != source.parent:
                    raise ValueError(f"Invalid camera study destination: {target}")
                # Relative references must still resolve after the final rename.
                tmp = stack.enter_context(NamedTemporaryFile(dir=target.parent, suffix=".watSim",
                                                             delete_on_close=False))
                tmp.close()
                staged[target] = Path(tmp.name)
                target = staged[target]
                stage_sim(target, doc, source, doc.source, uid)
            check(target, window, doc, source, uid)
        for final, temp in staged.items():
            temp.chmod(0o644)
            temp.replace(final)


if __name__ == "__main__":
    main()
