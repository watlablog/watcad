"""Headless script data extraction from real Part and assembly histories."""

import json
from uuid import uuid4

import numpy as np
import pytest

from watcad import bodycopy, elementcopy, productfile, samples
from watcad.document import History, PartDocument, evaluate, rectangle, sample_document
from watcad.materials import preset
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, Reference
from watcad.pyscript.api import ScriptAPI
from watcad.pyscript.models import part_records, product_records
from watcad.pyscript.records import Reference as Binding
from watcad.pyscript.snapshot import Snapshot
from watcad.saveexec import execute, inspect_plan, redirect_product
from watcad.sim.document import SimulationDocument
from watcad.sim.pair import open_sim

from test_saveplan import _fixture
from test_sim_document import _case, _history
from test_sim_evaluations import _rows


def _box(doc, x=0, owner=0):
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(x, 0., 100., 60.)], body_id=owner)
    doc.add_feature("Pad", sketch["id"], length=10.)


def _place(history, target, *, parent="root", **kwargs):
    return history.document.add_node(
        "Product" if isinstance(target, ProductHistory) else "Part", parent,
        document_id=target.session.document_id, revision=target.session.model_revision, **kwargs)


def test_part_fields_are_detached_and_do_not_rebuild(monkeypatch):
    doc = sample_document()
    doc.material = preset("SS400")
    line = doc.add_geometry("Line", method="two_points", points=[[0, 0, 0], [3, 4, 0]])
    point = doc.add_geometry("Point", x=1, y=2, z=3)
    history = History(doc, evaluate(doc))
    doc = history.document
    doc.scripts.add_script(doc.scripts.add_folder(), "Other", "print('PRIVATE_SOURCE')")
    result = doc.add_measure("between", [], dict(distance=4., delta=[4, 0, 0]), fixed=True)
    unresolved = doc.add_measure("between", [], dict(distance=3.), error="/PRIVATE_PATH")
    monkeypatch.setattr("watcad.document.evaluate", lambda *args, **kw: pytest.fail("Rebuilt Part"))
    records = part_records(history)
    assert "PRIVATE" not in json.dumps(records, allow_nan=False)
    part = records["part"]
    assert part["material"]["young_modulus_mpa"] == doc.material.young_modulus_gpa * 1000
    assert part["mass_kg"] == pytest.approx((60000 - 4 * np.pi * 9 * 10) * doc.material.density * 1e-9)
    assert part["provisional_density"] is False
    np.testing.assert_allclose(records["body:0"]["bounds_mm"]["$array"],
                               [[0, 0, 0], [100, 60, 10]], atol=1.e-10)
    pad, pocket = (records[r["$ref"]] for r in part["features"])
    assert pad["length_mm"] == 10 and "angle_deg" not in pad
    assert pocket["limit"] == "Through All" and "length_mm" not in pocket
    assert [d["value_mm"] for d in records[pad["sketch"]["$ref"]]["dimensions"]] == [100, 60]
    assert records[f"geometry:{line['id']}"]["length_mm"] == 5
    assert records[f"geometry:{point['id']}"]["point_mm"]["$array"] == [1, 2, 3]
    assert records[f"group:{line['group_id']}"]["geometries"] == part["geometries"]
    assert records[f"measure:{result['id']}"]["values"]["distance_mm"] == 4
    assert "$error" in records[f"measure:{unresolved['id']}"]["values"]
    doc.rename_geometry(line["id"], "Axis")
    assert part_records(history)[f"geometry:{line['id']}"]["name"] == "Axis"
    assert records[f"geometry:{line['id']}"]["name"] == line["name"]


def test_independent_bodies_and_consumed_tools():
    doc = PartDocument()
    _box(doc)
    tool = doc.add_body()["id"]
    _box(doc, 90, tool)
    history = History(doc, evaluate(doc))
    history.hidden_bodies.add(tool)
    assert part_records(history)["part"]["mass_kg"] == pytest.approx(.12)
    primary = part_records(history, primary=True)
    assert set(primary) == {"part", "body:0"}
    assert primary["part"]["mass_kg"] == pytest.approx(.06)
    doc.add_boolean("Add", tool)
    empty = doc.add_body()["id"]
    combined = part_records(History(doc, evaluate(doc)))
    assert combined["part"]["mass_kg"] == pytest.approx(.114)
    assert combined[f"body:{tool}"]["mass_kg"] == pytest.approx(.06)
    assert "$error" in combined[f"body:{empty}"]["mass_kg"]
    assert combined["part"]["provisional_density"]


def test_shapeset_and_measure_available_even_when_part_has_no_solids():
    doc = PartDocument()
    rim = doc.add_geometry("Circle", center=[0, 0, 0], plane={"plane": "XY"}, radius=10)
    tube = doc.add_geometry("Extrude", profile={"geometry": rim["id"]}, direction={"global": "Z"}, length=30)
    area = doc.add_measure("item", [{"kind": "geometry", "id": tube["id"]}], {})
    records = part_records(History(doc, evaluate(doc)))
    assert "$error" in records["part"]["volume_mm3"]
    assert records[f"geometry:{rim['id']}"]["radius_mm"] == 10
    assert records[f"geometry:{tube['id']}"]["area_mm2"] == pytest.approx(600 * np.pi)
    assert records[f"measure:{area['id']}"]["values"]["area_mm2"] == pytest.approx(600 * np.pi)


def test_nested_occurrence_transforms_and_mass(monkeypatch, tmp_path):
    doc = PartDocument()
    _box(doc)
    part = History(doc, evaluate(doc))
    catalog = Catalog()
    catalog.register(Reference.capture(part))
    sub = ProductHistory()
    group = sub.document.add_node("Internal", pose=[0, 0, 0, 0, 0, 2 ** -.5, 2 ** -.5])
    child = _place(sub, part, parent=group["id"], visible=False, pose=[10, 0, 0, 0, 0, 0, 1])
    catalog.register(Reference.capture(sub))
    assembly = ProductHistory()
    a = _place(assembly, sub)
    b = _place(assembly, sub, pose=[100, 0, 0, 0, 0, 0, 1])
    from watcad.pyscript import models
    captured = []

    def capture(history):
        captured.append(history.session.document_id)
        return part_records(history)
    monkeypatch.setattr(models, "part_records", capture)
    records = product_records(assembly, catalog)
    assert captured == [part.session.document_id]
    json.dumps(records, allow_nan=False)
    root = records["product"]
    assert len(root["children"]) == 2
    assert len(root["occurrences"]) == 6
    key = f"/{group['id']}/{child['id']}"
    first, second = (records[f"node:{node['id']}{key}"] for node in (a, b))
    assert first["$document"] != second["$document"]
    assert part.session.document_id in second["$document"]
    assert first["part"] != second["part"]
    for node in (first, second):
        local = records[node["part"]["$ref"]]
        feature = records[local["features"][0]["$ref"]]
        assert feature["$document"] == node["$document"]
        assert records[feature["sketch"]["$ref"]]["$owner"] == local["$owner"]
    Snapshot(records).prepare(tmp_path)
    component = ScriptAPI(tmp_path).product.children[1].children[0].children[0]
    assert component.part.bodies[0].features[0].length_mm == 10
    assert component.part.features[0].sketch.name == "Sketch.1"
    np.testing.assert_allclose(component.part.center_of_gravity_mm, [50, 30, 5])
    t = np.asarray(second["transform"]["$array"])
    np.testing.assert_allclose(t @ [50, 30, 5, 1], [70, 60, 5, 1])
    np.testing.assert_allclose(second["local_center_of_gravity_mm"]["$array"], [50, 30, 5])
    np.testing.assert_allclose(second["center_of_gravity_mm"]["$array"], [70, 60, 5])
    np.testing.assert_allclose(second["local_inertia_kg_mm2"]["$array"],
                               np.diag([18.5, 50.5, 68.]), atol=1.e-8)
    assert root["mass_kg"] == pytest.approx(.12)
    np.testing.assert_allclose(root["center_of_gravity_mm"]["$array"], [20, 60, 5])
    np.testing.assert_allclose(root["inertia_kg_mm2"]["$array"],
                               np.diag([101, 337, 436]), atol=1.e-8)


def test_relink_changes_identity_and_incomplete_assembly_is_not_summed():
    catalog = Catalog()
    doc = PartDocument()
    _box(doc)
    a = History(doc, evaluate(doc))
    b = History(doc, a.snapshot)
    catalog.register(Reference.capture(a))
    assembly = ProductHistory()
    unchanged = _place(assembly, a)
    slot = _place(assembly, a)
    key = "node:" + slot["id"]
    assert not product_records(assembly)[key]["resolved"]
    before = product_records(assembly, catalog)[key]["$document"]
    slot["document_id"] = b.session.document_id
    slot["revision"] = b.session.model_revision
    missing = product_records(assembly, catalog)
    assert missing[key]["$document"] != before
    assert not missing[key]["resolved"]
    assert "$error" in missing[key]["part"]
    assert "$error" in missing["product"]["mass_kg"]
    assert missing["node:" + unchanged["id"]]["mass_kg"] == pytest.approx(.06)
    catalog.register(Reference.capture(b))
    assert product_records(assembly, catalog)["product"]["mass_kg"] == pytest.approx(.12)
    assembly.document.pending = True
    assert "$error" in product_records(assembly, catalog)["product"]["mass_kg"]
    assembly.document.pending = False
    b.session.model_revision = str(uuid4())
    catalog.register(Reference.capture(b))
    stale = product_records(assembly, catalog)
    assert stale[key]["stale"]
    assert "$error" in stale[key]["part"]
    assert "$error" in stale["product"]["mass_kg"]


def _script(library, owner, *refs):
    return library.add_script(library.add_folder(owner), "Check", "pass", references=refs)


def _bindings(library, owner):
    entry, = [e for e in library.subset({owner}).items.values() if e.kind == "script"]
    return {ref.alias: ref for ref in entry.references}


def test_copy_remaps_only_cloned_entities_even_with_matching_numeric_ids():
    doc = sample_document()
    group = doc.add_group(body_id=0)["id"]
    line = doc.add_geometry("Line", method="two_points", points=[[0, 0, 0], [3, 4, 0]])
    outside = doc.add_body()["id"]
    owner = ("group", group)
    _script(doc.scripts, owner, Binding("solid", "body:0"),
            Binding("support", f"feature:{doc.features[0]['id']}"),
            Binding("profile", f"sketch:{doc.sketches[0]['id']}"),
            Binding("line", f"geometry:{line['id']}"), Binding("outside", f"body:{outside}"))
    snapshot = evaluate(doc)
    clip = bodycopy.capture(doc, snapshot, [0])
    pasted, _, (body,) = bodycopy.paste(doc, clip, same_part=True)
    refs = _bindings(pasted.scripts, ("group", pasted.geometry_groups[-1]["id"]))
    assert refs["solid"].key == f"body:{body}"
    assert refs["profile"].key == f"sketch:{pasted.sketches[2]['id']}"
    assert refs["support"].key == f"feature:{pasted.features[2]['id']}"
    assert refs["line"].key == f"geometry:{pasted.geometry_features[-1]['id']}"
    assert refs["outside"] == Binding("outside", f"body:{outside}")
    clip = elementcopy.capture(doc, snapshot, [owner])
    other = elementcopy.prepare(doc.clone(), clip).draft
    copied = _bindings(other.scripts, ("group", other.geometry_groups[-1]["id"]))
    assert copied["line"] == Binding("line", f"geometry:{other.geometry_features[-1]['id']}")
    for alias in ("solid", "support", "profile", "outside"):
        assert copied[alias].document == "unresolved"


def test_case_copy_rebinds_owned_children_and_shares_mesh():
    part = _history()
    doc = SimulationDocument(part)
    case = _case(doc)
    case["evaluations"].extend(_rows())
    doc.commit()
    mesh, uid = case["mesh_id"], case["id"]
    scripts = doc.scripts.copy()
    load = case["loads"][0]["id"]
    clamp = case["restraints"][0]["id"]
    _script(scripts, ("results", uid), Binding("study", f"case:{uid}"),
            Binding("data", f"results:{uid}", numerical=True), Binding("force", f"load:{load}"),
            Binding("fixed", f"restraint:{clamp}"), Binding("probe", "probe:a"), Binding("line", "path:b"),
            Binding("mesh", f"spec:{mesh}"), Binding("plate", "body:0", part.session.document_id))
    _script(scripts, ("spec", mesh), Binding("mesh", f"spec:{mesh}"))
    doc.commit_scripts(scripts)
    clone = doc.add_case(uid)
    refs = _bindings(doc.scripts, ("results", clone["id"]))
    assert refs["study"].key == f"case:{clone['id']}"
    assert refs["data"].key == f"results:{clone['id']}" and refs["data"].numerical
    assert refs["force"].key == f"load:{clone['loads'][0]['id']}"
    assert refs["fixed"].key == f"restraint:{clone['restraints'][0]['id']}"
    assert refs["probe"].key == f"probe:{clone['evaluations'][0]['id']}"
    assert refs["line"].key == f"path:{clone['evaluations'][1]['id']}"
    assert refs["plate"].document == part.session.document_id and refs["mesh"].key == f"spec:{mesh}"
    copied_mesh = doc.add_mesh(copy_id=mesh)["id"]
    assert _bindings(doc.scripts, ("spec", copied_mesh))["mesh"].key == f"spec:{copied_mesh}"
    assert doc.undo() and doc.undo() and doc.scripts == scripts
    assert doc.redo() and _bindings(doc.scripts, ("results", clone["id"])) == refs


def test_detached_sample_rebinds_simulation_undo_and_redo():
    part = _history()
    doc = SimulationDocument(part)
    scripts = doc.scripts.copy()
    uid = _script(scripts, ("root", None), Binding("plate", "part", part.session.document_id))
    doc.commit_scripts(scripts)
    scripts.edit(uid, source="print(1)")
    doc.commit_scripts(scripts)
    assert doc.undo()
    samples.detach_simulation(doc, part)
    assert doc.scripts.items[uid].references[0].document == part.session.document_id
    assert doc.redo() and doc.scripts.items[uid].references[0].document == part.session.document_id
    assert doc.undo() and doc.scripts.items[uid].references[0].document == part.session.document_id


def test_save_as_redirects_only_intentional_copies(tmp_path):
    plan, part, a, _, sim = _fixture(tmp_path)
    doc = plan.entries[sim].source
    original = plan.entries[a].source
    node = original.document.nodes[0]["id"]
    sid = _script(doc.scripts, ("root", None), Binding("plate", "part", part[0]))
    doc.commit()
    pid = _script(original.document.scripts, ("node", node),
                  Binding("plate", f"node:{node}", f"{node}:{part[0]}"))
    plan.save(part, tmp_path / "Fork.watPart")
    plan.redirect(a, part)
    plan.redirect(sim, part)
    plan.save(sim, tmp_path / "Fork.watSim")
    saved = execute(plan, inspect_plan(plan))
    new = saved[part].identity[0]
    assert new != part[0]
    assert doc.scripts.items[sid].references[0].document == part[0]
    assert original.document.scripts.items[pid].references[0].document == f"{node}:{part[0]}"
    copy = open_sim(saved[sim].path)[0]
    assert copy.scripts.items[sid].references[0].document == new
    product = productfile.read_product(saved[a].path)[0]
    assert product.document.scripts.items[pid].references[0].document == f"{node}:{new}"


def test_nested_redirect_uses_slot_and_path_not_only_part_uuid(tmp_path):
    parent, child = ProductHistory(), ProductHistory()
    sub = _place(parent, child)
    uid, replacement = str(uuid4()), str(uuid4())
    first, second = [child.document.add_node("Part", document_id=uid, revision=str(uuid4()),
                                              path=tmp_path / filename)
                     for filename in ("Original.watPart", "FinderCopy.watPart")]
    records = []
    for slot in (first, second):
        records.append(Binding(slot["id"], f"node:{sub['id']}/{slot['id']}",
                               f"{sub['id']}:{child.session.document_id}/{slot['id']}:{uid}"))
    sid = _script(parent.document.scripts, ("root", None), *records)
    nested = redirect_product(child.document, {(uid, first["path"]): (replacement, "Fork.watPart")})
    source = child.session.document_id, ""
    redirect_product(parent.document, {source: source}, {source: nested})
    a, b = parent.document.scripts.items[sid].references
    assert a.document.endswith(f"/{first['id']}:{replacement}")
    assert b == records[1]
