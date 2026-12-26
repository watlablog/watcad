"""The solved Kirsch gallery files remain self-contained when moved in pairs."""
from math import pi
import shutil

import numpy as np
import pytest

from watcad import partfile
from watcad.samples import PARTS, SIMULATIONS, detach_simulation
from watcad.sim.evaluations import evaluate
from watcad.sim.storage import read_sim


@pytest.mark.parametrize("quarter", [False, True])
def test_saved_kirsch_sample_is_editable_relocatable_and_solved(tmp_path, quarter):
    title = "Kirsch Plate Quarter" if quarter else "Kirsch Plate"
    part, analysis = (next(item for item in collection if item.title == title)
                      for collection in (PARTS, SIMULATIONS))
    for sample in (part, analysis):
        assert sample.thumbnail.read_bytes().startswith(b"\x89PNG")
        shutil.copyfile(sample.path, tmp_path / sample.path.name)
    assert part.thumbnail != analysis.thumbnail
    doc, source = read_sim(tmp_path / analysis.path.name)
    assert source == tmp_path / part.path.name
    history, _ = partfile.load_history(source)
    assert [f["kind"] for f in history.document.features] == ["Pad", "Pocket"]
    assert history.snapshot["metrics"]["volume"] == pytest.approx((20000 - 25*pi)/(4 if quarter else 1))
    assert not doc.bind(history)
    assert len(doc.cases) == (2 if quarter else 1)
    assert len(doc.meshes) == len(doc.specs) == 1
    assert doc.view["mode"] == "results"
    assert doc.view["field"] == "Von Mises [MPa]"
    for i, case in enumerate(doc.cases):
        assert doc.status(case) == "Up to date"
        assert len(case["restraints"]) == 3
        assert any(c["type"] == "vertex_displacement" for c in case["restraints"])
        assert case["loads"][0]["type"] == ("traction" if i else "force")
        result = doc.results[case["id"]]
        assert result.metrics["material"]["poisson_ratio"] == (0. if i else .3)
        assert result.metrics["force_error"] < 1.e-4
        assert result.metrics["moment_error"] < 1.e-3
        items = case["evaluations"]
        assert len(items) == 4
        for item in items:
            values = evaluate(result, item)
            assert values["valid"].all()
            assert np.all(np.isfinite(values[item["field"]]))
        a = evaluate(result, items[1])
        assert a["hoop_stress"][0] < 0. and a["hoop_stress"][90] > 0.
        assert a["angle_deg"][-1] == (90. if quarter else 360.)

    original = doc.source["document_id"]
    detach_simulation(doc, history)
    assert doc.source["document_id"] == history.session.document_id != original
    assert doc.path is None and history.session.path is None
    assert all(doc.status(case) == "Up to date" for case in doc.cases)
