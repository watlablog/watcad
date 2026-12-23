"""Parametric copies, reference identity and file/clipboard replay."""

import math

import pytest

from watcad import bodycopy, sketch
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import History, PartDocument, circle, evaluate, rectangle
from watcad.measurement import solid_target
from watcad.partfile import load_history, save_candidate
from watcad.pattern import axis_geometry, spacing
from watcad.references import reference_name

from test_bodyfile import VIEW


Z = {"kind": "global", "axis": "Z"}


def disk():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 40)])
    pad = doc.add_feature("Pad", profile["id"])
    hole = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(10, 0, 4)])
    doc.add_feature("Pocket", hole["id"], through_all=True)
    return doc


def test_through_pocket_rebuild_follows_profile_count_and_length(tmp_path):
    doc = disk()
    history = History(doc, evaluate(doc))
    draft = history.draft()
    p = draft.add_pattern(draft.features[-1]["id"], Z, 7)
    snap = evaluate(draft)
    assert snap["metrics"]["volume"] == pytest.approx(math.pi * (400 - 7*4) * 10)
    assert snap["metrics"]["face_count"] == 10
    walls = {f["role"] for f in snap["faces"] if f["feature"] == p["id"]}
    assert len(walls) == 6
    history.commit(draft, snap)
    assert history.undo() and history.document == doc
    assert history.redo()
    path = tmp_path / "Disk.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 8
    opened, _ = load_history(path)
    draft = opened.draft()
    assert draft.features[-1] == p
    draft.features[-1]["instances"] = 5
    draft.features[0]["length"] = 13.
    draft.sketches[-1]["entities"][0]["radius"] = 3.
    rebuilt = evaluate(draft)
    assert rebuilt["metrics"]["volume"] == pytest.approx(math.pi * (400 - 5*9) * 13)
    remaining = {f["role"] for f in rebuilt["faces"] if f["feature"] == p["id"]}
    assert len(remaining) == 4 and remaining < walls


@pytest.mark.parametrize("mode, angle, reverse", [("spacing", 45., False), ("total", 90., True)])
def test_pad_partial_angles_and_reverse(mode, angle, reverse):
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(10, 0, 2)])
    pad = doc.add_feature("Pad", profile["id"], length=2)
    p = doc.add_pattern(pad["id"], Z, 3, mode=mode, angle=angle, reverse=reverse)
    assert spacing(p) == (-45. if reverse else 45.)
    metrics = evaluate(doc)["metrics"]
    assert metrics["solid_count"] == 3
    center = 10 * (1 + math.sqrt(.5)) / 3
    assert metrics["centroid"] == pytest.approx([center, -center if reverse else center, 1])
    assert metrics["volume"] == pytest.approx(6 * math.pi)


@pytest.mark.parametrize("kind", ["edge", "face", "sketch_circle", "geometry"])
def test_cylinder_circle_axis_and_copy(kind, tmp_path):
    doc = disk()
    profile = doc.sketches[0]
    if kind == "geometry":
        circle3d = doc.add_geometry("Circle", center=[0, 0, 0], plane={"plane": "XY"}, radius=3)
        ref = dict(kind="geometry", geometry=circle3d["id"])
    elif kind == "sketch_circle":
        ref = dict(kind=kind, sketch_id=profile["id"], entity_id=profile["entities"][0]["id"])
    initial = evaluate(doc)
    if kind in ("edge", "face"):
        index = next(i for i, key in enumerate(initial["topology_keys"][kind])
                     if key and key[2] in ("face", "circle")
                     and all(fid == doc.features[0]["id"] for fid, _ in key[3])
                     and any(role > 2 for _, role in key[3]))
        ref = dict(kind="center_axis", target=solid_target(initial, kind, index))
    assert "Unknown" not in reference_name(doc, ref)
    origin, direction = axis_geometry(doc, initial, ref)
    assert origin[:2] == pytest.approx([0, 0])
    assert direction == pytest.approx([0, 0, 1])
    p = doc.add_pattern(doc.features[-1]["id"], ref, 4)
    snap = evaluate(doc)
    assert snap["metrics"]["volume"] == pytest.approx(math.pi * (400 - 16) * 10)
    assert snap["resolved_refs"][p["id"]]["d"] == pytest.approx(direction)
    path = tmp_path / "Axis.watPart"
    save_candidate(History(doc, snap), path, VIEW, None)
    reopened, _ = load_history(path)
    assert reopened.document.features[-1] == p
    clip = bodycopy.capture(doc, snap, [0])
    assert bool(clip.issues) == (kind == "geometry")
    copy, result, (body,) = bodycopy.paste(doc, clip, isolate=True)
    assert copy.features[-1]["seed_id"] == copy.features[-2]["id"] != p["seed_id"]
    assert result["bodies"][body]["metrics"]["volume"] == pytest.approx(snap["metrics"]["volume"])
    if kind == "geometry":
        assert copy.features[-1]["axis_ref"]["kind"] == "isolated"


def test_straight_edge_and_sketch_line():
    doc = PartDocument()
    block = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 5, 4)])
    doc.add_feature("Pad", block["id"])
    boss = doc.add_sketch({"plane": "XY"}, [circle(10, 0, 1)])
    seed = doc.add_feature("Pad", boss["id"])
    line = sketch.normalize(doc.add_sketch({"plane": "ZX"}, []))
    doc.sketches[-1] = line
    _, eid = sketch.add_line(line, [0., 0.], [25., 0.], construction=True)
    initial = evaluate(doc)
    edge = next(e for e in initial["edge_refs"] if e and
                all(math.hypot(*pt[:2]) < 1.e-6 for pt in e["points"]))
    p = doc.add_pattern(seed["id"], dict(kind="edge", faces=edge["faces"]))
    expected = evaluate(doc)["metrics"]["volume"]
    p["axis_ref"] = dict(kind="line", sketch_id=line["id"], entity_id=eid)
    assert evaluate(doc)["metrics"]["volume"] == pytest.approx(expected)


def test_partial_pattern_uses_same_axis_from_trimmed_edge_or_sketch_arc():
    doc = PartDocument()
    profile = sketch.normalize(doc.add_sketch({"plane": "XY"}, []))
    doc.sketches[-1] = profile
    arc = sketch.add_arc(profile, (0, 0), 20., 0., math.pi)
    sketch.add_line(profile, (-20, 0), (20, 0))
    pad = doc.add_feature("Pad", profile["id"])
    hole = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(10, 5, 3)])
    seed = doc.add_feature("Pocket", hole["id"], through_all=True)
    input_snapshot = evaluate(doc)
    index = next(i for i, key in enumerate(input_snapshot["topology_keys"]["edge"]) if key and key[2] == "arc")
    axis = dict(kind="center_axis", target=solid_target(input_snapshot, "edge", index))
    p = doc.add_pattern(seed["id"], axis, 3, mode="total", angle=90.)
    expected = math.pi * (200 - 3 * 1.5**2) * 10
    assert evaluate(doc)["metrics"]["volume"] == pytest.approx(expected)
    p["axis_ref"] = dict(kind="sketch_circle", sketch_id=profile["id"], entity_id=arc[1])
    assert evaluate(doc)["metrics"]["volume"] == pytest.approx(expected)


def test_seed_required_and_external_axis_isolatable(tmp_path):
    doc = disk()
    axis = doc.add_geometry("Line", method="two_points", points=[[0, 0, 0], [0, 0, 1]])
    seed = doc.features[-1]["id"]
    pattern = doc.add_pattern(seed, dict(kind="geometry", geometry=axis["id"]))
    snap = evaluate(doc)
    key = ("feature", pattern["id"])
    assert any(link.role == "Pattern seed" for link in DependencyGraph(doc).parents(key))
    deletion = Deletion(doc, snap, [("feature", seed)])
    assert [(i.key, i.can_isolate) for i in deletion.issues] == [(key, False)]
    deletion.delete_dependent(key)
    assert len(deletion.draft().features) == 1
    deletion = Deletion(doc, snap, [("geometry", axis["id"])])
    deletion.isolate(key)
    isolated = deletion.draft()
    assert isolated.features[-1]["axis_ref"]["kind"] == "isolated"
    assert evaluate(isolated)["metrics"]["volume"] == pytest.approx(snap["metrics"]["volume"])
    clip = bodycopy.capture(doc, snap, [0])
    missing, snapshot, (body,) = bodycopy.paste(PartDocument(), clip, isolate=False)
    assert "pending" in missing.body(body)
    path = tmp_path / "Unresolved.watPart"
    save_candidate(History(missing, snapshot), path, VIEW, None)
    reopened, _ = load_history(path)
    assert reopened.document.body(body)["pending"]["issues"][0]["kind"] == "axis"


def test_tilted_blade_and_references_follow_seed_and_instance():
    doc = PartDocument()
    plane = doc.add_geometry("Plane", method="angle", plane={"plane": "XY"},
                             axis={"global": "X"}, angle=30.)
    blade = doc.add_sketch({"geometry": plane["id"]}, [rectangle(8, -1, 5, 2)])
    seed = doc.add_feature("Pad", blade["id"], length=1.)
    p = doc.add_pattern(seed["id"], Z, 4)
    snap = evaluate(doc)
    key = next(k for k in snap["topology_keys"]["face"]
               if k and k[3][0][0] == p["id"] and k[3][0][1] >> 9 > 2)
    doc.appearance[key] = {"color": "#223344"}
    clip = bodycopy.capture(doc, snap, [0])
    copy, result, (body,) = bodycopy.paste(doc, clip, isolate=True)
    copied = next(k for k in copy.appearance if k[1] == body)
    assert copied in result["topology_keys"]["face"]
    assert copy.appearance[copied] == doc.appearance[key]
    seed["length"] = 1.5
    plane["params"]["angle"] = 45.
    p["instances"] = 7
    changed = evaluate(doc)
    assert changed["metrics"]["volume"] == pytest.approx(7 * 5 * 2 * 1.5)
    assert key in changed["topology_keys"]["face"]


def test_missing_material_does_not_silently_skip_a_copy():
    doc = disk()
    hole = doc.features[-1]
    ref = {"kind": "isolated", "o": [30., 0., 0.], "d": [0., 0., 1.]}
    doc.add_pattern(hole["id"], ref, 2)
    with pytest.raises(RuntimeError, match="CircularPattern.1: Instance 2"):
        evaluate(doc)


@pytest.mark.parametrize("params", [
    {"instances": 1}, {"instances": 361}, {"instances": True},
    {"mode": "spacing", "angle": 120.}, {"mode": "total", "angle": 360.},
    {"mode": "total", "angle": -30.}, {"mode": "spacing", "angle": math.nan},
    {"mode": "invalid"}, {"axis_ref": None}, {"seed_id": 999},
])
def test_invalid_parameters_rejected_before_modeling(params):
    doc = disk()
    p = doc.add_pattern(doc.features[-1]["id"], Z)
    p.update(params)
    with pytest.raises(ValueError):
        doc.payload()


def test_no_cross_body_or_pattern_seed():
    doc = disk()
    p = doc.add_pattern(doc.features[-1]["id"], Z, body_id=doc.add_body()["id"])
    with pytest.raises(ValueError, match="earlier Pad or Pocket"):
        doc.payload()
    p["body_id"] = 0
    doc.add_pattern(p["id"], Z)
    with pytest.raises(ValueError, match="earlier Pad or Pocket"):
        doc.payload()
