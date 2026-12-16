"""Copied display data and generation-local selection; no Qt or VTK imports."""

from dataclasses import dataclass
from typing import Literal

import numpy as np


@dataclass(frozen=True)
class Selection:
    generation: int
    kind: Literal["face", "edge"]
    index: int


@dataclass(frozen=True)
class DisplayData:
    points: np.ndarray
    triangles: np.ndarray
    face_ids: np.ndarray
    normals: np.ndarray
    edges: tuple[np.ndarray, ...]

    @classmethod
    def from_snapshot(cls, snapshot: dict) -> "DisplayData":
        def array(value, dtype):
            result = np.array(value, dtype=dtype, copy=True)
            result.setflags(write=False)
            return result

        mesh = snapshot["mesh"]
        data = cls(array(mesh["points"], float), array(mesh["triangles"], np.int64),
                   array(mesh["triangle_face_ids"], np.int64), array(mesh["face_normals"], float),
                   tuple(array(edge, float) for edge in mesh["edges"]))
        if (data.triangles.ndim != 2 or data.triangles.shape[1] != 3
                or data.face_ids.shape != (len(data.triangles),)
                or data.normals.shape != (len(data.triangles), 3)
                or any(e.ndim != 2 or e.shape[1] != 3 or len(e) < 2 for e in data.edges)):
            raise ValueError("Invalid display face or edge mapping.")
        return data

    def accepts(self, selection: Selection, generation: int) -> bool:
        if selection.generation != generation:
            return False
        if selection.kind == "face":
            return bool(np.any(self.face_ids == selection.index))
        return selection.kind == "edge" and 0 <= selection.index < len(self.edges)


def prepare_cases() -> dict[int, dict]:
    """Serialize native calls before entering the Qt event loop (native holds GIL)."""
    from .geometry import evaluate_case

    cases = {}
    for holes in (0, 1, 4):
        print(f"3D表示を準備中：{holes}穴", flush=True)
        result = evaluate_case(holes)
        if not result["passed"]:
            failures = ", ".join(c["name"] for c in result["checks"] if not c["passed"])
            raise RuntimeError(f"{holes}穴の形状検証に失敗しました：{failures}")
        result["display"] = DisplayData.from_snapshot(result["snapshot"])
        cases[holes] = result
    return cases
