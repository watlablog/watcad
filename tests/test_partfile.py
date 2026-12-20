"""Whole-file compatibility, rebuild failure and worker recovery."""

from copy import deepcopy
from pathlib import Path
import time

import pytest

from watcad.document import evaluate, sample_document
from watcad.partfile import load_history, save_candidate
from watcad.storage import read_part, write_part
from watcad.worker import ModelingProcess


EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "m24" / "Plate R1.watPart"


def test_v1_example_and_view_only_save(tmp_path):
    history, view = load_history(EXAMPLE)
    assert history.document.name == "Plate R1"
    assert len(history.session.operations) == 4 and not history.undo_stack
    assert history.snapshot["metrics"]["face_count"] == 35
    assert history.snapshot["metrics"]["volume"] == pytest.approx(58691.669, abs=.001)
    assert "hidden_planes" not in view and not history.hidden_planes
    history.hidden_planes.update({"XY", "ZX"})
    assert not history.dirty
    view["hidden_planes"] = sorted(history.hidden_planes)
    view["parallel_scale"] = 82
    path = tmp_path / "New Plate.watPart"
    saved, _ = save_candidate(history, path, view, None)
    assert saved["document"]["document_id"] != history.session.document_id
    assert saved["document"]["model_revision"] == history.session.model_revision
    reopened, restored = load_history(path)
    assert restored == view
    assert reopened.hidden_planes == {"XY", "ZX"}
    assert reopened.session.operations == history.session.operations
    assert reopened.document.features == history.document.features
    assert reopened.snapshot["topology_keys"] == history.snapshot["topology_keys"]


@pytest.mark.parametrize("invalid", [
    {"active_body": -1}, {"hidden_bodies": [0, 0]}, {"visible_sketches": [True]},
    {"hidden_planes": ["XY", "XY"]}, {"hidden_planes": ["XZ"]},
    {"hidden_planes": "YZ"}, {"hidden_planes": [0]},
    {"style": "unknown"}, {"position": [1, 2]}, {"up": [0, 0, 0]}, {"parallel_scale": 0},
    {"rotation_center": ["x", 0, 0]}, {"position": [1, 2, 3], "focal_point": [1, 2, 3]},
])
def test_bad_view_rejected_before_modeling(tmp_path, invalid, monkeypatch):
    path = tmp_path / "invalid.watPart"
    record, _ = read_part(EXAMPLE)
    record["view_state"].update(invalid)
    write_part(path, record, None)
    monkeypatch.setattr("watcad.partfile.evaluate", lambda doc: pytest.fail("unexpected native call"))
    with pytest.raises(ValueError):
        load_history(path)


def test_open_failure_then_edit_current_document(tmp_path):
    record, _ = read_part(EXAMPLE)
    path = tmp_path / "bad-radius.watPart"
    changed = deepcopy(record)
    changed["model"]["features"][-1]["radius"] = 1000.
    write_part(path, changed, None)
    worker = ModelingProcess()
    results = []

    def receive(result, message):
        results.append((result, message))

    def wait():
        end = time.monotonic() + 20
        while not results:
            assert time.monotonic() < end
            worker.poll()
            time.sleep(.01)
        return results.pop()

    try:
        worker.open_part(path, receive)
        result, message = wait()
        assert not result and "EdgeFillet" in message
        # Simulate an independent loss of the worker while opening a file.
        worker.open_part(EXAMPLE, receive)
        worker.process.terminate()
        result, message = wait()
        assert not result and "stopped" in message
        current = sample_document()
        current.features[0]["length"] = 13.
        worker.submit(current, receive)
        result, message = wait()
        assert not message and result["metrics"] == evaluate(current)["metrics"]
    finally:
        worker.close()
