"""End-to-end exact hole identification and linked, independently editable fasteners."""

import json
import math

import numpy as np
import pytest

from watcad.cadscript import execute
from watcad.codehistory import sources
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.partfile import load_history, save_candidate
from watcad.scriptbolt import hole_info

from test_bodyfile import VIEW


BOLT = "new_body('bolt')\nsimple_bolt('s1')"


def _wall(snapshot):
    index = next(i for i, geometry in enumerate(snapshot["bodies"][0]["measure_items"]["face"])
                 if geometry["kind"] == "cylinder")
    return snapshot["topology_keys"]["face"][index]


def _selection(key):
    return ((key, None, None),)


def test_linked_bolt_save_undo_and_follow_moving_seat(tmp_path):
    base = sample_document()
    history = History(base, evaluate(base))
    original = history.snapshot["metrics"]
    key = _wall(history.snapshot)
    doc, snap, bindings, report = execute(history.draft(), BOLT, selection=_selection(key))
    owner = doc.bodies[-1]["id"]
    assert len(base.bodies) == 1 and len(doc.bodies) == 2
    assert [f["kind"] for f in doc.features[-2:]] == ["Pad", "Pad"]
    assert all(f["body_id"] == owner for f in doc.features[-2:])
    assert report["dof"] == 0
    assert any("0.3 mm" in check for check in report["checks"])
    assert snap["bodies"][0]["metrics"]["volume"] == pytest.approx(original["volume"])
    bolt = snap["bodies"][owner]["metrics"]
    assert bolt["volume"] == pytest.approx(math.pi / 4 * (5.7**2 * 13 + 9**2 * 3))
    assert np.allclose(bolt["bounds"], [[5.5, 5.5, -3], [14.5, 14.5, 13]])
    history.commit(doc, snap, activate=owner, source=dict(code=BOLT, bindings=bindings, origin="ai"))
    assert history.undo() and len(history.document.bodies) == 1 and history.active_body_id == 0
    assert history.redo() and history.active_body_id == owner
    path = tmp_path / "Bolt.watPart"
    save_candidate(history, path, dict(VIEW, active_body=owner), None)
    loaded, _ = load_history(path)
    entry, = sources(loaded, ("body", owner))
    assert entry["code"] == BOLT and entry["status"] == "Original"
    d = loaded.draft()
    d.features[0]["length"] = 12.
    next(c for c in d.sketches[1]["constraints"] if c["kind"] == "dx")["value"] = 17.
    from watcad.sketch import solve
    d.sketches[1] = solve(d.sketches[1]).sketch
    moved = evaluate(d)
    assert np.allclose(moved["bodies"][owner]["metrics"]["bounds"],
                       [[12.5, 5.5, -1], [21.5, 14.5, 15]])


def test_chosen_rim_and_center_override_default_side():
    doc = sample_document()
    snap = evaluate(doc)
    edge = next(k for k, e in zip(snap["topology_keys"]["edge"], snap["boundary_refs"])
                if e and e["kind"] == "circle" and np.allclose(e["center"], [90, 50, 0]))
    center = ("point", edge[1], "circle-center", edge[3])
    entry = hole_info(snap, edge)
    assert hole_info(snap, center) == json.loads(json.dumps(entry))
    assert entry["axis"] == pytest.approx([0, 0, 1])
    assert entry["through"] and entry["depth"] == pytest.approx(10)
    for reverse, key, z in ((False, edge, -4), (True, center, -2)):
        _, result, _, _ = execute(doc, "new_body()\nsimple_bolt('s1',5,12,10,4,reverse=%s)" % reverse,
                                  selection=_selection(key))
        assert list(result["bodies"].values())[-1]["metrics"]["bounds"][0] == pytest.approx([85, 45, z])


def test_bolt_on_perpendicular_side_face():
    code = "sketch('YZ')\nrectangle(0,0,50,60)\npad(8)\nsketch('YZ')\ncircle(20,20,6)\npocket(reverse=True)"
    doc, s, _, _ = execute(PartDocument(), code)
    wall = _wall(s)
    info = hole_info(s, wall)
    assert info["axis"] == pytest.approx([-1, 0, 0])
    assert info["center"] == pytest.approx([8, 20, 20])
    _, result, _, _ = execute(doc, BOLT, selection=_selection(wall))
    assert np.allclose(list(result["bodies"].values())[-1]["metrics"]["bounds"],
                       [[-3, 15.5, 15.5], [11, 24.5, 24.5]])


def test_hole_alias_review_measures_and_builds_on_the_same_rim():
    doc = sample_document()
    code = ("find_element('bore','edge',shape='hole',position='top')\n"
            "measure_hole('bore')\nnew_body('bolt')\nsimple_bolt('bore')")
    _, _, _, report = execute(doc, code)
    rims = report["candidates"]["bore"]
    assert len(rims) == 8
    other = next(k for k in rims if k != report["aliases"]["bore"])
    _, result, _, revised = execute(doc, code, overrides={"bore": other})
    _, _, measured = revised["measurements"][0]
    assert measured == hole_info(result, other)
    owner = revised["owner"]
    assert np.allclose(result["bodies"][owner]["metrics"]["centroid"][:2], measured["center"][:2])
    with pytest.raises(ValueError, match="separate empty"):
        execute(doc, "simple_bolt('s1')", selection=_selection(other))
    with pytest.raises(ValueError, match="same type"):
        execute(doc, code, overrides={"bore": ("body", 0)})


def test_blind_hole_respects_floor_and_rejects_outer_cylinder():
    doc, snapshot, _, _ = execute(PartDocument(), "plate(100,60,10)\nhole_pattern([(14,16)],depth=5)")
    wall = _wall(snapshot)
    assert not hole_info(snapshot, wall)["through"]
    _, result, _, _ = execute(doc, BOLT, selection=_selection(wall))
    assert list(result["bodies"].values())[-1]["metrics"]["bounds"][0][2] == pytest.approx(5.5)
    for option in ("reverse=True", "length=6", "diameter=6.1", "head_diameter=5.9"):
        with pytest.raises(ValueError, match="blind hole|clearance|head diameter"):
            execute(doc, BOLT.replace("'s1'", "'s1'," + option), selection=_selection(wall))
    assert len(doc.bodies) == 1
    _, shaft, _, _ = execute(PartDocument(), "sketch()\ncircle(0,0,6)\npad(10)")
    with pytest.raises(ValueError, match="internal"):
        hole_info(shaft, _wall(shaft))


def test_bolt_checks_named_dimensions_in_the_request():
    from watcad.scriptmodel import verify
    base = sample_document()
    selected = _selection(_wall(evaluate(base)))
    doc, snap, bindings, report = execute(base, BOLT, selection=selected)
    intent = dict(prompt="この穴に別 Body で軸径5.7 mm、軸長13 mm、頭径9 mm、頭の高さ3 mm")
    verify(base, doc, snap, bindings, report, {"body_id": 0}, intent)
    assert sum(check.startswith("Bolt ") and "created" not in check for check in report["checks"]) == 4
    intent["prompt"] = "頭の高さを４ mmに変更"
    with pytest.raises(ValueError, match="Bolt head height"):
        verify(base, doc, snap, bindings, report, {"body_id": 0}, intent)
