"""Part-level material and measured mass survive saving, reopening and removal."""

from dataclasses import replace

import pytest

from watcad import materials
from watcad.document import History, evaluate, sample_document
from watcad.measurement import inertia
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.session import mark_saved, validate_record
from watcad.storage import write_part

from test_bodyfile import VIEW


def test_material_upgrades_measured_part_without_changing_shape_revision(tmp_path):
    doc = sample_document()
    doc.add_measure("inertia", [{"kind": "part"}], {})
    path = tmp_path / "Plate.watPart"
    legacy, _ = save_candidate(History(doc, evaluate(doc)), path, VIEW, None)
    assert legacy["metadata"]["schema_version"] == 4 and "material" not in legacy["model"]
    history, _ = load_history(path)
    assert history.document.material is None
    original = history.document.measures[0]["result"]
    assert original["density"] == 1000
    ss400 = materials.preset("SS400")
    modified = replace(materials.preset("A5052"), name="試験用 A5052", density=2700.,
                       young_modulus_gpa=70., poisson_ratio=.32, reference="Original catalogue, rev. A")
    materials.set_material(history, ss400)
    assert history.dirty and history.undo() and not history.dirty
    assert history.redo() and history.document.material == ss400
    materials.set_material(history, modified)
    new, stamp = save_candidate(history, path, VIEW, history.session.stamp)
    mark_saved(history, path, new, stamp)
    assert new["metadata"]["schema_version"] == 10
    assert new["model"]["material"] == materials.to_record(modified)
    assert new["document"]["document_id"] == legacy["document"]["document_id"]
    assert new["document"]["save_revision"] != legacy["document"]["save_revision"]
    assert new["document"]["model_revision"] == legacy["document"]["model_revision"]
    loaded, _ = load_history(path)
    assert loaded.document == history.document and not loaded.dirty
    assert loaded.document.material == modified
    assert loaded.session.operations == history.session.operations
    result = loaded.document.measures[0]["result"]
    assert result["density"] == 2700
    assert result["mass"] == pytest.approx(2.7 * original["mass"])
    copy, _ = save_candidate(loaded, tmp_path / "Copy.watPart", VIEW, None)
    assert copy["document"]["document_id"] != new["document"]["document_id"]
    assert copy["model"]["material"] == new["model"]["material"]
    materials.set_material(loaded, None)
    cleared, _ = save_candidate(loaded, path, VIEW, stamp)
    assert "material" not in cleared["model"] and cleared["metadata"]["schema_version"] == 10
    reopened, _ = load_history(path)
    assert reopened.document.material is None
    assert reopened.document.measures[0]["result"]["density"] == 1000
    changes = [t for op in reopened.session.operations for t in op["targets"] if t["kind"] == "material"]
    assert [t["change"] for t in changes] == ["create", "delete", "create", "update", "delete"]
    assert changes[-1]["before"] == new["model"]["material"]
    cleared["metadata"]["schema_version"] = 9
    with pytest.raises(ValueError, match="version 10"):
        validate_record(cleared)


def test_fixed_density_survives_without_a_material_or_material_log(tmp_path):
    doc = sample_document()
    targets = [{"kind": "body", "id": 0}]
    old = inertia(doc, evaluate(doc), targets, density=7930.)
    doc.add_measure("inertia", targets, old, fixed=True)
    history = History(doc, evaluate(doc))
    path = tmp_path / "Fixed.watPart"
    record, _ = save_candidate(history, path, VIEW, None)
    assert record["metadata"]["schema_version"] == 10
    loaded, _ = load_history(path)
    assert loaded.document.measures[0]["result"] == old
    draft = loaded.draft()
    draft.measures.clear()
    loaded.commit(draft, loaded.snapshot)
    archived, _ = save_candidate(loaded, path, VIEW, loaded.session.stamp)
    assert archived["metadata"]["schema_version"] == 10
    assert load_history(path)[0].session.operations == loaded.session.operations


@pytest.mark.parametrize("field,bad", [
    ("density", 0), ("young_modulus_gpa", False), ("poisson_ratio", .5),
    ("reference", None), ("name", " "), ("preset_id", "unknown"),
])
def test_invalid_material_rejected_before_shape_rebuild(tmp_path, field, bad):
    doc = sample_document()
    history = History(doc, evaluate(doc))
    materials.set_material(history, materials.preset("SS400"))
    path = tmp_path / "Damaged.watPart"
    saved, stamp = save_candidate(history, path, VIEW, None)
    saved["model"]["material"][field] = bad
    write_part(path, saved, stamp)
    with pytest.raises(ValueError):
        load_history(path, evaluator=lambda _: pytest.fail("unexpected native call"))


def test_kept_inertia_density_follows_material_unless_fixed_or_broken():
    doc = sample_document()
    targets = [{"kind": "part"}]
    doc.add_measure("inertia", targets, inertia(doc, evaluate(doc), targets))
    doc.material = materials.preset("SS400")
    model, styles = encode_document(doc)
    with pytest.raises(ValueError, match="density"):
        decode_document(doc.name, model, styles)
    item = model["measures"][0]
    item["error"] = "Target unavailable."
    decode_document(doc.name, model, styles)
    item.update(error="", fixed=True)
    decode_document(doc.name, model, styles)
    for bad in (True, 0, -1, float("inf")):
        item["result"]["density"] = bad
        with pytest.raises(ValueError):
            decode_document(doc.name, model, styles)
