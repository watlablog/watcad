"""Picking uses geometric corners of the BRep, independent of tessellation."""

from itertools import product

import numpy as np
import pytest

from watcad import _watcad_native
from watcad.document import PartDocument, circle, evaluate, profile, rectangle, sample_document


def corners(document):
    snapshot = _watcad_native.evaluate_document(*document.payload())
    return snapshot["bodies"][0]["mesh"]["corner_points"]


def check_corners(actual, expected):
    # Count separately so coincident duplicates cannot disappear in a set.
    assert len(actual) == len(expected)
    assert {tuple(np.round(p, 7)) for p in actual} == expected


def test_native_vertices_exclude_virtual_circle_points_and_tessellation_samples():
    expected = set(product((0, 100), (0, 60), (0, 10)))
    check_corners(corners(sample_document()), expected)
    check_corners(_watcad_native.evaluate_case(4)["mesh"]["corner_points"], expected)


def test_fillet_includes_exact_tangent_joins_once():
    from test_dressup_native import on_edge
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 20)])
    doc.add_feature("Pad", sketch["id"])
    on_edge(doc, "EdgeFillet", [40, 0, 5], radius=2.)
    snapshot = evaluate(doc)
    points = snapshot["mesh"]["corner_points"]
    sharp = set(product((0, 40), (0, 20), (0, 10))) - {(40, 0, 0), (40, 0, 10)}
    check_corners(points[:6], sharp)
    check_corners(points[6:], {(38, 0, 0), (38, 0, 10), (40, 2, 0), (40, 2, 10)})
    assert all(key[2] == "junction" for key in snapshot["topology_keys"]["point"][6:])


def test_rotated_cylinder_has_a_distinct_seam_and_exact_quadrants():
    doc = PartDocument()
    a = 2**-.5
    support = {"isolated": {"o": [0, 0, 0], "u": [a, a, 0], "v": [-a, a, 0]}}
    sketch = doc.add_sketch(support, [circle(0, 0, 20)])
    doc.add_feature("Pad", sketch["id"], length=25)
    snapshot = evaluate(doc)
    seam = round(10 * a, 7)
    cross = [(0, 0), (10, 0), (0, 10), (-10, 0), (0, -10), (seam, seam)]
    check_corners(snapshot["mesh"]["corner_points"], {(x, y, z) for x, y in cross for z in (0, 25)})
    assert sum(k[2] == "circle-seam" for k in snapshot["topology_keys"]["point"]) == 2


@pytest.mark.parametrize("round_cut", [False, True])
def test_through_notch_keeps_corners_at_outer_edge(round_cut):
    doc = PartDocument()
    base = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 40, 20)])
    pad = doc.add_feature("Pad", base["id"])
    cut = circle(10, 20, 10) if round_cut else rectangle(10, 15, 20, 10)
    notch = doc.add_sketch({"feature": pad["id"], "role": 2}, [cut])
    doc.add_feature("Pocket", notch["id"], through_all=True)
    expected = set(product((0, 40), (0, 20), (0, 10)))
    if round_cut:
        # One true corner lies exactly on the original cylinder's seam.
        expected.update(product((5, 15), (20,), (0, 10)))
    else:
        expected.update(product((10, 30), (15, 20), (0, 10)))
    check_corners(corners(doc), expected)


def test_extra_collinear_segment_does_not_add_corners():
    doc = PartDocument()
    outline = profile([(0, 0), (5, 0), (10, 0), (10, 8), (0, 8)])
    sketch = doc.add_sketch({"plane": "XY"}, [outline])
    doc.add_feature("Pad", sketch["id"])
    check_corners(corners(doc), set(product((0, 10), (0, 8), (0, 10))))


@pytest.mark.parametrize("angle", [90, 360])
def test_hollow_shaft_keeps_only_actual_end_corners(angle):
    doc = PartDocument()
    sketch = doc.add_sketch({"plane": "XY"}, [rectangle(2, 2, 6, 10)])
    doc.add_feature("Shaft", sketch["id"], angle=angle)
    expected = set()
    if angle == 90:
        expected.update(product((2, 8), (2, 12), (0,)))
        expected.update(product((0,), (2, 12), (-2, -8)))
    check_corners(corners(doc), expected)
