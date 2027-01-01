"""Build the editable, one-DOF slider-crank Product used by the motion lesson.

Run with .venv/bin/python tools/slider_crank.py. Regenerate the companion
simulation afterwards, since a new assembly receives new document IDs.
Dimensions are in mm. World XY is the plane of motion, with pin axes along Z.
"""
from math import asin, cos, isclose, pi, sin, sqrt
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import numpy as np

from watcad import productfile, sketch
from watcad.assembly import IDENTITY, solve_product
from watcad.assemblyrefs import make_target, resolve_target
from watcad.document import PartDocument
from watcad.product import ProductHistory

from fan_samples import (GRAPHITE, SILVER, TEAL, camera, circle, offset, pad,
                         polygon, save_part, sketch_on)


OUTPUT = Path(__file__).resolve().parents[1] / "src/watcad/assets/samples/motion"
RADIUS, LENGTH = 50., 200.
PISTON_X = sqrt(LENGTH**2 - RADIUS**2)
VIEW = camera([192, -315, 615], [111, 4, -17], 109)


def plane(doc, z):
    return sketch_on(doc, offset(doc, "XY", z))


def plate(s, x1, x2, y1, y2, cut):
    return polygon(s, [(x1 + cut, y1), (x2 - cut, y1), (x2, y1 + cut),
                       (x2, y2 - cut), (x2 - cut, y2), (x1 + cut, y2),
                       (x1, y2 - cut), (x1, y1 + cut)])


def slot(s, x1, x2, radius):
    sketch.add_arc(s, (x1, 0), radius, pi/2, 3*pi/2)
    sketch.add_arc(s, (x2, 0), radius, -pi/2, pi/2)
    for y in (-radius, radius):
        sketch.add_line(s, (x1, y), (x2, y))
    return s


def guide():
    doc = PartDocument("Guide")
    # The arm passes over the pedestal; the rails start beyond its swept disk.
    s = plane(doc, -37)
    polygon(s, [(-30, -19), (-21, -28), (19, -28), (40, -16), (88, -16),
                (111, -39), (285, -39), (295, -29), (295, 29), (285, 39),
                (111, 39), (88, 16), (40, 16), (19, 28), (-21, 28), (-30, 19)])
    for x, y in [(-17, 16), (281, 16)]:
        for side in (-1, 1):
            circle(s, (x, side*y), 4)
    slot(s, 45, 84, 7)
    pad(doc, s, 9)
    s = plane(doc, -28)
    for sign in (-1, 1):
        plate(s, 113, 289, sign*29 - 6.75, sign*29 + 6.75, 3)
    pad(doc, s, 11.5)
    # Hollow fixed journal, with 0.2 mm radial clearance in the crank bore.
    pad(doc, circle(circle(plane(doc, -28), (0, 0), 8), (0, 0), 4), 12.25)
    return doc


def pin(doc, xy):
    pad(doc, circle(plane(doc, -15.75), xy, 7.5), 15.75)
    s = sketch_on(doc)
    polygon(s, [(xy[0] + 4*cos(i*pi/3), xy[1] + 4*sin(i*pi/3)) for i in range(6)])
    doc.add_feature("Pocket", s["id"], length=3.5)


def crank():
    doc = PartDocument("Crank")
    # Two circular ends joined along their common external tangents.
    s = plane(doc, -27)
    sketch.add_arc(s, (0, 0), 20, -pi, 0)
    sketch.add_arc(s, (0, RADIUS), 20, 0, pi)
    for sign in (-1, 1):
        sketch.add_line(s, (sign*20, 0), (sign*20, RADIUS))
    pad(doc, s, 9.25)
    s = circle(plane(doc, -17.75), (0, 0), 18)
    pad(doc, circle(s, (0, RADIUS), 13), 2.)
    s = circle(plane(doc, -15.75), (0, 0), 8.2)
    doc.add_feature("Pocket", s["id"], through_all=True)
    pin(doc, (0, RADIUS))
    return doc


def rod():
    doc = PartDocument("Rod")
    # A milled slot between two through bores. The 0.75 mm running gap
    # clears the crank even at the folded dead centre.
    s = plane(doc, -15)
    sketch.add_arc(s, (0, 0), 15, pi/2, 3*pi/2)
    sketch.add_arc(s, (LENGTH, 0), 15, -pi/2, pi/2)
    for sign in (-1, 1):
        points = [(0, 15), (9, 15), (24, 10), (LENGTH-24, 10), (LENGTH-9, 15), (LENGTH, 15)]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            sketch.add_line(s, (x1, sign*y1), (x2, sign*y2))
    for x in (0, LENGTH):
        circle(s, (x, 0), 7.7)
    slot(s, 25, LENGTH-25, 5)
    pad(doc, s, 12)
    return doc


def piston():
    doc = PartDocument("Piston")
    pad(doc, plate(plane(doc, -27), -29, 29, -22, 22, 5), 11.25)
    pin(doc, (0, 0))
    return doc


def journal(parts, node, x, y, radius):
    """Find a unique bearing surface by its design dimensions in Part space."""
    snapshot = parts[node, ()][1]
    matches = []
    for face in snapshot["faces"]:
        if face["planar"]:
            continue
        try:
            target = make_target(node, (), snapshot, "face", face["index"])
            surface = resolve_target(target, parts)
        except ValueError:
            # The impeller also has non-analytic faces close to the hub.
            continue
        if (surface["kind"] == "cylinder" and isclose(surface["radius"], radius)
                and np.allclose(surface["origin"][:2], [x, y])):
            matches.append(target)
    if len(matches) != 1:
        raise ValueError(f"Expected one journal at ({x}, {y}) with radius {radius}.")
    return matches[0]


def assemble(folder):
    history = ProductHistory()
    doc = history.draft()
    parts = {}

    def mount(build, color, view, xy=(0., 0.), angle=0.):
        model = save_part(folder, build, color, view)
        session = model.session
        node = doc.add_node("Part", path=session.path, document_id=session.document_id,
                            revision=session.model_revision,
                            pose=[*xy, 0., 0., 0., sin(angle/2), cos(angle/2)])["id"]
        parts[node, ()] = (model.document, model.snapshot, IDENTITY)
        return node

    base = mount(guide, GRAPHITE, VIEW)
    arm = mount(crank, "#ec9437", camera([42, -31, 140], [0, 23, -13], 52))
    link = mount(rod, SILVER, camera([117, -103, 210], [100, 0, -9], 72),
                 (0., RADIUS), -asin(RADIUS/LENGTH))
    slide = mount(piston, TEAL, camera([34, -47, 97], [0, 0, -14], 39), (PISTON_X, 0.))
    doc.add_constraint("Fix", [{"node": base}], visible=False)
    for left, right, plane_name in [(base, arm, "XY"), (arm, link, "XY"),
                                    (link, slide, "XY"), (base, slide, "ZX")]:
        doc.add_constraint("Coincidence", [make_target(n, (), parts[n, ()][1], "plane", plane_name)
                                           for n in (left, right)], visible=False)
    for a, b in [((base, 0, 0, 8), (arm, 0, 0, 8.2)),
                 ((arm, 0, RADIUS, 7.5), (link, 0, 0, 7.7)),
                 ((slide, 0, 0, 7.5), (link, LENGTH, 0, 7.7))]:
        doc.add_constraint("Coincidence", [journal(parts, *a), journal(parts, *b)], visible=False)
    solved, warnings, dof = solve_product(doc, parts)
    if warnings or dof != {base: 0, arm: 1, link: 1, slide: 1}:
        raise ValueError((warnings, dof))
    history.commit(solved)
    return productfile.save_candidate(history, folder / "Slider Crank.watProduct",
                                      dict(camera=VIEW, style="edges"))


def generate(output=OUTPUT):
    with TemporaryDirectory() as work:
        folder = Path(work)
        assemble(folder)
        output.mkdir(parents=True, exist_ok=True)
        for path in folder.glob("*.wat*"):
            shutil.copyfile(path, output / path.name)


if __name__ == "__main__":
    generate()
