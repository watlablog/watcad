"""Build the V01 Fan Overview example from the completed, stationary assembly."""
from dataclasses import asdict, replace
from uuid import uuid4

from watcad import productfile
from watcad.samples import OVERVIEW_CAMERA, PRODUCTS
from watcad.video.model import CameraPath, CameraPose, Keyframe


def generate():
    source = PRODUCTS[0].path
    target = OVERVIEW_CAMERA.path
    if target == source or target.parent != source.parent:
        raise ValueError("Keep the overview next to the original assembly and its Parts.")
    history, view = productfile.read_product(source)
    # The orbit pivots on the hub's front cap. Leave room for the mounting
    # bracket, which reaches its largest projected height near the end.
    start = CameraPose((15, -210, 102), (0, -14, 43), (0, 0, 1), 74, (0, -21.5, 46))
    close = replace(start, parallel_scale=62)
    keys = (Keyframe(0., start), Keyframe(2., close, "Hold"),
            Keyframe(3., close, "Orbit", axis=(0, 0, 1), angle=60.))
    path = CameraPath(str(uuid4()), "Fan overview", "product", keys,
                      duration=5., fps=30, display={"style": view["style"]})
    history.commit_camera_paths((path,))
    view["camera"] = asdict(start)
    previous = productfile.read_product(target)[0].session.stamp if target.exists() else None
    productfile.save_candidate(history, target, view, previous)
    target.chmod(0o644)
    print(target.name, "·", path.name, "·", path.frames, "frames")


if __name__ == "__main__":
    generate()
