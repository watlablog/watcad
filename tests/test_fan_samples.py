"""The shipped assembly is editable and the shaft is the only free motion."""

from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from watcad.assembly import compose, matrix, solve_product
from watcad.assemblyrefs import resolve_target
from watcad.document import evaluate
from watcad.measurecache import MeasureCache
from watcad.productlinks import Catalog, ReadComponents
from watcad.samples import ROOT


@pytest.fixture(scope="module")
def fan():
    path = ROOT / "fan" / "Cooling Fan Unit.watProduct"
    loaded, failed = ReadComponents([path]).run(MeasureCache())
    assert not failed
    unit = loaded.pop(str(path)).history
    assert {Path(name).stem for name in loaded} == {
        "Fan Bracket", "Fan Frame", "Impeller", "Socket Screw"}
    catalog = Catalog()
    catalog.accept(loaded, failed)
    resolved = catalog.resolve(unit.document, unit.session.document_id)
    assert not resolved.errors and not resolved.stale and len(resolved.visible) == 7
    for source in loaded.values():
        part = source.history
        metrics = part.snapshot["metrics"]
        assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
        assert part.hidden_planes == {"XY", "YZ", "ZX"}
        assert part.document.sketches and all(f["kind"] != "Result" for f in part.document.features)
    return unit.document, resolved.parts


def test_unit_is_solved_and_four_placements_share_one_fastener(fan):
    doc, parts = fan
    assert not doc.pending and doc.constraints == doc.applied
    assert not any(c["visible"] for c in doc.constraints)
    solved, warnings, dof = solve_product(doc, parts)
    assert not warnings and solved == doc
    assert {node["name"]: dof[node["id"]] for node in doc.nodes} == {
        "Fan Bracket.1": 0, "Fan Frame.1": 0, "Impeller.1": 1,
        **{f"Socket Screw.{i}": 0 for i in range(1, 5)}}
    screws = [n for n in doc.nodes if n["name"].startswith("Socket Screw.")]
    assert len({id(parts[n["id"], ()][1]) for n in screws}) == 1
    assert {tuple(n["pose"][:3]) for n in screws} == {
        (-35, -25, 81), (35, -25, 81), (-35, -25, 11), (35, -25, 11)}
    rotor = next(n for n in doc.nodes if n["name"] == "Impeller.1")
    rotation = [0, 0, 0, *Rotation.from_euler("z", 22, degrees=True).as_quat()]
    goal = compose(rotor["pose"], rotation)
    moved, warnings, _ = solve_product(doc, parts, applied=True, moved={rotor["id"]: goal})
    assert not warnings
    for node in moved.nodes:
        expected = goal if node["id"] == rotor["id"] else doc.node(node["id"])["pose"]
        assert matrix(node["pose"]) == pytest.approx(matrix(expected), abs=1.e-6)


@pytest.mark.parametrize("count, pitch", [(7, 30), (7, 35), (9, 30), (9, 35)])
def test_edit_blades_and_pitch_keeps_clearance_and_shaft_reference(fan, count, pitch):
    doc, parts = fan
    key = next(key for key, (part, _, _) in parts.items() if part.name == "Impeller")
    rotor, snap, pose = parts[key]
    edit = rotor.clone()
    pattern = edit.features[-1]
    plane = next(g for g in edit.geometry_features if g["params"]["method"] == "angle")
    assert (pattern["kind"], pattern["instances"], plane["params"]["angle"]) == ("CircularPattern", 7, 30)
    if (count, pitch) != (7, 30):
        pattern["instances"] = count
        plane["params"]["angle"] = pitch
        snap = evaluate(edit)
        assert snap["metrics"]["valid"] and snap["metrics"]["solid_count"] == 1
    revised = {**parts, key: (edit, snap, pose)}
    solved, warnings, freedom = solve_product(doc, revised)
    assert not warnings and solved == doc and freedom[key[0]] == 1

    # Each blade has two tip arcs. Only the one on the sketch plane is centered at O.
    tips = [e for e in snap["boundary_refs"] if e and e["kind"] == "arc"
            and 34 < e["radius"] < 35 and np.allclose(e["center"], 0)]
    assert len(tips) == count
    for tip in tips:
        assert abs(tip["normal"][2]) == pytest.approx(np.cos(np.radians(pitch)))
        assert np.hypot(tip["radius"], edit.features[-2]["length"]) == pytest.approx(35.)

    # Measure actual cylinders used in the assembly, with 0.1 mm radial play on the shaft.
    axes = [[resolve_target(target, revised)["radius"] for target in c["targets"]]
            for c in doc.constraints if c["kind"] == "Coincidence"]
    assert axes[0] == pytest.approx([37, 37])
    assert axes[1] == pytest.approx([3, 3.1])
    assert all(pair == pytest.approx([2.25, 2]) for pair in axes[2:])
    # All tips stay at least 2 mm clear of the housing and above the four rear arms.
    points = np.asarray(snap["mesh"]["points"])
    r = np.linalg.norm(points[:, :2], axis=1)
    assert axes[0][1] - r.max() == pytest.approx(2., abs=.01)
    blade_z = points[r > 13.5001, 2] + 14.
    assert blade_z.min() > 3. and blade_z.max() < 25.


def test_copy_impeller_pattern_to_entire_bracket(fan, tmp_path):
    from watcad.document import History
    from watcad.elementcopy import capture, prepare
    from watcad.partfile import load_history, save_candidate
    from test_bodyfile import VIEW

    _, parts = fan
    models = {part.name: (part, snap) for part, snap, pose in parts.values()}
    rotor, initial = models["Impeller"]
    bracket, before = models["Fan Bracket"]
    pattern = rotor.features[-1]
    clip = capture(rotor, initial, [("feature", pattern["id"])])
    plan = prepare(bracket, clip, target=("body", 0))
    repeated = plan.draft.features[-1]
    assert repeated["seed_id"] is None and repeated["instances"] == 7
    assert len(plan.draft.sketches) == len(bracket.sketches)
    history = History(bracket, before)
    result = evaluate(plan.draft)
    metrics = result["metrics"]
    assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
    assert before["metrics"]["volume"] < metrics["volume"] < 7 * before["metrics"]["volume"]
    history.commit(plan.draft, result)
    path = tmp_path / "Bracket Pattern.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.features[-1]["seed_id"] is None
    assert opened.snapshot["metrics"]["volume"] == pytest.approx(metrics["volume"])
