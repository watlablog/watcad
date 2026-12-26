"""Versioned analysis input and the public, unit-explicit Python API."""
from __future__ import annotations

import json
from math import isfinite
from pathlib import Path

from .. import materials
from .mesh_api import MeshSpecification
from . import specification, traction
from .part import Face

RESTRAINTS = ("clamp", "displacement", "vertex_displacement")
FIELDS = {
    "vertex_displacement": "vector_mm", "traction": "vector_MPa",
    "clamp": None, "displacement": "vector_mm", "force": "vector_N",
    "pressure": "pressure_MPa", "gravity": "vector_m_s2",
}


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                          encoding="utf-8")


def _number(value):
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError("Expected a finite number in the indicated units.")
    return float(value)


def resolve_vertex(part, ref):
    """Resolve only model vertices. Derived circle points need not be mesh nodes."""
    index = specification.resolve(part, ref)
    if ref["kind"] != "point" or part.snapshot["point_sources"][index][0] != "point":
        raise ValueError("Select a real PartBody vertex.")
    return part.snapshot["mesh"]["corner_points"][index]


def vertex_target(part, vertex):
    if isinstance(vertex, (tuple, list)):
        import numpy as np
        xyz = np.asarray(vertex, dtype=float)
        if xyz.shape != (3,) or not np.isfinite(xyz).all():
            raise ValueError("Specify XYZ coordinates in mm.")
        matches = [i for i, p in enumerate(part.snapshot["mesh"]["corner_points"])
                   if part.snapshot["point_body_ids"][i] == 0 and
                   part.snapshot["point_sources"][i][0] == "point" and np.linalg.norm(p - xyz) <= 1e-7]
        if len(matches) != 1:
            raise ValueError("Coordinates must match one unique PartBody vertex.")
        vertex = matches[0]
    ref = (specification.target(part, "point", vertex) if type(vertex) is int
           else specification.select(part, vertex, default="point"))
    resolve_vertex(part, ref)
    return ref


def _condition(item, restraint):
    kind = item["type"]
    if kind not in FIELDS or (kind in RESTRAINTS) != restraint:
        raise ValueError(f"Invalid condition type or section: {kind}.")
    value = {"type": kind}
    if kind == "vertex_displacement":
        ref = item["vertex"]
        if (not isinstance(ref, dict) or set(ref) != {"kind", "key"} or ref["kind"] != "point"
                or not isinstance(ref["key"], list) or len(ref["key"]) != 4
                or ref["key"][:3] != ["point", 0, "point"]
                or not isinstance(ref["key"][3], list) or len(ref["key"][3]) < 3
                or any(not isinstance(pair, list) or len(pair) != 2 or
                       any(type(v) is not int or v < 1 for v in pair) for pair in ref["key"][3])):
            raise ValueError("Expected a PartBody vertex reference.")
        value["vertex"] = ref
    elif kind != "gravity":
        if not isinstance(item["faces"], str) or not item["faces"].strip():
            raise ValueError(f"{kind} needs a face group name.")
        value["faces"] = item["faces"]
    field = FIELDS[kind]
    if kind == "traction":
        value[field] = traction.validate(item[field])
    elif kind == "pressure":
        value[field] = _number(item[field])
    elif field:
        vector = item[field]
        if not isinstance(vector, (list, tuple)) or len(vector) != 3:
            raise ValueError(f"{field} needs three global XYZ components.")
        value[field] = [None if v is None and restraint else _number(v) for v in vector]
        if all(v is None for v in value[field]):
            raise ValueError("Specify at least one displacement component.")
    if set(item) != set(value):
        raise ValueError(f"Unknown {kind} fields: {set(item) - set(value)}.")
    return value


class StaticStudy:
    def __init__(self, part, name="Static Study.1", *, material=None):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Give the study a name.")
        self.part, self.name = part, name
        self.material = material
        self.mesh = MeshSpecification(self)
        self.restraints = []
        self.loads = []
        self.changes = []
        self.groups = dict(part.groups)

    @staticmethod
    def _mesh_size(size_mm, order=2):
        size = _number(size_mm)
        if size <= 0 or type(order) is not int or order not in (1, 2):
            raise ValueError("Use a positive mesh size in mm and order 1 or 2.")
        return size

    @property
    def size_mm(self):
        return self.mesh.settings["size_mm"]

    @size_mm.setter
    def size_mm(self, value):
        self.mesh.set_global(size_mm=value)

    def set_mesh(self, size_mm, order=2):
        self.mesh.set_global(size_mm=self._mesh_size(size_mm, order), order=order,
                             geometry="straight" if order == 1 else self.mesh.settings["geometry"])

    def convergence(self, specification, divisions, region,
                    quantities=("von_mises", "displacement", "reaction"),
                    max_dofs=180_000, tolerance=None, *, progress=print):
        from .convergence import convergence
        return convergence(self, specification, divisions, region, quantities, max_dofs, tolerance,
                           progress=progress)

    def sweep(self, parameter, values, *, specification=None, evaluate=None, max_dofs=180_000,
              tolerance=None, progress=print):
        """Run independent mesh levels and compare optional evaluate(result) measurements.

        Use global_size, absolute_sag, growth_rate or element_order globally.
        For local_size, local_sag, edge_distribution and hole_distribution,
        specify the name of an enabled local rule via specification=.
        """
        from .convergence import sweep
        return sweep(self, parameter, values, specification=specification, evaluate=evaluate,
                     max_dofs=max_dofs, tolerance=tolerance, progress=progress)

    def _name(self, faces):
        if isinstance(faces, str):
            if faces not in self.groups:
                self.groups[faces] = self.part.face_group(faces)
            return faces
        faces = (faces,) if isinstance(faces, Face) else tuple(faces)
        for name, group in self.part.groups.items():
            if len(group) == len(faces) and all(a is b for a, b in zip(group, faces)):
                if name not in self.groups or self.groups[name] == group:
                    self.groups[name] = group
                    return name
        i = 1
        while f"Faces.{i}" in self.part.groups or f"Faces.{i}" in self.groups:
            i += 1
        name = self.part.define_group(f"Faces.{i}", faces)
        self.groups[name] = faces
        return name

    def clamp(self, faces):
        self.restraints.append(dict(type="clamp", faces=self._name(faces)))

    def displacement(self, faces, vector_mm):
        self.restraints.append(dict(type="displacement", faces=self._name(faces), vector_mm=list(vector_mm)))

    def vertex_displacement(self, vertex, vector_mm):
        """Prescribe components at a CAD point (zero-based index, P1 label or XYZ in mm)."""
        self.restraints.append(_condition(dict(type="vertex_displacement",
                                               vertex=vertex_target(self.part, vertex),
                                               vector_mm=list(vector_mm)), True))

    def traction(self, faces, vector_MPa):
        """Global XYZ load density. Components may depend on x,y,z (mm) and nx,ny,nz."""
        self.loads.append(dict(type="traction", faces=self._name(faces),
                               vector_MPa=traction.validate(vector_MPa)))

    def force(self, faces, vector_N):
        self.loads.append(dict(type="force", faces=self._name(faces), vector_N=list(vector_N)))

    def pressure(self, faces, pressure_MPa):
        self.loads.append(dict(type="pressure", faces=self._name(faces), pressure_MPa=pressure_MPa))

    def gravity(self, vector_m_s2=(0, 0, -9.80665)):
        self.loads.append(dict(type="gravity", vector_m_s2=list(vector_m_s2)))

    def to_dict(self):
        part = self.part
        material = "from_part" if self.material is None else materials.to_record(self.material)
        extended = any(c["type"] in ("traction", "vertex_displacement") for c in self.loads + self.restraints)
        return dict(version=3 if extended else 2, type="linear_static", source=part.source, name=self.name,
                    material=material, mesh=self.mesh.settings,
                    faces={f.label: f.record() for f in part.faces},
                    groups={k: [f.label for f in faces] for k, faces in self.groups.items()},
                    restraints=[_condition(c, True) for c in self.restraints],
                    loads=[_condition(c, False) for c in self.loads])

    def save(self, path):
        path = Path(path)
        if path.suffix.lower() in (".watpart", ".watproduct", ".watsim") or (
                self.part.path and path.exists() and path.samefile(self.part.path)):
            raise ValueError("Choose a JSON path for the study. CAD documents must be preserved.")
        write_json(path, self.to_dict())

    @classmethod
    def from_dict(cls, part, record):
        try:
            if type(record["version"]) is not int or record["version"] not in (1, 2, 3) or record["type"] != "linear_static":
                raise ValueError("Expected a version 1, 2 or 3 linear_static study.")
            if (not isinstance(record["groups"], dict) or not isinstance(record["faces"], dict)
                    or not all(isinstance(record[key], list) for key in ("restraints", "loads"))):
                raise ValueError("Provide face and group dictionaries and lists of restraints and loads.")
            raw = record["material"]
            material = None if raw == "from_part" else (
                materials.preset(raw) if isinstance(raw, str) else materials.from_record(raw))
            study = cls(part, record["name"], material=material)
            settings = record["mesh"]
            if record["version"] == 1:
                if settings.get("order", 2) != 2:
                    raise ValueError("Legacy studies require parabolic elements.")
                settings = specification.legacy(cls._mesh_size(**settings))
            if record["source"]["document_id"] != part.source["document_id"]:
                raise ValueError("This study belongs to a different Part. Run sim inspect again.")
            study.mesh.replace(settings)
            study.restraints = [_condition(c, True) for c in record["restraints"]]
            study.loads = [_condition(c, False) for c in record["loads"]]
            for item in study.restraints + study.loads:
                if "vertex" in item:
                    resolve_vertex(part, item["vertex"])
                if "faces" in item and item["faces"] not in record["groups"]:
                    raise ValueError(f"Missing face group '{item['faces']}'.")
            study.changes = part.resolve(record)
            study.groups = {k: part.face_group(k) for k in record["groups"]}
            return study
        except (AttributeError, TypeError, KeyError, OverflowError) as exc:
            raise ValueError(f"Invalid study field: {exc}") from exc

    @classmethod
    def load(cls, part, path):
        return cls.from_dict(part, json.loads(Path(path).read_text(encoding="utf-8")))

    def conditions(self):
        result = []
        for c in self.restraints + self.loads:
            data = dict(c)
            if "vertex" in c:
                data["point_mm"] = resolve_vertex(self.part, c["vertex"])
            if "faces" in c:
                if c["faces"] not in self.groups:
                    raise ValueError(f"Missing face group '{c['faces']}'.")
                data["faces"] = [face.index for face in self.groups[c["faces"]]]
            result.append(data)
        return result

    def solve(self, *, progress=print):
        from .run import solve
        if self.part.path is None or self.part.history.dirty:
            raise ValueError("Save the Part before running a file-based study, or compute the current "
                             "Part in the Simulation workbench.")
        return solve(self, progress=progress)
