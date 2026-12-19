"""Editable Part definitions cross the JSON boundary without display indices."""

from copy import deepcopy
import json
import math

import numpy as np
import pytest

from watcad import external, sketch as sk
from watcad.document import History, PartDocument, circle, evaluate, rectangle, sample_document
from watcad.partcodec import check_rebuild, decode_document, encode_document, verification
from watcad.references import PLANES

from test_dressup_native import on_edge
from test_rebuild_bottom import add_bottom, before_bottom


def json_copy(value):
    return json.loads(json.dumps(value, allow_nan=False))


def round_trip(doc, snapshot=None):
    if snapshot is None:
        snapshot = evaluate(doc)
    model, appearance = encode_document(doc)
    assert json_copy([model, appearance]) == [model, appearance]
    restored = decode_document(doc.name, *json_copy([model, appearance]))
    assert restored == doc
    assert encode_document(restored) == (model, appearance)
    rebuilt = evaluate(restored)
    check_rebuild(restored, rebuilt, json_copy(verification(snapshot)))
    return restored, rebuilt


def test_empty_part_and_sketch_only():
    doc, snapshot = round_trip(PartDocument())
    assert snapshot["metrics"] is None
    section = sk.normalize(doc.add_sketch({"plane": "YZ"}, []))
    doc.sketches[0] = section
    a = sk.add_line(section, [2, 1], [2, 5], auto=False)
    b = sk.add_line(section, [-2, 5], [-2, 1], auto=False)
    symmetry = sk.add_constraint(section, "symmetry", [a, b, sk.V_AXIS])
    assert symmetry["flip"]
    section["appearance"] = {a: {"color": "#010203"}, ("p", 1): {"transparency": 21}}
    sk.add_constraint(section, "fix", [a])
    sk.add_constraint(section, "length", [b], 4, label=[12., 6.], reference=True)
    arc = sk.add_arc(section, [10, 10], 2, 0, math.pi)
    section["appearance"]["start", arc[1]] = {"color": "#000000"}
    point = sk.point(section, [3, 2])
    section["entities"].append({"id": sk.allocate(section), "kind": "point",
                                "point": point[1], "construction": True})
    restored, rebuilt = round_trip(doc)
    assert sk.solve(restored.sketches[0]).success and not rebuilt["mesh"]


def test_chamfer_keeps_per_edge_reversal_colors_and_roles():
    doc = sample_document()
    _, chamfer = on_edge(doc, "Chamfer", [10, 10, 10], mode="lengths", length1=2, length2=.5)
    chamfer["flipped"] = [chamfer["targets"][0]["key"]]
    snapshot = evaluate(doc)
    key = next(k for k in snapshot["topology_keys"]["face"] if k and k[3][0][0] == chamfer["id"])
    doc.appearance = {("body", 0): {"color": "#bbccdd"}, key: {"transparency": 61}}
    doc.appearance[("sketch", doc.sketches[0]["id"])] = {"color": "#012345"}
    for kind in ("edge", "point"):
        doc.appearance[next(k for k in snapshot["topology_keys"][kind] if k)] = {"transparency": 12}
    restored, rebuilt = round_trip(doc, snapshot)
    assert key in rebuilt["topology_keys"]["face"]
    restored.features[-1]["length1"] = 1.5
    assert evaluate(restored)["metrics"]["volume"] > rebuilt["metrics"]["volume"]


def test_linked_circle_and_legacy_profile_on_multiple_bodies():
    doc = PartDocument()
    profile = doc.add_sketch({"plane": "XY"}, [circle(10, 12, 10)])
    pad = doc.add_feature("Pad", profile["id"], direction_ref={"kind": "global", "axis": "Z"})
    snapshot = evaluate(doc)
    owner = doc.add_body()["id"]
    ring = sk.normalize(doc.add_sketch({"feature": pad["id"], "role": 2}, [], body_id=owner))
    doc.sketches[-1] = ring
    i = next(i for i, e in enumerate(snapshot["boundary_refs"]) if e and e["kind"] == "circle")
    ref = external.attach(ring, external.external_candidate(snapshot, PLANES["XY"], "edge", i))
    inner = sk.add_circle(ring, [10, 12], 5)
    for kind in ("concentric", "equal"):
        sk.add_constraint(ring, kind, [inner, ref])
    doc.add_feature("Pad", ring["id"], length=4)
    doc.add_body()
    doc, result = round_trip(History(doc, evaluate(doc)).document)
    assert result["metrics"] is None and len(result["bodies"]) == 3
    doc.sketches[0]["entities"][0]["radius"] = 4
    assert evaluate(doc)["bodies"][owner]["metrics"]["volume"] == pytest.approx(64 * math.pi)


def test_isolated_frame_and_rotation_axis():
    doc = PartDocument()
    profile = doc.add_sketch({"isolated": PLANES["XY"]}, [rectangle(3, 0, 2, 8)])
    doc.add_feature("Shaft", profile["id"], angle=180,
                    axis_ref={"kind": "isolated", "o": [0, 0, 0], "d": [0, 1, 0]})
    round_trip(doc)


def test_implicit_partbody_sketch_with_arc_can_still_be_edited():
    doc = PartDocument()
    section = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    section.pop("body_id")
    doc.sketches[0] = section
    sk.add_arc(section, [0, 0], 10, 0, math.pi)
    sk.add_line(section, [-10, 0], [10, 0], auto=False)
    doc.add_feature("Pad", section["id"])
    restored, _ = round_trip(doc)
    restored.features[0]["length"] = 7
    assert evaluate(restored)["metrics"]["volume"] == pytest.approx(350 * math.pi)


def test_four_rounds_recover_identical_solid_and_long_face_keys():
    doc, before = before_bottom()
    fourth = add_bottom(doc, before)
    snapshot = evaluate(doc)
    face = max(key for key in snapshot["topology_keys"]["face"] if key)
    assert max(k[3][0][1] for k in snapshot["topology_keys"]["face"] if k) > 2 ** 53
    doc.appearance[face] = {"transparency": 100}
    _, rebuilt = round_trip(doc, snapshot)
    assert rebuilt["metrics"]["face_count"] == 35
    assert rebuilt["metrics"]["volume"] == pytest.approx(58691.66896, abs=.0001)
    assert fourth["id"] in rebuilt["rebuild_diagnostics"]


@pytest.mark.parametrize("corrupt", [
    lambda d: d.update(next_id=2),
    lambda d: d["sketches"][0].update(next=1),
    lambda d: d["sketches"][0]["points"].append([1, [0, 0]]),
    lambda d: d["sketches"][0]["points"][0][1].__setitem__(0, np.inf),
    lambda d: d["sketches"][0]["entities"][0].update(p1=999),
    lambda d: d["sketches"][0]["entities"][0].update(id=1 << 60),
    lambda d: d["sketches"][0]["constraints"][0].update(refs=[["e", False]]),
    lambda d: d["sketches"][0]["constraints"][0].update(kind="drag"),
    lambda d: d["features"][0].update(defer_to=9, joint_corners=[]),
    lambda d: d["features"][0].update(sketch_id=4),
    lambda d: d["features"][1].update(body_id=True),
    lambda d: d["sketches"][1]["support"].update(role=2 ** 63),
    lambda d: d["features"][0].update(direction_ref={"kind": "global", "axis": "unknown"}),
])
def test_reject_invalid_inputs_before_native_rebuild(corrupt):
    model, appearance = encode_document(sample_document())
    corrupt(model)
    with pytest.raises(ValueError):
        decode_document("Invalid", model, appearance)


def test_reject_stale_appearance_metrics_and_topology():
    doc = sample_document()
    snapshot = evaluate(doc)
    saved = verification(snapshot)
    check_rebuild(doc, snapshot, saved)
    for key, value in [("face_count", 1), ("centroid", [0., 0., 0.]),
                       ("volume", 1.), ("valid", False)]:
        wrong = deepcopy(saved)
        wrong["bodies"][0]["metrics"][key] = value
        with pytest.raises(ValueError):
            check_rebuild(doc, snapshot, wrong)
    wrong = deepcopy(saved)
    wrong["bodies"][0]["topology"]["face"].pop()
    with pytest.raises(ValueError, match="topology"):
        check_rebuild(doc, snapshot, wrong)
    for name, vector in [("frames", "o"), ("resolved_refs", "d")]:
        wrong = deepcopy(saved)
        wrong[name][0][1][vector][2] += .001
        with pytest.raises(ValueError, match="direction"):
            check_rebuild(doc, snapshot, wrong)
    doc.appearance[("face", 0, "face", ((3, 99999),))] = {"transparency": 28}
    with pytest.raises(ValueError, match="appearance"):
        check_rebuild(doc, snapshot, saved)
    assert doc.appearance
