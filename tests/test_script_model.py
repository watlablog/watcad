"""Model proposals are compared with the real Part, including the selected topology."""
import json

import pytest

from watcad.cadscript import execute
from watcad.document import History, PartDocument, evaluate
from watcad.scriptmodel import summary, verify


PLATE = "plate(100,60,10)"
FOUR = PLATE + "\ncorner_holes(d=6,offset=10)"
REQUEST = "100×60×10 mmのプレートを作成して、四隅から10 mmの位置にφ6の貫通穴を4つ開けてください。"
CONDITIONS = ["4 holes", "ø6", "100×60×10 mm", "through all"]


def propose(code, prompt, conditions, doc=None, selection=()):
    doc = doc or PartDocument()
    draft, snap, bindings, report = execute(doc, code, selection=selection)
    picks = summary(doc, evaluate(doc), 0, selection)["selection"] if selection else []
    verify(doc, draft, snap, bindings, report, dict(body_id=0, selection=selection),
           dict(prompt=prompt, requirements=conditions, selection=picks))
    return report


def top(s):
    key = next(k for k in s["topology_keys"]["face"] if k and (2, 2) in k[3])
    return ((key, None, None),)


def test_summary_exposes_numeric_aliases_but_excludes_private_content():
    h = History(PartDocument(), evaluate(PartDocument()))
    code = "# internal private notes\n" + FOUR
    d, s, b, _ = execute(h.draft(), code)
    h.commit(d, s, source=dict(code=code, bindings=b, origin="python"))
    d = h.document
    d.name = "Confidential"
    d.features[0]["name"] = "Private label"
    context = summary(d, s, 0, top(s))
    text = json.dumps(context)
    assert context["selection"][0]["pad_end"] == "f2"
    assert context["sketches"][0]["parameters"]["width"] == 22
    assert all(not x in text for x in ("Private", "internal", "Confidential",
                                        "code", "source_id", "mesh", h.session.document_id))
    with pytest.raises(ValueError, match="32"):
        summary(d, s, 0, top(s) * 33)


def test_measured_plate_matches_intent_and_dimension_changes_follow():
    assert not propose(FOUR, REQUEST, CONDITIONS)["unverified"]
    d, s, _, _ = execute(PartDocument(), FOUR)
    report = propose("set_dimension('k1',22,120)", "板幅を120 mmに変更", ["width 120 mm"], d)
    assert not report["unverified"]
    assert report["affected"] == ["Sketch.1", "Pad.1", "Sketch.2", "Pocket.1"]
    report = propose("set_parameter('f2',length=13)", "この面を3 mm外に出して", ["3 mm"], d, top(s))
    assert any("10 → 13" in line for line in report["unverified"])
    with pytest.raises(ValueError, match="wrong direction"):
        propose("set_parameter('f2',length=7)", "この面を3 mm外に出して", [], d, top(s))
    with pytest.raises(ValueError, match="Select one"):
        propose("set_parameter('f2',length=13)", "この面を3 mm外に出して", [], d)


def test_japanese_extrude_and_hole_offsets_are_not_face_moves():
    r = propose("sketch('XY')\nrectangle(0,0,100,60)\npad(10)",
                "XY平面に長方形を書いて10 mm押し出してください", ["10 mm"])
    assert r["unverified"]
    r = propose(FOUR, REQUEST + " 上面にオフセットを指定", CONDITIONS)
    assert r["checks"]


@pytest.mark.parametrize(("code", "prompt", "reason"), [
    (FOUR.replace("offset=10", "offset=12"), REQUEST, "corner hole"),
    (FOUR, REQUEST.replace("φ6", "φ8"), "diameter"),
    (FOUR, "板厚を15 mmとする", "thickness"),
    (PLATE, "100×60×10 の板に穴径10", "cylindrical holes"),
    (PLATE + "\nhole_pattern([(30,30)],6)", "深さ5 mmの止まり穴を1個", "blind hole"),
    (PLATE + "\nhole_pattern([(30,30)],6,depth=3)", "深さ5 mmの止まり穴を1個", "Hole depth"),
    (PLATE + "\nhole_pattern([(30,30)],6,depth=3)", "貫通穴を1個", "Through All"),
])
def test_reject_verified_mismatch_even_if_omitted_from_ai_requirements(code, prompt, reason):
    with pytest.raises(ValueError, match=reason):
        propose(code, prompt, ["100×60×10 mm"])


def test_additional_changes_and_unverified_conditions_need_review():
    size = ["100×60×10 mm"]
    assert propose(FOUR, "100×60×10 mmの板", size)["unverified"]
    assert propose("bracket(100,60,10,2)", "100×60×10 mmの板", size)["unverified"]
    assert propose(FOUR, REQUEST, CONDITIONS + ["steel grade 100"])["unverified"]
    d, s, _, _ = execute(PartDocument(), PLATE)
    code = "set_dimension('k1',22,120)\nset_parameter('f2',length=2)"
    assert propose(code, "板幅を120mmに変更", ["width 120 mm"], d)["unverified"]
    edge = next(k for k in s["topology_keys"]["edge"] if k and (2, 2) not in k[3])
    picks = ((edge, None, None),)
    prompt = "選択したエッジに R1 mm のフィレットを付けて"
    with pytest.raises(ValueError, match="targets differ"):
        propose("fillet(1,['top_outer'])", prompt, ["R1"], d, picks)
    assert propose("fillet(1)", "外周だけR1", ["R1"], d, picks)["unverified"]
    assert not propose("fillet(1)", prompt, ["R1"], d, picks)["unverified"]
    assert propose("set_parameter('f2',length=25)\nfillet(1)", prompt, ["R1"], d, picks)["unverified"]
