"""Check construction dimensions in the shipped SVG, after serialization."""

from math import hypot
from pathlib import Path
import runpy
from xml.etree import ElementTree

import pytest


TOOLS = Path(__file__).resolve().parents[1] / "tools"
brand = runpy.run_path(str(TOOLS / "brand_geometry.py"))


def distance(point, p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]
    return abs(dx * (point[1] - p[1]) - dy * (point[0] - p[0])) / hypot(dx, dy)


def test_brand_sources_are_reproducible():
    for target, content in brand["generate"]().items():
        assert content == target.read_text(encoding="utf-8"), target
        ElementTree.fromstring(content)


@pytest.mark.parametrize("changes", [{}, {"face_gap": 7, "chamfer_size": 20, "frame_width": 14}])
def test_projected_frame_and_gaps(changes):
    design = brand["Design"](**changes)
    icon = brand["generate"](design)[brand["ASSETS"] / "app-icon.svg"]
    paths = {path.attrib["id"]: path for path in ElementTree.fromstring(icon)}

    def loop(key, index=0):
        data = paths[key].attrib["d"].split("M")[index+1].strip().removesuffix("Z")
        return [tuple(map(float, pair.split(","))) for pair in data.split()]

    top, left, right = loop("A"), loop("C"), loop("D")
    assert top[0][0] == top[2][0] == 0
    assert top[1] == pytest.approx((-top[3][0], top[3][1]))
    assert left[1] == pytest.approx((-right[0][0], right[0][1]))
    assert left[-2] == pytest.approx((-right[-1][0], right[-1][1]))
    assert top[1][1] - top[0][1] == pytest.approx(design.cube_size * .5)
    assert hypot(top[1][0], top[1][1] - top[0][1]) == pytest.approx(design.cube_size)
    for gap in (distance(left[0], top[3], top[2]), distance(left[1], top[3], top[2]),
                distance(right[0], top[1], top[2]), distance(right[1], top[1], top[2]),
                right[0][0] - left[1][0]):
        assert gap == pytest.approx(design.face_gap, abs=2e-7)
    # The outer D has the same chamfer in both directions before projection.
    assert right[2][1] - right[1][1] == pytest.approx(design.chamfer_size * .5)
    assert right[4][1] - right[3][1] == pytest.approx(design.chamfer_size * 1.5)
    for i, inner in enumerate(loop("D", 1)):
        assert distance(inner, right[i], right[(i+1) % 6]) == pytest.approx(design.frame_width)
    assert distance(left[5], left[0], left[1]) == pytest.approx(design.frame_width)
    assert distance(loop("W")[0], left[5], left[6]) == pytest.approx(design.inner_margin)
    assert loop("T")[4][0] - loop("T")[5][0] == pytest.approx(design.t_stem_width)
    for name in ("A", "W", "T"):
        assert paths[name].get("fill") == design.primary_color
    for name in ("counter", "C", "D"):
        assert paths[name].get("fill") == design.secondary_color
