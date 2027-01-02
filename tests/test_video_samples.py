"""V01 opens finished paths without changing the starting documents for earlier lessons."""

from watcad import partfile, productfile, samples
from watcad.productlinks import Reference
from watcad.sim.pair import open_sim, save_pair
from watcad.video.timeline import Timeline
from watcad.video.tree import status

from test_samples import copy_of, read


def test_fan_overview_and_parts_survive_first_save(tmp_path):
    base, _ = productfile.read_product(samples.PRODUCTS[0].path)
    assert not base.document.camera_paths
    history, view, catalog = copy_of(samples.OVERVIEW_CAMERA)
    path, = history.document.camera_paths
    assert path.name == "Fan overview" and path.mode == "product" and path.frames == 150
    assert [(k.time, k.transition) for k in path.keys] == [(0, "Smooth"), (2, "Hold"), (3, "Orbit")]
    assert path.keys[-1].angle == 60
    refs = {k: Reference.capture(r.history, r.view) for k, r in catalog.current.items()}
    bundle = samples.SampleBundle(tmp_path / "Orbit", Reference.capture(history, view), refs)
    bundle.publish(*read(bundle.stage()))
    loaded, failed = read(bundle.path)
    assert not failed and len(loaded) == 5
    saved = loaded[str(bundle.path)].history
    assert saved.document.camera_paths == (path,)
    assert saved.session.model_revision == base.session.model_revision


def test_beam_paths_reference_solved_case_after_save_as(tmp_path):
    base, source = open_sim(samples.BEAM_SIMULATION.path)
    doc, part = open_sim(samples.BEAM_CAMERA.path)
    assert not base.camera_paths and doc.document_id != base.document_id and part == source
    history, view = partfile.load_history(part)
    samples.detach_simulation(doc, history)
    assert not doc.bind(history)
    paths = doc.camera_paths
    assert [(p.name, p.mode) for p in paths] == [
        ("Beam setup", "setup"), ("Beam mesh", "mesh"), ("Beam deflection", "results")]
    assert all(p.case_id == doc.active["id"] and p.frames == 150 for p in paths)
    timeline = Timeline(paths[-1])
    assert timeline.frame(0)[2] == 0 and timeline.frame(149)[2] == 20
    target = tmp_path / "Beam.watSim"
    save_pair(history, doc, target.with_suffix(".watPart"), target, view, None, None)
    saved, link = open_sim(target)
    assert link == target.with_suffix(".watPart") and saved.camera_paths == paths
    assert not saved.bind(partfile.load_history(link)[0])
    assert all(not status(saved, p) for p in paths)
