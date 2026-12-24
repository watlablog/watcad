"""Variable angular spacing and patterns of the current body's material."""

import math

import pytest

from watcad import bodycopy
from watcad.dependencies import Deletion, DependencyGraph, ORDER
from watcad.document import History, PartDocument, circle, evaluate, rectangle
from watcad.dressup import candidate
from watcad.partfile import load_history, save_candidate
from watcad.pattern import angles, intervals
from watcad.samples import ROOT
from watcad.session import validate_record

from test_bodyfile import VIEW
from test_circular_pattern import Z, disk


def profile(*, owner=0):
    doc = PartDocument()
    if owner:
        owner = doc.add_body()["id"]
    s = doc.add_sketch({"plane": "XY"}, [rectangle(12, -5, 8, 10)], body_id=owner)
    pad = doc.add_feature("Pad", s["id"], length=3)
    hole = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(16, 0, 3)], body_id=owner)
    doc.add_feature("Pocket", hole["id"], through_all=True)
    return doc


def test_last_automatic_interval_absorbs_changes():
    p = PartDocument().add_pattern(None, Z, variable_pitch=True, pitches={"0": 60.})
    assert intervals(p) == (60., 90., 90., 120.)
    assert angles(p) == (0., 60., 150., 240.)
    p["pitches"]["3"] = 100.
    assert intervals(p) == (60., 90., 110., 100.)
    p.update(reverse=True)
    assert angles(p) == (0., -60., -150., -260.)
    p.update(mode="total", angle=180., pitches={"0": 40.})
    assert intervals(p) == (40., 60., 80.)
    assert angles(p) == (0., -40., -100., -180.)
    p.update(mode="spacing", angle=50.)
    assert intervals(p) == (40., 50., 50.)
    assert angles(p) == (0., -40., -90., -140.)


@pytest.mark.parametrize("changes", [
    {"pitches": {"0": 180.}},  # leaves zero in the last free interval
    {"pitches": {"0": 40., "1": 90., "2": 90., "3": 90.}},
    {"pitches": {"0": True}}, {"pitches": {"0": math.nan}}, {"pitches": {"0": -10.}},
    {"pitches": {"4": 60.}}, {"pitches": {"-1": 60.}}, {"pitches": {"01": 60.}},
    {"mode": "spacing", "angle": 90., "pitches": {"1": 180.}},
    {"mode": "total", "angle": 120., "pitches": {"3": 20.}},
    {"variable_pitch": False, "pitches": {"0": 60.}},
])
def test_invalid_pitch_never_reaches_kernel(changes):
    doc = profile()
    p = doc.add_pattern(None, Z, variable_pitch=True)
    p.update(changes)
    with pytest.raises(ValueError):
        doc.payload()


def test_partial_feature_pitch_uses_cumulative_angles_and_versioned_log(tmp_path):
    doc = disk()
    doc.add_pattern(doc.features[-1]["id"], Z, instances=3, mode="total", angle=120.)
    history = History(doc, evaluate(doc))
    draft = history.draft()
    draft.features[-1].update(variable_pitch=True, pitches={"0": 30.}, reverse=True)
    snapshot = evaluate(draft)
    # The centroid moves away from the three through holes at 0°, -30° and -120°.
    factor = -10 * 4 / (400 - 3*4)
    assert snapshot["metrics"]["centroid"] == pytest.approx([
        factor*(1 + math.sqrt(3))/2, -factor*(1 + math.sqrt(3))/2, 5.])
    history.commit(draft, snapshot)
    assert history.undo()
    path = tmp_path / "Undone.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 9  # only the update log requires v9
    record["metadata"]["schema_version"] = 8
    with pytest.raises(ValueError):
        validate_record(record)
    assert history.redo()
    path = tmp_path / "Variable.watPart"
    save_candidate(history, path, VIEW, None)
    opened, _ = load_history(path)
    assert opened.document.features[-1] == draft.features[-1]


def test_current_solid_includes_holes_fillets_and_preserves_face_owners():
    doc = profile()
    before = evaluate(doc)
    top = next(f["index"] for f in before["faces"] if f["role"] == 2)
    fillet = doc.add_dress_up("EdgeFillet", radius=.4)
    fillet["targets"] = [candidate(before, fillet, "face", top)]
    original = evaluate(doc)["metrics"]
    p = doc.add_pattern(None, Z, 3, variable_pitch=True, pitches={"0": 75.})
    snap = evaluate(doc)
    assert snap["metrics"]["solid_count"] == 3
    assert snap["metrics"]["volume"] == pytest.approx(3 * original["volume"])
    assert {record["source"][0] for record in snap["pattern_role_maps"][p["id"]]} == {
        f["id"] for f in doc.features[:-1]}
    graph = DependencyGraph(doc)
    links = graph.parents(("feature", p["id"]))
    assert any(link.source == ("feature", fillet["id"]) and link.role == ORDER for link in links)
    assert not any(link.role == "Pattern seed" for link in links)


@pytest.mark.parametrize("transfer", ["body", "steps"])
def test_current_solid_repeat_keeps_references_on_copy_save_and_edit(tmp_path, transfer):
    doc = profile()
    p = doc.add_pattern(None, Z, 4, variable_pitch=True, pitches={"0": 60.})
    snap = evaluate(doc)
    top = next(r for r in snap["pattern_role_maps"][p["id"]] if r["source"] == [doc.features[0]["id"], 2])
    role = (top["role"] << 9) | 1
    support = {"feature": p["id"], "role": role}
    doc.add_sketch(support, [circle(8, 14, 1)])
    doc.appearance["face", 0, "face", ((p["id"], role),)] = {"color": "#331144"}
    if transfer == "body":
        clip = bodycopy.capture(doc, evaluate(doc), [0])
        copied, snapshot, (b,) = bodycopy.paste(PartDocument(), clip)
    else:
        from watcad import elementcopy
        destination = PartDocument()
        b = destination.add_body()["id"]
        keys = [("feature", f["id"]) for f in doc.features] + [("sketch", doc.sketches[-1]["id"])]
        clip = elementcopy.capture(doc, evaluate(doc), keys)
        plan = elementcopy.prepare(destination, clip, target=("body", b))
        assert not plan.issues
        copied = plan.draft
        snapshot = evaluate(copied)
    assert "pending" not in copied.body(b)
    pattern = copied.features[-1]
    assert pattern["seed_id"] is None and pattern["role_map"]
    assert copied.sketches[-1]["support"] == {"feature": pattern["id"], "role": role}
    assert next(iter(copied.appearance)) in snapshot["topology_keys"]["face"]
    path = tmp_path / "Copied.watPart"
    record, _ = save_candidate(History(copied, snapshot), path, VIEW, None)
    assert record["metadata"]["schema_version"] == 9
    opened, _ = load_history(path)
    edited = opened.draft()
    edited.features[0]["length"] = 5.
    edited.features[-1].update(instances=5, pitches={"0": 70.})
    rebuilt = evaluate(edited)
    assert rebuilt["bodies"][b]["metrics"]["volume"] == pytest.approx(5*5*(80-2.25*math.pi))
    assert rebuilt["frames"][edited.sketches[-1]["id"]]["o"][2] == pytest.approx(5.)
    assert next(iter(copied.appearance)) in rebuilt["topology_keys"]["face"]


def test_current_solid_unions_overlaps_and_uses_original_for_every_instance():
    doc = PartDocument()
    s = doc.add_sketch({"plane": "XY"}, [rectangle(-1, -1, 5, 2)])
    doc.add_feature("Pad", s["id"], length=1.)
    doc.add_pattern(None, Z, 2)
    metrics = evaluate(doc)["metrics"]
    assert metrics["solid_count"] == 1
    assert metrics["volume"] == pytest.approx(16.)
    assert metrics["centroid"] == pytest.approx([0., 0., .5])


def test_redundant_current_solid_placements_warn_and_keep_original_topology():
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 40)])
    pad = doc.add_feature("Pad", sketch["id"], length=10.)
    original = evaluate(doc)
    pattern = doc.add_pattern(None, Z, 4)
    reference = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(15, 0, 2)])
    result = evaluate(doc)
    assert "instances 2-4" in result["boolean_warnings"][pattern["id"]]
    assert result["frames"][reference["id"]]["o"][2] == pytest.approx(10.)
    assert result["topology_keys"] == original["topology_keys"]

    # A union of a disk and a rotated disk fills the off-axis hole exactly
    # once. The later placements are contained in this now-complete disk.
    doc = disk()
    pattern = doc.add_pattern(None, Z, 4)
    result = evaluate(doc)
    assert "instances 3-4" in result["boolean_warnings"][pattern["id"]]
    assert result["metrics"]["volume"] == pytest.approx(4000*math.pi)


def test_nested_current_solid_uses_local_offset_axis_and_body():
    doc = profile(owner=1)
    owner = doc.bodies[1]["id"]
    doc.add_pattern(None, Z, 2, body_id=owner)
    doc.add_pattern(None, {"kind": "isolated", "o": [40., 0., 0.], "d": [0., 0., 1.]}, 2, body_id=owner)
    snap = evaluate(doc)
    assert snap["bodies"][0]["metrics"] is None
    metrics = snap["bodies"][owner]["metrics"]
    assert metrics["solid_count"] == 4
    assert metrics["centroid"] == pytest.approx([40., 0., 1.5])
    assert metrics["volume"] == pytest.approx(12*(80-2.25*math.pi))
    removed = [("feature", f["id"]) for f in doc.features[:2]]
    assert Deletion(doc, snap, removed).issues


def test_current_solid_on_empty_body_rejected():
    doc = PartDocument()
    doc.add_pattern(None, Z)
    with pytest.raises(ValueError, match="earlier solid"):
        doc.payload()


def test_pattern_on_consumed_negative_body_precedes_assembly():
    doc = PartDocument()
    s = doc.add_sketch({"plane": "XY"}, [rectangle(-25, -25, 50, 50)])
    pad = doc.add_feature("Pad", s["id"], length=3.)
    tool = doc.add_body()["id"]
    holes = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(16, 0, 4)], body_id=tool)
    doc.add_feature("Pocket", holes["id"], length=6.)
    assembly = doc.add_boolean("Assemble", tool)
    p = doc.add_pattern(None, Z, body_id=tool, variable_pitch=True, pitches={"0": 75.})
    assert doc.negative(tool)
    assert doc.ranks()[p["id"]] < doc.ranks()[assembly["id"]]
    snap = evaluate(doc)
    assert snap["bodies"][tool]["metrics"]["volume"] == pytest.approx(6*16*math.pi)
    assert snap["bodies"][0]["metrics"]["volume"] == pytest.approx(3*(2500-16*math.pi))


def test_pending_current_solid_keeps_owned_geometry_and_styles(tmp_path):
    doc = PartDocument()
    axis = doc.add_geometry("Line", method="two_points", points=[[0, 0, 0], [0, 0, 1]])
    group = doc.add_group(body_id=0)
    plane = doc.add_geometry("Plane", method="offset", plane={"plane": "XY"}, offset=1.)
    shape = doc.add_sketch({"geometry": plane["id"]}, [rectangle(8, -2, 4, 4)])
    doc.add_feature("Pad", shape["id"], length=3.)
    doc.add_pattern(None, {"kind": "geometry", "geometry": axis["id"]},
                    variable_pitch=True, pitches={"0": 60.})
    doc.appearance = {("group", group["id"]): {"color": "#123434"},
                      ("geometry", plane["id"]): {"color": "#111222"}}
    clip = bodycopy.capture(doc, evaluate(doc), [0])
    pasted, snap, (owner,) = bodycopy.paste(PartDocument(), clip)
    assert "pending" in pasted.body(owner)
    path = tmp_path / "Pending.watPart"
    record, _ = save_candidate(History(pasted, snap), path, VIEW, None)
    assert record["metadata"]["schema_version"] == 9
    loaded, _ = load_history(path)
    repaired, result, *_ = bodycopy.repair(loaded.draft(), owner, auto=True)
    assert "pending" not in repaired.body(owner)
    assert repaired.features[-1]["axis_ref"]["kind"] == "isolated"
    assert {k[0] for k in repaired.appearance} == {"group", "geometry"}
    assert result["bodies"][owner]["metrics"]["volume"] == pytest.approx(192.)


def test_shipped_impeller_allows_variable_pitch():
    h, _ = load_history(ROOT / "fan" / "Impeller.watPart")
    doc = h.draft()
    p = doc.features[-1]
    p.update(variable_pitch=True, pitches={"0": 45.})
    assert intervals(p) == pytest.approx([45., *([360/7]*5), 360-45-5*360/7])
    changed = evaluate(doc)
    assert changed["metrics"]["valid"] and changed["metrics"]["solid_count"] == 1
    assert changed["metrics"]["volume"] == pytest.approx(h.snapshot["metrics"]["volume"])
