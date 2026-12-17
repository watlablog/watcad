"""Direction and axis references through the document and the real SMLib worker API."""

from copy import deepcopy
import math

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.document import PartDocument, circle, evaluate, rectangle, sample_document
from watcad.references import default_axis, feature_reference, prepare_reference, resolve_geometry, through_distance


def line(doc, support, a, b):
    sketch = sk.normalize(doc.add_sketch(support, []))
    doc.sketches[-1] = sketch
    _, eid = sk.add_line(sketch, a, b, construction=True, auto=False)
    return {"kind": "line", "sketch_id": sketch["id"], "entity_id": eid}


def solid(doc, expected):
    result = evaluate(doc)
    metrics = result["metrics"]
    assert metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
    assert metrics["volume"] == pytest.approx(expected, rel=1e-6)
    assert len(result["edge_refs"]) == len(result["mesh"]["edges"])
    return result


@pytest.mark.parametrize("plane,normal", [("XY", "Z"), ("YZ", "X"), ("ZX", "Y")])
def test_global_axes_and_reference_planes(plane, normal):
    for name in "XYZ":
        doc = PartDocument()
        profile = doc.add_sketch({"plane": plane}, [rectangle(0, 0, 10, 5)])
        axis = {"kind": "global", "axis": name}
        f = doc.add_feature("Pad", profile["id"], direction_ref=axis)
        if name == normal:
            explicit = solid(doc, 500)
            f["direction_ref"] = {"kind": "plane", "plane": plane}
            assert solid(doc, 500)["metrics"]["bounds"] == explicit["metrics"]["bounds"]
        else:
            with pytest.raises(ValueError, match="parallel"):
                doc.payload()
        doc.features.clear()
        shaft = doc.add_feature("Shaft", profile["id"], axis_ref=axis)
        if name == normal:
            with pytest.raises(ValueError, match="perpendicular"):
                doc.payload()
        else:
            expected = (250 if name == plane[0] else 500) * math.pi
            explicit = solid(doc, expected)
            shaft.pop("axis_ref")
            shaft["axis_mode"] = "H" if name == plane[0] else "V"
            local = solid(doc, expected)
            assert np.allclose(explicit["metrics"]["bounds"], local["metrics"]["bounds"])


@pytest.mark.parametrize("reverse", [False, True])
def test_oblique_pad_end_caps_and_reference_recomputation(reverse):
    doc = PartDocument()
    ref = line(doc, {"plane": "ZX"}, [0, 0], [4, 3])
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 20, 10)])
    f = doc.add_feature("Pad", profile["id"], direction_ref=ref, reverse=reverse)
    result = solid(doc, 1600)
    s = -1 if reverse else 1
    assert np.allclose(result["metrics"]["centroid"], [10+3*s, 5, 4*s])
    cap = next(face for face in result["faces"] if face["role"] == 2)
    assert cap["frame"]["o"][2] == pytest.approx(8*s)
    assert all(result["edge_refs"])
    origin, d = resolve_geometry(result, f, prepare_reference(doc, f, set()), profile["entities"])
    assert np.allclose(origin, [0, 0, 0]) and np.allclose(d, [.6*s, 0, .8*s])
    assert set(f["direction_ref"]) == {"kind", "sketch_id", "entity_id"}
    source = doc.sketch(ref["sketch_id"])
    source["points"][source["entities"][0]["p2"]] = [3, 4]
    assert solid(doc, 1200)["metrics"]["centroid"] == pytest.approx([10+4*s, 5, 3*s])
    source["entities"].clear()
    with pytest.raises(ValueError, match="reference line"):
        doc.payload()


def test_oblique_through_all_away_from_origin():
    doc = PartDocument()
    ref = line(doc, {"plane": "ZX"}, [0, 0], [4, 3])
    plate = doc.add_sketch({"plane": "XY"}, [rectangle(30, 0, 30, 20)])
    pad = doc.add_feature("Pad", plate["id"], length=12)
    holes = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(50, 10, 4)])
    base = evaluate(doc)
    frame = base["frames"][holes["id"]]
    assert through_distance(base["metrics"]["bounds"], frame, [-.6, 0, -.8]) == pytest.approx(16, abs=1e-5)
    doc.add_feature("Pocket", holes["id"], direction_ref=ref, through_all=True)
    solid(doc, 7200-48*math.pi)


@pytest.mark.parametrize("angle", [90, 180, 360])
@pytest.mark.parametrize("slope", [0., .25])
@pytest.mark.parametrize("round_profile", [False, True])
def test_offset_and_tilted_axis_volume(angle, slope, round_profile):
    doc = PartDocument()
    ref = line(doc, {"plane": "ZX"}, [-10, 0], [-10+slope, 1])
    shape = circle(0, 7, 4) if round_profile else rectangle(0, 5, 20, 4)
    profile = doc.add_sketch({"plane": "XY"}, [shape])
    doc.add_feature("Shaft", profile["id"], axis_ref=ref, angle=angle)
    # Only the normal component of rotational velocity sweeps volume.
    area = 4*math.pi if round_profile else 80
    result = solid(doc, 7*math.radians(angle)*area/math.hypot(1, slope))
    if not slope and angle == 360:
        assert result["metrics"]["centroid"] == pytest.approx([0 if round_profile else 10, 0, -10], abs=1e-5)


def test_global_axis_is_not_translated_to_a_face_sketch_origin():
    doc = PartDocument()
    plate = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 30, 30)])
    pad = doc.add_feature("Pad", plate["id"], length=10)
    profile = doc.add_sketch({"feature": pad["id"], "role": 2}, [rectangle(5, 3, 10, 4)])
    groove = doc.add_feature("Groove", profile["id"], angle=30, reverse=True,
                            axis_ref={"kind": "global", "axis": "X"})
    expected = 9000 - 40*5*math.radians(30)
    global_result = solid(doc, expected)
    groove["axis_ref"] = {"kind": "sketch_axis", "sketch_id": profile["id"], "axis": "H"}
    local_result = solid(doc, expected)
    assert not np.allclose(global_result["metrics"]["centroid"], local_result["metrics"]["centroid"])


def test_edge_face_and_history_prefix_references():
    doc = sample_document()
    pad, pocket = doc.features
    prefix = doc.before_feature(pocket["id"])
    assert prefix.features == [pad]
    assert len(doc.before_feature(pad["id"]).sketches) == 1
    prior = evaluate(prefix)
    edge = next(e for e in prior["edge_refs"] if e and abs(np.diff(e["points"], axis=0)[0, 2]) > 9)
    pocket["direction_ref"] = {"kind": "edge", "faces": edge["faces"]}
    pad["length"] = 17
    volume = 17*(6000-36*math.pi)
    result = solid(doc, volume)
    assert sum(e is not None for e in result["edge_refs"]) == 12
    for ref, points in zip(result["edge_refs"], result["mesh"]["edges"]):
        if ref:
            assert np.allclose(ref["points"], points) or np.allclose(ref["points"], points[::-1])
    pocket["direction_ref"] = {"kind": "face", "feature": pad["id"], "role": 1}
    solid(doc, volume)
    pocket["direction_ref"] = {"kind": "edge", "faces": [[pad["id"], 1], [pad["id"], 2]]}
    with pytest.raises(RuntimeError, match="missing or ambiguous"):
        evaluate(doc)


def test_invalid_reference_types_and_dependencies_are_not_silently_replaced():
    doc = sample_document()
    pad, pocket = doc.features
    for ref in ({"kind": "face", "feature": pad["id"], "role": 2},
                {"kind": "face", "feature": pocket["id"], "role": 1},
                {"kind": "edge", "faces": [[pad["id"], 1], [pad["id"], 2]]},
                line(doc, {"feature": pocket["id"], "role": 1}, [0, 0], [3, 4])):
        pad["direction_ref"] = ref
        with pytest.raises(ValueError, match="cycle"):
            doc.payload()
    for bad in (None, {"kind": "global", "axis": "Q"}, {"kind": "face", "role": 0},
                {"kind": "edge", "faces": []}, {"kind": "mesh", "index": 1}):
        pad["direction_ref"] = bad
        with pytest.raises(ValueError):
            doc.payload()


def test_sketch_line_as_axis_auto_selection_and_contact():
    doc = PartDocument()
    profile = sk.normalize(doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 20, 10)]))
    doc.sketches = [profile]
    ref = {"kind": "line", "sketch_id": profile["id"], "entity_id": profile["entities"][0]["id"]}
    external = line(doc, {"plane": "ZX"}, [3, 0], [3, 10])
    feature = doc.add_feature("Shaft", profile["id"], axis_ref=ref)
    solid(doc, 2000*math.pi)
    assert default_axis(profile) is None
    for y in (-5, -10):
        ref = sk.add_line(profile, [0, y], [20, y], construction=True, auto=False)
        sk.entity(profile, ref)["axis"] = True
        if y == -5:
            assert default_axis(profile)["entity_id"] == ref[1]
    assert default_axis(profile) is None
    feature["axis_ref"] = None
    with pytest.raises(ValueError, match="rotation axis"):
        doc.payload()
    feature["axis_ref"] = external
    with pytest.raises(ValueError, match="projected"):
        doc.payload()
    legacy = deepcopy(feature)
    legacy.pop("axis_ref")
    legacy["axis_mode"] = "construction"
    with pytest.raises(ValueError, match="one Construction"):
        feature_reference(doc, legacy)


@pytest.mark.parametrize("kind", ["Shaft", "Groove"])
def test_revolution_around_a_straight_edge_follows_its_support(kind):
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(-10, 0, 20, 40)])
    pad = doc.add_feature("Pad", base["id"], length=10)
    prior = evaluate(doc)
    edge = next(e for e in prior["edge_refs"] if e and np.allclose(np.array(e["points"])[:, 1:], [[0, 10], [0, 10]]))
    reverse = (edge["points"][1][0] < edge["points"][0][0]) != (kind == "Groove")
    sketch = doc.add_sketch({"feature": pad["id"], "role": 2}, [rectangle(-4, 5, 8, 4)])
    feature = doc.add_feature(kind, sketch["id"], axis_ref={"kind": "edge", "faces": edge["faces"]},
                              angle=20, reverse=reverse)
    delta = (1 if kind == "Shaft" else -1) * 32 * 7 * math.radians(20)
    for height in (10, 16):
        pad["length"] = height
        solid(doc, 800 * height + delta)
    feature["axis_ref"]["faces"][-1][-1] = 2203
    with pytest.raises(RuntimeError, match="ambiguous"):
        evaluate(doc)
