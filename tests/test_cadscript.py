"""CAD source acceptance tests. Each successful solid is evaluated by SMLib."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.cadscript import execute, parse, reference
from watcad.cadscript_api import EXAMPLES, COMMANDS, MAX_BYTES, MAX_CALLS
from watcad.codehistory import sources
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partfile import load_history, save_candidate

from test_bodyfile import VIEW


PLATE = "plate(100,60,10)"
FOUR = PLATE + "\ncorner_holes(d=6,offset=10)"


@pytest.mark.parametrize("unsafe", [
    "import os", "x = plate(1,2,3)", "plate(1,2,3); plate(1,2,3)", "plate(*(1,2,3))",
    "open('file')", "plate(1,2,3).__class__", "plate(width=1,width=2,height=3,thickness=4)",
    "plate(1,2,3,extra=1)", "plate(1,2)", "plate(True,2,3)", "plate(0,1,2)", "plate(1e500,1,2)",
    "plate(-1,2,3)", "plate(10**20,1,2)", "plate(1+2,3,4)", "plate(x,2,3)", "plate(lambda:None,2,3)",
    "plate(watcad(),2,3)", "plate(**{})", "plate(1,2,float('inf'))", "sketch(f'{1}')",
    "while True: pass", "for i in range(10): plate(1,2,3)", "os.system('x')", "assert False",
    "sketch('file:///private')", "hole_pattern([[(1,2)]])", "hole_pattern([(2,3)]*1000)",
    "sketch()\n" * MAX_CALLS, "#" + "a"*MAX_BYTES, "x"*5000 + "()", "plate(" + "-"*5000 + "1,1,1)",
])
def test_parse_entire_input_before_geometry(unsafe):
    calls = []
    with pytest.raises(ValueError, match="Line"):
        execute(PartDocument(), PLATE + "\n" + unsafe, evaluator=calls.append)
    assert not calls


def test_context_and_help_from_same_registry():
    full = reference()
    assert all(command.signature(name) in full for name, command in COMMANDS.items())
    brief = reference("四隅の穴を作る")
    assert "corner_holes(" in brief and len(brief) < len(full)
    assert "top_outer" in reference("外周だけR2")
    assert all(name in brief for name in COMMANDS)
    docs = Path(__file__).parents[1] / "docs" / "development" / "python-api" / "README.md"
    assert all(command.signature(name) in docs.read_text() for name, command in COMMANDS.items())
    assert parse("# offsets\n\nline(-1,2,+3,4)")[0].line == 3


@pytest.mark.parametrize("code", EXAMPLES)
def test_examples_survive_save_and_open(code, tmp_path):
    empty = PartDocument()
    h = History(empty, evaluate(empty))
    d, s, b, r = execute(h.draft(), code)
    assert not h.dirty and not h.undo_stack
    h.commit(d, s, source=dict(code=code, bindings=b, origin="python"))
    assert h.dirty and h.undo() and not h.document.features and h.redo()
    path = tmp_path / "Fixture.watPart"
    save_candidate(h, path, VIEW, None)
    reopened, _ = load_history(path)
    assert reopened.document.features == h.document.features
    record, = sources(reopened)
    assert record["status"] == "Original" and record["code"] == code
    assert record["bindings"] == b and r["checks"]


def test_plate_and_linked_holes_are_one_edit_and_follow_hand_edits():
    empty = PartDocument()
    history = History(empty, evaluate(empty))
    doc, snapshot, bindings, report = execute(history.draft(), FOUR)
    assert empty == PartDocument() and not history.undo()
    assert [f["kind"] for f in doc.features] == ["Pad", "Pocket"]
    assert doc.features[-1]["through_all"]
    assert report["dof"] == 0
    assert snapshot["metrics"]["volume"] == pytest.approx((6000 - 36*math.pi)*10)
    assert np.allclose(snapshot["metrics"]["centroid"], [50, 30, 5])
    holes = doc.sketches[1]
    assert len(holes["external_refs"]) == 4
    assert sum(c["kind"] == "equal" for c in holes["constraints"]) == 3
    source = dict(code=FOUR, bindings=bindings, origin="ai")
    history.commit(doc, snapshot, source=source)
    assert history.undo() and not history.document.features and history.redo()
    draft = history.draft()
    draft.features[0]["length"] = 15.
    history.commit(draft, evaluate(draft))
    record, = sources(history)
    code = "# Edited in WATCAD\n" + FOUR.replace("100", "120")
    new, snap, updated, report = execute(history.draft(), code, rebuild=record)
    assert report["changed"] == ["k1.d22"]
    assert [dict(b, line=b["line"]+1) for b in bindings] == updated
    assert new.features[0]["length"] == 15
    assert np.allclose([e["center"] for e in sk.materialize(new.sketches[1])],
                       [[10,10], [10,50], [110,10], [110,50]])
    assert snap["metrics"]["volume"] == pytest.approx((7200 - 36*math.pi)*15)
    history.commit(new, snap, source=dict(record, code=code, bindings=updated, changed=report["changed"]))
    latest, = sources(history)
    assert latest["status"] == "Mixed"
    assert history.undo() and history.document.features[0]["length"] == 15.


def test_dimensions_rebuild_holes_and_reject_missing_bindings():
    doc, _, bindings, _ = execute(PartDocument(), FOUR)
    source = json.loads(json.dumps(dict(code=FOUR, bindings=bindings)))
    updated = FOUR.replace("d=6", "d=8").replace("offset=10", "offset=12")
    new, snap, _, report = execute(doc, updated, rebuild=source)
    assert report["dof"] == 0
    assert snap["metrics"]["volume"] == pytest.approx((6000 - 64*math.pi)*10)
    assert all(e["radius"] == pytest.approx(4.) for e in sk.materialize(new.sketches[1]))
    assert np.allclose([e["center"] for e in sk.materialize(new.sketches[1])],
                       [[12,12], [12,48], [88,12], [88,48]])
    for code in (PLATE, FOUR.replace("plate", "bracket").replace("60,10", "60,10,4"),
                 FOUR.replace("d=6", "d=6,support='s1'"), FOUR.replace("d=6", "d=30")):
        with pytest.raises(ValueError, match="Line"):
            execute(doc, code, rebuild=source)
    doc.features.pop()
    with pytest.raises(ValueError, match="missing"):
        execute(doc, updated, rebuild=source)


def test_current_part_ids_selections_and_isolated_target_body():
    doc = sample_document()
    original = doc.clone()
    picks = ((("feature", 3), None, None), (("sketch", 4), None, None))
    current = "set_parameter('s1',length=12)"
    result, snap, bindings, report = execute(doc, current, selection=picks)
    assert doc == original and report["changed"] == ["f3.length"]
    assert snap["metrics"]["volume"] == pytest.approx((6000 - 36*math.pi)*12)
    new, _, _, _ = execute(result, current.replace("12","15"),
                           rebuild=dict(code=current, bindings=bindings))
    assert new.features[0]["length"] == 15
    d = next(c["id"] for c in doc.sketches[1]["constraints"] if c["kind"] == "diameter")
    edited, _, _, _ = execute(doc, f"set_dimension('s2','d{d}',8)", selection=picks)
    assert sk.materialize(edited.sketches[1])[0]["radius"] == pytest.approx(4.)
    other = doc.add_body()["id"]
    with pytest.raises(ValueError, match="another body"):
        execute(doc, "set_parameter('f3',length=18)", body_id=other)
    with pytest.raises(ValueError, match="missing"):
        execute(doc, "set_parameter('f999',length=18)")
    two, snapshot, _, _ = execute(doc, FOUR, body_id=other)
    assert two.features[-1]["body_id"] == other
    assert snapshot["bodies"][other]["metrics"]["volume"] == pytest.approx((6000 - 36*math.pi)*10)


def test_holes_on_selected_support_and_off_material_errors():
    d, s, _, _ = execute(PartDocument(), PLATE)
    key = next(k for k in s["topology_keys"]["face"] if k[3][0][1] == 2)
    picks = ((key, None, None),)
    cmd = "hole_pattern([(20,20),(40,20)],4,support='s1',depth=3)"
    _, snap, _, report = execute(d, cmd, selection=picks)
    assert "blind" in " ".join(report["checks"])
    assert snap["metrics"]["volume"] == pytest.approx(60000-24*math.pi)
    for code in ("corner_holes(offset=1)", "corner_holes(offset=29)", "hole_pattern([(20,20),(120,20)])",
                 "hole_pattern([(1,10)])", "hole_pattern([(10,10)],depth=12)"):
        with pytest.raises(ValueError, match="Line 1"):
            execute(d, code)
    assert len(d.features) == 1


def test_outer_round_has_four_targets_not_hole_rims():
    doc, snap, _, report = execute(PartDocument(), FOUR+"\nfillet(2, targets=['top_outer'])")
    rounds = doc.features[-1]
    assert len(rounds["targets"]) == 4 and all(t["key"][2] == "line" for t in rounds["targets"])
    assert any("through" in line for line in report["checks"])
    assert snap["metrics"]["valid"] and snap["metrics"]["volume"] < (6000 - 36*math.pi)*10
    d, s, _, _ = execute(PartDocument(), PLATE)
    edge = s["topology_keys"]["edge"][0]
    result, _, _, _ = execute(d, "chamfer(1,30)", selection=((edge, None, None),))
    assert result.features[-1]["targets"][0]["key"] == edge


def test_sweeps_open_or_closed_geometry_and_constraints():
    code = ("sketch('ZX')\nrectangle(0,0,10,5)\nshaft(axis='H')\n"
            "sketch('ZX')\nrectangle(4,4,2,2)\ngroove(axis='H')")
    _, snap, _, _ = execute(PartDocument(), code)
    assert snap["metrics"]["volume"] == pytest.approx((250 - 18)*math.pi)
    _, snap, _, _ = execute(PartDocument(), "sketch()\narc(0,0,5,0,180)\nline(-5,0,5,0)\npad(10)")
    assert snap["metrics"]["volume"] == pytest.approx(125*math.pi)
    with pytest.raises(ValueError, match="Line 3"):
        execute(PartDocument(), "sketch()\nline(1,2,3,4)\npad(5)")
    drawn, _, _, report = execute(PartDocument(), """sketch()
line(-5,0,-5,4)
line(5,0,5,4)
symmetry('e1','e2','V')
circle(-5,0,2)
circle(5,0,2)
coincident('e3.center','e1.start')
equal('e3','e4')
dimension('diameter',['e3'],3)""")
    assert report["dof"] > 0
    assert sk.materialize(drawn.sketches[0])[-1]["radius"] == pytest.approx(1.5)


def test_rebuild_free_sketch_and_parameterized_solid_examples():
    for original, changed in [(EXAMPLES[1], EXAMPLES[1].replace("60", "70")),
                              (EXAMPLES[2], EXAMPLES[2].replace("30,50", "40,50")),
                              (EXAMPLES[3], EXAMPLES[3].replace(",6)", ",8)"))]:
        d, _, bindings, _ = execute(PartDocument(), original)
        _, snap, _, _ = execute(d, changed, rebuild=dict(code=original, bindings=bindings))
        _, expected, _, _ = execute(PartDocument(), changed)
        assert snap["metrics"]["volume"] == pytest.approx(expected["metrics"]["volume"])


def test_multiline_call_diagnostic_and_bindings_stay_on_first_line():
    original = "# shaft\n" + EXAMPLES[2]
    doc, _, bindings, _ = execute(PartDocument(), original)
    assert {record["line"] for record in bindings} == {2}
    updated = "stepped_shaft([(20,30),(40,50),(20,30)])"
    _, snap, new, _ = execute(doc, updated, rebuild=dict(code=original, bindings=bindings))
    assert {record["line"] for record in new} == {1}
    assert snap["metrics"]["bounds"][1][1] == pytest.approx(20.)
    with pytest.raises(ValueError, match="Line 2"):
        parse(original.replace("30,50", "-10,50"))
    with pytest.raises(ValueError, match="Line 4"):
        parse(original + "; sketch()")


def test_projected_selection_and_dimension_are_associative():
    plate, snap, _, _ = execute(PartDocument(), PLATE)
    key = next(k for i, k in enumerate(snap["topology_keys"]["edge"])
               if (2, 2) in k[3] and all(abs(x - 100) < sk.EPS for x, y, z in snap["edge_refs"][i]["points"]))
    code = """sketch('top')
circle(90,20,6)
dimension('distance',['e1.center','s1'],10)
dimension('dy',['O','e1.center'],20)
dimension('diameter',['e1'],6)
pocket()"""
    doc, _, _, _ = execute(plate, code, selection=((key, None, None),))
    edited, _, _, _ = execute(doc, "set_dimension('k1',22,120)")
    center = sk.materialize(edited.sketches[1])[0]["center"]
    assert center == pytest.approx([110, 20])
