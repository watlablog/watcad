"""Exact body operations exercised directly at the history-to-SMLib boundary."""

import math

import numpy as np
import pytest

from watcad import _watcad_native as native


def block(fid, owner, x, y, z, width, height, depth, *, kind="Pad", negative=False):
    outline = dict(id=1, kind="rectangle",
                   points=[[x, y], [x + width, y], [x + width, y + height], [x, y + height]])
    frame = dict(o=[0, 0, z], u=[1, 0, 0], v=[0, 1, 0])
    sketch = dict(id=fid - 1, body_id=owner, support={"isolated": frame}, entities=[outline])
    return dict(id=fid, kind=kind, body_id=owner, sketch=sketch, direction_ref={"kind": "normal"},
                length=depth, reverse=False, through_all=False, negative=negative)


def op(kind, fid=9, tool=3, *, analyze=False, negative=False, keep=(), remove=(), fill=()):
    return dict(id=fid, body_id=0, tool_body_id=tool if kind != "RemoveLump" else None,
                kind=kind, tool_negative=negative, keep=list(keep), remove=list(remove),
                fill=list(fill), analyze=analyze)


def run(*items, **options):
    return native.evaluate_document(list(items), [f["sketch"] for f in items if "sketch" in f], **options)


def plate():
    return block(2, 0, 0, 0, 0, 100, 60, 10)


def bar():
    return block(5, 3, 45, 25, -5, 10, 10, 25)


def check_solid(data, volume, solids=1, voids=0, *, owner=0):
    metrics = data["bodies"][owner]["metrics"]
    assert metrics["valid"] and metrics["manifold"]
    assert metrics["solid_count"] == solids and metrics["void_count"] == voids
    assert metrics["volume"] == pytest.approx(volume)


def oriented_volume(mesh):
    # Every split region is watertight, including temporary interfaces.
    a, b, c = np.swapaxes(np.array(mesh["points"])[mesh["triangles"]], 0, 1)
    return np.einsum("ij,ij->", a, np.cross(b, c)) / 6


@pytest.mark.parametrize("kind,volume", [("Add", 61500), ("Assemble", 61500),
                                         ("Remove", 59000), ("Intersect", 1000)])
def test_ranked_history_and_independently_retained_tool(kind, volume):
    tool = bar()
    tool.update(id=14, _rank=4)
    tool["sketch"].update(id=13, _rank=3)
    result = run(plate(), op(kind), tool)
    check_solid(result, volume)
    check_solid(result, 2500, owner=3)
    assert not result["boolean_warnings"]
    assert {s["feature"] for s in result["boolean_sources"][9]} == {14}
    assert {f["feature"] for f in result["bodies"][0]["faces"]} <= {2, 9}


def test_negative_body_sweeps_and_through_all():
    pocket = block(5, 3, 1, 1, 8, 2, 2, 5, kind="Pocket", negative=True)
    pad = block(7, 3, 1.5, 1.5, 3, 1, 1, 2, negative=True)
    result = run(plate(), pocket, pad, op("Assemble", negative=True))
    check_solid(result, 18, owner=3)
    check_solid(result, 60000 - 18, voids=1)
    assert result["bodies"][3]["metrics"]["bounds"][0][2] == pytest.approx(3)
    with pytest.raises(RuntimeError, match="Through All"):
        run(dict(pocket, through_all=True))
    with pytest.raises(RuntimeError, match="Through All"):
        run(pocket, dict(pad, kind="Pocket", through_all=True))
    groove = block(5, 3, 10, 0, 0, 10, 20, 0, kind="Groove", negative=True)
    groove.update(angle=360., axis_ref={"kind": "global", "axis": "Y"})
    check_solid(run(groove), math.pi * 300 * 20, owner=3)


def test_empty_tool_and_zero_material_rules():
    for kind in ("Add", "Assemble", "Remove"):
        result = run(plate(), op(kind))
        check_solid(result, 60000)
        assert "empty" in result["boolean_warnings"][9]
    for kind in ("Add", "Assemble"):
        assert run(op(kind))["bodies"][0]["mesh"] is None
        check_solid(run(bar(), op(kind)), 2500)
    for operation in (op("Remove"), op("Assemble", negative=True), op("Intersect")):
        with pytest.raises(RuntimeError, match="target body"):
            run(bar(), operation)
    with pytest.raises(RuntimeError, match="target body"):
        run(op("Assemble", negative=True))
    same = block(5, 3, 0, 0, 0, 100, 60, 10)
    with pytest.raises(RuntimeError, match="no material"):
        run(plate(), same, op("Remove"))
    distant = block(5, 3, 110, 0, 0, 10, 10, 10)
    with pytest.raises(RuntimeError, match="no material"):
        run(plate(), distant, op("Intersect"))
    with pytest.raises(RuntimeError, match="shared volume"):
        run(plate(), distant, op("UnionTrim"))
    assert "no shared volume" in run(plate(), distant, op("Remove"))["boolean_warnings"][9]
    inside = block(5, 3, 10, 10, 1, 2, 2, 2)
    assert "contains the tool" in run(plate(), inside, op("Add"))["boolean_warnings"][9]
    outside = block(5, 3, -1, -1, -1, 102, 62, 12)
    assert "contains the target" in run(plate(), outside, op("Intersect"))["boolean_warnings"][9]


def test_boolean_face_lineage_survives_copy_and_supports_new_sketch():
    ref = run(plate(), bar(), op("Remove"))["boolean_role_maps"][9]
    wall = next(row for row in ref if row["source"] == [5, 1100])
    tool = block(25, 3, 45, 25, -5, 10, 10, 25)
    feature = dict(op("Remove", 29), role_map=[dict(wall, source=[25, 1100])])
    support = dict(id=30, body_id=0, support=dict(feature=29, role=wall["role"]))
    result = native.evaluate_document([plate(), tool, feature], [plate()["sketch"], tool["sketch"], support])
    assert result["frames"][30]["o"] == pytest.approx([0, 25, 0])
    tool["sketch"]["entities"][0]["id"] = 2
    with pytest.raises(RuntimeError, match="support is missing or ambiguous"):
        native.evaluate_document([plate(), tool, feature], [plate()["sketch"], tool["sketch"], support])


def test_disjoint_contours_in_one_profile_are_separate_lumps():
    tool = bar()
    tool["sketch"]["entities"].append(dict(bar()["sketch"]["entities"][0], id=2,
                                           points=[[0, 0], [2, 0], [2, 2], [0, 2]]))
    check_solid(run(tool), 2600, 2, owner=3)


def test_face_contact_permitted_but_nonmanifold_contacts_rejected():
    check_solid(run(plate(), block(5, 3, 100, 0, 0, 10, 10, 10), op("Add")), 61000)
    for z in (0, 10):
        with pytest.raises(RuntimeError, match="point|edge"):
            run(plate(), block(5, 3, 100, 60, z, 10, 10, 10), op("Add"))


def test_union_trim_cylinder_preview_and_persistent_selection():
    tool = bar()
    tool["sketch"]["entities"] = [dict(id=1, kind="circle", center=[50, 30], radius=10)]
    preview = run(plate(), tool, op("UnionTrim", analyze=True))
    check_solid(preview, 60000)
    cells = preview["boolean_regions"][9]
    assert sorted(c["side"] for c in cells) == ["common", "target", "tool", "tool"]
    for cell in cells:
        assert oriented_volume(cell["mesh"]) == pytest.approx(cell["volume"], rel=1e-3)
        assert bool(cell["mesh"]["pick_triangles"]) == (cell["side"] != "common")
    lower, upper = sorted((c for c in cells if c["side"] == "tool"), key=lambda c: c["volume"])
    feature = op("UnionTrim", remove=[lower["key"]])
    check_solid(run(plate(), tool, feature), 60000 + 1000 * math.pi)
    check_solid(run(plate(), tool, op("UnionTrim", keep=[upper["key"]])), 60000 + 1000 * math.pi)
    tool["length"] += 5
    check_solid(run(plate(), tool, feature), 60000 + 1500 * math.pi)
    with pytest.raises(RuntimeError, match="changed or disappeared"):
        run(plate(), bar(), feature)


def test_cross_with_coincident_planes_keeps_one_arm_on_each_side():
    parts = [block(2, 0, 0, -5, 0, 60, 10, 10), block(5, 3, 25, -30, 0, 10, 60, 10)]
    cells = run(*parts, op("UnionTrim", analyze=True))["boolean_regions"][9]
    assert len(cells) == 5
    for cell in cells:
        assert oriented_volume(cell["mesh"]) == pytest.approx(cell["volume"])
    keys = [next(c["key"] for c in cells if c["side"] == side) for side in ("target", "tool")]
    check_solid(run(*parts, op("UnionTrim", keep=keys)), 6000)


def test_remove_lump_nested_island_and_cavity():
    parts = [block(2, 0, 0, 0, 0, 10, 10, 10), block(5, 3, 1, 1, 1, 8, 8, 8), op("Remove", 6),
             block(9, 7, 4, 4, 4, 2, 2, 2), op("Add", 10, tool=7)]
    result = run(*parts, op("RemoveLump", 11, analyze=True))
    check_solid(result, 496, 2, 1)
    assert oriented_volume(result["bodies"][0]["mesh"]) == pytest.approx(496)
    cells = result["boolean_regions"][11]
    for cell in cells:
        assert oriented_volume(cell["mesh"]) == pytest.approx(cell["volume"])
    island, shell, void = sorted(cells, key=lambda c: c["volume"])
    assert void["side"] == "cavity" and void["volume"] == pytest.approx(504)
    check_solid(run(*parts, op("RemoveLump", 11, fill=[void["key"]])), 1000)
    check_solid(run(*parts, op("RemoveLump", 11, remove=[island["key"]])), 488, voids=1)
    check_solid(run(*parts, op("RemoveLump", 11, keep=[island["key"]])), 8)
    with pytest.raises(RuntimeError, match="no material"):
        run(*parts, op("RemoveLump", 11, remove=[island["key"], shell["key"]]))
    with pytest.raises(RuntimeError, match="Select a region"):
        run(*parts, op("RemoveLump", 11))


@pytest.mark.parametrize("kind", ["EdgeFillet", "Chamfer"])
def test_disjoint_sweeps_dress_up_and_exact_result_export(kind):
    parts = [block(2, 0, 0, 0, 0, 10, 10, 10), block(5, 0, 20, 0, 0, 10, 10, 10)]
    edge = dict(faces=[[2, 2], [2, 1100]], first=[2, 2], beta=90, d1=1., d2=1., role=1, kind="line")
    dress = dict(id=8, body_id=0, kind=kind, radius=1., edges=[edge])
    result = run(*parts, dress, export_bodies=[0])
    expected = 2000 - 10 * (1 - math.pi / 4 if kind == "EdgeFillet" else .5)
    check_solid(result, expected, 2)
    seed = dict(id=1, body_id=0, kind="Solid", data=result["exports"][0]["data"])
    check_solid(run(seed), expected, 2)
