"""Fixed M1 geometry cases and checks against independent analytic values.

Only copied coordinates and measurements cross the native boundary. Face IDs
describe a single generated shape, not persistent CAD references.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import _watcad_native as native

CENTERS = ((10.0, 10.0), (10.0, 50.0), (90.0, 10.0), (90.0, 50.0))
POSITION_TOLERANCE = 1e-5
VOLUME_TOLERANCE = 1e-6


def expected_metrics(hole_count: int) -> dict:
    if hole_count not in (0, 1, 4):
        raise ValueError("hole_count must be 0, 1, or 4")
    removed = 90 * math.pi
    volume = 60000 - hole_count * removed
    active = CENTERS[:hole_count]
    centroid = [
        (60000 * 50 - removed * sum(p[0] for p in active)) / volume,
        (60000 * 30 - removed * sum(p[1] for p in active)) / volume,
        5.0,
    ]
    return {"volume": volume, "centroid": centroid, "bounds": [[0, 0, 0], [100, 60, 10]]}


def section_loops(curves: list) -> list[np.ndarray]:
    """Join actual section curves by endpoints; do not infer circles from inputs."""
    pending = [np.asarray(curve, dtype=float) for curve in curves]
    if any(c.ndim != 2 or c.shape[1] != 3 or len(c) < 2 or not np.isfinite(c).all() for c in pending):
        raise ValueError("Section contains invalid curve samples")
    loops = []
    while pending:
        loop = pending.pop(0)
        while np.linalg.norm(loop[-1] - loop[0]) > POSITION_TOLERANCE:
            found = False
            for i, candidate in enumerate(pending):
                if np.linalg.norm(loop[-1] - candidate[0]) <= POSITION_TOLERANCE:
                    following = pending.pop(i)
                elif np.linalg.norm(loop[-1] - candidate[-1]) <= POSITION_TOLERANCE:
                    following = pending.pop(i)[::-1]
                else:
                    continue
                loop = np.concatenate((loop, following[1:]))
                found = True
                break
            if not found:
                raise ValueError("Section curves do not form closed loops")
        loops.append(loop)
    # Largest XY bounding-box area is the outer contour for these plate cases.
    return sorted(loops, key=lambda p: float(np.prod(np.ptp(p[:, :2], axis=0))), reverse=True)


def check_snapshot(snapshot: dict, hole_count: int) -> list[dict]:
    expected = expected_metrics(hole_count)
    metrics = snapshot["metrics"]
    checks = []

    def add(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    relative_error = abs(metrics["volume"] - expected["volume"]) / expected["volume"]
    add("体積", math.isfinite(relative_error) and relative_error <= VOLUME_TOLERANCE,
        f"相対誤差 {relative_error:.3e} / 許容値 {VOLUME_TOLERANCE:.0e}")
    for key, name in [("centroid", "重心"), ("bounds", "外形")]:
        error = float(np.max(np.abs(np.asarray(metrics[key]) - expected[key])))
        add(name, math.isfinite(error) and error <= POSITION_TOLERANCE,
            f"最大絶対誤差 {error:.3e} mm / 許容値 {POSITION_TOLERANCE:.0e} mm")
    add("閉じた単一ソリッド", metrics["manifold"] and metrics["solid_count"] == 1 and metrics["void_count"] == 0)
    add("カーネル妥当性 Level 2", metrics["valid"] and metrics["validity_failure_count"] == 0,
        f"失敗診断 {metrics['validity_failure_count']} 件")

    samples = snapshot["samples"]
    expected_points = {(x, y, z) for x, y in (*CENTERS, (50.0, 30.0)) for z in (1.0, 5.0, 9.0)}
    actual_points = {tuple(item["point"]) for item in samples}
    sample_ok = len(samples) == 15 and actual_points == expected_points
    active = set(CENTERS[:hole_count])
    sample_ok &= all(item["material"] == (tuple(item["point"][:2]) not in active) for item in samples)
    add("穴中心の空所と材料対照点", sample_ok, "各候補位置と材料対照点を Z=1,5,9 mmで分類")

    try:
        loops = section_loops(snapshot["section"])
        contour_ok = len(loops) == 1 + hole_count
        contour_ok &= all(np.max(np.abs(loop[:, 2] - 5)) <= POSITION_TOLERANCE for loop in loops)
        outer_bounds = np.array([loops[0].min(axis=0), loops[0].max(axis=0)])
        contour_ok &= np.allclose(outer_bounds, [[0, 0, 5], [100, 60, 5]], atol=POSITION_TOLERANCE, rtol=0)
        remaining = list(CENTERS[:hole_count])
        for loop in loops[1:]:
            if not remaining:
                contour_ok = False
                break
            center = min(remaining, key=lambda c: np.linalg.norm(loop[:, :2].mean(axis=0) - c))
            remaining.remove(center)
            contour_ok &= np.max(np.abs(np.linalg.norm(loop[:, :2] - center, axis=1) - 3)) <= POSITION_TOLERANCE
        contour_ok &= not remaining
        add("中央断面の外周・穴輪郭", contour_ok, f"外周1、穴輪郭{len(loops) - 1}、Z=5 mm")
    except (ValueError, IndexError) as error:
        add("中央断面の外周・穴輪郭", False, str(error))

    mesh = snapshot["mesh"]
    points = np.asarray(mesh["points"], dtype=float)
    triangles = np.asarray(mesh["triangles"], dtype=int)
    normals = np.asarray(mesh["face_normals"], dtype=float)
    face_ids = np.asarray(mesh["triangle_face_ids"], dtype=int)
    shape_ok = (points.ndim == 2 and points.shape[1] == 3 and len(points) > 0
                and triangles.ndim == 2 and triangles.shape[1] == 3 and len(triangles) > 0
                and normals.shape == (len(triangles), 3) and face_ids.shape == (len(triangles),))
    indices_ok = shape_ok and triangles.min() >= 0 and triangles.max() < len(points)
    add("完全な表示メッシュ", indices_ok and np.isfinite(points).all() and np.isfinite(normals).all())
    add("全三角形と元面の対応", shape_ok and set(face_ids) == set(range(metrics["face_count"])))
    if indices_ok:
        vertices = points[triangles]
        cross = np.cross(vertices[:, 1] - vertices[:, 0], vertices[:, 2] - vertices[:, 0])
        add("三角形の向きと非退化", np.all(np.linalg.norm(cross, axis=1) > 1e-12)
            and np.all(np.einsum("ij,ij->i", cross, normals) > 0))
    else:
        add("三角形の向きと非退化", False)
    return checks


def evaluate_case(hole_count: int, brep_path: Path | None = None) -> dict:
    """Generate copied geometry data, optionally testing independent BRep reload."""
    expected_metrics(hole_count)  # Validate before crossing the native boundary.
    snapshot = native.evaluate_case(hole_count, str(brep_path) if brep_path else None)
    result = {"hole_count": hole_count, "expected": expected_metrics(hole_count),
              "snapshot": snapshot, "checks": check_snapshot(snapshot, hole_count)}
    if "restored" in snapshot:
        restored = snapshot["restored"]
        result["checks"].extend({**c, "name": "再読込：" + c["name"]} for c in check_snapshot(restored, hole_count))
        for key in ("volume", "area", "centroid", "bounds"):
            before, after = snapshot["metrics"][key], restored["metrics"][key]
            result["checks"].append({"name": "保存前後：" + key,
                                     "passed": bool(np.allclose(before, after, rtol=0, atol=POSITION_TOLERANCE)),
                                     "detail": "独立に再読込した実形状との比較"})
    result["passed"] = all(c["passed"] for c in result["checks"])
    return result
