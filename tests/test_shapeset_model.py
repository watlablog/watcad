"""ShapeSet containment only changes tree layout, never modeling order."""
from copy import deepcopy

import pytest

from watcad.document import History, PartDocument, evaluate, rectangle
from watcad.geohistory import group_body, group_roots
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.session import prepare_save
from watcad.storage import write_part

from test_bodyfile import VIEW


def test_work_object_is_view_state_and_survives_reopening(tmp_path):
    doc = PartDocument()
    body = doc.add_body()["id"]
    first = doc.add_group(body_id=0)["id"]
    second = doc.add_group(body_id=body)["id"]
    history = History(doc, evaluate(doc))
    assert history.work_object == ("group", second)
    history.define_work_object("group", first)
    history.define_work_object("body", body)
    assert not history.undo_stack and not history.dirty
    assert history.active_geometry_group_id == first
    view = dict(VIEW, active_body=body)
    path = tmp_path / "Solid.watPart"
    save_candidate(history, path, view, None)
    opened, _ = load_history(path)
    assert opened.work_object == ("body", body)
    assert opened.active_geometry_group_id == first
    opened.define_work_object("group", second)
    assert opened.active_body_id == body and not opened.dirty
    path = tmp_path / "Construction.watPart"
    save_candidate(opened, path, view, None)
    reopened, _ = load_history(path)
    assert reopened.work_object == ("group", second)
    assert reopened.active_body_id == body
    assert not reopened.undo_stack and not reopened.dirty
    for key in (("sketch", body), ("body", second), ("group", 0), ("group", None)):
        with pytest.raises(ValueError):
            reopened.define_work_object(*key)
        assert reopened.work_object == ("group", second)


def test_move_under_later_body_keeps_plane_and_history(tmp_path):
    doc = PartDocument()
    root = doc.add_group(body_id=0)["id"]
    assert doc.group(root)["name"] == "ShapeSet.1"
    child = doc.add_group(parent_id=root)["id"]
    plane = doc.add_geometry("Plane", plane={"plane": "XY"}, offset=13)["id"]
    profile = doc.add_sketch({"geometry": plane}, [rectangle(0, 0, 5, 4)])
    pad = doc.add_feature("Pad", profile["id"], length=3)
    other = doc.add_body()["id"]
    history = History(doc, evaluate(doc))
    revision = history.session.model_revision
    draft = history.draft()
    draft.move_groups([child, root], body_id=other)
    draft.rename_group(root, "  断面 A  ")
    assert draft.step_ids() == doc.step_ids()
    assert draft.group(child)["parent_id"] == root
    assert group_body(draft, "geometry", plane) == other
    assert draft.group(root)["name"] == "断面 A"
    assert draft.active_geometry_group_id == child
    assert evaluate(draft.before_feature(pad["id"]))["frames"][profile["id"]]["o"][2] == pytest.approx(13)
    history.commit(draft, history.snapshot)
    assert history.session.model_revision == revision
    assert history.active_body_id == 0
    assert history.undo() and group_body(history.document, "group", child) == 0
    assert history.redo() and group_body(history.document, "group", child) == other
    path = tmp_path / "Moved.watPart"
    save_candidate(history, path, dict(VIEW, hidden_geometry=[root]), None)
    opened, _ = load_history(path)
    assert opened.document.geometry_groups == draft.geometry_groups
    assert opened.hidden_geometry == {root}
    assert opened.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(60)


def test_group_across_parents_and_return_to_part():
    doc = PartDocument()
    first = doc.add_group()["id"]
    second = doc.add_group(body_id=0)["id"]
    child = doc.add_group(parent_id=second)["id"]
    assert group_roots(doc, [child, second, first, second]) == [second, first]
    parent = doc.group_sets([child, second, first])
    assert parent["body_id"] == 0
    assert [g["id"] for g in doc.geometry_groups] == [first, second, child, parent["id"]]
    assert doc.group(child)["parent_id"] == second
    assert doc.active_geometry_group_id == parent["id"]
    assert all("body_id" not in doc.group(i) and doc.group(i)["parent_id"] == parent["id"]
               for i in [first, second])
    nested = doc.group_sets([first, second], "外形")
    assert nested["parent_id"] == parent["id"]
    doc.move_groups([nested["id"]])
    assert group_body(doc, "group", child) is None
    assert doc.group(nested["id"])["parent_id"] is None
    doc.payload()


def test_invalid_destinations_and_names_are_atomic():
    doc = PartDocument()
    first = doc.add_group()["id"]
    child = doc.add_group(parent_id=first)["id"]
    other = doc.add_group()["id"]
    pending = doc.add_body()
    pending["pending"] = {}
    original = deepcopy(doc)
    for args in ({"parent_id": first}, {"parent_id": child}, {"parent_id": 99}, {"body_id": 999},
                 {"body_id": pending["id"]}, {"body_id": False}, {"body_id": 0, "parent_id": child}):
        with pytest.raises(ValueError):
            doc.move_groups([other, first], **args)
    for ids in ([first], [child, first], [99, other]):
        with pytest.raises(ValueError):
            doc.group_sets(ids)
    for name in ("", "  ", "ShapeSet.1", "x\0y"):
        with pytest.raises(ValueError):
            doc.rename_group(child, name)
    with pytest.raises(ValueError):
        doc.add_group(body_id=pending["id"])
    assert doc == original


def test_reject_broken_containers_on_decode():
    doc = PartDocument()
    parent = doc.add_group(body_id=0)
    doc.add_group(parent_id=parent["id"])
    for owner in (99, None, False):
        model, appearance = encode_document(doc)
        model["geometry_groups"][0]["body_id"] = owner
        with pytest.raises(ValueError):
            decode_document("Part", model, appearance)
    model, appearance = encode_document(doc)
    model["geometry_groups"][1]["body_id"] = 0
    with pytest.raises(ValueError):
        decode_document("Part", model, appearance)


def test_legacy_group_names_and_counters_round_trip(tmp_path):
    doc = PartDocument()
    automatic = doc.add_group()["id"]
    custom = doc.add_group("基準点")["id"]
    doc.add_group("ShapeSet.4")
    doc.name_counters["Geometry Group"] = 3
    del doc.name_counters["ShapeSet"]
    doc.group(automatic)["name"] = "Geometry Group.1"
    path = tmp_path / "Legacy.watPart"
    record = prepare_save(History(doc, evaluate(doc)), path, VIEW)
    write_part(path, record, None)
    opened, _ = load_history(path)
    assert not opened.dirty
    assert opened.document.group(automatic)["name"] == "ShapeSet.1"
    assert opened.document.group(custom)["name"] == "基準点"
    assert "Geometry Group" not in opened.document.name_counters
    draft = opened.draft()
    assert draft.add_group()["name"] == "ShapeSet.5"
    opened.commit(draft, opened.snapshot)
    save_candidate(opened, path, VIEW, opened.session.stamp)
    assert load_history(path)[0].document.geometry_groups == draft.geometry_groups


def test_legacy_migration_reserves_existing_custom_shapeset_labels():
    doc = PartDocument()
    original = doc.add_group("Geometry Group.1")
    custom = doc.add_group("ShapeSet.1")
    doc.name_counters["Geometry Group"] = 1
    restored = decode_document("Part", *encode_document(doc))
    assert restored.group(original["id"])["name"] == "ShapeSet.2"
    assert restored.group(custom["id"])["name"] == "ShapeSet.1"
    assert restored.add_group()["name"] == "ShapeSet.3"
