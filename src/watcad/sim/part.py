"""Load the saved CAD revision and identify PartBody faces independently of visibility."""
from __future__ import annotations

from copy import copy, deepcopy
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from pathlib import Path

import numpy as np

from .. import partfile
from ..document import evaluate
from ..external import topology_key
from .mesh_history.diagnostics import digest as _digest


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
        return dict(key=list(self.key) if self.key else None, kind=self.kind,
                    center_mm=list(self.center_mm), area_mm2=self.area_mm2,
                    normal=list(self.normal) if self.normal else None,
                    axis=list(self.axis) if self.axis else None)


def face_key(record):
    """Check a persisted face independently of whether its Part is available."""
    key = record.get("key")
    if (not isinstance(key, (list, tuple)) or len(key) != 2
            or any(type(n) is not int or n <= 0 for n in key)):
        raise ValueError("Face is missing or ambiguous. Select a unique PartBody face.")
    if not isinstance(record.get("kind"), str) or not record["kind"]:
        raise ValueError("Invalid face type.")
    area = record.get("area_mm2")
    if type(area) not in (int, float) or not np.isfinite(area) or area <= 0:
        raise ValueError("Invalid face area.")
    for name in ("center_mm", "normal", "axis"):
        vector = record.get(name)
        if name != "center_mm" and vector is None:
            continue
        if (not isinstance(vector, (list, tuple)) or len(vector) != 3
                or any(type(v) not in (int, float) or not np.isfinite(v) for v in vector)):
            raise ValueError(f"Invalid face {name}.")
    return tuple(key)


def changed(face, saved):
    """A rotation can change the load direction without changing area or center."""
    for name in ("normal", "axis"):
        old, new = saved.get(name), getattr(face, name)
        if old is not None and (new is None or not np.allclose(old, new, atol=1e-7, rtol=1e-9)):
            return True
    return (not np.allclose(face.center_mm, saved["center_mm"], atol=1e-6, rtol=1e-9)
            or not np.isclose(face.area_mm2, saved["area_mm2"], atol=1e-6, rtol=1e-8))


class Part:
    def __init__(self, path):
        from .. import _watcad_native

        self.path = Path(path).resolve()
        self.context = _watcad_native.MeasureContext()
        self.history, _ = partfile.load_history(
            self.path, evaluator=lambda doc: evaluate(doc, measure_context=self.context))
        self._index()

    @classmethod
    def from_history(cls, history):
        """Capture a committed generation without touching disk or replaying CAD.

        Native handles remain in the modeling process. Display-independent
        PartBody metadata in the validated snapshot is enough for setup.
        """
        part = cls.__new__(cls)
        part.context = None
        part.path = history.session.path
        part.history = copy(history)
        part.history.session = deepcopy(history.session)
        part.history.document = history.document.clone()
        part.history.undo_stack, part.history.redo_stack = [], []
        part._index()
        return part

    def _index(self):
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
        self._by_key = {f.key: f for f in self.faces if f.key}

    @cached_property
    def _geometry_key(self):
        """Identify this PartBody snapshot, including the numbering used by mesh face tags.

        The kernel's fixed tessellation here is only a fingerprint. It comes from
        the complete PartBody snapshot before visibility, color or rendering. The
        analysis mesh is generated separately on the worker's native BRep.
        """
        body = self.snapshot["bodies"][0]
        digest = sha256(self.snapshot["kernel_commit"].encode())
        for field, dtype in (("points", "<f8"), ("triangles", "<i8"), ("triangle_face_ids", "<i8")):
            array = np.ascontiguousarray(body["mesh"][field], dtype=dtype)
            digest.update(str(array.shape).encode())
            digest.update(array)
        digest.update(_digest([(f.index, f.key, f.kind) for f in self.faces]).encode())
        return digest.hexdigest()

    @property
    def source(self):
        s = self.history.session
        return dict(name=self.path.name if self.path else self.history.document.name,
                    document_id=s.document_id, model_revision=s.model_revision,
                    save_revision=s.save_revision)

    def resolve_face(self, saved, label="Face"):
        if saved is not None:
            current = self._by_key.get(face_key(saved))
            if current is not None and current.kind == saved["kind"]:
                return current
        raise ValueError(f"{label} is missing, split, ambiguous or changed type. Reselect the face.")

    def refresh_face_record(self, saved):
        """Refresh comparison data without dropping an unresolved identity."""
        try:
            return self.resolve_face(saved).record()
        except ValueError:
            return saved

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
        changes, groups = [], {}
        for name, labels in record["groups"].items():
            if not isinstance(labels, list) or not labels:
                raise ValueError(f"Select at least one face for '{name}'.")
            group = []
            for label in labels:
                saved = record["faces"].get(label)
                current = self.resolve_face(saved, f"{name} / {label}")
                if changed(current, saved):
                    changes.append(dict(group=name, face=label, before=saved, after=current.record()))
                group.append(current)
            groups[name] = self._checked_group(name, group)
        self.groups.update(groups)
        return changes


def load_part(path):
    return Part(path)
