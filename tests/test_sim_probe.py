"""Independent analytic patches for the numerical point / curve evaluator."""
import csv
import json

import numpy as np
import pytest

from watcad.sim.probe import cylindrical_axes, transform_tensor
from watcad.sim.result import Result


def _tet(order, field, *, lift=0.):
    # Unit tetrahedron. Raising the 0-1 midpoint by changing its Z coordinate
    # gives x=r, y=s, z=t + 4*lift*r*(1-r-s-t).
    nodes = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    if order == 2:
        nodes = np.vstack((nodes, [[.5, 0, lift], [.5, .5, 0], [0, .5, 0],
                                  [0, 0, .5], [.5, 0, .5], [0, .5, .5]]))
    arrays = {"nodes": nodes, "displacement_mm": field(nodes), f"tetra{len(nodes)}": np.arange(len(nodes))[None],
              "stress_MPa": np.array([[1., 2., 3., 4., 5., 6.]])}
    mesh = {"points": nodes[:4], "triangles": np.array([[1, 2, 3], [0, 1, 2], [0, 1, 3], [0, 2, 3]])}
    return Result({}, {"material": {"young_modulus_gpa": 200., "poisson_ratio": .25}}, mesh, arrays)


@pytest.mark.parametrize("order,lift", [(1, 0.), (2, 0.), (2, -.12)])
def test_constant_strain_patch_body_motion_and_axes(order, lift):
    model = _tet(order, lambda p: np.array([.12, .03, 0.]) + p*[.001, -.00025, -.00025], lift=lift)
    location = [.2, .4, .1]
    sample = model.probe(location)
    assert sample["valid"]
    np.testing.assert_allclose(sample["displacement"], [.1202, .02990, -.000025], atol=1.e-12)
    np.testing.assert_allclose(sample["stress"], np.diag([200., 0., 0.]), atol=1.e-8)
    np.testing.assert_allclose(sample["strain"], np.diag([.001, -.00025, -.00025]), atol=1.e-12)
    assert sample["principal_stress_1"] == pytest.approx(200.)
    assert sample["principal_stress_2"] == pytest.approx(0., abs=1.e-8)
    assert sample["von_mises"] == pytest.approx(200.)
    axes = [[0., 1., 0.], [-1., 0., 0.], [0., 0., 1.]]
    rotated = model.probe(location, axes=axes)
    assert rotated["stress_yy"] == pytest.approx(200.)
    assert rotated["displacement_y"] == pytest.approx(-.1202)
    assert rotated["von_mises"] == pytest.approx(200.)
    with pytest.raises(ValueError, match="orthonormal"):
        model.probe(location, axes=np.diag([1., 1., -1.]))
    body = _tet(order, lambda p: np.array([.02, .08, .03]) + .001*np.cross(p, [2., 0., 1.]), lift=lift)
    np.testing.assert_allclose(body.probe(location)["strain"], 0., atol=1.e-13)


def test_curved_p2_map_gradient_and_volume():
    model = _tet(2, lambda p: np.column_stack((.001*p[:, 0]**2, np.zeros((len(p), 2)))), lift=-.125)
    # Below the affine hull; an affine-only locator would reject the point.
    sample = model.probe([.4, .125, -.08])
    assert sample["valid"] and sample["elements"] == [0]
    assert sample["displacement_x"] == pytest.approx(.00016)
    assert sample["strain_xx"] == pytest.approx(.0008)
    assert not model.probe([.4, .125, -.11])["valid"]
    centroid = model.centroids()
    # det J = 1+r/2 on the reference tetrahedron.
    assert centroid["volume_mm3"][0] == pytest.approx(1.125/6)
    np.testing.assert_allclose(centroid["xyz_mm"][0], [.25, .25, .25-.125/4])
    np.testing.assert_allclose(centroid["stress"][0], [[1, 4, 6], [4, 2, 5], [6, 5, 3]])
    assert centroid["displacement_x"][0] == pytest.approx(.001*.25**2)


def test_two_traces_mean_and_exports(tmp_path):
    model = _tet(1, np.zeros_like)
    model.arrays.update(nodes=np.vstack((model.arrays["nodes"], [0., 0., -1.])),
                        displacement_mm=np.vstack((np.zeros((4, 3)), [0., 0., -.001])),
                        tetra4=np.array([[0, 1, 2, 3], [0, 2, 1, 4]]))
    p = [.2, .1, 0.]
    hit = model.probe(p)
    assert hit["elements"] == [0, 1]
    assert hit["stress_zz"] == pytest.approx(120.)
    assert model.probe(p, element=0)["stress_zz"] == pytest.approx(0.)
    assert model.probe(p, element=1)["stress_zz"] == pytest.approx(240.)
    assert not model.probe([.1, .1, .1], element=1)["valid"]
    with pytest.raises(ValueError, match="element"):
        model.probe(p, element=-1)
    table = model.path.line([.2, .1, -1.], [.2, .1, 1.], samples=5).evaluate("stress_zz")
    np.testing.assert_array_equal(table["valid"], [False, True, True, True, False])
    np.testing.assert_allclose(table["distance_mm"], [0., .5, 1., 1.5, 2.])
    assert np.isnan(table["stress_zz"][0])
    data = json.loads(table.export_json(tmp_path / "line.json").read_text())
    assert data["stress_zz"][0] is None and data["elements"][2] == [0, 1]
    with table.export_csv(tmp_path / "line.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 5 and rows[0]["stress_zz"] == "" and rows[2]["elements"] == "0 1"
    with pytest.raises(ValueError, match="document"):
        table.export_json(tmp_path / "study.watSim")


def test_circle_hoop_and_invariants():
    model = _tet(1, lambda p: p*[.001, -.00025, -.00025])
    line = model.path.circle([.2, .2, .1], .1, samples=9).evaluate("hoop_stress")
    np.testing.assert_allclose(line["hoop_stress"][:3], [0., 100., 200.], atol=1.e-10)
    np.testing.assert_allclose(line["radial_stress"][:3], [200., 100., 0.], atol=1.e-10)
    np.testing.assert_allclose(line["shear_stress"][:3], [0., -100., 0.], atol=1.e-10)
    assert line["distance_mm"][-1] == pytest.approx(.2*np.pi)
    assert line["angle_deg"][-1] == 360.
    cartesian = np.array([[10., -5., 4.], [-5., 30., 8.], [4., 8., 14.]])
    axes = cylindrical_axes([3., 1., -2.], normal=[2., -1., 4.])
    local = transform_tensor(cartesian, axes)
    np.testing.assert_allclose(np.linalg.eigvalsh(local), np.linalg.eigvalsh(cartesian))
    np.testing.assert_allclose(transform_tensor(local, axes.T), cartesian)
    with pytest.raises(ValueError, match="axis"):
        cylindrical_axes([0., 0., 1.])


@pytest.mark.parametrize("order", [1, 2])
def test_ray_intersection_is_distinct_from_nominal_coordinate(order):
    # Intersection with the x+y+z=1 exterior triangle in a z=.2 section.
    model = _tet(order, np.zeros_like, lift=-.075 if order == 2 else 0.)
    arc = model.path.arc([0., 0., .2], .6, start_deg=40., end_deg=50., samples=5, surface=True)
    table = arc.evaluate()
    assert table["valid"].all()
    np.testing.assert_allclose(table["xyz_mm"][2], [.4, .4, .2], atol=1.e-11)
    assert not np.allclose(table["xyz_mm"], table["requested_mm"])
    miss = model.path.circle([0., 0., .2], 3., surface=True, samples=5).evaluate()
    assert not miss["valid"].any()
    assert np.isnan(miss["xyz_mm"]).all()


def test_radial_ray_intersects_quadratic_patch_in_a_tilted_frame():
    model = _tet(2, lambda p: .003*p, lift=-.125)
    table = model.path.arc(center=(.4, .125, .2), radius=.3, normal=(0, 1, 0),
                           x_axis=(0, 0, -1), start_deg=0, end_deg=30, samples=2, surface=True).evaluate()
    assert table["valid"][0]
    # At r=.4 and s=.125 the surface t=0 has z=-.5*.4*(1-.4-.125).
    np.testing.assert_allclose(table["xyz_mm"][0], [.4, .125, -.095], atol=1.e-11)
    assert table["displacement_z"][0] == pytest.approx(-.095*.003)
