"""Display-only properties keep stable ownership and do not change geometry."""

import math

from watcad import sketch as sk
from watcad.document import History, PartDocument
from watcad.graphics import (
    change, clear_sketch_overrides, mesh_colors, prune_sketch_appearance, reset_targets, style,
)


def test_body_and_topological_overrides_survive_reindex_and_inherit_independently():
    body = ("body", 3)
    face = ("face", 3, "face", ((8, 1),))
    edge = ("edge", 3, "line", ((8, 1), (8, 2)))
    point = ("point", 3, "point", ((8, 1), (8, 2), (8, 3)))
    properties = {body: {"color": "#102030", "transparency": 40},
                  face: {"color": "#c0ffee"}, edge: {"transparency": 0}, point: {"transparency": 100}}
    snapshot = {"faces": [{"body_id": 0}, {"body_id": 3}], "point_body_ids": [3],
                "edge_body_ids": [3], "topology_keys": {"face": (None, face), "edge": (edge,), "point": (point,)}}
    assert mesh_colors(snapshot, "face", properties).tolist() == [[174, 194, 208, 255], [192, 255, 238, 153]]
    assert mesh_colors(snapshot, "edge", properties).tolist() == [[16, 32, 48]]
    assert mesh_colors(snapshot, "point", properties).tolist() == [[16, 32, 48, 0]]
    snapshot["faces"].pop(0)
    snapshot["topology_keys"]["face"] = (face,)
    assert mesh_colors(snapshot, "face", properties).tolist() == [[192, 255, 238, 153]]
    change(properties, face, None)
    assert style(properties, face) == properties[body]
    change(properties, body, None)
    assert style(properties, point) == {"color": "#ffffff", "transparency": 100}


def test_graphics_pruned_on_topology_loss_and_restored_with_revision():
    document = PartDocument()
    key = ("face", 0, "face", ((1, 1),))
    snapshot = {"topology_keys": {"face": (key,)}}
    history = History(document, snapshot)
    document.appearance[key] = {"color": "#ff0000"}
    history.commit(document, snapshot)
    history.commit(document, {"topology_keys": {"face": (None, None)}})
    assert history.document.appearance == {}
    history.undo()
    assert history.snapshot is snapshot and history.document.appearance == document.appearance
    history.undo()
    assert not history.dirty and history.document.appearance == {}


def test_trim_inherits_line_color_and_discards_missing_endpoints():
    profile = sk.normalize({"entities": []})
    line = sk.add_line(profile, [-10, 0], [10, 0])
    sk.add_line(profile, [-3, -5], [-3, 5], construction=True)
    sk.add_line(profile, [3, -5], [3, 5], construction=True)
    profile["appearance"] = {line: {"color": "#ff0000"}, ("p", 9000): {"transparency": 60}}
    split, _, _ = sk.trim(profile, line, [0, 0])
    pieces = [("e", e["id"]) for e in split["entities"] if not e["construction"]]
    assert len(pieces) == 2
    assert split["appearance"] == {ref: {"color": "#ff0000"} for ref in pieces}
    split["entities"] = []
    prune_sketch_appearance(split)
    assert "appearance" not in split


def test_arc_split_moves_end_marker_to_the_correct_piece():
    profile = sk.normalize({"entities": []})
    arc = sk.add_arc(profile, [0, 0], 10, 0, math.pi)
    for x in (-3, 3):
        sk.add_line(profile, [x, -20], [x, 20], construction=True, auto=False)
    profile["appearance"] = {("end", arc[1]): {"color": "#ff0000"}}
    split, _, _ = sk.trim(profile, arc, [0, 10])
    last = [e for e in split["entities"] if e["kind"] == "arc"][-1]
    assert last["id"] != arc[1]
    assert split["appearance"] == {("end", last["id"]): {"color": "#ff0000"}}


def test_reset_uses_ownership_including_hidden_features_and_nested_sketch():
    doc = PartDocument()
    profile = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    doc.sketches[0] = profile
    line = sk.add_line(profile, [0, 0], [5, 7])
    profile["appearance"] = {line: {"color": "#ff2020"}}
    sid = profile["id"]
    pad = doc.add_feature("Pad", sid)["id"]
    other = doc.add_body()["id"]
    # Referencing the face of another body is not a parent in the tree.
    child = sk.normalize(doc.add_sketch({"feature": pad, "role": 1}, [], body_id=other))
    doc.sketches[-1] = child
    ring = sk.add_circle(child, [2, 3], 1)
    child["appearance"] = {ring: {"transparency": 30}}
    sketch, other_sketch = ("sketch", sid), ("sketch", child["id"])
    face = ("face", 0, "face", ((pad, 1),))
    edge = ("edge", 0, "line", ((pad, 1), (pad, 2)))
    corner = ("point", 0, "point", ((pad, 1), (pad, 2), (pad, 3)))
    doc.appearance = {k: {"color": "#002244"} for k in (face, edge, corner, sketch, other_sketch)}
    sub = ("element", sid, line)
    assert reset_targets(doc, [("body", 0)]) == {face, edge, corner, sketch, sub}
    assert reset_targets(doc, [("feature", pad)]) == {face, edge, corner, sketch, sub}
    assert reset_targets(doc, [sketch]) == {sketch, sub}
    assert reset_targets(doc, [("body", other)]) == {other_sketch, ("element", child["id"], ring)}
    assert reset_targets(doc, [("part", None)]) == reset_targets(doc, [("body", 0), ("body", other)])
    assert reset_targets(doc, [("body", 0)], properties={}) == {sub}
    assert reset_targets(doc, [("body", 0)], properties={}, cleared={sid}) == set()


def test_reset_subshapes_leaves_siblings_and_parents_intact():
    doc = PartDocument()
    body = ("body", 0)
    face = ("face", 0, "face", ((6, 1),))
    edge = ("edge", 0, "line", ((6, 1), (6, 2)))
    corner = ("point", 0, "point", ((6, 1), (6, 2), (6, 3)))
    opposite = ("point", 0, "point", ((6, 1), (6, 3), (6, 4)))
    back = ("face", 0, "face", ((6, 4),))
    doc.appearance = {k: {"color": "#234567"} for k in (body, face, edge, corner, opposite, back)}
    assert reset_targets(doc, [face]) == {face, edge, corner, opposite}
    assert reset_targets(doc, [edge]) == {edge, corner}
    assert reset_targets(doc, [corner]) == {corner}
    assert reset_targets(doc, [edge, face]) == {face, edge, corner, opposite}


def test_reset_curve_removes_endpoint_and_center_styles_in_the_draft_only():
    doc = PartDocument()
    sketch = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    sid = sketch["id"]
    line = sk.add_line(sketch, [-7, 0], [1, 6])
    circle = sk.add_circle(sketch, [8, 5], 2)
    arc = sk.add_arc(sketch, [0, 0], 1, 0, math.pi)
    endpoints = sk.endpoints(sketch, line)
    center = ("p", sk.entity(sketch, circle)["center"])
    arc_points = [*sk.endpoints(sketch, arc), ("p", sk.entity(sketch, arc)["center"])]
    sketch["appearance"] = {ref: {"transparency": 30} for ref in (*endpoints, center, arc, *arc_points)}
    for target, children in [(line, endpoints), (circle, [center]), (arc, [arc, *arc_points])]:
        refs = reset_targets(doc, [("element", sid, target)], edited=sketch)
        assert refs == {("element", sid, ref) for ref in children}
    assert reset_targets(doc, [("body", 0)]) == set()
    assert len(reset_targets(doc, [("body", 0)], edited=sketch)) == 7


def test_reusing_a_resolved_sketch_snapshot_does_not_restore_cleared_styles():
    doc = PartDocument()
    profile = sk.normalize(doc.add_sketch({"plane": "XY"}, []))
    sid = profile["id"]
    ring = sk.add_circle(profile, [3, 12], 4)
    profile["appearance"] = {ring: {"transparency": 80}}
    profile["external_refs"] = {}
    doc.sketches[0] = profile
    snapshot = {"resolved_sketches": {sid: profile}}
    history = History(doc, snapshot)
    draft = history.document.clone()
    clear_sketch_overrides(draft, {sid})
    history.commit(draft, snapshot)
    assert not reset_targets(history.document, [("body", 0)])
    assert history.undo() and history.document.sketch(sid)["appearance"] == profile["appearance"]
    assert history.redo() and "appearance" not in history.document.sketch(sid)
