"""Keep pre-cleanup references intact across new Boolean operations and file I/O."""

import pytest

from watcad import bodycopy
from watcad.document import BOOLEAN_KINDS, History, PartDocument, evaluate, rectangle
from watcad.partcodec import decode_document, encode_document
from watcad.partfile import load_history, save_candidate
from watcad.storage import write_part

from test_bodyfile import VIEW
from test_boolean_file import block
from test_boolean_refine import filleted_plate, trim_regions


@pytest.mark.parametrize("kind", BOOLEAN_KINDS)
def test_new_operations_enable_cleanup_and_validate_the_setting(kind):
    doc = PartDocument()
    block(doc, 0, (0, 0, 10, 10), 5)
    tool = None if kind == "RemoveLump" else doc.add_body()["id"]
    op = doc.add_boolean(kind, tool)
    assert doc.payload()[0][-1]["refine"] is True
    model, styles = encode_document(doc)
    assert decode_document(doc.name, model, styles) == doc
    op["refine"] = 1
    model, styles = encode_document(doc)
    with pytest.raises(ValueError, match="cleanup"):
        decode_document(doc.name, model, styles)
    with pytest.raises(ValueError, match="cleanup"):
        doc.payload()


def test_refined_trim_retains_round_hole_and_support_after_save_and_copy(tmp_path):
    doc, tool = filleted_plate()
    before = evaluate(doc)
    # The cylinder crosses this round fillet. A split into arcs loses the style.
    rim = next(key for key, ref in zip(before["topology_keys"]["edge"], before["boundary_refs"], strict=True)
               if key and key[2] == "circle" and ref["center"] == pytest.approx([10, 50, 10]))
    doc.appearance[rim] = {"color": "#3159cb"}
    trim, regions = trim_regions(doc, tool)
    trim["remove"] = [r["key"] for r in regions if r["side"] == "tool"]
    doc.add_sketch({"feature": doc.features[0]["id"], "role": 2}, [rectangle(1, 1, 2, 2)])
    path = tmp_path / "plate.watPart"
    save_candidate(History(doc, evaluate(doc)), path, VIEW, None)
    loaded, _ = load_history(path)
    assert loaded.document.appearance == doc.appearance
    assert loaded.document.features[-1]["refine"] is True
    clip = bodycopy.capture(loaded.document, loaded.snapshot, [0])
    copied, snap, (root,) = bodycopy.paste(PartDocument(), clip)
    assert copied.features[-1]["refine"] is True
    assert snap["bodies"][root]["metrics"]["face_count"] == 18
    assert snap["frames"][copied.sketches[-1]["id"]]["o"][2] == pytest.approx(10)
    assert next(iter(copied.appearance)) in snap["topology_keys"]["edge"]


def test_legacy_trim_with_split_support_and_edge_survives_paste_and_reopen(tmp_path):
    doc = PartDocument()
    block(doc, 0, (0, 0, 20, 20), 10)
    tool = doc.add_body()["id"]
    block(doc, tool, (10, 8, 16, 8), 18)
    trim = doc.add_boolean("UnionTrim", tool)
    del trim["refine"]  # Original v3 files stored the partition as separate faces.
    trim["analyze"] = True
    regions = evaluate(doc)["boolean_regions"][trim["id"]]
    del trim["analyze"]
    trim["remove"] = [r["key"] for r in regions if r["side"] == "tool"]
    original = evaluate(doc)
    stock = original["bodies"][0]
    assert stock["metrics"]["face_count"] == 10
    edges = zip(original["topology_keys"]["edge"], original["mesh"]["edge_tangent"], strict=True)
    split = next(key for key, tangent in edges if key and key[1] == 0 and tangent)
    doc.appearance[split] = {"color": "#123456"}
    top = next(f for f in stock["faces"] if f["frame"]["o"][2] == pytest.approx(10))
    edge = next(e for e in stock["edge_refs"] if e and all(p[:2] == pytest.approx([20, 0]) for p in e["points"]))
    assert top["feature"] == trim["id"] and any(f == trim["id"] for f, _ in edge["faces"])
    sketch = doc.add_sketch({"feature": trim["id"], "role": top["role"]}, [rectangle(1, 1, 2, 2)])
    other = doc.add_body()["id"]
    pad = block(doc, other, (0, 0, 3, 3), 4)
    pad["direction_ref"] = {"kind": "edge", "faces": edge["faces"]}
    path = tmp_path / "legacy.watPart"
    record, _ = save_candidate(History(doc, evaluate(doc)), path, VIEW, None)
    assert "refined" not in record["validation"]["replay"]
    loaded, _ = load_history(path)
    assert loaded.document.features == doc.features
    assert loaded.snapshot["frames"][sketch["id"]]["o"][2] == pytest.approx(10)
    assert abs(loaded.snapshot["resolved_refs"][pad["id"]]["d"][2]) == pytest.approx(1)

    clip = bodycopy.capture(loaded.document, loaded.snapshot, [0, other])
    pasted, snapshot, (root, child) = bodycopy.paste(PartDocument(), clip)
    assert snapshot["bodies"][root]["metrics"]["face_count"] == 10
    assert "pending" not in pasted.body(child)
    assert "refine" not in pasted.features[-2]
    # Cut a separate hole. Cleaning it must leave the old, styled split intact.
    cutter = pasted.add_body()["id"]
    block(pasted, cutter, (1, 2, 3, 3), 14)
    new_op = pasted.add_boolean("Remove", cutter, body_id=root)
    path = tmp_path / "mixed.watPart"
    record, stamp = save_candidate(History(pasted, evaluate(pasted)), path, VIEW, None)
    assert record["validation"]["replay"]["refined"] == [new_op["id"]]
    restored, _ = load_history(path)
    assert restored.document.features == pasted.features
    assert restored.snapshot["bodies"][root]["metrics"]["face_count"] == 14
    assert restored.document.appearance == pasted.appearance
    assert next(iter(pasted.appearance)) in restored.snapshot["topology_keys"]["edge"]
    del record["model"]["features"][-1]["refine"]
    write_part(path, record, stamp)
    with pytest.raises(ValueError, match="cleanup"):
        load_history(path)
