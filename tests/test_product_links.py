"""Component resolution independent of the Qt workspace."""
from pathlib import Path
from types import SimpleNamespace

from watcad.assembly import solve_product
from watcad.document import History, evaluate, sample_document
from watcad.measurecache import MeasureCache
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, ReadComponents, Reference


def test_manual_example_resolves_relative_links_and_keeps_all_five_placements():
    path = Path(__file__).resolve().parents[1] / "docs/assets/parts/assembly/Assembly.watProduct"
    loaded, failed = ReadComponents([path]).run(MeasureCache())
    assert not failed
    history = loaded.pop(str(path)).history
    assert len(loaded) == 2
    catalog = Catalog()
    catalog.accept(loaded, failed)
    resolved = catalog.resolve(history.document, history.session.document_id)
    assert not resolved.errors and not resolved.stale and len(resolved.visible) == 5
    assert len({id(s) for _, s, _ in resolved.parts.values()}) == 2
    solved, warnings, freedom = solve_product(history.document, resolved.parts)
    assert not warnings and solved == history.document
    assert sorted(freedom.values()) == [0, 1, 1, 1, 1]


def test_unsaved_part_reopen_does_not_mutate_applied_generation():
    doc = sample_document()
    source = History(doc, evaluate(doc))
    ref = Reference.capture(source)
    opened = ref.editable()
    draft = opened.draft()
    draft.features[0]["length"] = 20
    opened.commit(draft, evaluate(draft))
    opened.hidden_bodies.add(0)
    assert source.session.operations == ref.history.session.operations == []
    assert not ref.history.hidden_bodies
    assert ref.history.document.features[0]["length"] == 10
    assert ref.history.snapshot is source.snapshot
    assert ref.history.session.document_id == opened.session.document_id


def test_nested_open_product_tracks_new_unsaved_child_in_each_instance(tmp_path):
    sub = ProductHistory()
    sub.session.path = tmp_path / "Sub.watProduct"
    doc = sample_document()
    part = History(doc, evaluate(doc))
    parent = ProductHistory()
    catalog = Catalog()
    catalog.register(Reference.capture(sub))
    for _ in range(2):
        parent.document.add_node("Product", path=sub.session.path, document_id=sub.session.document_id,
                                 revision=sub.session.model_revision)
    draft = sub.draft()
    group = draft.add_node("Internal", pose=[4, 0, 0, 0, 0, 0, 1])
    item = draft.add_node("Part", group["id"], document_id=part.session.document_id,
                          revision=part.session.model_revision, pose=[0, 2, 0, 0, 0, 0, 1])
    sub.commit(draft)
    catalog.watch([SimpleNamespace(history=h) for h in (sub, part, parent)])
    result = catalog.resolve(parent.document, parent.session.document_id)
    assert len(result.stale) == 2 and not result.parts
    result = catalog.resolve(parent.document, parent.session.document_id, update=True)
    assert not result.errors and not result.stale and len(result.parts) == 2
    for node in parent.document.nodes:
        key = node["id"], (group["id"], item["id"])
        assert result.parts[key][2][:3] == [4, 2, 0]
    assert (parent.session.document_id, "") not in catalog.current
