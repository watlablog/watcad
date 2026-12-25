"""BRep → tagged discrete surfaces → positive volume elements."""
import json

import numpy as np
import pytest

from watcad.document import History, PartDocument, evaluate
from watcad.partfile import save_candidate
from watcad.references import PLANES
from watcad.samples import PARTS
from watcad.sim import load_part, meshing
from test_boolean_file import block
from test_bodyfile import VIEW

gmsh = pytest.importorskip("gmsh")


def _part(name):
    return load_part(next(sample.path for sample in PARTS if sample.title == name))


def _volumes(mesh):
    a, b, c, d = mesh["points"][mesh["tets"]].transpose(1, 0, 2)
    return np.einsum("ij,ij->i", b - a, np.cross(c - a, d - a)) / 6


def test_beam_tessellation_is_independent_of_display_and_refines():
    part = _part("Cantilever Beam")
    part.snapshot["mesh"] = None
    part.snapshot["bodies"][0]["mesh"] = None
    counts = []
    for size in (10., 5., 2.5):
        mesh = meshing.generate_mesh(part, size)
        volumes = _volumes(mesh)
        counts.append(len(volumes))
        assert volumes.min() > 0
        assert volumes.sum() == pytest.approx(40000)
        assert not mesh["regions"].any()
        assert mesh["quality"]["surface_size_mm"] == size
        assert mesh["quality"]["max_face_area_error"] < 1e-10
        assert 0 < mesh["quality"]["min_quality"] <= 1
        json.dumps(mesh["quality"], allow_nan=False)
        a, b, c = mesh["points"][mesh["triangles"]].transpose(1, 0, 2)
        normals = np.cross(b - a, c - a)
        for face in part.faces:
            selected = mesh["face_ids"] == face.index
            assert selected.any()
            assert np.all(normals[selected] @ face.normal > 0)
    assert counts[0] < counts[1] < counts[2]


def test_plate_hole_tags_and_pressure_normals():
    part = _part("Four-Hole Plate")
    mesh = meshing.generate_mesh(part, 6.)
    assert mesh["quality"]["surface_size_mm"] == 6
    assert _volumes(mesh).sum() == pytest.approx(60000 - 4 * np.pi * 3**2 * 10, rel=.001)
    holes = [f for f in part.faces if f.kind == "cylinder"]
    assert len(holes) == 4
    for face in holes:
        tr = mesh["triangles"][mesh["face_ids"] == face.index]
        a, b, c = mesh["points"][tr].transpose(1, 0, 2)
        # At a through-hole the outward normal points towards its axis.
        normal = np.cross(b - a, c - a)
        assert np.all(np.einsum("ij,ij->i", normal, face.center_mm - a) > 0)
        assert np.linalg.norm(normal, axis=1).sum() / 2 == pytest.approx(2 * np.pi * 3 * 10, rel=.002)


def test_cavity_and_nested_island_keep_their_regions(tmp_path):
    doc = PartDocument()
    block(doc, 0, (0, 0, 10, 10), 10)
    cut = doc.add_body()["id"]
    block(doc, cut, (1, 1, 8, 8), 8, support={"isolated": dict(PLANES["XY"], o=[0, 0, 1])})
    doc.add_boolean("Remove", cut)
    island = doc.add_body()["id"]
    block(doc, island, (4, 4, 2, 2), 2, support={"isolated": dict(PLANES["XY"], o=[0, 0, 4])})
    doc.add_boolean("Add", island)
    other = doc.add_body()["id"]
    block(doc, other, (20, 20, 10, 10), 10)
    path = tmp_path / "Cavity.watPart"
    view = dict(VIEW, active_body=other, hidden_bodies=[0])
    save_candidate(History(doc, evaluate(doc)), path, view, None)
    part = load_part(path)
    mesh = meshing.generate_mesh(part, 2.)
    assert set(mesh["face_ids"]) == {face.index for face in part.faces}
    assert len(part.faces) == 18
    assert sorted(np.bincount(mesh["regions"], weights=_volumes(mesh))) == pytest.approx([8, 488])
    assert mesh["points"].max() == pytest.approx(10)
    assert mesh["quality"]["solid_count"] == 2


def test_invalid_sizes_rejected_before_native_calls(monkeypatch):
    part = _part("Cantilever Beam")
    monkeypatch.setattr(part, "context", None)
    for size in (0, -1, float("nan"), float("inf"), 1e-300):
        with pytest.raises(ValueError, match="mesh size|Mesh size"):
            meshing.generate_mesh(part, size)


def test_invalid_source_surface_and_failed_generation_release_gmsh(monkeypatch):
    part = _part("Cantilever Beam")
    source = part.context.analysis_surface(0, 8)
    source["triangles"][0].reverse()
    with pytest.raises(ValueError, match="inconsistently oriented"):
        meshing._check_surface(source, part.snapshot["bodies"][0]["metrics"])

    def fail(*args):
        raise RuntimeError("test meshing failure")
    monkeypatch.setattr(gmsh.model.mesh, "generate", fail)
    with pytest.raises(ValueError, match="test meshing failure"):
        meshing.generate_mesh(part, 8)
    assert not gmsh.isInitialized()


def test_one_retry_for_bad_elements_preserves_requested_volume_size(monkeypatch):
    part = _part("Cantilever Beam")
    original = meshing._tetrahedralize
    attempts = []

    def invert_first(*args):
        result = original(*args)
        attempts.append(args[-1])
        if len(attempts) == 1:
            result[1][0, [0, 1]] = result[1][0, [1, 0]]
        return result

    monkeypatch.setattr(meshing, "_tetrahedralize", invert_first)
    log = []
    mesh = meshing.generate_mesh(part, 10, log.append)
    assert any("Retrying" in line for line in log) and attempts == [10., 10.]
    assert mesh["quality"]["surface_size_mm"] == 8.
    assert _volumes(mesh).min() > 0
