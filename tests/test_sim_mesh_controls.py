"""Verify CAD controls using actual Gmsh boundary connectivity after generation."""
from math import pi

import numpy as np
import pytest

from watcad.samples import PARTS
from watcad.sim import load_part, meshing
from watcad.sim.sizing import arc_count

pytest.importorskip("gmsh")


def _part(title):
    return load_part(next(sample.path for sample in PARTS if sample.title == title))


@pytest.fixture(scope="module")
def plate():
    return _part("Four-Hole Plate")


def _rule(method, kind, *indices, **values):
    targets = [dict(kind=kind, index=i) for i in indices]
    return dict(name=method + ".1", type=method, targets=targets, **values)


def _mesh(part, *rules, **settings):
    return meshing.generate_mesh(part, 5., spec=dict(size_mm=5., local=list(rules), **settings))


def _ring(mesh, face, z):
    triangles = mesh["triangles"][mesh["face_ids"] == face]
    points = mesh["points"][np.unique(triangles)]
    return points[np.isclose(points[:, 2], z)]


@pytest.mark.parametrize("n", [16, 32, 64])
def test_through_hole_distribution_at_both_rims(plate, n):
    faces = [f for f in plate.faces if f.kind == "cylinder"]
    rule = _rule("hole", "face", *(f.index for f in faces), divisions=n)
    mesh = _mesh(plate, rule)
    assert len(mesh["quality"]["distributions"]) == 4
    for face, report in zip(faces, mesh["quality"]["distributions"], strict=True):
        assert report["counts"] == [n, n] and report["nodes"] == 2*n
        for z in (0., 10.):
            ring = _ring(mesh, face.index, z)
            assert len(ring) == n
            xy = ring[:, :2] - face.center_mm[:2]
            np.testing.assert_allclose(np.linalg.norm(xy, axis=1), 3., atol=1.e-6)
            theta = np.sort(np.arctan2(xy[:, 1], xy[:, 0]))
            np.testing.assert_allclose(np.diff(np.r_[theta, theta[0]+2*pi]), 2*pi/n, atol=1.e-7)


def test_explicit_hole_axial_pitch_and_invalid_convex_wall(plate):
    mesh = _mesh(plate, _rule("hole", "edge", 12, divisions=16, axial_size_mm=1.))
    t = mesh["triangles"][mesh["face_ids"] == 6]
    np.testing.assert_allclose(np.unique(np.round(mesh["points"][t, 2], 6)), np.arange(11))
    bolt = _part("Simple Bolt")
    with pytest.raises(ValueError, match="through hole"):
        _mesh(bolt, _rule("hole", "edge", 5, divisions=32))


def test_sag_conflict_before_meshing_and_explicit_priority(plate, monkeypatch):
    rule = _rule("hole", "face", 6, divisions=16)
    spec = dict(size_mm=5., local=[rule], sag_mm=.01)
    assert arc_count(3., .01) == 39
    with monkeypatch.context() as guard:
        guard.setattr(plate, "context", None)
        assert meshing.conflicts(plate, spec) == [dict(name="hole.1", requested=16, minimum=39)]
        with pytest.raises(ValueError, match="sag requires 39"):
            _mesh(plate, rule, sag_mm=.01)
    for priority, count in [("distribution", 16), ("sag", 39)]:
        mesh = _mesh(plate, dict(rule, priority=priority), sag_mm=.01)
        for z in (0., 10.):
            assert len(_ring(mesh, 6, z)) == count


def test_local_sag_and_incompatible_counts(plate):
    rule = _rule("sag", "face", 6, sag_mm=.005)
    mesh = _mesh(plate, rule, sag_mm=.05)
    count = len(_ring(mesh, 6, 0.))
    assert count > len(_ring(mesh, 7, 0.))
    assert 3. * (1 - np.cos(pi / count)) <= .005
    with pytest.raises(ValueError, match="Conflicting"):
        _mesh(plate, _rule("edge", "edge", 12, divisions=20), _rule("hole", "face", 6, divisions=32))


def test_open_edge_count_and_local_size(plate):
    dist = _rule("edge", "edge", 0, divisions=20)
    mesh = _mesh(plate, dist, _rule("size", "face", 0, size_mm=1.), order=1)
    report, = mesh["quality"]["distributions"]
    assert report["nodes"] == report["corner_nodes"] == 21
    xyz = mesh["points"]
    on_edge = np.isclose(xyz[:, 0], 100) & np.isclose(xyz[:, 1], 0)
    np.testing.assert_allclose(np.sort(xyz[on_edge, 2]), np.linspace(0., 10., 21))
    a, b = np.bincount(mesh["face_ids"])[[0, 2]]
    assert a > 10*b


def test_point_refinement_and_growth():
    beam = _part("Cantilever Beam")
    point = np.array(beam.snapshot["mesh"]["corner_points"][0])
    rule = _rule("refinement", "point", 0, level=2, distance_mm=10.)
    refined = _mesh(beam, rule)
    plain = _mesh(beam, curvature=False)

    def nearby(m):
        return np.sum(np.linalg.norm(m["points"] - point, axis=1) < 6.)
    assert nearby(refined) > nearby(plain)
    rule = _rule("size", "face", 1, size_mm=1.)
    assert len(_mesh(beam, rule, growth=1.1)["points"]) > len(_mesh(beam, rule, growth=2.)["points"])


def test_unsafe_controls_do_not_start_a_giant_mesh(plate):
    with pytest.raises(ValueError, match="too many divisions"):
        _mesh(plate, sag_mm=1.e-100)
    with pytest.raises(ValueError, match="too large|Too many boundary"):
        _mesh(plate, _rule("size", "face", 0, size_mm=.0001))


def test_refine_preserves_winding_on_both_sides_of_any_edge():
    from itertools import combinations
    from watcad.sim.mesh_refine import _split
    points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    triangles = np.array([[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]])
    a, b, c = points[triangles].transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    for n in (1, 2, 3):
        for marked in combinations(((0, 1), (1, 2), (0, 2)), n):
            split = {e: i+4 for i, e in enumerate(marked)}
            xyz = np.vstack((points, points[np.asarray(marked)].mean(axis=1)))
            tris, labels = _split(xyz, triangles, np.arange(4), split)
            assert len(tris) == 4 + 2*n
            a, b, c = xyz[tris].transpose(1, 0, 2)
            assert np.all((np.cross(b-a, c-a) * normals[labels]).sum(axis=1) > 0)
            directed = {(int(i), int(j)) for row in tris for i, j in zip(row, np.roll(row, -1), strict=True)}
            assert len(directed) == len(tris)*3
            assert all((j, i) in directed for i, j in directed)


def test_refinement_never_compounds_on_the_same_support(plate):
    from watcad.sim.sizing import Sizing
    a = _rule("refinement", "face", 6, level=2, distance_mm=10.)
    b = _rule("refinement", "face", 6, level=1, distance_mm=10.)
    for local in ([a, b], [b, a]):
        assert Sizing(plate, dict(size_mm=5., local=local)).sizes["face", 6] == 1.25


def test_hole_band_and_growth_are_independent(plate):
    counts = []
    for band, growth in [(1., 2.), (6., 2.), (6., 1.1)]:
        hole = _rule("hole", "face", 6, divisions=16, distance_mm=band, growth=growth)
        mesh = _mesh(plate, hole)
        assert len(_ring(mesh, 6, 0.)) == 16
        counts.append(len(mesh["points"]))
    assert counts[0] < counts[1] < counts[2]
