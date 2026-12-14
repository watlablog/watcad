"""Real-kernel integration checks and independent negative controls."""

import copy
import json
import subprocess
import sys

import numpy as np
import pytest

from watcad.geometry import check_snapshot, evaluate_case, native, section_loops


@pytest.fixture(scope="module", params=[0, 1, 4])
def case(request, tmp_path_factory):
    path = tmp_path_factory.mktemp(f"plate-{request.param}") / "body.smb"
    result = evaluate_case(request.param, path)
    return result, path


def test_real_geometry_and_independent_roundtrip(case):
    result, path = case
    assert result["passed"], [c for c in result["checks"] if not c["passed"]]
    assert path.stat().st_size > 0
    assert len(section_loops(result["snapshot"]["section"])) == 1 + result["hole_count"]
    # Another process has no access to the creating process's BRep/context.
    script = (
        "import json,sys; from watcad.geometry import native; "
        "print(json.dumps(native.load_brep(sys.argv[1])['metrics']))"
    )
    process = subprocess.run([sys.executable, "-c", script, str(path)], capture_output=True, text=True, check=True)
    restored = json.loads(process.stdout)
    assert restored["valid"]
    assert restored["solid_count"] == 1
    assert np.allclose(restored["centroid"], result["expected"]["centroid"], rtol=0, atol=1e-5)
    assert restored["volume"] == pytest.approx(result["expected"]["volume"], rel=1e-6)


def test_validation_rejects_wrong_volume(case):
    result, _ = case
    snapshot = copy.deepcopy(result["snapshot"])
    snapshot["metrics"]["volume"] *= 1.01
    assert not next(c["passed"] for c in check_snapshot(snapshot, result["hole_count"]) if c["name"] == "体積")


def test_validation_rejects_lost_face_mapping(case):
    result, _ = case
    snapshot = copy.deepcopy(result["snapshot"])
    snapshot["mesh"]["triangle_face_ids"][0] = -1
    assert not all(c["passed"] for c in check_snapshot(snapshot, result["hole_count"]))


def test_validation_rejects_wrong_void_classification(case):
    result, _ = case
    snapshot = copy.deepcopy(result["snapshot"])
    snapshot["samples"][0]["material"] = not snapshot["samples"][0]["material"]
    assert not all(c["passed"] for c in check_snapshot(snapshot, result["hole_count"]))


@pytest.mark.parametrize("holes", [-1, 2, 3, 5])
def test_native_rejects_unsupported_cases(holes):
    with pytest.raises(ValueError):
        native.evaluate_case(holes)


def test_missing_native_file_reports_api_error(tmp_path):
    with pytest.raises(RuntimeError, match="SmApiReadBrepFromFile.*SmStatus"):
        native.load_brep(str(tmp_path / "missing.smb"))


def test_section_rejects_open_loop():
    with pytest.raises(ValueError, match="closed loops"):
        section_loops([[[0, 0, 5], [10, 0, 5]]])
