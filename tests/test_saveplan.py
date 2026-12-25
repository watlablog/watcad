"""Mixed-document Save Management transactions without Qt or an assembly Update."""

from pathlib import Path
from uuid import uuid4

import pytest

from test_bodyfile import VIEW
from watcad import partfile, productfile, session, storage
from watcad.document import History, sample_document, evaluate
from watcad.materials import preset, set_material
from watcad.product import ProductHistory
from watcad.productlinks import history_key, link_key
from watcad.saveexec import execute, inspect_plan, find_conflicts
from watcad.saveplan import Document, DocumentGraph, SavePlan
from watcad.sim.document import SimulationDocument
from watcad.sim.pair import open_sim


def _unsaved_pair(graph):
    model = sample_document()
    history = History(model, evaluate(model))
    part = graph.add(history, VIEW)
    sim = graph.add_sim(SimulationDocument(history), part, VIEW)
    return part, sim


def test_new_part_follows_simulation_folder_until_explicit_save_as(tmp_path):
    plan = SavePlan(DocumentGraph())
    part, sim = _unsaved_pair(plan.graph)
    name = plan.entries[part].name
    plan.save(sim)
    with pytest.raises(ValueError, match=r"\.watSim to save .* in the same folder"):
        plan.validate()
    plan.save(sim, tmp_path / "First" / "Stress.watSim")
    assert plan.action(part) == "Save auto"
    assert plan.destination(part) == tmp_path / "First" / name
    assert plan.validate() == [part, sim]
    plan.save(sim, tmp_path / "Second" / "Bending.watSim")
    assert plan.destination(part) == tmp_path / "Second" / name
    assert not list(tmp_path.iterdir())

    explicit = tmp_path / "CAD" / "Named.watPart"
    plan.save(part, explicit)
    plan.save(sim, tmp_path / "Third" / "Trial.watSim")
    assert plan.action(part) == "Save As" and plan.destination(part) == explicit
    plan.reset([part])
    assert plan.action(part) == "Save auto"
    assert plan.destination(part) == tmp_path / "Third" / name
    plan.reset([sim])
    assert plan.action(part) == "None" and plan.destination(part) is None
    assert not list(tmp_path.iterdir())


def test_auto_part_collision_requires_resolution_or_replace(tmp_path):
    plan = SavePlan(DocumentGraph())
    part, sim = _unsaved_pair(plan.graph)
    other, second = _unsaved_pair(plan.graph)
    target = tmp_path / plan.entries[part].name
    plan.save(sim, tmp_path / "First.watSim")
    plan.save(second, tmp_path / "Second.watSim")
    assert plan.destination(part) == plan.destination(other) == target
    with pytest.raises(ValueError, match="twice"):
        plan.validate()
    plan.save(other, tmp_path / "Other.watPart")
    assert len(plan.validate()) == 4
    _, stamp = partfile.save_candidate(plan.entries[other].source, target, VIEW, None)
    before = target.read_bytes()
    assert inspect_plan(plan)[part] == stamp  # triggers the existing Replace confirmation
    assert target.read_bytes() == before


def test_no_automatic_path_for_ambiguous_folders_or_unsafe_part_names(tmp_path):
    plan = SavePlan(DocumentGraph())
    part, sim = _unsaved_pair(plan.graph)
    other = plan.graph.add_sim(SimulationDocument(plan.entries[part].source), part, VIEW)
    plan.save(sim, tmp_path / "A" / "First.watSim")
    plan.save(other, tmp_path / "B" / "Second.watSim")
    assert plan.destination(part) is None
    with pytest.raises(ValueError, match="Choose Save As"):
        plan.validate()
    plan.entries[part].name = "../Outside.watPart"
    plan.reset([other])
    assert plan.destination(part) is None
    with pytest.raises(ValueError, match="Choose Save As"):
        plan.validate()


def _fixture(folder):
    model = sample_document()
    model.material = preset("SS400")
    part = History(model, evaluate(model))
    path = folder / "Parts" / "Plate.watPart"
    path.parent.mkdir(parents=True)
    session.mark_saved(part, path, *partfile.save_candidate(part, path, VIEW, None))
    graph = DocumentGraph()
    key = graph.add(part, VIEW)
    parents = []
    for name in ("A", "B"):
        product = ProductHistory()
        draft = product.draft()
        for _ in range(2):
            draft.add_node("Part", document_id=key[0], path=path, revision=part.session.model_revision)
        product.commit(draft)
        target = folder / (name + ".watProduct")
        productfile.mark_saved(product, target, *productfile.save_candidate(product, target, None))
        parent = graph.add(product)
        parents.append(parent)
        graph.link(parent, key)
        graph.link(parent, key)
    sim = SimulationDocument(part)
    sim.add_case()
    sim_key = graph.add_sim(sim, key, VIEW)
    return SavePlan(graph), key, *parents, sim_key


def test_modified_part_is_automatic_once_for_multiple_products_and_sim(tmp_path):
    plan, part, a, b, sim = _fixture(tmp_path)
    plan.save(a)
    assert plan.action(part) == "None"
    source = plan.entries[part].source
    set_material(source, preset("SUS304"))
    plan.save(sim, tmp_path / "Analysis.watSim")
    plan.save(b)
    assert plan.action(part) == "Save auto" and len(plan.order()) == 4
    assert plan.order()[0] == part
    assert len(plan.graph.children[a]) == 1
    result = execute(plan, inspect_plan(plan))
    assert source.dirty  # file workers do not mutate the caller
    assert result[part].history.document.material == preset("SUS304")
    for parent in (a, b):
        loaded, _ = productfile.read_product(Path(parent[1]))
        assert [link_key(node) for node in loaded.document.nodes] == [part, part]
    doc, link = open_sim(result[sim].path)
    assert link == Path(part[1]) and doc.source["save_revision"] == result[part].stamp.save_revision
    plan.reset([sim, a, b])
    assert not plan.order() and plan.action(part) == "None"


def test_fork_switches_only_checked_parent_and_all_occurrences(tmp_path):
    plan, part, a, b, sim = _fixture(tmp_path)
    old = {key: Path(key[1]).read_bytes() for key in (b, part)}
    new = tmp_path / "Independent.watPart"
    plan.save(part, new)
    assert plan.order() == [part]
    plan.redirect(a, part)
    plan.redirect(sim, part)
    assert plan.action(a) == plan.action(sim) == "Save auto"
    assert plan.action(part) == "Save As" and plan.action(b) == "None"
    with pytest.raises(ValueError, match="Save As"):
        plan.validate()
    plan.save(sim, tmp_path / "Copy.watSim")
    assert not new.exists()
    result = execute(plan, inspect_plan(plan))
    target = result[part].identity
    assert Path(target[1]) == new and target[0] != part[0]
    loaded, _ = productfile.read_product(Path(a[1]))
    assert [link_key(node) for node in loaded.document.nodes] == [target, target]
    analysis, link = open_sim(result[sim].path)
    assert link == new and analysis.source["document_id"] == target[0]
    assert all(Path(key[1]).read_bytes() == data for key, data in old.items())
    assert history_key(plan.entries[part].source) == part
    assert all(link_key(node) == part for node in plan.entries[a].source.document.nodes)


def test_propagation_creates_portable_tree_and_detects_collision(tmp_path):
    plan, part, a, b, _ = _fixture(tmp_path / "From")
    root = tmp_path / "To" / "Unit.watProduct"
    plan.save(a, root)
    plan.propagate(a, flatten=True)
    assert plan.destination(part) == root.parent / "Plate.watPart"
    plan.propagate(a)
    assert plan.destination(part) == root.parent / "Parts" / "Plate.watPart"
    plan.save(b, root)
    with pytest.raises(ValueError, match="twice"):
        plan.validate()
    assert not root.parent.exists()
    plan.reset([b])
    result = execute(plan, inspect_plan(plan))
    assert result[a].identity[0] != a[0]
    moved = tmp_path / "Moved"
    root.parent.rename(moved)
    linked = productfile.read_product(moved / root.name)[0].document.nodes
    assert all(Path(n["path"]) == moved / "Parts" / "Plate.watPart" for n in linked)


def test_external_conflict_broken_and_circular_links_do_not_block_others(tmp_path):
    plan, part, a, b, sim = _fixture(tmp_path)
    missing = str(uuid4()), str(tmp_path / "Lost.watPart")
    plan.graph.entries[missing] = Document(missing, "Part", "Lost.watPart", None)
    plan.graph.link(a, missing)
    plan.save(a)
    with pytest.raises(ValueError, match="Relink"):
        plan.validate()
    plan.reset()
    plan.graph.link(b, b)
    plan.save(b)
    with pytest.raises(ValueError, match="Circular"):
        plan.validate()
    plan.reset()
    plan.save(sim, tmp_path / "Sim.watSim")
    assert plan.validate() == [sim]
    Path(part[1]).write_bytes(b"modified outside")
    assert find_conflicts(plan).entries[part].state == "Conflict"
    with pytest.raises(ValueError, match="changed outside"):
        inspect_plan(plan)


def test_publish_failure_rolls_back_part_and_product_and_removes_new_files(tmp_path, monkeypatch):
    plan, part, a, b, sim = _fixture(tmp_path)
    plan.save(a)
    plan.save(b, tmp_path / "nested" / "new.watProduct")
    plan.save(sim, tmp_path / "Fail.watSim")
    set_material(plan.entries[part].source, preset("A5052"))
    plan.evaluate()
    initial = {key: Path(key[1]).read_bytes() for key in (part, a, b)}
    original = storage._publish

    def fail(temp, path, expected, kind):
        if path == plan.destination(sim):
            raise OSError("simulated disk problem")
        return original(temp, path, expected, kind)

    monkeypatch.setattr(storage, "_publish", fail)
    with pytest.raises(OSError, match="disk problem"):
        execute(plan, inspect_plan(plan))
    assert all(Path(key[1]).read_bytes() == data for key, data in initial.items())
    assert not plan.destination(b).parent.exists()
    assert not list(tmp_path.rglob(".watcad-*"))
    assert plan.entries[part].source.dirty


def test_concurrent_write_during_rollback_keeps_recovery_file(tmp_path, monkeypatch):
    plan, part, a, _, _ = _fixture(tmp_path)
    plan.save(part)
    plan.save(a)
    path = Path(part[1])
    before = path.read_bytes()
    original = storage._publish

    def fail(temp, target, expected, kind):
        if target == Path(a[1]):
            path.write_bytes(b"another writer")
            raise OSError("concurrent modification")
        original(temp, target, expected, kind)

    monkeypatch.setattr(storage, "_publish", fail)
    with pytest.raises(RuntimeError, match="Rollback incomplete") as info:
        execute(plan, inspect_plan(plan))
    assert path.read_bytes() == b"another writer"
    backup, = tmp_path.rglob(".watcad-*")
    assert str(backup) in str(info.value)
    assert backup.read_bytes() == before


def test_nested_product_and_two_modified_parts_save_once_in_dependency_order(tmp_path):
    plan, first, inner, outer, _ = _fixture(tmp_path)
    source = plan.entries[first].source
    set_material(source, preset("A5052"))
    model = sample_document()
    new = History(model, evaluate(model))
    other = tmp_path / "Other.watPart"
    session.mark_saved(new, other, *partfile.save_candidate(new, other, VIEW, None))
    set_material(new, preset("SUS304"))
    second = plan.graph.add(new, VIEW)
    sub = plan.entries[inner].source
    assembly = plan.entries[outer].source
    draft = assembly.draft()
    draft.add_node("Product", document_id=inner[0], path=Path(inner[1]), revision=sub.session.model_revision)
    draft.add_node("Part", document_id=second[0], path=other, revision=new.session.model_revision)
    assembly.commit(draft)
    plan.graph.link(outer, second)
    plan.graph.link(outer, inner)
    plan.save(outer)
    assert plan.order() == [first, second, outer]
    assert plan.action(first) == plan.action(second) == "Save auto" and plan.action(inner) == "None"
    fixed = Path(inner[1]).read_bytes()
    execute(plan, inspect_plan(plan))
    assert Path(inner[1]).read_bytes() == fixed
    saved, _ = productfile.read_product(Path(outer[1]))
    assert [link_key(n) for n in saved.document.nodes] == [first, first, inner, second]
    for key, expected in ((first, "A5052"), (second, "SUS304")):
        assert partfile.load_history(Path(key[1]))[0].document.material == preset(expected)


def test_closed_tab_discard_does_not_save_cached_edits_through_parent(tmp_path):
    from types import SimpleNamespace

    from watcad.productlinks import Catalog, Reference

    setup, part, a, _, _ = _fixture(tmp_path)
    prior = Path(part[1]).read_bytes()
    model = setup.entries[part].source
    set_material(model, preset("SUS304"))
    product = SimpleNamespace(key=1, simulation=None, history=setup.entries[a].source, catalog=Catalog())
    product.catalog.register(Reference.capture(model))
    plan = SavePlan(DocumentGraph.collect([product], lambda ws: None))
    plan.save(a)
    assert plan.action(part) == "None"
    execute(plan, inspect_plan(plan))
    assert Path(part[1]).read_bytes() == prior
    plan.save(part, tmp_path / "Copy.watPart")
    with pytest.raises(ValueError, match="Reopen"):
        plan.validate()


def test_staging_simulation_does_not_clear_live_mesh_diagnostics(tmp_path, monkeypatch):
    from watcad.sim import pair

    plan, _, _, _, sim = _fixture(tmp_path)
    doc = plan.entries[sim].source
    doc._reference["geometry"] = "previous geometry"
    diagnostics = {doc.specs[0]["id"]: "Unresolved edge"}
    doc.mesh_errors.update(diagnostics)
    plan.save(sim, tmp_path / "Study.watSim")

    def fail(*args):
        raise OSError("simulated failure")

    monkeypatch.setattr(pair, "stage_sim", fail)
    with pytest.raises(OSError, match="simulated failure"):
        execute(plan, inspect_plan(plan))
    assert doc.mesh_errors == diagnostics
