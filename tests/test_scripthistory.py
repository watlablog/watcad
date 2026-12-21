"""Tree scripts use the GUI history, graph, copy and repair services."""

import pytest

from watcad import external, scriptmodel, sketch
from watcad.bodycopy import capture, paste
from watcad.cadscript import execute, parse
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.references import PLANES
from watcad.scripthistory import sources
from test_bodycopy import linked


def run(doc, code, **options):
    draft, snap, bindings, report = execute(doc, code, **options)
    scriptmodel.verify(doc, draft, snap, bindings, report, dict(body_id=0, selection=()), None)
    return draft, snap, report


def test_inspect_and_delete_use_the_same_graph_and_keep_the_input_sketch():
    doc = sample_document()
    pad, pocket = [f"f{f['id']}" for f in doc.features]
    unchanged, _, report = run(doc, f"parents_children('{pad}')")
    assert report["query"] and unchanged == doc
    assert any("Pocket.1" in check for check in report["checks"])
    trial, snap, report = run(doc, f"delete('{pocket}')")
    assert not report["query"] and trial.sketches == doc.sketches
    assert any("Delete · PartBody / Pocket.1" in check for check in report["checks"])
    assert any("Keep · PartBody / Sketch.2" in check for check in report["checks"])
    assert snap["metrics"]["volume"] == pytest.approx(60000)
    assert len(doc.features) == 2


def test_broken_links_require_explicit_removals_isolation_or_cascade():
    doc = sample_document()
    pad, pocket = [f"f{f['id']}" for f in doc.features]
    with pytest.raises(ValueError, match="isolate"):
        run(doc, f"delete('{pad}')")
    with pytest.raises(ValueError, match="cascade"):
        run(doc, f"delete('{pad}', mode='isolate')")
    trial, _, report = run(doc, f"delete(['{pad}', '{pocket}'], mode='isolate')")
    assert not trial.features and "isolated" in trial.sketches[-1]["support"]
    assert any("Isolate" in check for check in report["checks"])
    cascade, _, report = run(doc, f"delete('{pad}', mode='cascade')")
    assert not cascade.features and cascade.sketches == doc.sketches[:1]
    assert any("Pocket.1" in check for check in report["checks"])
    assert len(doc.features) == 2


def test_delete_active_body_prunes_owners_and_selects_valid_work_body():
    doc, owner, child = linked()
    trial, _, report = run(doc, f"delete('b{owner}', mode='isolate')", body_id=owner)
    assert [b["id"] for b in trial.bodies] == [0, child]
    assert report["owner"] == 0 and owner not in report["owners"]
    assert "isolated" in trial.sketches[-1]["support"]


def test_cross_tab_result_copy_creates_independent_solid_and_names_target():
    doc = sample_document()
    original = doc.clone()
    code = "copy_body('b0', source='d2', mode='result', alias='imported')"
    assert sources(parse(code)) == {"d2"}
    trial, snap, report = run(PartDocument(), code, documents={"d2": doc})
    assert doc == original
    assert len(trial.features) == 1 and trial.features[0]["kind"] == "Solid"
    assert trial.solids and report["aliases"]["imported"] == ("body", report["owner"])
    assert snap["bodies"][report["owner"]]["metrics"]["volume"] == pytest.approx(
        evaluate(original)["metrics"]["volume"])
    with pytest.raises(ValueError, match="unavailable"):
        run(PartDocument(), code)


def test_worker_copy_and_activation_are_one_undoable_revision_with_source():
    from watcad import codehistory
    from watcad.measurecache import MeasureCache
    from watcad.worker import _ScriptJob

    target = PartDocument()
    script = "copy_body('b0', source='d2')"
    options = dict(selection=(), body_id=0, documents={"d2": sample_document()}, new=True,
                   intent=dict(prompt="Copy the plate", requirements=[], selection=[]))
    draft, snap, bindings, report, original = _ScriptJob(target, script, options).run(MeasureCache())
    history = History(target, original)
    owner = report["owner"]
    history.commit(draft, snap, activate=owner, source=dict(code=script, origin="ai", bindings=bindings))
    assert history.active_body_id == owner
    record, = codehistory.sources(history, ("body", owner))
    assert record["code"] == script and record["origin"] == "ai"
    committed = history.document
    assert history.undo() and history.document == target and history.active_body_id == 0
    assert history.redo() and history.document == committed and history.active_body_id == owner


def test_history_copy_uses_local_parent_and_isolates_across_tabs():
    doc, owner, child = linked()
    trial, _, report = run(doc, f"copy_body('b{owner}', after='b0')")
    assert trial.bodies[1]["id"] == report["owner"]
    assert trial.sketches[-1]["support"] == doc.sketches[-2]["support"]
    assert any("Keep link" in item for item in report["checks"])
    code = f"copy_body(['b{owner}', 'b{child}'], source='d1')"
    dest, _, report = run(PartDocument(), code, documents={"d1": doc})
    assert dest.sketches[-1]["support"]["feature"] == dest.features[-2]["id"]
    assert "isolated" in dest.sketches[-2]["support"]
    assert dest.features[-2]["direction_ref"]["kind"] == "isolated"
    assert report["owner"] == dest.bodies[-1]["id"]
    assert any("Isolate" in item for item in report["checks"])
    with pytest.raises(ValueError, match="require isolation"):
        run(PartDocument(), code[:-1] + ", isolate=False)", documents={"d1": doc})


def test_repair_and_reassign_definitions_and_recover_as_result():
    source, owner, _ = linked()
    clip = capture(source, evaluate(source, export_bodies=[owner]), [owner])
    doc, _, (body,) = paste(PartDocument(), clip)
    pending = doc.body(body)["pending"]
    assert len(pending["issues"]) == 2
    repaired, _, report = run(doc, f"repair_body('b{body}')")
    assert report["owner"] == body
    assert "isolated" in repaired.sketches[-1]["support"]
    sketch, feature = repaired.sketches[-1]["id"], repaired.features[-1]["id"]
    trial, _, _ = run(repaired, f"replace_reference('k{sketch}', 'XY')\nreplace_reference('f{feature}', 'Z')")
    assert trial.sketches[-1]["support"] == {"plane": "XY"}
    assert trial.features[-1]["direction_ref"] == {"kind": "global", "axis": "Z"}
    with pytest.raises(ValueError, match="not isolated"):
        run(trial, f"replace_reference('k{sketch}', 'XY')")
    index = next(i for i, issue in enumerate(pending["issues"], 1) if issue["kind"] == "support")
    manual, _, _ = run(doc, f"repair_body('b{body}', replacements=[({index},'XY')])")
    assert manual.sketches[-1]["support"] == {"plane": "XY"}
    solid, _, _ = run(doc, f"repair_body('b{body}', mode='result')")
    assert solid.features[-1]["kind"] == "Solid"
    assert "pending" in doc.body(body)


def test_reassign_projected_circle_center_keeps_point_semantics_in_both_repair_paths():
    doc = sample_document()
    snap = evaluate(doc)
    a, b = [i for i, key in enumerate(snap["topology_keys"]["edge"]) if key and key[2] == "circle"][:2]
    owner = doc.add_body()["id"]
    profile = sketch.normalize(doc.add_sketch({"plane": "XY"}, [], body_id=owner))
    doc.sketches[-1] = profile
    point = external.external_candidate(snap, PLANES["XY"], "edge", a, center=True)
    origin = external.attach(profile, point)
    sketch.add_circle(profile, point["geometry"]["points"][0], 1)
    sketch.add_constraint(profile, "coincident", [("p", profile["entities"][0]["center"]), origin])
    pending, _, (body,) = paste(doc, capture(doc, evaluate(doc), [owner]))
    key = snap["topology_keys"]["edge"][b]
    selection = ((key, None, None),)
    manual, _, _ = run(pending, f"repair_body('b{body}', replacements=[(1,'s1')])", selection=selection)
    isolated, _, _ = run(pending, f"repair_body('b{body}')")
    sketch_id = isolated.sketches[-1]["id"]
    restored, _, _ = run(isolated, f"replace_reference('k{sketch_id}', 's1', projection={origin[1]})",
                         selection=selection)
    for repaired in (manual, restored):
        ref = repaired.sketches[-1]["external_refs"][origin[1]]
        assert ref["key"] == key and ref["center"] and not ref.get("isolated")


@pytest.mark.parametrize("code", [
    "copy_body('b0',source='/tmp')", "copy_body('s1',source='d2')", "copy_body('b0',isolate=1)",
    "delete([])", "delete('f2',mode='auto')", "repair_body('b1', replacements=[(2,'XY'),(2,'YZ')])",
    "replace_reference('k1','s1',projection=0)",
])
def test_invalid_tree_commands_fail_during_parsing(code):
    with pytest.raises(ValueError):
        parse(code)
