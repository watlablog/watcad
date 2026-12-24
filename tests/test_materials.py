"""The same Part properties drive the headless API, saved labels and the console."""

from dataclasses import replace
import math

import numpy as np
import pytest

from watcad import bodycopy, materials
from watcad.cadscript import execute
from watcad.document import History, PartDocument, evaluate, rectangle, sample_document


def test_plate_assignment_never_rebuilds_or_overwrites_fixed_measures(monkeypatch):
    doc = sample_document()
    doc.appearance[("body", 0)] = {"color": "#1166ee", "transparency": 30}
    history = History(doc, evaluate(doc))
    initial = materials.mass_properties(history)
    assert "provisional" in initial["notes"][-1]
    assert initial["volume"] == pytest.approx((6000 - 36*math.pi)*10)
    assert initial["mass"] == pytest.approx(.058869026645)
    draft = history.draft()
    for fixed in (False, True):
        draft.add_measure("inertia", [{"kind": "part"}], initial, fixed=fixed)
    history.commit(draft, history.snapshot)
    mesh = history.snapshot["mesh"]
    original_revision = history.session.model_revision
    monkeypatch.setattr("watcad.document._evaluate_native", lambda *_a, **_kw: pytest.fail("Geometry replay"))
    for material, ratio in zip(materials.presets(), (7.85, 7.93, 2.68), strict=True):
        assert materials.set_material(history, material)
        assert not materials.set_material(history, material)
        assert history.snapshot["mesh"] is mesh
        assert history.session.model_revision == original_revision
        assert history.document.appearance == doc.appearance
        live, fixed = history.document.measures
        assert fixed["result"] == initial
        r = materials.mass_properties(history, body_id=0)
        assert r == live["result"]
        for key in ("area", "volume", "centroid"):
            assert r[key] == initial[key]
        for key in ("mass", "principal", "inertia"):
            assert np.allclose(r[key], np.asarray(initial[key]) * ratio)
    changed = replace(material, name="A5052 test", density=2700., poisson_ratio=.31)
    assert changed.modified and not material.modified
    assert materials.set_material(history, changed)
    assert materials.mass_properties(history)["mass"] == pytest.approx(.158946372)
    assert materials.set_material(history, None)
    assert history.document.measures[0]["result"] == initial
    assert history.undo() and history.document.material == changed
    assert history.redo() and history.document.material is None


@pytest.mark.parametrize("mode", ["history", "result"])
def test_body_paste_uses_destination_material(mode):
    source = sample_document()
    source.material = materials.preset("SUS304")
    clipboard = bodycopy.capture(source, evaluate(source, export_bodies=(0,)), [0])
    dest = PartDocument(material=materials.preset("A5052"))
    draft, snapshot, (body,) = bodycopy.paste(dest, clipboard, mode=mode)
    history = History(draft, snapshot)
    assert history.document.material == materials.preset("A5052")
    assert materials.mass_properties(history, body_id=body)["mass"] == pytest.approx(.1577689914)
    assert source.material == materials.preset("SUS304")


def test_all_bodies_share_density_and_boolean_tool_counted_once():
    doc = PartDocument()
    second = doc.add_body()["id"]
    for owner, x in ((0, 0), (second, 5)):
        s = doc.add_sketch({"plane": "XY"}, [rectangle(x, 0, 10, 10)], body_id=owner)
        doc.add_feature("Pad", s["id"], length=10.)
    history = History(doc, evaluate(doc))
    materials.set_material(history, materials.preset("SS400"))
    assert materials.mass_properties(history)["mass"] == pytest.approx(.01570)
    assert materials.mass_properties(history, body_id=second)["mass"] == pytest.approx(.00785)
    draft = history.draft()
    draft.add_boolean("Add", second)
    history.commit(draft, evaluate(draft))
    result = materials.mass_properties(history)
    assert result["bodies"] == [0]
    assert result["mass"] == pytest.approx(.011775)
    assert materials.mass_properties(history, body_id=second)["mass"] == pytest.approx(.00785)


def test_python_console_uses_assigned_density_and_retains_explicit_trial():
    doc = sample_document()
    doc.material = materials.preset("SS400")
    draft, _, _, report = execute(doc, "measure_inertia(density=1000)\nmeasure_inertia(keep=True)")
    trial, saved = (row[2] for row in report["measurements"])
    assert trial["density"] == 1000 and "Trial" in trial["notes"][-1]
    assert saved["density"] == 7850 and draft.measures[0]["result"] == saved
    with pytest.raises(ValueError, match="trial density"):
        execute(doc, "measure_inertia(density=1000,keep=True)")
    draft.features[0]["length"] = 15.
    rebuilt = History(draft, evaluate(draft))
    assert rebuilt.document.measures[0]["result"]["mass"] == pytest.approx(1.5 * saved["mass"])


@pytest.mark.parametrize("kwargs", [
    {"poisson_ratio": -1.}, {"poisson_ratio": .5}, {"young_modulus_gpa": 0.},
    {"density": float("nan")}, {"density": -1}, {"density": True},
    {"young_modulus_gpa": float("inf")}, {"name": "  "}, {"name": "bad\nname"},
])
def test_reject_invalid_properties(kwargs):
    with pytest.raises(ValueError):
        replace(materials.preset("SS400"), **kwargs)
