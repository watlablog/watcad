"""Sample copies are local documents and a self-contained first save is all or nothing."""

from pathlib import Path

import pytest

from watcad.measurecache import MeasureCache
from watcad.productlinks import Catalog, ReadComponents, Reference, external_nodes, history_key, link_key
from watcad.samples import PARTS, PRODUCTS, ROOT, SampleBundle, detach


def read(path):
    return ReadComponents([path]).run(MeasureCache())


def copy_of(sample):
    return detach(sample.path, *read(sample.path))


def test_basics_match_manual():
    examples = Path(__file__).resolve().parents[1] / "docs/assets/parts/assembly"
    for name in ("Plate.watPart", "Bolt.watPart", "Assembly.watProduct"):
        assert (ROOT / "basics" / name).read_bytes() == (examples / name).read_bytes()


def test_open_twice_is_independent_and_a_part_has_no_path(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    part, _, catalog = copy_of(PARTS[4])
    assert not part.dirty and part.session.path is None and catalog is None
    assert [f["kind"] for f in part.document.features] == ["Pad", "Pocket"]
    ids = {part.session.document_id}
    for _ in range(2):
        h, _, catalog = copy_of(PRODUCTS[1])
        nodes = list(external_nodes(h.document))
        assert not h.dirty and not h.session.path and not any(n["path"] for n in nodes)
        assert len({link_key(n) for n in nodes}) == 2
        assert len(catalog.resolve(h.document, h.session.document_id).parts) == 5
        keys = {h.session.document_id} | {n["document_id"] for n in nodes}
        assert len(keys) == 3 and not keys.intersection(ids)
        ids.update(keys)


def bundle_at(path):
    h, view, catalog = copy_of(PRODUCTS[1])
    sources = {key: Reference.capture(ref.history, ref.view) for key, ref in catalog.current.items()}
    return SampleBundle(path, Reference.capture(h, view), sources), h, catalog


def test_staging_reopen_relative_links_and_undo(tmp_path):
    b, h, catalog = bundle_at(tmp_path / "Plate Demo")
    draft = h.draft()
    draft.nodes[0]["visible"] = False
    h.commit(draft)
    b.product = Reference.capture(h, b.product.view)
    staged = b.stage()
    assert staged.is_file() and not b.folder.exists() and h.session.path is None
    b.publish(*read(staged))
    b.bind(h, catalog)
    assert not h.dirty and h.session.path == b.path and h.document.name == "Plate Demo"
    assert len(list(b.folder.glob("Parts/*.watPart"))) == 2
    assert not catalog.resolve(h.document, h.session.document_id).errors
    h.undo()
    assert all(n["path"] for n in external_nodes(h.document))
    relocated = b.folder.rename(tmp_path / "Relocated") / b.path.name
    loaded, failed = read(relocated)
    assert not failed
    product = loaded.pop(str(relocated)).history
    assert history_key(product) == (h.session.document_id, str(relocated))
    assert len(loaded) == 2
    new_catalog = Catalog()
    new_catalog.accept(loaded, failed)
    assert not new_catalog.resolve(product.document, product.session.document_id).errors
    assert all(Path(n["path"]).parent == relocated.parent / "Parts" for n in external_nodes(product.document))


def test_failed_validation_and_existing_folder_leave_no_partial_save(tmp_path):
    b, h, _ = bundle_at(tmp_path / "Parts Test")
    b.stage()
    with pytest.raises(ValueError, match="invalid"):
        b.publish({}, {"Part": "invalid"})
    assert not list(tmp_path.iterdir()) and not h.session.path
    assert not any(n["path"] for n in external_nodes(h.document))
    result = read(b.stage())
    b.folder.mkdir()
    with pytest.raises(ValueError, match="already exists"):
        b.publish(*result)
    assert not list(b.folder.iterdir()) and not h.session.path
    with pytest.raises(ValueError):
        b.stage()


def test_bundle_keeps_external_references_and_forks_separately_saved_parts(tmp_path):
    from watcad.partfile import save_candidate
    from watcad.session import mark_saved

    h, view, catalog = copy_of(PRODUCTS[1])

    def save(ref, name):
        path = tmp_path / name
        source = ref.history
        mark_saved(source, path, *save_candidate(source, path, ref.view, None))
        return source.session

    sources = {}
    for key, ref in list(catalog.current.items()):
        if ref.history.document.name == "Plate":
            ref = Reference.capture(ref.history, ref.view)
            session = save(ref, "Separate.watPart")
            original_id = session.document_id
            catalog.saved_paths[original_id] = str(session.path)
            catalog.normalize(h.document)
            catalog.register(ref)
        sources[history_key(ref.history)] = Reference.capture(ref.history, ref.view)
    extra = Reference(*copy_of(PARTS[5])[:2])
    external = save(extra, "External.watPart")
    h.document.add_node("Part", path=external.path, document_id=external.document_id,
                        revision=external.model_revision)
    b = SampleBundle(tmp_path / "Demo", Reference.capture(h, view), sources)
    b.publish(*read(b.stage()))
    b.bind(h, catalog)
    loaded, failed = read(b.path)
    assert not failed
    assert str(external.path) in loaded
    assert loaded[str(external.path)].history.session.document_id == external.document_id
    assert loaded[str(b.folder / "Parts/Separate.watPart")].history.session.document_id != original_id
    assert (tmp_path / "Separate.watPart").exists()
    assert not list(tmp_path.glob(".watcad-*"))
