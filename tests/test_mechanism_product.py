"""Exercise the Product → SI mechanism bridge on real headless CAD references."""
from copy import deepcopy
from math import sqrt
from types import SimpleNamespace

import numpy as np
import pytest

from watcad.assemblyrefs import make_target
from watcad.document import History, evaluate, sample_document
from watcad.measurecache import MeasureCache
from watcad.product import ProductHistory
from watcad.productlinks import Catalog, ReadComponents, Reference
from watcad.samples import PRODUCTS, detach
from watcad.sim.mechanism import KinematicsStudy, validate_spec
from watcad.sim.mechanism.product import ProductSource
from watcad.sim.mechanism.session import MechanismSession


def _place(product, component, **options):
    kind = "Product" if isinstance(component, ProductHistory) else "Part"
    return product.document.add_node(kind, document_id=component.session.document_id,
                                     revision=component.session.model_revision, **options)


def _resolve(root, *sources):
    catalog = Catalog()
    for h in sources:
        catalog.register(Reference.capture(h))
    resolved = catalog.resolve(root.document, root.session.document_id)
    return SimpleNamespace(resolved=resolved, history=root, scene_doc=root.document,
                           errors={}, stale=resolved.stale)


@pytest.fixture
def plate():
    doc = sample_document()
    return History(doc, evaluate(doc))


def test_repeated_nested_occurrences_transform_once_and_preserve_local_ids(plate):
    group, root = ProductHistory(), ProductHistory()
    internal = group.document.add_node("Internal", pose=[0., 3., 0., 0., 0., 0., 1.])
    leaf = _place(group, plate, parent=internal["id"], pose=[0., 0., 5., 0., 0., 0., 1.])
    p = sqrt(.5)
    first = _place(root, group, pose=[100., 0., 0., p, 0., 0., p], visible=False)
    _place(root, group)
    ws = _resolve(root, group, plate)
    before = root.document.clone()
    source = ProductSource.from_workspace(ws)
    one, two = source.occurrences.values()
    assert len(ws.resolved.visible) == 1
    assert one.instance_id != two.instance_id and one.document_id == two.document_id
    assert one.name != two.name
    assert one.position_m == pytest.approx([.1, -.005, .003])
    assert two.position_m == pytest.approx([0., .003, .005])
    path = [internal["id"], leaf["id"]]
    hit = make_target(first["id"], path, plate.snapshot, "edge", 17)
    pick = source.pick(hit)
    assert pick.instance_id == one.instance_id == source.instance_id(one.target)
    assert pick.origin_m == pytest.approx([.11, -.015, .053])
    assert pick.axis == pytest.approx([0., 1., 0.])
    model = source.model(instance_ids=[one.instance_id])
    body, = [b for b in model.bodies.values() if b.instance_id]
    marker = model.add_marker("Center", body, **pick.local(body))
    assert marker.pose[:3, 3] == pytest.approx([.01, .05, .01])
    with pytest.raises(ValueError, match="rigid body"):
        pick.local(model.ground)
    joint = model.revolute("Spin", model.ground, body, **pick.frame())
    case = KinematicsStudy(model).time(end_s=.25, output_step_s=.05)
    case.drive(joint, rz=60)
    result = validate_spec(case.to_spec()).solve()
    assert result.body(body).angular_velocity[-1] == pytest.approx([0., 2*np.pi, 0.])
    assert result.marker(marker).velocity[-1] == pytest.approx([0., 0., 0.], abs=1e-14)
    assert root.document == before
    first.update(visible=True, name="Renamed")
    revised = ProductSource.from_workspace(_resolve(root, group, plate))
    assert source.signature == revised.signature and revised.instance_id(hit) == one.instance_id
    version = model.version
    revised.refresh(model, {marker.id: pick, joint.b: pick})
    assert model.version == version
    with pytest.raises(ValueError, match="multiple rigid bodies"):
        revised.add_bodies(model, [two.instance_id, one.instance_id])
    assert model.version == version
    extra, = revised.add_bodies(model, [two.instance_id])
    assert extra.instance_id == two.instance_id
    assert model.undo() and model.version == version
    # Reorganization inside the referenced Product must not lose the selection.
    draft = group.draft()
    draft.move(leaf["id"], "root", 0)
    group.commit(draft)
    for instance in root.document.nodes:
        instance["revision"] = group.session.model_revision
    organized = ProductSource.from_workspace(_resolve(root, group, plate))
    assert organized.signature != source.signature
    assert organized.occurrences[one.instance_id].signature == one.signature
    links = {marker.id: pick}
    organized.refresh(model, links)
    assert links[marker.id].target["path"] == [leaf["id"]]
    assert model.version == version


def test_shape_picks_require_stable_topology_and_preserve_binding(plate):
    root = ProductHistory()
    item = _place(root, plate)
    source = ProductSource.from_workspace(_resolve(root, plate))

    def pick(kind, index, **args):
        return source.pick(make_target(item["id"], [], plate.snapshot, kind, index, **args))

    assert pick("edge", 17, mode="center").axis is None
    assert pick("face", 6).kind == "cylinder"
    assert pick("face", 6, mode="axis").kind == "line"
    assert pick("face", 0).origin_m == pytest.approx([.05, 0., .005])
    assert pick("plane", "XY").axis == pytest.approx([0., 0., 1.])
    assert pick("point", 0).origin_m == pytest.approx([.1, 0., .01])
    hit = make_target(item["id"], [], plate.snapshot, "edge", 17)
    bound = source.pick(hit)
    bound.target["path"].append("bad")
    assert bound.target == hit
    hit["key"][1].clear()
    assert bound.target != hit
    for bad in (hit, dict(bound.target, index=17), dict(node=item["id"], kind="node")):
        with pytest.raises(ValueError, match="unambiguous"):
            source.pick(bad)
    with pytest.raises(ValueError, match="occurrence"):
        source.instance_id(dict(node="missing"))


def test_refresh_geometry_and_placement_is_atomic_and_does_not_remate(plate):
    root = ProductHistory()
    item, other = _place(root, plate), _place(root, plate)
    source = ProductSource.from_workspace(_resolve(root, plate))
    chosen = source.pick(make_target(item["id"], [], plate.snapshot, "edge", 17))
    model = source.model(instance_ids=[chosen.instance_id])
    _, body = model.bodies.values()
    joint = model.revolute("J", model.ground, body, **chosen.frame())
    links = {joint.b: chosen}
    original = model.version
    previous = model.markers[joint.b].pose.copy()
    draft = plate.draft()
    draft.features[0]["length"] = 17
    plate.commit(draft, evaluate(draft))
    for n in (item, other):
        n["revision"] = plate.session.model_revision
    item["pose"][0] = 1.
    ws = _resolve(root, plate)
    assert len(ws.resolved.parts) == 2
    updated = ProductSource.from_workspace(ws)
    assert updated.signature != source.signature
    updated.refresh(model, links)
    assert model.bodies[body.id].pose[0, 3] == pytest.approx(.001)
    assert model.markers[joint.b].pose[2, 3] == pytest.approx(.017)
    assert links[joint.b].origin_m == pytest.approx([.011, .05, .017])
    assert len(model.bodies) == 2
    study = KinematicsStudy(model)
    study.drive(joint, rz=60)
    assert study.diagnose().status == "Inconsistent Constraint"
    assert model.undo() and model.version == original
    np.testing.assert_array_equal(model.markers[joint.b].pose, previous)
    bad = deepcopy(ws)
    keys = bad.resolved.parts[item["id"], ()][1]["topology_keys"]
    keys["edge"] = (None,) * len(keys["edge"])
    with pytest.raises(ValueError, match="J.B needs a new selection"):
        ProductSource.from_workspace(bad).refresh(model, links)
    assert model.version == original and model.bodies[body.id] is body
    assert model.redo() and model.markers[joint.b].pose[2, 3] == pytest.approx(.017)


def test_reassign_does_not_silently_reuse_even_identical_topology(plate):
    root = ProductHistory()
    first, second = _place(root, plate), _place(root, plate)
    source = ProductSource.from_workspace(_resolve(root, plate))
    hit = make_target(first["id"], [], plate.snapshot, "edge", 17)
    old = source.pick(hit)
    replacement = source.instance_id({"node": second["id"]})
    session = MechanismSession(source)
    case = session.add_study(source.model(instance_ids=[old.instance_id]))
    _, body = case.model.bodies.values()
    with session.edit_model(case.model) as draft:
        spin = draft.revolute("Spin", draft.ground, body, **old.frame())
        session.bindings(draft)[spin.b] = old
    with session.edit_study(case) as draft:
        draft.time(end_s=.25, output_step_s=.01)
        drive = draft.drive(spin, rz=60)
    result = session.solve(case)
    root.document.remove(first["id"])
    revised = ProductSource.from_workspace(_resolve(root, plate))
    session.refresh(revised)
    assert session.status(case) == "Missing Reference"
    with session.edit_model(case.model) as draft:
        body2 = revised.reassign(draft, body.id, replacement, session.bindings(draft))
        assert body2.instance_id == replacement and body2.name == second["name"]
    assert session.status(case) == "Missing Reference"
    assert session.active.last_result is result
    with pytest.raises(ValueError, match="different occurrence"):
        session.solve(case)
    assert session.undo() and session.active.model.bodies[body.id].instance_id == old.instance_id
    assert session.redo() and session.status(case) == "Missing Reference"
    with session.edit_model(case.model) as draft:
        picked = revised.pick(dict(hit, node=second["id"]))
        draft.edit(spin.b, **picked.local(body2))
        session.bindings(draft)[spin.b] = picked
    assert session.status(case) == "Update Required"
    assert session.active.drives[drive.id].joint_id == spin.id
    session.solve(case)
    assert session.status(case) == "Up to date"


def test_reject_ground_unknown_and_duplicate_placement_without_changing_model(plate):
    root = ProductHistory()
    _place(root, plate)
    _place(root, plate)
    source = ProductSource.from_workspace(_resolve(root, plate))
    model = source.model()
    ground, first, second = model.bodies.values()
    version = model.version
    for uid, instance in ((ground.id, first.instance_id), (first.id, second.instance_id),
                          (first.id, first.instance_id), (first.id, "other"), ("missing", second.instance_id)):
        with pytest.raises(ValueError):
            source.reassign(model, uid, instance, {})
        assert model.version == version


def test_stale_pending_preview_missing_and_relinked_sources(plate):
    root = ProductHistory()
    with pytest.raises(ValueError, match="Insert a Part"):
        ProductSource.from_workspace(_resolve(root))
    leaf = _place(root, plate)
    ws = _resolve(root, plate)
    source = ProductSource.from_workspace(ws)
    model = source.model()
    with pytest.raises(ValueError):
        source.model(instance_ids=[])
    with pytest.raises(ValueError):
        source.model(instance_ids=list(source.occurrences)*2)
    for name, value in (("errors", {"id": "bad"}), ("stale", {"id"})):
        with pytest.raises(ValueError, match="Update"):
            ProductSource.from_workspace(SimpleNamespace(**{**vars(ws), name: value}))
    ws.scene_doc = ws.history.draft()
    ws.scene_doc.nodes[0]["pose"][0] = 3.
    with pytest.raises(ValueError, match="preview"):
        ProductSource.from_workspace(ws)
    with pytest.raises(ValueError, match="missing"):
        ProductSource.from_workspace(_resolve(root))
    root.document.pending = True
    with pytest.raises(ValueError, match="Update"):
        ProductSource.from_workspace(_resolve(root, plate))
    root.document.pending = False
    replacement = History(plate.document, plate.snapshot)
    leaf.update(document_id=replacement.session.document_id, revision=replacement.session.model_revision)
    with pytest.raises(ValueError, match="relinked"):
        ProductSource.from_workspace(_resolve(root, replacement)).refresh(model, {})


def test_cooling_fan_copy_revolves_about_the_picked_bore():
    path = PRODUCTS[0].path
    root, _, catalog = detach(path, *ReadComponents([path]).run(MeasureCache()))
    doc = root.document
    before = doc.clone()
    resolved = catalog.resolve(doc, root.session.document_id)
    source = ProductSource(doc, resolved, root.session.document_id)
    assert len(source.occurrences) == 7
    rotor = next(o for o in source.occurrences.values() if o.name.startswith("Impeller"))
    snapshot = resolved.parts[rotor.node, ()][1]
    # Pick the impeller shaft reference used by its assembly coincidence.
    hit = next(t for c in doc.constraints if c["kind"] == "Coincidence" for t in c["targets"]
               if t["node"] == rotor.node and t.get("surface_type") == "cylinder")
    axis = source.pick(hit)
    assert axis.origin_m[2] == pytest.approx(.046)
    assert abs(axis.axis[1]) == pytest.approx(1.)
    model = source.model(instance_ids=[rotor.instance_id])
    _, body = model.bodies.values()
    spin = model.revolute("Spin", model.ground, body, **axis.frame())
    study = KinematicsStudy(model).time(end_s=.5, output_step_s=.05)
    study.drive(spin, rz=120)
    result = study.solve()
    assert result.joint(spin).angle[-1] == pytest.approx(2*np.pi)
    assert result.body(body).position[-1] == pytest.approx(rotor.position_m)
    assert doc == before and snapshot is resolved.parts[rotor.node, ()][1]
