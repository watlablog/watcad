"""Build the editable fan sample with the same document operations as the UI.

Run from the repository with .venv/bin/python tools/fan_samples.py.
All distances are mm. The frame, impeller and screw share a local Z axis.
"""
from math import acos, atan2, cos, hypot, isclose, pi, radians, sin, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

import numpy as np

from watcad import partfile, productfile, sketch
from watcad.assembly import IDENTITY, solve_product
from watcad.assemblyrefs import make_target, resolve_target
from watcad.document import History, PartDocument, evaluate
from watcad.dressup import candidate
from watcad.product import ProductHistory


OUTPUT = Path(__file__).resolve().parents[1] / "src/watcad/assets/samples/fan"
MOUNTS = [(-35, 35), (35, 35), (35, -35), (-35, -35)]
AXIS = dict(kind="global", axis="Z")
SILVER, GRAPHITE, TEAL, TITANIUM = "#c7d4de", "#384c60", "#16bfb5", "#95a7b6"


def sketch_on(doc, support="XY"):
    if isinstance(support, str):
        support = {"plane": support}
    s = doc.add_sketch(support, [])
    s.update(version=2, points={}, constraints=[], next=1)
    return s


def offset(doc, plane, distance):
    p = doc.add_geometry("Plane", method="offset", plane={"plane": plane}, offset=distance)
    return {"geometry": p["id"]}


def polygon(s, points):
    for a, b in zip(points, points[1:] + points[:1]):
        sketch.add_line(s, a, b)
    return s


def circle(s, center, radius):
    ref = sketch.add_circle(s, center, radius)
    sketch.add_constraint(s, "diameter", [ref], radius * 2)
    return s


def pad(doc, s, length):
    return doc.add_feature("Pad", s["id"], length=length)


def turn(doc, points):
    s = polygon(sketch_on(doc, "ZX"), points)
    return doc.add_feature("Shaft", s["id"], axis_mode="H", axis_ref=AXIS)


def finish(doc, kind, centers, **params):
    snap = evaluate(doc)
    f = doc.add_dress_up(kind, **params)
    for index, edge in enumerate(snap["boundary_refs"]):
        if edge is None:
            continue
        center = (edge["center"] if edge["kind"] == "circle"
                  else np.mean(edge["points"], axis=0) if edge["kind"] == "line" else None)
        if center is not None and any(np.allclose(center, point) for point in centers):
            f["targets"].append(candidate(snap, f, "edge", index))
    if len(f["targets"]) != len(centers):
        raise ValueError(f"{doc.name} {kind} needs {len(centers)} unique edges")


def bracket():
    doc = PartDocument("Fan Bracket")
    # Bent 3 mm stock. The ZX mounting face is at Y=0 and its axis is 46 above the foot.
    s = sketch_on(doc, offset(doc, "YZ", -44))
    polygon(s, [(-44, 0), (3, 0), (3, 90), (0, 90), (0, 3), (-44, 3)])
    pad(doc, s, 88.)
    finish(doc, "EdgeFillet", [(x, 1.5, 90) for x in (-44, 44)] +
           [(x, -44, 1.5) for x in (-44, 44)], radius=5.)
    s = circle(sketch_on(doc, "ZX"), (46, 0), 37.)
    for x, z in MOUNTS:
        circle(s, (46 + z, x), 2.1)
    doc.add_feature("Pocket", s["id"], reverse=True, through_all=True)
    s = sketch_on(doc)
    for x in (-26., 26.):
        sketch.add_arc(s, (x - 5, -34), 3, pi / 2, 3 * pi / 2)
        sketch.add_arc(s, (x + 5, -34), 3, -pi / 2, pi / 2)
        for y in (-31, -37):
            sketch.add_line(s, (x - 5, y), (x + 5, y))
    doc.add_feature("Pocket", s["id"], reverse=True, length=5.)
    # Two reinforcing webs outside the frame.
    for x in (-43.5, 40.5):
        s = sketch_on(doc, offset(doc, "YZ", x))
        pad(doc, polygon(s, [(0, 3), (-29, 3), (0, 28)]), 3.)
    return doc


def screw():
    doc = PartDocument("Socket Screw")
    turn(doc, [(-28, 0), (-28, 1.6), (-27.6, 2), (0, 2), (0, 3.5),
               (3.8, 3.5), (3.8, 0)])
    finish(doc, "Chamfer", [(0, 0, 3.8)], length1=.35)
    s = sketch_on(doc, offset(doc, "XY", 3.8))
    polygon(s, [(sqrt(3) * cos(i * pi / 3), sqrt(3) * sin(i * pi / 3)) for i in range(6)])
    doc.add_feature("Pocket", s["id"], length=2.2)
    return doc


def flange(doc, support):
    s = sketch_on(doc, support)
    for i, xy in enumerate([(35, 35), (-35, 35), (-35, -35), (35, -35)]):
        sketch.add_arc(s, xy, 5, i * pi / 2, (i + 1) * pi / 2)
    for side in (-40, 40):
        sketch.add_line(s, (side, -35), (side, 35))
        sketch.add_line(s, (-35, side), (35, side))
    pad(doc, s, 3.)


def frame():
    doc = PartDocument("Fan Frame")
    # Building from the rear flange keeps the long housing wall cylindrical.
    flange(doc, "XY")
    pad(doc, circle(sketch_on(doc), (0, 0), 39), 22.)
    s = sketch_on(doc)
    for xy in MOUNTS:
        circle(s, xy, 4.5)
    pad(doc, s, 22.)
    flange(doc, offset(doc, "XY", 22))
    s = circle(sketch_on(doc), (0, 0), 37.)
    for xy in MOUNTS:
        circle(s, xy, 2.25)
    doc.add_feature("Pocket", s["id"], reverse=True, through_all=True)
    s = polygon(sketch_on(doc), [(5, -2), (37.5, 4), (37.5, 7), (5, 2)])
    arm = pad(doc, s, 3.)
    doc.add_pattern(arm["id"], AXIS, instances=4, mode="complete")
    pad(doc, circle(sketch_on(doc), (0, 0), 12), 6.)
    pad(doc, circle(sketch_on(doc), (0, 0), 3), 19.)
    lip = circle(sketch_on(doc, offset(doc, "XY", 25)), (0, 0), 38.)
    doc.add_feature("Pocket", lip["id"], length=1.)
    return doc


def blade(s, thickness):
    # The largest swept radius includes the outboard face of the tilted Pad.
    radius = sqrt(35**2 - thickness**2)
    low, high = radians(-14), radians(20)
    tip = sketch.add_arc(s, (0, 0), radius, low, high)
    sketch.add_constraint(s, "radius", [tip], radius)
    for sign, angle, rounding, endpoint in ((-1, low, 3., "start"), (1, high, 4., "end")):
        x, y = ((radius - rounding) * f(angle) for f in (cos, sin))
        a, b = 10., sign * 3.3
        # Tangent from the root to a blend circle internally tangent to the tip.
        tangent = atan2(b - y, a - x) + sign * 2 * pi - sign * acos(rounding / hypot(a - x, b - y))
        start, end = sorted([angle, tangent])
        blend = sketch.add_arc(s, (x, y), rounding, start, end)
        sketch.add_constraint(s, "coincident", [(endpoint, tip[1]),
                              ("end" if sign == -1 else "start", blend[1])])
        sketch.add_line(s, (a, b), (x + rounding * cos(tangent), y + rounding * sin(tangent)))
    sketch.add_line(s, (10, -3.3), (10, 3.3))


def impeller():
    doc = PartDocument("Impeller")
    # Recessed front cap, shoulder at -8 and 14 mm deep blind bore.
    shell = circle(sketch_on(doc, offset(doc, "XY", -8)), (0, 0), 13.5)
    circle(shell, (0, 0), 3.1)
    pad(doc, shell, 15.)
    turn(doc, [(6, 0), (7.5, 0), (7.5, 9), (8, 9.5), (8, 12), (7, 13.5), (7, 3.1), (6, 3.1)])
    plane = doc.add_geometry("Plane", method="angle", plane={"plane": "XY"},
                             axis={"global": "X"}, angle=30.)
    s = sketch_on(doc, {"geometry": plane["id"]})
    blade(s, 1.5)
    seed = pad(doc, s, 1.5)
    doc.add_pattern(seed["id"], AXIS, instances=7, mode="complete")
    return doc


def camera(position, target, scale, up=(0, 1, 0)):
    return dict(position=position, focal_point=target, rotation_center=target,
                parallel_scale=scale, up=list(up))


HERO = camera([85, -205, 108], [0, -14, 41], 62, up=(0, 0, 1))
MODELS = [
    (bracket, SILVER, HERO),
    (screw, TITANIUM, camera([60, -32, 31], [0, 0, -11], 17)),
    (impeller, TEAL, camera([29, 48, 95], [0, 0, 0], 42)),
    (frame, GRAPHITE, camera([63, 41, 135], [0, 0, 12.5], 55)),
]


def save_part(folder, build, color, view):
    doc = build()
    doc.appearance["body", 0] = {"color": color}
    snap = evaluate(doc)
    if not snap["metrics"]["valid"] or snap["metrics"]["solid_count"] != 1:
        raise ValueError(f"Invalid sample {doc.name}")
    h = History(doc, snap)
    h.define_work_object("body", 0)
    path = folder / (doc.name + ".watPart")
    state = dict(**view, style="edges", active_body=0, work_kind="body",
                 hidden_bodies=[], hidden_planes=["XY", "YZ", "ZX"], visible_sketches=[],
                 hidden_geometry=[g["id"] for g in (*doc.geometry_groups, *doc.geometry_features)])
    partfile.save_candidate(h, path, state, None)
    return partfile.load_history(path)[0]


def save_unit(folder, models):
    h = ProductHistory()
    doc = h.draft()
    parts = {}

    def mount(name, x=0, y=0, z=0):
        model = models[name]
        session = model.session
        # A quarter turn about X points local Z out of the bracket.
        pose = IDENTITY if name == "Fan Bracket" else [x, -z, 46 + y, sqrt(.5), 0., 0., sqrt(.5)]
        node = doc.add_node("Part", path=session.path, document_id=session.document_id,
                            revision=session.model_revision, pose=pose)["id"]
        parts[node, ()] = (model.document, model.snapshot, IDENTITY)
        return node

    def face(node, axis="Z", offset=0., *, radius=None, center=(0, 0)):
        # Resolve by design dimensions. No dependency on tessellation or face order.
        direction = "XYZ".index(axis)
        snap = parts[node, ()][1]
        matches = []
        for f in snap["faces"]:
            if f["planar"] != (radius is None):
                continue
            try:
                t = make_target(node, (), snap, "face", f["index"])
                g = resolve_target(t, parts)
            except ValueError:  # Non-analytic faces such as a chamfer cone.
                continue
            if not np.isclose(abs(g["direction"][direction]), 1.):
                continue
            if radius is not None:
                if (g["kind"] == "cylinder" and isclose(g["radius"], radius)
                        and np.allclose(np.delete(g["origin"], direction), center)):
                    matches.append(t)
            elif g["kind"] == "plane" and np.isclose(g["origin"][direction], offset):
                matches.append(t)
        if len(matches) != 1:
            raise ValueError(f"{doc.node(node)['name']} expected one mounting face at {axis}={offset}, R{radius}")
        return matches[0]

    def parallel(a, b):
        doc.add_constraint("Angle", [make_target(n, (), parts[n, ()][1], "plane", "YZ")
                                     for n in (a, b)], mode="parallel", visible=False)

    base = mount("Fan Bracket")
    shell = mount("Fan Frame")
    rotor = mount("Impeller", z=14)
    doc.add_constraint("Fix", [{"node": base}], visible=False)
    doc.add_constraint("Coincidence", [face(base, "Y", radius=37, center=(0, 46)),
                                       face(shell, radius=37)], visible=False)
    doc.add_constraint("Contact", [face(base, "Y"), face(shell)], visible=False)
    parallel(base, shell)

    doc.add_constraint("Coincidence", [face(shell, radius=3), face(rotor, radius=3.1)], visible=False)
    doc.add_constraint("Contact", [face(shell, offset=6), face(rotor, offset=-8)], visible=False)
    for x, y in MOUNTS:
        fastener = mount("Socket Screw", x, y, 25)
        doc.add_constraint("Coincidence", [face(shell, radius=2.25, center=(x, y)),
                                           face(fastener, radius=2)], visible=False)
        doc.add_constraint("Contact", [face(shell, offset=25), face(fastener)], visible=False)
        parallel(shell, fastener)
    solved, warnings, dof = solve_product(doc, parts)
    if warnings or dof != {n["id"]: int(n["id"] == rotor) for n in doc.nodes}:
        raise ValueError((warnings, dof))
    h.commit(solved)
    productfile.save_candidate(h, folder / "Cooling Fan Unit.watProduct",
                               dict(camera=HERO, style="edges"))


def generate():
    # Build together in isolation. All links are relative to the finished Product.
    with TemporaryDirectory() as work:
        folder = Path(work)
        parts = [save_part(folder, *model) for model in MODELS]
        save_unit(folder, {h.document.name: h for h in parts})
        OUTPUT.mkdir(parents=True, exist_ok=True)
        for path in folder.glob("*.wat*"):
            shutil.copyfile(path, OUTPUT / path.name)


if __name__ == "__main__":
    generate()
