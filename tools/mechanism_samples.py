"""Build the two solved kinematics lessons using only the regular CAD and solver APIs.

Run with .venv/bin/python tools/mechanism_samples.py. The standard fan and the
slider_crank.py Product are inputs. Existing parts are never regenerated here.
"""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import numpy as np

from watcad import productfile
from watcad.assembly import capture_lock, compose, inverse, solve_product
from watcad.measurecache import MeasureCache
from watcad.productlinks import Catalog, ReadComponents
from watcad.samples import INCLINED_FAN, MECHANISMS, PRODUCTS
from watcad.sim.mechanism.document import MotionDocument
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.pair import open_sim, stage_sim

from slider_crank import RADIUS, journal


def read_assembly(path):
    loaded, failed = ReadComponents([path]).run(MeasureCache())
    if failed:
        raise ValueError(failed)
    root = loaded.pop(str(path))
    catalog = Catalog()
    catalog.accept(loaded, failed)
    h = root.history
    return h, root.view, catalog.resolve(h.document, h.session.document_id)


def incline(folder):
    """Rigidly rotate even the base lock, leaving every mounting mate intact."""
    h, view, resolved = read_assembly(folder / PRODUCTS[0].path.name)
    doc = h.draft()
    rotor = next(n for n in doc.nodes if n["name"] == "Impeller.1")
    # Local X is world X. The right-handed rotor Z is world (0, 3/5, 4/5).
    target = [10., 20., -30., -1 / np.sqrt(10), 0., 0., 3 / np.sqrt(10)]
    turn = compose(target, inverse(rotor["pose"]))
    for node in doc.nodes:
        node["pose"] = compose(turn, node["pose"])
    for constraint in doc.constraints:
        capture_lock(doc, constraint)
    doc.name = INCLINED_FAN.title
    solved, warnings, dof = solve_product(doc, resolved.parts)
    if warnings or dof != {n["id"]: int(n is rotor) for n in doc.nodes}:
        raise ValueError((warnings, dof))
    h.commit(solved)
    view["camera"] = dict(position=[97., 81., 158.], focal_point=[10., 16., -33.],
                          rotation_center=target[:3], parallel_scale=68., up=[0., 1., 0.])
    productfile.save_candidate(h, folder / INCLINED_FAN.path.with_suffix(".watProduct").name, view)


def solve(path, fan):
    product = path.with_suffix(".watProduct")
    history, view, resolved = read_assembly(product)
    source = ProductSource(history.document, resolved, history.session.document_id)
    doc = MotionDocument.create(history, source)
    doc.view["camera"] = view["camera"]
    occurrences = {o.name: o for o in source.occurrences.values()}
    bodies = ["Impeller.1"] if fan else ["Crank.1", "Rod.1", "Piston.1"]
    model = source.model(instance_ids=[occurrences[name].instance_id for name in bodies])
    bindings = {}

    def hinge(name, parent, child, owner, y, radius):
        node = occurrences[owner].node
        pick = source.pick(journal(resolved.parts, node, 0., y, radius))
        axis = (0., .6, .8) if fan else (0., 0., 1.)
        np.testing.assert_allclose(pick.axis, axis, atol=1e-12)
        joint = model.revolute(name, parent, child, **pick.frame())
        bindings[joint.a if owner == parent else joint.b] = pick

    if fan:
        hinge("Spin", model.ground, "Impeller.1", "Impeller.1", 0., 13.5)
        model.add_marker("Tip", "Impeller.1", position_m=(.030, 0., 0.))
    else:
        hinge("Spin", model.ground, "Crank.1", "Crank.1", 0., 18.)
        hinge("Pin B", "Crank.1", "Rod.1", "Crank.1", RADIUS, 7.5)
        hinge("Pin C", "Rod.1", "Piston.1", "Piston.1", 0., 7.5)
        model.prismatic("Slide", model.ground, "Piston.1", axis=(1., 0., 0.))

    session = doc.session
    uid = session.add_study(model).id
    with session.edit_model(model) as draft:
        session.bindings(draft).update(bindings)
    with session.edit_study(uid) as case:
        case.drive("Spin", rz=-120 if fan else 60)
        case.time(end_s=1., output_step_s=.01, max_step_s=.005)
    session.solve(uid)
    stage_sim(path, doc, product, doc.source, doc.document_id)
    restored, link = open_sim(path)
    restored.bind(source)
    if link != product or restored.session.status(uid) != "Up to date":
        raise ValueError("The saved solution does not match the sample assembly.")
    print(path.name, "·", len(restored.session.active.last_result.time), "samples", flush=True)


def generate(sample):
    fan = sample == INCLINED_FAN
    parent = sample.path.parent
    original = PRODUCTS[0].path if fan else sample.path.with_suffix(".watProduct")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for part in parent.glob("*.watPart"):
            shutil.copyfile(part, folder / part.name)
        shutil.copyfile(original, folder / original.name)
        if fan:
            incline(folder)
        path = folder / sample.path.name
        solve(path, fan)
        if fan:
            shutil.copyfile(path.with_suffix(".watProduct"), sample.path.with_suffix(".watProduct"))
        shutil.copyfile(path, sample.path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=[s.title for s in MECHANISMS])
    args = parser.parse_args()
    for sample in MECHANISMS:
        if not args.only or args.only == sample.title:
            generate(sample)
