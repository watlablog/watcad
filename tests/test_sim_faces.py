"""Saved Study face references across actual .watPart edits. No GUI or solver."""
import json

import pytest

from watcad.dependencies import Deletion
from watcad.document import History, PartDocument, evaluate, sample_document
from watcad.materials import preset
from watcad.partfile import load_history, save_candidate
from watcad.sim import StaticStudy, load_part

from test_boolean_file import block
from test_bodyfile import VIEW


def _plate(tmp_path, *, extra_body=False):
    doc = sample_document()
    doc.material = preset("SS400")
    view = VIEW
    if extra_body:
        owner = doc.add_body()["id"]
        block(doc, owner, (110, 0, 20, 20), 15)
        view = dict(VIEW, active_body=owner, hidden_bodies=[0])
    path = tmp_path / "Plate.watPart"
    save_candidate(History(doc, evaluate(doc)), path, view, None)
    return load_part(path)


def _overwrite(part, draft):
    history, view = load_history(part.path)
    history.commit(draft, evaluate(draft))
    save_candidate(history, part.path, view, history.session.stamp)
    return load_part(part.path)


def _top(part):
    return next(face for face in part.faces if face.normal == pytest.approx((0., 0., 1.)))


def _holes(part):
    return [face for face in part.faces if face.kind == "cylinder"]


def test_hidden_partbody_only_and_json_round_trip(tmp_path):
    part = _plate(tmp_path, extra_body=True)
    assert part.history.active_body_id != 0 and part.history.hidden_bodies == {0}
    assert len(part.snapshot["faces"]) == 16 and len(part.faces) == 10
    assert all(part.snapshot["faces"][f.index]["body_id"] == 0 for f in part.faces)
    assert len(_holes(part)) == 4
    part.define_group("穴の内壁", _holes(part))
    study = StaticStudy(part, "Case A", material=preset("A5052"))
    study.set_mesh(6)
    study.clamp("穴の内壁")
    study.force(_top(part), (0, 0, -100))
    study.gravity()
    path = tmp_path / "plate.json"
    study.save(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert all("index" not in entry for entry in raw["faces"].values())
    assert raw["groups"]["穴の内壁"] == [f.label for f in _holes(part)]
    again = load_part(part.path)
    restored = StaticStudy.load(again, path)
    assert not restored.changes and restored.conditions() == study.conditions()
    assert restored.material == preset("A5052") and again.material == preset("SS400")
    assert restored.size_mm == 6 and restored.name == "Case A"
    assert restored.conditions()[0]["faces"] == [f.index for f in _holes(again)]
    assert all(a is b for a, b in zip(restored.groups["穴の内壁"], _holes(again), strict=True))


def test_same_part_updated_thickness_rebinds_and_reports_changes(tmp_path):
    original = _plate(tmp_path)
    original.define_group("top", [_top(original)])
    original.define_group("holes", _holes(original))
    study = StaticStudy(original)
    study.clamp("holes")
    study.pressure("top", 2.)
    path = tmp_path / "plate.json"
    study.save(path)
    draft = original.history.draft()
    draft.features[0]["length"] = 15.
    draft.material = preset("SUS304")
    edited = _overwrite(original, draft)
    assert edited.source["document_id"] == original.source["document_id"]
    assert edited.source["model_revision"] != original.source["model_revision"]
    rebound = StaticStudy.load(edited, path)
    assert rebound.material is None and rebound.part.material == preset("SUS304")
    assert rebound.to_dict()["material"] == "from_part"
    assert [f.key for f in rebound.groups["holes"]] == [f.key for f in _holes(original)]
    assert len(rebound.changes) == 5
    for row in rebound.changes:
        before, after = row["before"], row["after"]
        if row["group"] == "top":
            assert before["center_mm"][2] == pytest.approx(10)
            assert after["center_mm"][2] == pytest.approx(15)
        else:
            assert row["group"] == "holes"
            assert after["area_mm2"] == pytest.approx(1.5 * before["area_mm2"])
    rebound.save(path)
    assert not StaticStudy.load(load_part(original.path), path).changes


def test_save_as_fork_is_not_rebound_despite_identical_geometry(tmp_path):
    original = _plate(tmp_path)
    study = StaticStudy(original)
    study.clamp(_top(original))
    copy = tmp_path / "Copy.watPart"
    save_candidate(original.history, copy, VIEW, None)
    fork = load_part(copy)
    assert fork.faces == original.faces
    assert fork.source["document_id"] != original.source["document_id"]
    with pytest.raises(ValueError, match="different Part"):
        StaticStudy.from_dict(fork, study.to_dict())
    assert not fork.groups


def test_deleted_pocket_and_recreated_holes_never_rebind_by_position(tmp_path):
    original = _plate(tmp_path)
    study = StaticStudy(original)
    study.pressure(_holes(original)[0], 1.)
    doc = original.history.document
    pocket = doc.features[-1]
    draft = Deletion(doc, original.snapshot, [("feature", pocket["id"])]).draft()
    plate = _overwrite(original, draft)
    assert not _holes(plate)
    with pytest.raises(ValueError, match="missing"):
        StaticStudy.from_dict(plate, study.to_dict())
    rebuilt = plate.history.draft()
    rebuilt.add_feature("Pocket", rebuilt.sketches[-1]["id"], through_all=True)
    other = _overwrite(plate, rebuilt)
    old, new = _holes(original)[0], _holes(other)[0]
    assert old.center_mm == pytest.approx(new.center_mm) and old.key != new.key
    with pytest.raises(ValueError, match="missing"):
        StaticStudy.from_dict(other, study.to_dict())


def test_slot_reorders_hole_faces_and_splits_the_top(tmp_path):
    part = _plate(tmp_path)
    top_case = StaticStudy(part)
    top_case.clamp(_top(part))
    other = load_part(part.path)
    holes_case = StaticStudy(other)
    holes_case.pressure(_holes(other), 1.)
    draft = part.history.draft()
    block(draft, 0, (45, -1, 10, 62), 5, kind="Pocket",
          support={"feature": draft.features[0]["id"], "role": 2})
    cut = _overwrite(part, draft)
    ambiguous = [f for f in cut.faces if f.key is None]
    assert len(ambiguous) == 2
    with pytest.raises(ValueError, match="ambiguous"):
        StaticStudy.from_dict(cut, top_case.to_dict())
    with pytest.raises(ValueError, match="uniquely"):
        cut.define_group("split", ambiguous)
    assert not cut.groups
    assert [f.index for f in _holes(other)] != [f.index for f in _holes(cut)]
    current = StaticStudy.from_dict(cut, holes_case.to_dict())
    faces = current.conditions()[0]["faces"]
    assert [cut.faces[i].key for i in faces] == [f.key for f in _holes(other)]
    assert not current.changes


def test_an_independent_body_does_not_replace_an_empty_partbody(tmp_path):
    doc = PartDocument()
    owner = doc.add_body()["id"]
    block(doc, owner, (0, 0, 10, 10), 5)
    path = tmp_path / "Empty.watPart"
    save_candidate(History(doc, evaluate(doc)), path, dict(VIEW, active_body=owner), None)
    with pytest.raises(ValueError, match="PartBody"):
        load_part(path)


def test_group_and_condition_validation(tmp_path):
    part = _plate(tmp_path)
    face = _top(part)
    for name, members in (("", [face]), ("empty", []), ("duplicate", [face, face]),
                          ("foreign", [_top(load_part(part.path))])):
        with pytest.raises(ValueError):
            part.define_group(name, members)
    assert not part.groups
    part.define_group("fixed", [face])
    study = StaticStudy(part)
    study.displacement("fixed", [0., None, None])
    study.force(_holes(part), [-10., 0., 0.])
    assert StaticStudy.from_dict(part, study.to_dict()).conditions() == study.conditions()
    invalid = [
        dict(version=99), dict(version=True), dict(type="thermal"), dict(mesh=dict(size_mm=0., order=2)),
        dict(loads={}), dict(restraints="none"), dict(faces=[]), dict(groups=[]),
        dict(mesh=dict(size_mm=1., order=1)), dict(material="missing"),
        dict(groups={"fixed": ["unknown"]}), dict(groups={"fixed": [face.label, face.label]}),
        dict(restraints=[dict(type="displacement", faces="fixed", vector_mm=[None] * 3)]),
        dict(restraints=[dict(type="pressure", faces="fixed", pressure_MPa=1.)]),
        dict(loads=[dict(type="force", faces="fixed", vector_N=[1, 2])]),
        dict(loads=[dict(type="gravity", vector_m_s2=[0., 0., float("nan")])]),
        dict(loads=[dict(type="pressure", faces="fixed", pressure_MPa=True)]),
        dict(loads=[dict(type="pressure", faces="unknown", pressure_MPa=1.)]),
    ]
    for patch in invalid:
        with pytest.raises(ValueError):
            StaticStudy.from_dict(part, {**study.to_dict(), **patch})
    record = study.to_dict()
    record["faces"][face.label]["kind"] = "cylinder"
    with pytest.raises(ValueError, match="changed type"):
        StaticStudy.from_dict(part, record)


def test_invalid_references_leave_existing_groups_intact(tmp_path):
    source = _plate(tmp_path)
    bottom = next(f for f in source.faces if f.normal == pytest.approx((0., 0., -1.)))
    source.define_group("support", [_top(source)])
    source.define_group("load", [bottom])
    study = StaticStudy(source)
    study.clamp("support")
    study.force("load", (0, 0, -100))
    # The first group of an incoming study would overwrite this one if the
    # resolver committed it before checking the final group and all conditions.
    target = load_part(source.path)
    target.define_group("support", _holes(target))
    initial = target.groups.copy()
    feature, role = bottom.key
    assert role == 1   # True compares equal to this role in Python.
    invalid = [
        dict(key=[feature, True]), dict(key=[feature, 1.]), dict(key=[feature]),
        dict(key=None), dict(key=[]), dict(key=[0, role]),
        dict(center_mm=0.), dict(center_mm=[0]), dict(center_mm=[0, float("inf"), 0]),
        dict(center_mm=["1", "2", "3"]), dict(area_mm2=True), dict(area_mm2=-1),
        dict(area_mm2=float("nan")),
    ]
    for fields in invalid:
        record = study.to_dict()
        record["faces"][bottom.label].update(fields)
        with pytest.raises(ValueError):
            StaticStudy.from_dict(target, record)
        assert target.groups == initial
    record = study.to_dict()
    record["groups"]["load"].append(bottom.label)
    with pytest.raises(ValueError, match="Duplicate"):
        StaticStudy.from_dict(target, record)
    assert target.groups == initial
    record = study.to_dict()
    record["loads"][0]["faces"] = "not in file"
    with pytest.raises(ValueError, match="Missing face group"):
        StaticStudy.from_dict(target, record)
    assert target.groups == initial
