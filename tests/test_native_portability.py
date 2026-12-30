"""Cross-ABI invariants for SMLib and the persistent Part topology."""

import math
import sys

import pytest

from watcad import _watcad_native as native
from watcad.document import History, PartDocument, circle, evaluate, rectangle
from watcad.dressup import candidate, resolve_targets
from watcad.partfile import load_history, save_candidate
from watcad.storage import read_part


VIEW = {
    "active_body": 0, "hidden_bodies": [], "visible_sketches": [], "style": "edges",
    "position": [0, 0, 200], "focal_point": [0, 0, 0], "up": [0, 1, 0],
    "parallel_scale": 100, "rotation_center": [0, 0, 0],
}
OFFSETS = (0, 1 << 32, 1 << 53)
LAST = OFFSETS[-1]
TOP = (LAST + 7, 2)
FRONT = (LAST + 7, 100 + (LAST + 6) * 1000)
FACE = ("face", 0, "face", (FRONT,))
EDGE = ("edge", 0, "line", (TOP, FRONT))


def _part(offsets=OFFSETS):
    # Each pad ID and each corresponding profile role share their low 32 bits.
    doc = PartDocument()
    for index, offset in enumerate(offsets):
        doc.next_id = 5 + offset
        sketch = doc.add_sketch({"plane": "XY"}, [rectangle(12 * index, 0, 8, 5)])
        doc.add_feature("Pad", sketch["id"], length=2 + index)
    return doc


def _check_part(path, height):
    record, _ = read_part(path)
    topology = record["validation"]["bodies"][0]["topology"]
    expected = {(7 + offset, role) for offset in OFFSETS
                for role in (1, 2, *(6100 + offset * 1000 + i for i in range(4)))}
    assert {tuple(keys[0]) for _, _, _, keys in topology["face"]} == expected
    assert {tuple(key) for _, _, _, keys in topology["edge"] for key in keys} == expected
    history, view = load_history(path)
    assert history.document.appearance[FACE] == {"color": "#123456"}
    assert history.document.appearance[EDGE] == {"color": "#925326"}
    # Check the actual support plane and both endpoints of the corresponding
    # edge after replay. A different box with the same low bits must not match.
    snapshot = history.snapshot
    assert snapshot["frames"][LAST + 8]["o"] == pytest.approx([0, 0, height])
    edge, = (e for e in snapshot["edge_refs"] if e and tuple(map(tuple, e["faces"])) == EDGE[3])
    a, b = sorted(edge["points"])
    assert a == pytest.approx([24, 0, height])
    assert b == pytest.approx([32, 0, height])
    return history, view


def test_colliding_low_words_survive_save_rebuild_edit_resave(tmp_path):
    if sys.platform == "win32":
        assert native._narrow_tags
    path = tmp_path / "部品 64.watPart"
    doc = _part()
    doc.add_sketch({"feature": TOP[0], "role": TOP[1]}, [circle(26, 2, 1)])
    doc.appearance[FACE] = {"color": "#123456"}
    doc.appearance[EDGE] = {"color": "#925326"}
    save_candidate(History(doc, evaluate(doc)), path, VIEW, None)
    history, view = _check_part(path, 4)
    draft = history.draft()
    draft.features[-1]["length"] = 8
    history.commit(draft, evaluate(draft))
    save_candidate(history, path, view, history.session.stamp)
    _check_part(path, 8)


def test_retained_context_and_as_result_have_independent_identities():
    context = native.MeasureContext()
    evaluate(_part(), measure_context=context)
    # Same geometry with different source IDs in a different tag generation.
    # Neither the transient tags nor their generation may reach the payload.
    other = evaluate(_part((10, 20, 30)), export_bodies=(0,))
    payload = context.sheet_support(0)
    assert payload["data"] == other["exports"][0]["data"]
    assert b"\r\n" not in payload["data"]
    assert payload["roles"] == list(range(1, 19))
    owner = (1 << 32) + 3
    feature = dict(kind="Solid", id=LAST + 13, body_id=owner, name="Solid.1", data=payload["data"])
    restored = native.evaluate_document([feature], [])
    faces = restored["bodies"][owner]["faces"]
    assert {(f["feature"], f["role"]) for f in faces} == {(LAST + 13, i) for i in range(1, 19)}


def test_nested_evaluation_restores_outer_tags_even_after_error():
    doc = PartDocument()
    doc.next_id = (1 << 32) + 5
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 8, 5)])
    doc.add_feature("Pad", sketch["id"], length=5)
    before = evaluate(doc)
    fillet = doc.add_dress_up("EdgeFillet")
    fillet["targets"] = [candidate(before, fillet, "edge", 0)]
    edge, = resolve_targets(before, fillet)

    def callback(feature, snapshot):
        evaluate(_part())
        with pytest.raises(RuntimeError, match="has no solid"):
            native.evaluate_document([], [], export_bodies=(777,))
        return {**feature, "edges": [edge]}

    result = native.evaluate_document(*doc.payload(), resolve_dressup=callback)
    faces = result["bodies"][0]["faces"]
    assert {(f["feature"], f["role"]) for f in faces} == {
        (f["feature"], f["role"]) for f in before["faces"]
    } | {(fillet["id"], edge["role"])}


def test_pattern_roles_match_pre_port_lp64_values():
    doc = PartDocument()
    doc.next_id = (1 << 32) + 5
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(12, -5, 8, 10)])
    doc.add_feature("Pad", sketch["id"], length=5)
    pattern = doc.add_pattern(None, {"kind": "global", "axis": "Z"}, 4)
    roles = evaluate(doc)["pattern_role_maps"][pattern["id"]]
    assert {tuple(r["source"]): r["role"] for r in roles} == {
        (4294967303, 1): 12167404866160678,
        (4294967303, 2): 12164106331276045,
        (4294967303, 4294967302100): 15448107043749271,
        (4294967303, 4294967302101): 15449206555377482,
        (4294967303, 4294967302102): 15445908020492849,
        (4294967303, 4294967302103): 15447007532121060,
    }


def test_native_file_api_unicode_path(tmp_path):
    path = str(tmp_path / "四穴 plate.smb")
    native.evaluate_case(4, path)
    metrics = native.load_brep(path)["metrics"]
    assert metrics["valid"] and metrics["face_count"] == 10
    assert metrics["volume"] == pytest.approx((6000 - 36 * math.pi) * 10)
