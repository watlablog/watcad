"""Saved result queries must never change the FE model, solver state or input deck."""
from uuid import uuid4

import numpy as np
import pytest

from watcad.partfile import load_history
from watcad.samples import BEAM_SIMULATION
from watcad.sim.evaluations import evaluate, validate
from watcad.sim.storage import read_sim, write_sim


def _rows():
    probe = dict(name="Free end", type="probe", id="a", visible=True, point=[200, 10, 5],
                 axes=None, field="displacement_z")
    line = dict(name="Skin", type="path", id="b", visible=True, shape="line", start=[0, 10, 10],
                end=[200, 10, 10], samples=41, axes=None, field="stress_xx")
    return probe, line


def test_annotations_round_trip(tmp_path):
    doc, path = read_sim(BEAM_SIMULATION.path)
    doc.bind(load_history(path)[0])
    uid = doc.active_id
    key = doc.result_key(doc.active)
    original = doc.active["evaluations"].copy()
    doc.active["evaluations"].extend(_rows())
    doc.commit()
    assert doc.result_key(doc.active) == key
    assert doc.status(doc.active) == "Up to date"
    assert doc.undo() and doc.active["evaluations"] == original
    assert doc.redo()
    copied = doc.add_case(uid)
    assert {r["id"] for r in copied["evaluations"]}.isdisjoint({r["id"] for r in original} | {"a", "b"})
    file = tmp_path / "inspection.watSim"
    write_sim(file, doc, path, doc.source, str(uuid4()))
    loaded, _ = read_sim(file)
    case = next(c for c in loaded.cases if c["id"] == uid)
    assert case["evaluations"][:len(original)] == original
    probe, line = case["evaluations"][len(original):]
    result = loaded.results[uid]
    assert evaluate(result, probe)["displacement_z"][0] < 0
    values = evaluate(result, line)
    assert values["valid"].all()
    assert values["stress_xx"][20] == pytest.approx(30, abs=1.)
    mirrored = evaluate(result, dict(probe, point=[-200, 10, 5]))
    assert not mirrored["valid"][0] and not mirrored["elements"][0]
    invalid = evaluate(result, dict(line, end=[250, 10, 10]))
    assert invalid["valid"][0] and not invalid["valid"][-1]
    for settings in (dict(end=line["start"]), dict(samples=10**8), dict(field="hoop_stress"),
                     dict(axes=np.ones((3, 3)).tolist()), dict(end=[np.inf, 0, 0])):
        with pytest.raises(ValueError):
            validate(dict(line, **settings))


def test_material_pick_on_quadratic_patch():
    pv = pytest.importorskip("pyvista")
    pytest.importorskip("pyvistaqt")
    from watcad.sim.elements import EDGES
    from watcad.sim.scene_plot import material_coordinates, material_point

    tet = np.vstack((np.zeros(3), np.eye(3)))
    nodes = np.vstack((tet, tet[EDGES].mean(axis=1)))
    nodes[4, 2] = -.1
    arrays = dict(nodes=nodes, tetra10=np.arange(10).reshape(1, 10))
    surface = pv.Triangle()
    surface.cell_data["element"] = [0]
    surface.point_data["material"] = material_coordinates(arrays)[[0, 4, 6]]
    # At x=1/4, y=0 the material z is -0.075, not the display chord's -0.05.
    np.testing.assert_allclose(material_point(arrays, surface, 0, (.5, 0, 0)), [.25, 0, -.075])
