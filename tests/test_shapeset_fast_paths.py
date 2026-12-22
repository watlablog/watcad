"""Every ShapeSet command can append to an unchanged solid without rebuilding it."""
import pickle

import pytest

from watcad.document import History, evaluate, sample_document
from watcad.geohistory import KINDS
from watcad.measurecache import MeasureCache
from watcad.measurement import solid_target

from test_shape_operations import add, line


@pytest.fixture(scope="module")
def plate():
    # Include earlier curves and sheets whose exact definitions stay in the worker.
    doc = sample_document()
    middle = add(doc, "Plane", method="offset", plane="XY", offset=5)
    x = line(doc, [-5, 0, 0], [5, 0, 0])
    y = line(doc, [0, -4, 0], [0, 4, 0])
    z = line(doc, [5, 0, 0], [5, 0, 20])
    above = line(doc, [30, 20, 15], [60, 20, 15])
    a, b = [add(doc, "Extrude", profile=[c], direction="Z", length=20) for c in (x, y)]
    cache = MeasureCache()
    base = cache.evaluate(doc)
    cache.retain([base["_measure_token"]])
    top = solid_target(base, "face", next(f["index"] for f in base["faces"] if f["role"] == 2))
    edge = solid_target(base, "edge", next(i for i, path in enumerate(base["mesh"]["edges"])
                        if len(path) == 2 and all(abs(p[2] - 10) < 1.e-6 for p in path)))
    sketch = {"sketch": doc.sketches[0]["id"]}
    cases = {
        "Point": dict(method="on_surface", surface=top, u=.5, v=.5),
        "Plane": dict(method="offset", plane=top, offset=4),
        "Line": dict(method="normal", surface=top, point=[50, 30, 10], end=8),
        "Circle": dict(method="center_radius", center=[50, 30, 10], plane=top, radius=7),
        "Arc": dict(method="three_points", points=[[0, 0, 0], [1, 1, 0], [2, 0, 0]]),
        "Spline": dict(points=[[0, 0, 0], [5, 3, 1], [8, 0, 2]]),
        "Extrude": dict(profile=[sketch], direction="Z", length=3),
        "Revolve": dict(profile=[z], axis="Z", angle=180),
        "Fill": dict(profile=[sketch]),
        "Projection": dict(projected=[above], support=top, direction="Z"),
        "Intersection": dict(first={"solid": 0}, second=middle),
        "Boundary": dict(source=edge, mode="complete"),
        "Extract": dict(elements=[top]),
        "Extract-edge": dict(elements=[edge]),
        "Extract-sketch": dict(elements=[sketch]),
        "Extract-legacy": dict(surface=top),
        "Join": dict(elements=[x, z]),
        "Split": dict(target=a, cutter=b, other=True),
        "Trim": dict(target=a, cutter=b, remove=[[1, 0, 5], [0, -2, 5]]),
        "Split-curve": dict(target=x, cutter=y),
        "Trim-curve": dict(target=x, cutter=y),
    }
    return History(doc, base), cache, cases


@pytest.mark.parametrize("case", [*KINDS, "Extract-edge", "Extract-sketch", "Extract-legacy",
                                  "Split-curve", "Trim-curve"])
def test_append_matches_full_replay_without_solid_build(plate, case, monkeypatch):
    history, cache, cases = plate
    base = history.snapshot
    draft = history.draft()
    key = draft.add_geometry(case.split("-")[0], **cases[case])["id"]
    expected = evaluate(draft)["geometries"][key]

    def unexpected(*args, **kwargs):
        pytest.fail(f"{case} replayed an unchanged solid")

    monkeypatch.setattr("watcad.document._evaluate_native", unexpected)
    result = cache.extend_geometry(draft, base["_measure_token"])
    assert result["bodies"] is base["bodies"]
    assert result["_measure_token"] != base["_measure_token"]
    assert key not in base["geometries"]
    assert not result.get("exports")
    assert result["geometries"][key] == expected
    pickle.dumps(result)  # No worker-only native handles in UI snapshots.


def test_extract_tangency_visits_a_long_chain_once(monkeypatch):
    from watcad import shapeops

    visits = []

    def edges(*args):
        visits.append(True)
        for i in reversed(range(200)):
            yield dict(face=i, tangent=True, adjacent=[i, i + 1])
        yield dict(face=200, tangent=True, adjacent=[200, 0])
        yield dict(face=200, tangent=False, adjacent=[200, 201])

    monkeypatch.setattr(shapeops, "_edges", edges)
    specs = shapeops._expanded(None, dict(kind="Sheet", patch=0, spec={}))
    assert [s["face"] for s in specs] == list(range(201))
    assert len(visits) == 1


def test_tangent_extract_on_rounded_plate_preserves_all_face_integrals(monkeypatch):
    from pathlib import Path
    from watcad.partfile import load_history

    cache = MeasureCache()
    path = Path(__file__).resolve().parents[1] / "docs/m24/Plate R1.watPart"
    history, _ = load_history(path, evaluator=cache.evaluate)
    base = history.snapshot
    faces = base["bodies"][0]["measure_items"]["face"]
    top = max((i for i, f in enumerate(faces) if f["kind"] == "plane" and f["normal"][2] > .99),
              key=lambda i: faces[i]["area"])
    draft = history.draft()
    ref = solid_target(base, "face", top)
    key = add(draft, "Extract", elements=[ref], propagation="tangent")["geometry"]
    monkeypatch.setattr("watcad.document._evaluate_native", lambda *a, **kw: pytest.fail("Solid rebuilt"))
    result = cache.extend_geometry(draft, base["_measure_token"])
    sheet = result["geometries"][key]
    assert len(sheet["faces"]) == len(faces) == 35
    assert sheet["area"] == pytest.approx(sum(f["area"] for f in faces), abs=1e-8)
    assert sorted(f["centroid"] for f in sheet["faces"]) == sorted(f["centroid"] for f in faces)
    assert "source_faces" not in cache.entries[result["_measure_token"]].exact_geometry[key]["spec"]
