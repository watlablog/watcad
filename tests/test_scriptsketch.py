"""The same commands operate on a copy of a Part or a local Sketcher session."""

import json

import pytest

from watcad import sketch as sk
from watcad.cadscript import execute, parse
from watcad.document import PartDocument
from watcad.scriptsketch import draft_summary, edit_draft


def draft(code):
    initial = sk.normalize(PartDocument().add_sketch({"plane": "XY"}, []))
    return edit_draft(initial, [], code)[0]


def test_closed_profile_and_construction_allow_subsequent_pad():
    code = """sketch()
profile([(0,0),(20,0),(20,10),(0,10)])
axis(0,-10,0,30)
point(5,7)
line(0,0,20,10)
construction("e7")
pad(5)"""
    doc, snap, *_ = execute(PartDocument(), code)
    assert snap["metrics"]["volume"] == pytest.approx(1000)
    assert len(doc.sketches[0]["constraints"]) == 4
    item = doc.sketches[0]
    edited, _, *_ = execute(doc, f'edit_sketch("k{item["id"]}")\nremove_elements(["e7","e6"])\nend_sketch()')
    assert len(edited.sketches[0]["entities"]) == 5
    assert len(item["entities"]) == 7


def test_open_profile_joined_and_trim_preserves_first_element_id():
    item = draft('profile([(-10,0),(10,0),(10,5)],False)\nline(2,-3,2,3)')
    first = item["entities"][0]["id"]
    proposal, text = edit_draft(item, [("e", first)], 'trim("s1",-7,0)')
    assert "entire" not in text
    assert sk.curve(proposal, ("e", first))["points"][0] == pytest.approx([2, 0])
    assert sk.curve(item, ("e", first))["points"][0] == [-10, 0]
    proposal, text = edit_draft(item, [], 'trim("e2",10,2)')
    assert "entire" in text and len(proposal["entities"]) == 2


def test_interactive_selection_respects_order_and_stable_ids():
    item = draft("point(1,2)\npoint(10,20)")
    first, second = [("p", e["point"]) for e in item["entities"]]
    proposal, text = edit_draft(item, [second, first], 'coincident("s1","s2")')
    assert sk.position(proposal, first) == pytest.approx([10, 20])
    assert sk.position(item, first) == pytest.approx([1, 2])
    assert "degrees of freedom" in text
    report = json.loads(json.dumps(draft_summary(item, [second, first])))
    assert report["selection"][0]["point"] == [10, 20]
    second_id = report["entities"][1]["id"]
    edited, _ = edit_draft(item, [], f'remove_elements("e1")\nmove("{second_id}",0,5)')
    assert sk.position(edited, second) == pytest.approx([0, 5], abs=sk.EPS)


def test_circle_motion_and_duplicate_reference_dimensions():
    item = draft('circle(1,2,6)')
    circle = ("e", item["entities"][0]["id"])
    moved, _ = edit_draft(item, [circle], 'move("s1.center",3,4)\nmove("s1",7,4)')
    curve = sk.curve(moved, circle)
    assert curve["center"] == pytest.approx([3,4])
    assert curve["radius"] == pytest.approx(4)
    fixed, _ = edit_draft(moved, [], 'dimension("diameter", ["e1"],8)\ndimension("radius",["e1"],4)')
    driver, ref = fixed["constraints"]
    assert ref["reference"]
    with pytest.raises(ValueError, match="already constrained"):
        edit_draft(fixed, [], 'dimension("radius",["e1"],6)')
    with pytest.raises(ValueError, match="read-only"):
        edit_draft(fixed, [("c", ref["id"])], 'change_dimension("s1",6)')
    updated, _ = edit_draft(fixed, [("c", driver["id"])],
                            f'change_dimension("s1",12)\nlabel_dimension("d{ref["id"]}",10,15)')
    assert sk.curve(updated, circle)["radius"] == pytest.approx(6)
    assert updated["constraints"][1]["label"] == [10,15]
    freed, _ = edit_draft(updated, [], f'remove_constraint({driver["id"]})\nmove("e1",8,4)')
    assert sk.curve(freed, circle)["radius"] == pytest.approx(5)


def test_external_selection_is_attached_only_when_used():
    item = draft("point(4,3)")
    item["external_refs"] = {-1: dict(key=None, center=False, geometry=dict(kind="point", points=[[0., 0.]]))}
    out, _ = edit_draft(item, [("external", -1)], 'coincident("s1","e1")')
    assert all(key > 0 for key in out["external_refs"])
    assert sk.materialize(out)[0]["points"][0] == pytest.approx([0, 0], abs=sk.EPS)
    assert list(item["external_refs"]) == [-1]
    out, _ = edit_draft(item, [("external", -1)], 'point(2,4)')
    assert not out.get("external_refs")


@pytest.mark.parametrize("bad", ['profile([(0,0)])', 'construction([2])', 'move("s1",True,2)',
                                 'change_dimension("other",3)', 'axis("x",1,2,3)'])
def test_bad_arguments_fail_before_execution(bad):
    with pytest.raises(ValueError):
        parse(bad)


@pytest.mark.parametrize("bad", ['pad(5)', 'new_body()', 'edit_sketch("k1")', 'end_sketch()', 'sketch()'])
def test_no_feature_or_document_side_effects_in_open_sketch(bad):
    with pytest.raises(ValueError):
        edit_draft(draft("point(0,0)"), [], bad)


def test_numeric_rebuild_keeps_support_and_profile():
    code = ('sketch()\npoint(1,2)\naxis(0,0,0,20)\ncircle(0,0,10)\npad(4)')
    doc, _, bindings, _ = execute(PartDocument(), code)
    info = dict(code=code, bindings=bindings)
    altered = code.replace("1,2", "2,3").replace("0,20", "0,30")
    result, _, *_ = execute(doc, altered, rebuild=info)
    point, axis, _ = sk.materialize(result.sketches[0])
    assert point["points"][0] == [2,3] and axis["points"][1] == [0,30]
    edit = f"edit_sweep('f{doc.features[0]['id']}',length=5)"
    doc, _, bindings, _ = execute(doc, edit)
    info = dict(code=edit, bindings=bindings)
    result, _, *_ = execute(doc, edit.replace("length=5", "length=7"), rebuild=info)
    assert result.features[0]["length"] == 7
    with pytest.raises(ValueError, match="references"):
        execute(doc, edit.replace("length=5", "length=7,direction='Z'"), rebuild=info)


def test_temporary_geometry_removed_by_same_source_is_not_a_missing_output():
    from watcad.codehistory import sources
    from watcad.document import History, evaluate
    base = PartDocument()
    h = History(base, evaluate(base))
    code = "sketch()\nline(0,0,4,5)\nremove_elements('e1')\ncircle(5,1,3)\npad(2)"
    doc, snap, bindings, _ = execute(base, code)
    h.commit(doc, snap, source=dict(code=code, bindings=bindings, origin="ai"))
    source, = sources(h)
    assert source["status"] == "Original"
    with pytest.raises(ValueError, match="removed"):
        execute(doc, code.replace("4,5", "7,5"), rebuild=source)
    rebuilt, _, *_ = execute(doc, code.replace("pad(2)", "pad(4)"), rebuild=source)
    assert rebuilt.features[0]["length"] == 4
