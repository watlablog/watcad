"""Load the saved CAD revision and identify PartBody faces independently of visibility."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .. import partfile
from ..document import evaluate
from ..external import topology_key


@dataclass(frozen=True)
class Face:
    index: int
    key: tuple[int, int] | None  # feature id and face role, only within this PartBody
    kind: str
    center_mm: tuple[float, ...]
    area_mm2: float
    normal: tuple[float, ...] | None
    axis: tuple[float, ...] | None

    @property
    def label(self):
        return f"F{self.index + 1}"

    def record(self):
        data = asdict(self)
        del data["index"]
        return data


class Part:
    def __init__(self, path):
        from .. import _watcad_native

        self.path = Path(path).resolve()
        self.context = _watcad_native.MeasureContext()
        self.history, _ = partfile.load_history(
            self.path, evaluator=lambda doc: evaluate(doc, measure_context=self.context))
        self.snapshot = self.history.snapshot
        body = self.snapshot["bodies"][0]
        if not body["metrics"] or not body["metrics"]["valid"] or not body["metrics"]["solid_count"]:
            raise ValueError("PartBody must contain at least one valid solid.")
        self.material = self.history.document.material
        self.faces = []
        for i, face in enumerate(self.snapshot["faces"]):
            if face["body_id"] != 0:
                continue
            meta = body["measure_items"]["face"][len(self.faces)]
            key = topology_key(self.snapshot, "face", i)
            self.faces.append(Face(
                i, key[3][0] if key else None, meta["kind"], tuple(meta["centroid"]), meta["area"],
                tuple(meta["normal"]) if "normal" in meta else None,
                tuple(meta["axis"]) if "axis" in meta else None))
        self.groups = {}

    @property
    def source(self):
        s = self.history.session
        return dict(name=self.path.name, document_id=s.document_id, model_revision=s.model_revision,
                    save_revision=s.save_revision)

    def _checked_group(self, name, faces):
        faces = tuple(faces)
        by_index = {f.index: f for f in self.faces}
        if not isinstance(name, str) or not name.strip() or not faces:
            raise ValueError("A named group needs at least one face.")
        for face in faces:
            if not isinstance(face, Face) or by_index.get(face.index) is not face or not face.key:
                raise ValueError(f"{name} needs uniquely identified PartBody faces from this Part.")
        if len(set(faces)) != len(faces):
            raise ValueError(f"Duplicate face in {name}.")
        return faces

    def define_group(self, name, faces):
        """Name a list of faces from this Part for reuse across studies."""
        self.groups[name] = self._checked_group(name, faces)
        return name

    def face_group(self, name):
        if name not in self.groups:
            raise ValueError(f"Select faces for group '{name}' with sim inspect --pick.")
        return self.groups[name]

    def resolve(self, record):
        """Rebind by unique feature and role only. A label is local to one JSON file."""
        if record["source"]["document_id"] != self.source["document_id"]:
            raise ValueError("This study belongs to a different Part. Run sim inspect again.")
        by_key = {face.key: face for face in self.faces if face.key}
        changes, groups = [], {}
        for name, labels in record["groups"].items():
            if not isinstance(labels, list) or not labels:
                raise ValueError(f"Select at least one face for '{name}'.")
            group = []
            for label in labels:
                saved = record["faces"].get(label)
                key = saved and saved["key"]
                current = None
                if (isinstance(key, (list, tuple)) and len(key) == 2
                        and all(type(n) is int and n > 0 for n in key)):
                    current = by_key.get(tuple(key))
                if current is None or current.kind != saved["kind"]:
                    raise ValueError(f"{name} / {label} is missing, split, ambiguous or changed type. "
                                     "Reselect using sim inspect --pick.")
                center = np.asarray(saved["center_mm"])
                area = saved["area_mm2"]
                if (center.shape != (3,) or center.dtype.kind not in "iuf" or not np.isfinite(center).all()
                        or type(area) not in (int, float) or not np.isfinite(area) or area <= 0):
                    raise ValueError(f"Invalid face geometry in {name} / {label}.")
                if (not np.allclose(current.center_mm, center, atol=1e-6, rtol=1e-9)
                        or not np.isclose(current.area_mm2, saved["area_mm2"], atol=1e-6, rtol=1e-8)):
                    changes.append(dict(group=name, face=label, before=saved, after=current.record()))
                group.append(current)
            groups[name] = self._checked_group(name, group)
        self.groups.update(groups)
        return changes


def load_part(path):
    return Part(path)
