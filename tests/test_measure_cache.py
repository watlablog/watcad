"""Lifetime, exact picks and fail-safe recovery of interactive measurements."""

from copy import deepcopy
import time
import weakref

import pytest

from watcad.document import History, sample_document
from watcad.measurecache import MeasureCache, RestoreGeometry
from watcad.measurement import solid_target
from watcad.partfile import load_history, save_candidate
from watcad.worker import ModelingProcess

from test_bodyfile import VIEW


def thickness(snapshot):
    targets = [solid_target(snapshot, "face", i) for i in (5, 4)]
    return dict(id=-1, kind="between", targets=targets, modes=["surface", "surface"],
                exact=True, supplement=False)


def test_exact_picks_and_trimmed_face_use_one_generation(monkeypatch):
    cache = MeasureCache()
    snapshot = cache.evaluate(sample_document())
    token = snapshot["_measure_token"]
    cache.retain([token])

    def unexpected(*args, **kwargs):
        pytest.fail("Interactive measurements should not replay the history.")

    monkeypatch.setattr("watcad.measurecache.evaluate", unexpected)
    monkeypatch.setattr("watcad.document.evaluate", unexpected)
    query = thickness(snapshot)
    top = query["targets"][0]
    for _ in range(3):
        result = cache.measure(token, query)
        assert result["distance"] == pytest.approx(10.) and not result["approx"]
    center = solid_target(snapshot, "edge", 16)
    gap = cache.measure(token, dict(query, targets=[center, top], modes=["center", "surface"]))
    assert gap["distance"] == pytest.approx(3.) and not gap["approx"]
    query["targets"][0] = dict(top, hit=[30., 25., 10.002])
    query["modes"][0] = "pick"
    original = deepcopy(query)
    result = cache.measure(token, query)
    assert result["points"][0] == pytest.approx([30., 25., 10.], abs=1.e-6)
    assert result["distance"] == pytest.approx(10.) and not result["approx"]
    assert query == original


def test_release_unpinned_results_and_do_not_serialize_tokens(tmp_path):
    cache = MeasureCache()
    doc = sample_document()
    snapshot = cache.evaluate(doc)
    first = snapshot["_measure_token"]
    cache.retain([first])
    original = weakref.ref(cache.entries[first].context)
    path = tmp_path / "Plate.watPart"
    record, _ = save_candidate(History(doc, snapshot), path, VIEW, None)
    assert first not in str(record) and "_measure_token" not in str(record)
    opened, _ = load_history(path, evaluator=cache.evaluate)
    second = opened.snapshot["_measure_token"]
    assert first != second
    duplicate = weakref.ref(cache.entries[second].context)
    cache.retain([first, second])
    for _ in range(3):
        cache.evaluate(doc)
        assert len(cache.entries) == 3
    cache.retain([first])
    assert duplicate() is None and original() is not None
    assert cache.measure(second, thickness(snapshot)) is None
    cache.retain([])
    assert original() is None and not cache.entries


def test_restore_rejects_stale_geometry_and_changed_local_indices():
    cache = MeasureCache()
    doc = sample_document()
    snapshot = cache.evaluate(doc)
    token = snapshot["_measure_token"]
    cache.retain([])
    query = thickness(snapshot)
    changed = doc.clone()
    changed.features[0]["length"] = 15.
    with pytest.raises(ValueError, match="changed"):
        cache.measure(token, query, RestoreGeometry.capture(changed, snapshot))
    assert token not in cache.entries

    restore = RestoreGeometry.capture(doc, snapshot)
    restore.order = b"changed"
    assert cache.measure(token, query, restore)["distance"] == pytest.approx(10.)
    query["targets"][0] = dict(kind="face", body=0, index=5)
    with pytest.raises(ValueError, match="element order"):
        cache.measure(token, query)


def test_worker_uses_only_latest_selection_and_recovers_once_after_restart():
    worker = ModelingProcess()
    replies, restores = [], []
    doc = sample_document()

    def received(value, error):
        assert not error, error
        replies.append(value)

    def wait():
        deadline = time.monotonic() + 20
        while not replies:
            assert time.monotonic() < deadline
            worker.poll()
            time.sleep(.002)
        return replies.pop()

    def supply():
        restores.append(True)
        return doc

    def stale(*args):
        pytest.fail("An obsolete selection was delivered.")

    try:
        worker.submit(doc, received)
        snapshot = wait()
        query = thickness(snapshot)
        worker.retain_measures([snapshot])
        worker.measure(snapshot, query, stale, document=supply)
        worker.measure(snapshot, query, received, document=supply)
        assert wait()["distance"] == pytest.approx(10.) and not restores
        worker.measure(snapshot, query, stale, document=supply)
        worker.cancel()
        worker.close()
        for _ in range(2):
            worker.measure(snapshot, query, received, document=supply)
            assert wait()["distance"] == pytest.approx(10.)
        assert len(restores) == 1
        worker.retain_measures([])
        worker.retain_measures([snapshot])
        worker.measure(snapshot, query, received, document=supply)
        assert wait()["distance"] == pytest.approx(10.) and len(restores) == 2
    finally:
        worker.close()
