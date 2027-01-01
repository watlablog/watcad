"""Render gallery cards and joint location diagrams from the actual solved samples.

Pure software rendering with WATCAD's orthographic depth buffer. No Qt window.
"""
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgb
from matplotlib.figure import Figure
import numpy as np

from watcad.productscene import ProductScene
from watcad.rendering import rasterize_view
from watcad.samples import INCLINED_FAN, MECHANISMS
from watcad.sim.pair import open_sim

from mechanism_samples import read_assembly


OUTPUT = Path(__file__).resolve().parents[1] / "docs/assets/tutorials/kinematics"


def render(sample):
    doc, product = open_sim(sample.path)
    h, _, resolved = read_assembly(product)
    scene = ProductScene(h.document, resolved)
    mesh = scene.snapshot["mesh"]
    result = doc.session.active.last_result
    camera = doc.view["camera"]
    eye = np.subtract(camera["position"], camera["focal_point"], dtype=float)
    eye /= np.linalg.norm(eye)
    right = np.cross(camera["up"], eye)
    right /= np.linalg.norm(right)
    basis = np.column_stack((right, np.cross(eye, right), eye))
    points = np.asarray(mesh["points"]) @ basis[:, :2]
    center = (points.min(axis=0) + points.max(axis=0)) / 2
    span = np.ptp(points, axis=0)
    normals = np.asarray(mesh["face_normals"]) @ basis
    palette = np.array([to_rgb(scene.styles["body", i]["color"]) for i in scene.snapshot["bodies"]])
    owner = np.asarray([f["body_id"] for f in scene.snapshot["faces"]])[mesh["triangle_face_ids"]]
    colors = palette[owner] * (.53 + .55 * np.maximum(0, normals @ [-.34, .55, .76]))[:, None]
    colors = np.clip(colors + .07 * normals[:, 2:3]**6, 0, 1)
    # Allow for the changing width of the three-column gallery.
    ratio = 2.2
    height = max(span[0]/1.85, span[1]) * 1.18
    size = height * np.array([ratio, 1.])
    lo, hi = center - size/2, center + size/2
    background = np.linspace(to_rgb("#083247"), to_rgb("#356a82"), 860)[:, None, :]
    pixels = rasterize_view(mesh, 1892, basis, lo, hi, colors, background=background)
    fig = Figure(figsize=(11, 5))
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes([0., 0., 1., 1.])
    ax.set_axis_off()
    ax.imshow(pixels, extent=(lo[0], hi[0], lo[1], hi[1]), origin="lower", interpolation="lanczos")
    ax.set_autoscale_on(False)
    fig.set_dpi(70)
    canvas.print_png(sample.thumbnail)

    def project(xyz):
        return (np.asarray(xyz) * 1e3) @ basis[:, :2]

    def label(point, text, offset):
        xy = project(point)
        ax.plot(*xy, "o", color="#ffbd45", mec="#ffffff", ms=6, mew=1.2)
        ax.annotate(text, xy, xytext=offset, textcoords="offset points", color="white",
                    fontsize=13, fontweight="bold", ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=.4", fc="#0a2638", ec="white", lw=1),
                    arrowprops=dict(arrowstyle="-", color="white", lw=1.5, shrinkB=4))

    if sample == INCLINED_FAN:
        tip = result.marker("Tip").position
        ax.plot(*project(tip[:51]).T, "--", color="#ffe083", lw=1.4)
        label(result.body("Impeller.1").position[0], "Spin", (-181, -64))
        label(tip[0], "Tip", (99, 64))
    else:
        label(result.marker("Spin.A").position[0], "O", (-60, -72))
        label(result.marker("Pin B.A").position[0], "B", (64, 36))
        label(result.marker("Pin C.B").position[0], "C", (25, 92))
    fig.set_dpi(150)
    canvas.print_png(OUTPUT / (sample.title.lower().replace(" ", "-") + ".png"))


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for item in MECHANISMS:
        render(item)
        print(item.title, flush=True)
