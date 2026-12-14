import numpy as np
import pytest

from watcad.geometry import evaluate_case
from watcad.viewdata import DisplayData, Selection, prepare_cases


@pytest.mark.parametrize("holes", [0, 1, 4])
def test_source_faces_edges_and_copied_arrays(holes):
    result = evaluate_case(holes)
    data = DisplayData.from_snapshot(result["snapshot"])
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


def test_failed_shape_is_not_displayed(monkeypatch):
    monkeypatch.setattr("watcad.geometry.evaluate_case", lambda holes: {
        "passed": False, "checks": [{"name": "形状妥当性", "passed": False}]})
    with pytest.raises(RuntimeError, match="0穴.*形状妥当性"):
        prepare_cases()
