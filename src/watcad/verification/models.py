"""Editable sample geometry and public Simulation inputs for verification."""
from dataclasses import replace
from math import isclose, pi
from pathlib import Path

import numpy as np

from .. import materials, partfile, sketch
from ..document import History, PartDocument, evaluate
from ..samples import ROOT
from ..sim import StaticStudy, load_part
from .analytical import Cantilever, Kirsch

BASICS = ROOT / "basics"
BEAM = BASICS / "Cantilever Beam.watPart"
PLATES = {False: BASICS / "KirschPlate.watPart", True: BASICS / "KirschPlateQuarter.watPart"}


def build_plate(folder, quarter, ref=Kirsch()):
    """Native history, with the hole centred on the origin at mid-thickness."""
    path = Path(folder) / PLATES[quarter].name
    doc = PartDocument(path.stem)
    doc.material = materials.Material("Elastic steel · 210 GPa", 7850., ref.modulus/1000, .3,
                                      "SS400", "Verification parameters · custom elastic constants")
    dx, dy, dz = ref.length/2, ref.width/2, ref.thickness/2
    plane = doc.add_geometry("Plane", method="offset", plane={"plane": "XY"}, offset=-dz)

    def profile():
        s = doc.add_sketch({"geometry": plane["id"]}, [])
        s.update(version=2, points={}, constraints=[], next=1)
        return s
    base = profile()
    sketch.add_rectangle(base, (0., 0.) if quarter else (-dx, -dy), (dx, dy), dimensions=True)
    doc.add_feature("Pad", base["id"], length=ref.thickness)
    hole = profile()
    circle = sketch.add_circle(hole, (0., 0.), ref.radius)
    sketch.add_constraint(hole, "diameter", [circle], 2*ref.radius)
    doc.add_feature("Pocket", hole["id"], reverse=True, through_all=True)
    snap = evaluate(doc)
    volume = (ref.length*ref.width-pi*ref.radius**2)*ref.thickness / (4 if quarter else 1)
    if not snap["metrics"]["valid"] or not isclose(snap["metrics"]["volume"], volume, rel_tol=1e-6):
        raise ValueError("Check the through hole and dimensions of the plate.")
    history = History(doc, snap)
    history.define_work_object("body", 0)
    view = camera(quarter, ref)
    view.update(style="edges", active_body=0, work_kind="body", hidden_bodies=[],
                hidden_planes=["XY", "YZ", "ZX"], visible_sketches=[],
                hidden_geometry=[g["id"] for g in (*doc.geometry_groups, *doc.geometry_features)])
    partfile.save_candidate(history, path, view, None)
    return path


def camera(quarter, ref=Kirsch()):
    center = [ref.length/4, ref.width/4, 0.] if quarter else [0., 0., 0.]
    return dict(position=[center[0]+50., center[1]-120., 320.], focal_point=center,
                rotation_center=center, parallel_scale=44. if quarter else 88., up=[0., 1., 0.])


def _face(part, axis, position):
    face, = [f for f in part.faces if f.kind == "plane" and abs(f.normal[axis]) > .999999
             and abs(f.center_mm[axis]-position) < 1.e-6]
    return face


def _edges(part, predicate):
    return [f"E{i+1}" for i, edge in enumerate(part.snapshot["bodies"][0]["measure_items"]["edge"])
            if predicate(edge)]


def beam(part=None, *, order=2, size=5., divisions=None):
    part = part or load_part(BEAM)
    ref = Cantilever()
    expected = [[0., 0., 0.], [ref.length, ref.width, ref.height]]
    if (not np.allclose(part.snapshot["bodies"][0]["metrics"]["bounds"], expected, atol=1.e-6, rtol=0.)
            or not isclose(part.material.young_modulus_gpa*1000, ref.modulus)
            or not isclose(part.material.poisson_ratio, .30)):
        raise ValueError("Restore the original cantilever geometry and material before verification.")
    study = StaticStudy(part, "Cantilever")
    study.set_mesh(size, order)
    study.clamp(_face(part, 0, 0.))
    study.force(_face(part, 0, ref.length), [0., 0., -ref.force])
    if divisions is not None:
        edges = _edges(part, lambda e: abs(np.ptp(e["points"], axis=0)[2]-ref.height)<1.e-6)
        study.mesh.edge_distribution(edges, divisions, name="Beam height", priority="distribution")
    return study


def plate(part, quarter, *, exact=False, order=2, size=4., divisions=32, ref=Kirsch(),
          poisson=.3, geometry="curved"):
    if exact and not quarter:
        raise ValueError("The Exact BC benchmark uses the quarter plate.")
    if divisions % 4 or divisions < 8:
        raise ValueError("Use a multiple of four, at least eight, for the full circumference.")
    override = None
    if exact or poisson != part.material.poisson_ratio:
        override = replace(part.material, name="Elastic · plane stress extension" if exact else "Elastic",
                           poisson_ratio=0. if exact else poisson)
    study = StaticStudy(part, "Kirsch · Exact BC" if exact else "Kirsch · Finite", material=override)
    study.mesh.set_global(size_mm=size, order=order, geometry=geometry if order == 2 else "straight")
    dx, dy, z = ref.length/2, ref.width/2, -ref.thickness/2
    expected = [[0. if quarter else -dx, 0. if quarter else -dy, z], [dx, dy, -z]]
    metrics = part.snapshot["bodies"][0]["metrics"]
    volume = (ref.length*ref.width-pi*ref.radius**2)*ref.thickness / (4 if quarter else 1)
    if (not np.allclose(metrics["bounds"], expected, atol=1.e-6, rtol=0.)
            or not isclose(metrics["volume"], volume, rel_tol=1.e-6)
            or not isclose(part.material.young_modulus_gpa*1000, ref.modulus)):
        raise ValueError("Restore the original plate geometry and material before verification.")
    if quarter:
        study.displacement(_face(part, 0, 0.), [0., None, None])
        study.displacement(_face(part, 1, 0.), [None, 0., None])
        study.vertex_displacement((dx, dy, z), [None, None, 0.])
        arcs = _edges(part, lambda e: e["kind"] == "arc")
        if len(arcs) != 2:
            raise ValueError("Expected two quarter arcs on the bore.")
        study.mesh.edge_distribution(arcs, divisions//4, priority="distribution", name="Quarter rims")
        # Keep the adjacent straight edges resolved at the ends of the arc.
        # Their first chord otherwise remains several mm long even at N=128.
        near = [f"P{i+1}" for i, (x, y, _) in enumerate(part.snapshot["mesh"]["corner_points"])
                if abs(np.hypot(x, y)-ref.radius) < 1.e-6]
        study.mesh.local_refinement(near, level=4, distance_mm=10., name="Rim endpoints")
        sides = _edges(part, lambda e: e["kind"] == "line" and
                       abs(np.hypot(*e["points"][0][:2])-ref.radius) < 1.e-6 and
                       np.ptp(e["points"], axis=0)[2] > 0)
        study.mesh.edge_distribution(sides, max(1, round(ref.thickness)), priority="distribution",
                                     name="Through thickness")
    else:
        # Six independent constraints remove just the rigid-body motion.
        study.vertex_displacement((-dx, -dy, z), [0., 0., 0.])
        study.vertex_displacement((dx, -dy, z), [None, 0., 0.])
        study.vertex_displacement((-dx, dy, z), [None, None, 0.])
        wall, = [f for f in part.faces if f.kind == "cylinder"]
        study.mesh.hole_distribution(wall, divisions, axial_size_mm=1., priority="distribution")
    if exact:
        study.traction([_face(part, 0, dx), _face(part, 1, dy)], ref.traction())
    else:
        force = ref.nominal*ref.width*ref.thickness
        study.force(_face(part, 0, dx), [force/2 if quarter else force, 0., 0.])
        if not quarter:
            study.force(_face(part, 0, -dx), [-force, 0., 0.])
    return study
