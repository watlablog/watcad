"""Feature script integration with actual SMLib solids and persistent region IDs."""

import math

import pytest

from watcad.cadscript import execute, parse
from watcad.document import PartDocument, circle, evaluate, rectangle, sample_document
from watcad.partcodec import decode_document, encode_document


def _pair(*, floor=-5, height=20):
    doc = PartDocument()
    plate = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 100, 60)])
    doc.add_feature("Pad", plate["id"])
    tool = doc.add_body()["id"]
    frame = dict(o=[0., 0., float(floor)], u=[1., 0., 0.], v=[0., 1., 0.])
    stem = doc.add_sketch({"isolated": frame}, [circle(50, 30, 10)], body_id=tool)
    doc.add_feature("Pad", stem["id"], length=height)
    return doc, tool


def _check(doc, snapshot, expected):
    volume = snapshot["bodies"][0]["metrics"]["volume"]
    assert volume == pytest.approx(expected)
    restored = decode_document(doc.name, *encode_document(doc))
    assert evaluate(restored)["bodies"][0]["metrics"]["volume"] == pytest.approx(volume)


@pytest.mark.parametrize("kind,volume", [
    ("add", 60000 + math.pi * 250), ("Assemble", 60000 + math.pi * 250),
    ("remove", 60000 - math.pi * 250), ("Intersect", math.pi * 250),
])
def test_boolean_on_active_body(kind, volume):
    source, tool = _pair()
    output, result, bindings, _ = execute(source, f"boolean('{kind}', 'b{tool}')")
    _check(output, result, volume)
    assert result["consumed"] == {tool: bindings[0]["id"]}
    assert not source.consumers()


def test_multiple_tools_and_invalid_operands():
    code = """plate(20,20,5)
new_body('a')
plate(2,2,5)
new_body('b')
sketch()
rectangle(5,5,3,3)
pad(5)
use_body('b0')
boolean('remove',['a','b'])"""
    doc, snapshot, _, _ = execute(PartDocument(), code)
    _check(doc, snapshot, 1935)
    assert len(doc.consumers()) == 2
    for invalid in ("intersect", "union_trim"):
        with pytest.raises(ValueError, match="exactly one"):
            execute(PartDocument(), code.replace("'remove'", repr(invalid)))
    with pytest.raises(ValueError, match="already belongs"):
        execute(doc, f"boolean('add','b{doc.bodies[-1]['id']}')")


@pytest.mark.parametrize("choice", ["keep='tool.top'", "remove='tool.bottom'", "remove=[50,30,-5]"])
def test_union_trim_regions_and_redefinition(choice):
    base, tool = _pair()
    doc, snapshot, _, _ = execute(base, f"boolean('union_trim','b{tool}',{choice})")
    _check(doc, snapshot, 60000 + 125 * math.pi)
    assert math.isclose(snapshot["bodies"][0]["metrics"]["bounds"][1][2], 15.)
    fid = doc.features[-1]["id"]
    new, cut, _, _ = execute(doc, f"edit_boolean('f{fid}', keep='common')")
    assert new.features[-1]["id"] == fid
    _check(new, cut, 250 * math.pi)
    assert not new.features[-1]["keep"] and len(new.features[-1]["remove"]) == 3


def test_trim_selected_face_and_split_wall_ambiguity():
    doc, tool = _pair()
    snapshot = evaluate(doc)
    _, wall, top = sorted([k for k in snapshot["topology_keys"]["face"] if k[1] == tool],
                          key=lambda k: {1: 0, 2: 2}.get(k[3][0][1], 1))
    code = f"boolean('UnionTrim','b{tool}',remove='s1')"
    with pytest.raises(ValueError, match="ambiguous"):
        execute(doc, code, selection=((wall, None, None),))
    result, snapshot, *_ = execute(doc, code, selection=((top, None, None),))
    _check(result, snapshot, 60000 + math.pi * 125)
    assert snapshot["bodies"][0]["metrics"]["bounds"][0][2] == pytest.approx(-5)


def test_remove_lump_fill_and_separated_solids():
    doc, tool = _pair(floor=2, height=5)
    result, snapshot, *_ = execute(doc, f"boolean('remove','b{tool}')\nboolean('remove_lump',fill='cavity.all')")
    _check(result, snapshot, 60000)
    separate = """sketch()
rectangle(0,0,10,10)
rectangle(20,0,5,5)
pad(5)
boolean('remove_lump',remove='solid.left')"""
    result, snapshot, *_ = execute(PartDocument(), separate)
    _check(result, snapshot, 125)


def test_two_lengths_individual_reverse_and_edit():
    doc = sample_document()
    snapshot = evaluate(doc)
    edge = next(k for k in snapshot["topology_keys"]["edge"] if k and k[2] == "line" and (3, 2) in k[3])
    result, snap, _, _ = execute(doc, "chamfer(1,length2=2,flipped='s1')", selection=((edge, None, None),))
    feature = result.features[-1]
    assert feature["flipped"] == [edge] and feature["mode"] == "lengths"
    assert snap["metrics"]["volume"] < snapshot["metrics"]["volume"]
    updated, again, _, _ = execute(result, f"edit_dress('f{feature['id']}', angle=30, flipped='none', reverse=True)")
    assert updated.features[-1]["mode"] == "angle" and not updated.features[-1]["flipped"]
    assert updated.features[-1]["reverse"] and again["metrics"]["volume"] > snap["metrics"]["volume"]


def test_fillet_swap_targets_on_original_stock():
    result, _, *_ = execute(sample_document(), "fillet(1,targets='top_outer')")
    changed, snap, *_ = execute(result, f"edit_dress('f{result.features[-1]['id']}', targets='top', radius=0.5)")
    assert changed.features[-1]["radius"] == .5
    assert changed.features[-1]["targets"][0]["key"][0] == "face"
    assert snap["metrics"]["valid"]


@pytest.mark.parametrize("axis", ["e1", "construction", "H", "X"])
def test_local_line_and_rotation_axis_edit(axis):
    script = f"sketch()\naxis(0,0,10,0)\nrectangle(0,1,10,3)\nshaft(angle=180,axis='{axis}')"
    doc, snap, _, _ = execute(PartDocument(), script)
    _check(doc, snap, 75 * math.pi)
    fid = doc.features[-1]["id"]
    new, partial, *_ = execute(doc, f"edit_sweep('f{fid}',angle=90,reverse=True,axis='H')")
    assert "axis_ref" not in new.features[-1] and new.features[-1]["axis_mode"] == "H"
    _check(new, partial, 37.5 * math.pi)


def test_linked_directions_and_blind_pocket_edit():
    base = sample_document()
    topology = evaluate(base)["topology_keys"]
    vertical = next(k for k in topology["edge"] if k and k[2] == "line" and all(r[1] > 2 for r in k[3]))
    top = next(k for k in topology["face"] if (3, 2) in k[3])
    script = ("new_body()\nsketch()\nrectangle(0,0,10,10)\npad(5,direction='s1')\n"
              "sketch('top')\ncircle(5,5,2)\npocket(direction='s2')")
    doc, snap, *_ = execute(base, script, selection=((vertical, None, None), (top, None, None)))
    pad, pocket = doc.features[-2:]
    owner = pocket["body_id"]
    assert pad["direction_ref"]["kind"] == "edge" and pocket["direction_ref"]["kind"] == "face"
    assert snap["bodies"][owner]["metrics"]["volume"] == pytest.approx(500 - 5 * math.pi)
    edit = (f"edit_sweep('f{pad['id']}',direction='Z',length=6)\n"
            f"edit_sweep('f{pocket['id']}',direction='XY',length=2)")
    revised, after, *_ = execute(doc, edit, body_id=owner)
    assert not revised.features[-1]["through_all"] and pocket["through_all"]
    assert after["bodies"][owner]["metrics"]["volume"] == pytest.approx(600 - 2 * math.pi)
    with pytest.raises(ValueError, match="parallel"):
        execute(doc, f"edit_sweep('f{pad['id']}',direction='X')", body_id=owner)


def test_associative_direction_from_other_sketch():
    base, *_ = execute(PartDocument(), "sketch('YZ')\naxis(0,0,3,4)")
    item = base.sketches[-1]
    eid = item["entities"][0]["id"]
    selected = ((("sketch", item["id"]), None, ("e", eid)),)
    for text in ("s1", f"k{item['id']}.e1", f"k{item['id']}"):
        script = f"new_body()\nsketch()\nrectangle(0,0,10,10)\npad(5,direction='{text}')"
        doc, snap, *_ = execute(base, script, selection=selected)
        feature = doc.features[-1]
        assert feature["direction_ref"] == {"kind": "line", "sketch_id": item["id"], "entity_id": eid}
        assert snap["bodies"][feature["body_id"]]["metrics"]["bounds"][1] == pytest.approx([10, 13, 4])


@pytest.mark.parametrize("code", ["boolean('delete','b2')", "boolean('add',tools=1)", "fillet(None)",
                                  "chamfer(1,length2=1,angle=30)", "edit_dress('f3')",
                                  "pad(1,direction=2)", "shaft(angle=361)", "pocket(reverse=None)",
                                  "edit_sweep('f3',length=2,through_all=True)"])
def test_reject_unsupported_parameters(code):
    with pytest.raises(ValueError):
        parse(code)
