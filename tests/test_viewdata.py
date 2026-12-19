import numpy as np
import pytest

from watcad.geometry import evaluate_case
from watcad.viewdata import DisplayData, Selection, assemble_snapshot, prepare_cases


@pytest.mark.parametrize("holes", [0, 1, 4])
def test_source_faces_edges_and_copied_arrays(holes):
    result = evaluate_case(holes)
    data = DisplayData.from_snapshot(result["snapshot"])
    assert data.corner_points.shape == (8, 3)
    assert not data.corner_points.flags.writeable and not data.point_body_ids.flags.writeable
    assert not data.point_body_ids.any()
    assert data.accepts(Selection(3, "point", 7), 3)
    for generation, index in [(2, 0), (3, -1), (3, 8)]:
        assert not data.accepts(Selection(generation, "point", index), 3)
    assert len(set(data.face_ids)) == result["snapshot"]["metrics"]["face_count"]
    for index in set(data.face_ids):
        assert data.accepts(Selection(3, "face", int(index)), 3)
    assert np.array_equal(data.triangles, result["snapshot"]["mesh"]["triangles"])
    for index, edge in enumerate(data.edges):
        assert data.accepts(Selection(3, "edge", index), 3)
        assert np.array_equal(edge, result["snapshot"]["mesh"]["edges"][index])
        assert not edge.flags.writeable
    assert not data.accepts(Selection(2, "face", 0), 3)
    assert not data.accepts(Selection(3, "face", -1), 3)
    assert not data.accepts(Selection(3, "edge", len(data.edges)), 3)


def test_prepare_all_real_cases():
    cases = prepare_cases()
    assert set(cases) == {0, 1, 4}
    assert all(case["passed"] and len(case["checks"]) == 10 for case in cases.values())
    assert all("restored" not in case["snapshot"] for case in cases.values())


def test_coincident_body_corners_keep_separate_owners():
    from watcad.document import PartDocument, evaluate, rectangle

    doc = PartDocument()
    other = doc.add_body()["id"]
    for owner in (0, other):
        sketch = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 2, 2)], body_id=owner)
        doc.add_feature("Pad", sketch["id"])
    snapshot = evaluate(doc)
    data = DisplayData.from_snapshot(snapshot)
    assert data.point_body_ids.tolist() == [0] * 8 + [other] * 8
    assert {tuple(p) for p in data.corner_points[:8]} == {tuple(p) for p in data.corner_points[8:]}
    filtered = DisplayData.from_snapshot(assemble_snapshot(snapshot, {0}))
    assert filtered.point_body_ids.tolist() == [other] * 8
    assert not assemble_snapshot(snapshot, {0, other})["point_body_ids"]


def test_corner_data_accepts_no_corners_and_rejects_invalid_mappings():
    snapshot = evaluate_case(0)["snapshot"]
    snapshot["mesh"]["corner_points"] = []
    data = DisplayData.from_snapshot(snapshot)
    assert data.corner_points.shape == (0, 3)
    assert not data.accepts(Selection(1, "point", 0), 1)
    for coords in ([[1, 2]], [[np.nan, 0, 0]]):
        snapshot["mesh"]["corner_points"] = coords
        with pytest.raises(ValueError, match="corner"):
            DisplayData.from_snapshot(snapshot)
    snapshot["mesh"]["corner_points"] = [[0, 0, 0]]
    with pytest.raises(ValueError, match="corner"):
        DisplayData.from_snapshot({**snapshot, "point_body_ids": []})


def test_failed_shape_is_not_displayed(monkeypatch):
    monkeypatch.setattr("watcad.geometry.evaluate_case", lambda holes: {
        "passed": False, "checks": [{"name": "形状妥当性", "passed": False}]})
    with pytest.raises(RuntimeError, match="0穴.*形状妥当性"):
        prepare_cases()
