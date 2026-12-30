"""Display data only. No render window, user desktop, kernel worker or new FEM run."""
import json
from types import SimpleNamespace

import pytest
pytest.importorskip("pyvistaqt")

from watcad import partfile
from watcad.productscene import ProductScene
from watcad.reports.capture import capture_status, fingerprint, store
from watcad.reports.capture_render import render_view
from watcad.reports.export import export_html
from watcad.reports.images import decode
from watcad.reports.references import Resolver
from watcad.samples import BEAM_REPORT, PRODUCTS
from test_bodyfile import VIEW
from test_pyscript_workflow import beam
from test_samples import copy_of
from test_sim_document import _history


def _design(mode):
    return dict(mode=mode, hidden_bodies=[], width=440, height=240, axes=True,
                camera=dict(position=[180, -200, 250], focal_point=[50, 30, 5],
                            parallel_scale=70., up=[0, 0, 1]))


def test_history_capture_is_stable_after_save_and_ignores_newer_step(tmp_path):
    h = _history()
    s = dict(_design("part"), crop=[.1, .25, .90, .75], feature=h.document.features[0]["id"])
    from watcad.document import evaluate
    step = evaluate(h.document.through_feature(s["feature"]))
    image, _ = render_view(h, s, snapshot=step)
    assert decode(image.data)[1:3] == (352, 120)
    lib = h.document.reports.copy()
    view = store(lib, "Pad", s, fingerprint(h, s), image)
    latest = _design("part")
    result, _ = render_view(h, latest)
    total = store(lib, "All", latest, fingerprint(h, latest), result)
    assert h.commit_reports(lib)
    path = tmp_path / "part.watPart"
    partfile.save_candidate(h, path, VIEW, None)
    h = partfile.load_history(path)[0]
    assert capture_status(h, total) == capture_status(h, view) == "Up to date"
    h.document.features[1]["length"] = 7.5
    assert capture_status(h, view) == "Up to date"
    assert capture_status(h, total) == "Update Required"
    h.document.features.clear()
    assert capture_status(h, view) == "Broken Reference"


def test_assembly_pose_and_pending():
    h, _, catalog = copy_of(PRODUCTS[1])
    resolved = catalog.resolve(h.document, h.session.document_id)
    ws = SimpleNamespace(resolved=resolved, parts=resolved.parts, stale={}, errors={},
                         scene=ProductScene(h.document, resolved))
    s = _design("product")
    result, _ = render_view(h, s, ws)
    view = store(h.document.reports, "Bolted Plate", s, fingerprint(h, s, ws), result)
    assert capture_status(h, view, ws) == "Up to date"
    h.document.pending = True
    assert capture_status(h, view, ws) == "Update Required"


def test_beam_export_inert_and_capture_dependencies(tmp_path):
    _, doc = beam(BEAM_REPORT)
    reports = doc.reports
    assert len(reports.captures) == 2
    states = {uid: capture_status(doc, c) for uid, c in reports.captures.items()}
    assert set(states.values()) == {"Up to date"}
    report, = [e for e in reports.items.values() if e.kind == "document"]
    resolved = Resolver(reports, report, doc.scripts, states)
    path = tmp_path / "beam.html"
    assert not export_html(path, report.source, resolved, title=report.name, allow_errors=False)
    html = path.read_text()
    assert html.count("data:image/") == 3
    assert "-0.775671" in html and "<svg" in html and "<script" not in html
    assert "Working Folder" not in html and "import matplotlib" not in html
    assert all(result.arrays._data is None for result in doc.results.values())
    doc.cases[1]["loads"][0]["vector_N"][2] = -99
    assert all(capture_status(doc, c) == "Up to date" for c in reports.captures.values())
    doc.cases[0]["loads"][0]["vector_N"][2] = -77
    for c in reports.captures.values():
        assert capture_status(doc, c) == "Update Required"
        doc.reports.assets.pop(c.asset)
        assert capture_status(doc, c) == "Missing Asset"


@pytest.mark.parametrize("mode", ["results", "mesh", "setup"])
def test_section_without_live_viewport(mode):
    _, doc = beam(BEAM_REPORT)
    c = next(c for c in doc.reports.captures.values() if c.name == "displacement_z")
    s = dict(json.loads(c.settings), width=720, height=300, mode=mode, axes=True,
             edges=True, annotations=True, plane=[[150., 0., 0.], [1., 0., 0.]], field="Von Mises [MPa]")
    result, _ = render_view(doc, s)
    assert decode(result.data).width == 720
    before = doc.reports.copy()
    with pytest.raises(ValueError):
        render_view(doc, dict(s, width=10**8))
    assert doc.reports == before
