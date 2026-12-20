"""Native result solids must retain their own references after an SMB round trip."""

import math

import numpy as np
import pytest

from watcad import _watcad_native as native
from watcad.document import PartDocument, circle, evaluate, sample_document
from watcad.dressup import candidate
from watcad.external import CIRCLE_POINTS


def top_face(snapshot, feature):
    return next(f for f in snapshot["faces"] if (f["feature"], f["role"]) == (feature["id"], 2))


def seed(data, identifier=42, owner=3):
    return {"kind": "Solid", "id": identifier, "body_id": owner, "name": "Solid.1", "data": data}


@pytest.mark.parametrize("shape", ["plate", "cylinder", "EdgeFillet", "Chamfer"])
def test_result_round_trip_preserves_metrics_and_local_face_identity(shape):
    if shape == "cylinder":
        doc = PartDocument()
        sketch = doc.add_sketch({"plane": "XY"}, [circle(0, 0, 100)])
        doc.add_feature("Pad", sketch["id"], length=1000)
    else:
        doc = sample_document()
        if shape != "plate":
            snapshot = evaluate(doc)
            cap = top_face(snapshot, doc.features[0])
            dress = doc.add_dress_up(shape)
            dress["targets"] = [candidate(snapshot, dress, "face", cap["index"])]

    source = evaluate(doc, export_bodies=(0,))
    payload = source["exports"][0]
    data, roles = payload["data"], payload["roles"]
    assert isinstance(data, bytes) and data.isascii()
    assert sorted(roles) == list(range(1, len(source["faces"]) + 1))
    mapping = {(f["feature"], f["role"]): roles[f["index"]] for f in source["faces"]}
    for key, adjacent in zip(source["topology_keys"]["edge"], payload["edge_roles"], strict=True):
        if key:
            assert adjacent == sorted(mapping[pair] for pair in key[3])
    # The viewer adds circle centers, quadrants and seams. Their incident
    # faces belong to the rim, while actual vertices have their own roles.
    vertices = []
    for key, (kind, index) in zip(source["topology_keys"]["point"], source["point_sources"], strict=True):
        if kind in CIRCLE_POINTS:
            adjacent = payload["edge_roles"][index]
        else:
            vertices.append(index)
            adjacent = payload["point_roles"][index]
        if key:
            assert adjacent == sorted(mapping[pair] for pair in key[3])
    assert vertices == list(range(len(payload["point_roles"])))
    replay = native.evaluate_document([seed(data)], [])
    assert not replay["frames"] and not replay["resolved_refs"]
    result = replay["bodies"][3]
    metrics = result["metrics"]
    assert metrics["manifold"] and metrics["valid"] and metrics["solid_count"] == 1
    for key in ("face_count", "void_count", "volume", "area", "bounds", "centroid"):
        np.testing.assert_allclose(metrics[key], source["metrics"][key], rtol=1e-6, atol=1e-5)
    faces = {face["role"]: face for face in result["faces"]}
    assert sorted(faces) == sorted(roles)
    for original, role in zip(source["faces"], roles, strict=True):
        restored = faces[role]
        assert restored["feature"] == 42 and restored["planar"] == original["planar"]
        if restored["planar"]:
            for key in ("o", "u", "v"):
                np.testing.assert_allclose(restored["frame"][key], original["frame"][key], atol=1e-6)


def test_result_seed_accepts_face_supported_pocket_only_in_target_body():
    source = sample_document()
    snapshot = evaluate(source, export_bodies=(0,))
    payload = snapshot["exports"][0]
    top = top_face(snapshot, source.features[0])
    support = {"feature": 42, "role": payload["roles"][top["index"]]}
    sketch = {"id": 43, "body_id": 3, "support": support,
              "entities": [dict(circle(50, 30, 6), id=1)]}
    pocket = {"kind": "Pocket", "id": 44, "body_id": 3, "sketch": sketch, "reverse": False,
              "length": 10., "through_all": True, "direction_ref": {"kind": "normal"}}
    other = seed(payload["data"], identifier=41, owner=2)
    result = native.evaluate_document([other, seed(payload["data"]), pocket], [sketch], export_bodies=(3,))
    assert set(result["exports"]) == {3}
    volume = snapshot["metrics"]["volume"]
    assert result["bodies"][2]["metrics"]["volume"] == pytest.approx(volume)
    assert result["bodies"][3]["metrics"]["volume"] == pytest.approx(volume - 90 * math.pi)
    assert {f["feature"] for f in result["bodies"][3]["faces"]} == {42, 44}


def test_result_rejects_empty_source_invalid_data_duplicate_roles_and_second_seed():
    with pytest.raises(RuntimeError, match="no solid"):
        native.evaluate_document([], [], export_bodies=(0,))
    with pytest.raises(RuntimeError, match="Invalid"):
        native.evaluate_document([seed(b"not solid data")], [])
    data = evaluate(sample_document(), export_bodies=(0,))["exports"][0]["data"]
    lines = data.splitlines(keepends=True)
    face = lines.index(b"//Face Data\n") + 4
    # Give two faces the same UserIndex1 in the native ASCII file.
    fields = lines[face].split()
    fields[2] = lines[face + 2].split()[2]
    lines[face] = b" ".join(fields) + b"\n"
    with pytest.raises(RuntimeError, match="ambiguous"):
        native.evaluate_document([seed(b"".join(lines))], [])
    with pytest.raises(RuntimeError, match="first solid"):
        native.evaluate_document([seed(data), seed(data, identifier=43)], [])
