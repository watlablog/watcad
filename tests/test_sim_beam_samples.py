"""Three independent chapters use the same solved beam and the same measurement points."""
import shutil
from pathlib import Path

import pytest

from watcad import partfile, samples
from watcad.sim.evaluations import evaluate
from watcad.sim.pair import open_sim, save_pair


def test_copyable_tutorial_examples_match_the_completed_lessons():
    tutorials = Path(__file__).resolve().parents[1] / "docs" / "tutorials"
    python = (tutorials / "python-cantilever.md").read_text(encoding="utf-8")
    markdown = (tutorials / "cantilever-report.md").read_text(encoding="utf-8")
    for sample in (samples.BEAM_PYTHON, samples.BEAM_REPORT):
        doc, _ = open_sim(sample.path)
        script, = [s for s in doc.scripts.items.values() if s.kind == "script"]
        assert f"```python\n{script.source.rstrip()}\n```" in python
        if sample == samples.BEAM_REPORT:
            page, = [p for p in doc.reports.items.values() if p.kind == "document"]
            assert f"```markdown\n{page.source.rstrip()}\n```" in markdown


def test_beam_lessons_add_the_comparison_then_the_report(tmp_path):
    part = next(s for s in samples.PARTS if s.title == "Cantilever Beam")
    copied_part = tmp_path / part.path.name
    shutil.copyfile(part.path, copied_part)
    assert samples.BEAM_SIMULATION in samples.SIMULATIONS
    assert samples.BEAM_PYTHON in samples.PYTHON_SCRIPTS
    assert samples.BEAM_REPORT in samples.MARKDOWN
    ids = set()
    for sample in (samples.BEAM_SIMULATION, samples.BEAM_PYTHON, samples.BEAM_REPORT):
        assert sample.thumbnail.read_bytes().startswith(b"\x89PNG")
        path = tmp_path / sample.path.name
        shutil.copyfile(sample.path, path)
        doc, source = open_sim(path)
        assert source == copied_part and doc.document_id not in ids
        ids.add(doc.document_id)
        history, view = partfile.load_history(source)
        assert history.snapshot["metrics"]["bounds"] == [[0, 0, 0], [200, 20, 10]]
        samples.detach_simulation(doc, history)
        assert not doc.bind(history) and not doc.dirty
        assert doc.path is None and history.session.path is None
        assert doc.view["mode"] == "results"
        mesh, = doc.specs
        assert mesh["name"] == "Mesh.1" and len(doc.meshes) == 1
        assert mesh["settings"]["geometry"] == "straight" and mesh["settings"]["order"] == 2
        first, second = doc.cases
        assert first["mesh_id"] == second["mesh_id"] == mesh["id"]
        assert doc.status(first) == doc.status(second) == "Up to date"
        assert [c["loads"][0]["vector_N"] for c in doc.cases] == [[0, 0, -100], [0, 0, -50]]
        assert doc.active == first and not second["evaluations"]
        point, line = first["evaluations"]
        assert point["name"] == "Probe.1" and line["name"] == "Path.1"
        assert point["point"] == line["end"] == [200, 10, 5]
        assert line["start"] == [0, 10, 5] and line["samples"] == 101
        result = doc.results[first["id"]]
        tip = evaluate(result, point)["displacement_z"][0]
        path_values = evaluate(result, line)
        assert path_values["valid"].all()
        assert path_values["displacement_z"][-1] == pytest.approx(tip)
        assert tip == pytest.approx(-.775671, abs=1.e-6)

        assert bool(doc.scripts) == (sample != samples.BEAM_SIMULATION)
        assert bool(doc.reports) == (sample == samples.BEAM_REPORT)
        dest = tmp_path / ("My " + sample.path.name)
        save_pair(history, doc, dest.with_suffix(".watPart"), dest, view, None, None)
        saved, linked = open_sim(dest)
        assert linked == dest.with_suffix(".watPart") and saved.document_id not in ids
        assert saved.active["evaluations"] == first["evaluations"]
        assert saved.scripts == doc.scripts and saved.reports == doc.reports
        if doc.scripts:
            script, = [s for s in doc.scripts.items.values() if s.kind == "script"]
            assert script.name == samples.BEAM_PYTHON.title and script.keep_results
            assert script.references[0].document == history.session.document_id
            assert script.result.values[1][1] == pytest.approx(tip)
            assert script.result.values[4][1] == pytest.approx(tip / 2)
            assert len(script.result.plots) == 1
        if doc.reports:
            page, = [s for s in doc.reports.items.values() if s.kind == "document"]
            assert page.name == samples.BEAM_REPORT.title and "0.5 mm" in page.source
            assert [b.target for b in page.bindings if b.kind == "script"] == [script.uid]
            assert {b.target for b in page.bindings if b.kind == "capture"} == set(doc.reports.captures)
