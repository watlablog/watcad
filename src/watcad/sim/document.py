"""Editable simulation definitions, independent of Qt, solving and file storage.

The undo stack owns definitions only. Meshes are shared by geometry and mesh
settings. Results retain the exact inputs of the last successful run of each
study, even after later edits, a failed solve, or a broken Part link.
"""
from __future__ import annotations

from copy import copy, deepcopy
from hashlib import sha256
import json
from uuid import UUID, uuid4

import numpy as np

from .. import materials
from .part import Part, changed, face_key
from .study import StaticStudy, _condition

_SECTIONS = ("restraints", "loads")
_META = {"id", "name", "visible"}


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _geometry(part):
    """Identify the final material, including the numbering used by mesh face tags.

    The kernel's fixed tessellation here is only a fingerprint. It comes from
    the complete PartBody snapshot before visibility, color or rendering. The
    analysis mesh is generated separately on the worker's native BRep.
    """
    body = part.snapshot["bodies"][0]
    digest = sha256(part.snapshot["kernel_commit"].encode())
    for field, dtype in (("points", "<f8"), ("triangles", "<i8"), ("triangle_face_ids", "<i8")):
        array = np.ascontiguousarray(body["mesh"][field], dtype=dtype)
        digest.update(str(array.shape).encode())
        digest.update(array)
    digest.update(_digest([(f.index, f.key, f.kind) for f in part.faces]).encode())
    return digest.hexdigest()


def mesh_key(shape, size_mm, order=2):
    """Stable across Save As and recreation in the isolated compute worker."""
    return _digest((shape, float(size_mm), order))


def _name(items, base):
    names = {item["name"].casefold() for item in items}
    i = 1
    while f"{base}.{i}".casefold() in names:
        i += 1
    return f"{base}.{i}"


def _lookup(items, uid):
    for item in items:
        if item["id"] == uid:
            return item
    raise ValueError(f"Unknown reference: {uid}.")


def _material(case):
    value = case["material"]
    return None if value == "from_part" else materials.from_record(value)


def _properties(material):
    if material is not None:
        return material.density, material.young_modulus_gpa, material.poisson_ratio


def _selections(cases, groups):
    """Yield each stored selection once, including groups shared across cases."""
    for group in groups:
        yield group["name"], group["faces"]
    for case in cases:
        for entry in case["restraints"] + case["loads"]:
            if isinstance(entry.get("faces"), list):
                yield f"{case['name']} / {entry['name']}", entry["faces"]


def _check_faces(records):
    if not isinstance(records, list) or not records:
        raise ValueError("Select at least one PartBody face.")
    if len({face_key(f) for f in records}) != len(records):
        raise ValueError("A face selection contains duplicates.")


def _validate(cases, groups, active_id):
    """Validate a definition without resolving any external references."""
    ids = set()

    def register(item, names=None):
        uid, name = item["id"], item["name"]
        if not isinstance(uid, str) or not uid.strip() or uid in ids:
            raise ValueError("Missing or duplicate simulation identifier.")
        ids.add(uid)
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            raise ValueError("Give each item a name.")
        if names is not None:
            normalized = name.strip().casefold()
            if normalized in names:
                raise ValueError(f"Duplicate name: {name}.")
            names.add(normalized)

    if not isinstance(cases, list) or not isinstance(groups, list):
        raise ValueError("Expected lists of studies and face groups.")
    group_names, case_names = set(), set()
    for group in groups:
        register(group, group_names)
        _check_faces(group["faces"])
    for case in cases:
        register(case, case_names)
        _material(case)
        mesh = case["mesh"]
        if set(mesh) != {"size_mm", "order"}:
            raise ValueError("Provide a mesh size and order.")
        StaticStudy._mesh_size(**mesh)
        for section in _SECTIONS:
            if not isinstance(case[section], list):
                raise ValueError(f"Invalid {section} list.")
            for condition in case[section]:
                register(condition)
                if type(condition["visible"]) is not bool:
                    raise ValueError("Condition visibility must be true or false.")
                item = {k: v for k, v in condition.items() if k not in _META}
                if item["type"] != "gravity":
                    if isinstance(item["faces"], str):
                        _lookup(groups, item["faces"])
                    else:
                        _check_faces(item["faces"])
                        item["faces"] = "selection"
                _condition(item, section == "restraints")
    if active_id is not None:
        _lookup(cases, active_id)
    elif cases:
        raise ValueError("Choose the active study.")


def _inputs(case, groups):
    """Normalize physical inputs, omitting display and tree properties."""
    values = []
    for section in _SECTIONS:
        for condition in case[section]:
            item = {k: v for k, v in condition.items() if k not in _META}
            if "faces" in item:
                selected = item["faces"]
                if isinstance(selected, str):
                    selected = _lookup(groups, selected)["faces"]
                item["faces"] = sorted((face_key(f), f["kind"]) for f in selected)
            values.append(item)
    return values


class SimulationDocument:
    """One referenced Part, any number of independent linear static studies."""

    def __init__(self, history=None):
        self.path = self.stamp = self.document_id = self.save_revision = None
        self.source = {}
        self.part = None
        self.empty_body = False
        self._reference = None
        self.cases, self.groups = [], []
        self.active_id = None
        self.view = {}
        self.meshes, self.results, self.errors = {}, {}, {}
        self._undo, self._redo = [], []
        self._generation = 0
        if history is not None:
            self.bind(history)
        self._current = self._state()
        self.mark_saved()

    @property
    def active(self):
        return _lookup(self.cases, self.active_id) if self.active_id is not None else None

    def _state(self):
        return deepcopy((self.cases, self.groups, self.active_id))

    @property
    def dirty(self):
        return (self._generation != self._saved_generation
                or (self.cases, self.groups) != self._saved[:2])

    def mark_saved(self):
        self._saved = self._state()
        self._saved_generation = self._generation

    def computed(self):
        self._generation += 1

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def _accept(self, state):
        # Keep diagnostics on unrelated studies, including when the edit
        # involved a shared face group. Result freshness is computed separately.
        def inputs(snapshot):
            cases, groups = snapshot[:2]
            return {c["id"]: (c["material"], c["mesh"], _inputs(c, groups))
                    for c in cases if c["id"] in self.errors}

        old, new = inputs(self._current), inputs(state)
        for uid in list(self.errors):
            if old.get(uid) != new.get(uid):
                del self.errors[uid]
        self._current = state

    def commit(self):
        """Accept direct edits as one transaction or restore the last valid definitions."""
        try:
            _validate(self.cases, self.groups, self.active_id)
        except (KeyError, TypeError, AttributeError, OverflowError, ValueError) as exc:
            self.cases, self.groups, self.active_id = deepcopy(self._current)
            raise ValueError(f"Invalid simulation edit. {exc}") from exc
        state = self._state()
        if state[:2] == self._current[:2]:
            self._current = state
            return False
        self._undo.append(self._current)
        self._redo.clear()
        self._accept(state)
        return True

    def _restore(self, source, target):
        if not source:
            return False
        target.append(self._current)
        self._accept(source.pop())
        self.cases, self.groups, self.active_id = deepcopy(self._current)
        return True

    def undo(self):
        return self._restore(self._undo, self._redo)

    def redo(self):
        return self._restore(self._redo, self._undo)

    def add_case(self, copy_id=None):
        if copy_id is None:
            case = dict(material="from_part", mesh=dict(size_mm=5., order=2), restraints=[], loads=[])
        else:
            case = deepcopy(_lookup(self.cases, copy_id))
            for item in case["restraints"] + case["loads"]:
                item["id"] = str(uuid4())
        case.update(id=str(uuid4()), name=_name(self.cases, "Static Analysis"))
        self.cases.append(case)
        self.active_id = case["id"]
        self.commit()
        return case

    def delete_case(self, uid):
        case = _lookup(self.cases, uid)
        index = self.cases.index(case)
        self.cases.remove(case)
        if self.active_id == uid:
            self.active_id = self.cases[min(index, len(self.cases) - 1)]["id"] if self.cases else None
        self.commit()

    def bind(self, history, *, relink=False):
        """Update the Part generation. Keep unresolved references editable."""
        if history is None:
            self.empty_body = False
            self.part = None
            return ["Reference Part is missing. Relink it to continue."]
        session = history.session
        if self.source and session.document_id != self.source["document_id"] and not relink:
            raise ValueError("This is a different Part. Use Relink to change the reference.")
        metrics = history.snapshot["bodies"][0]["metrics"]
        if self.source and (not metrics or not metrics["valid"] or not metrics["solid_count"]):
            # Deleting the last Pad must not prevent a paired save or destroy
            # the last solution. Only the Part workbench can restore the solid.
            self.empty_body = True
            self.part = None
            self._reference = None
            self.source.update(model_revision=session.model_revision, save_revision=session.save_revision,
                               name=session.path.name if session.path else history.document.name)
            if relink:
                self.computed()
            return ["PartBody has no valid solid. Restore it in Part Design before computing."]
        candidate = Part.from_history(history)
        self.empty_body = False
        shape = _geometry(candidate)
        previous = self.part
        # A material edit does not advance model_revision. Conversely a change
        # to another Body can advance it without changing any simulation input.
        # Keep this small comparison available even before loading result arrays.
        before = self._reference
        self._reference = dict(geometry=shape, material=_digest(_properties(candidate.material)))
        shape_changed = before is not None and before["geometry"] != shape
        material_changed = before is not None and before["material"] != self._reference["material"]
        if relink and (self.source != candidate.source or previous is None or previous.path != candidate.path):
            self._generation += 1
        if shape_changed or (before is None and self.source != candidate.source):
            self.errors.clear()
        self.part, self.source = candidate, candidate.source
        notices = []
        if material_changed:
            inherited = []
            for case in self.cases:
                if case["material"] == "from_part":
                    self.errors.pop(case["id"], None)
                    inherited.append(case["name"])
            if inherited:
                notices.append("Part material properties changed. Check " + ", ".join(inherited) + ".")
        if previous is not None and not shape_changed and not relink:
            return notices
        count = len(notices)
        for name, records in _selections(self.cases, self.groups):
            for saved in records:
                try:
                    face = self.part.resolve_face(saved, name)
                except ValueError as exc:
                    notices.append(str(exc))
                    continue
                if previous is not None:
                    saved = previous.refresh_face_record(saved)
                if changed(face, saved):
                    center = lambda xyz: "(" + ", ".join(f"{x:.5g}" for x in xyz) + ")"
                    notices.append(f"{name}: {face.label} changed. Area {saved['area_mm2']:.5g} → "
                                   f"{face.area_mm2:.5g} mm², center {center(saved['center_mm'])} → "
                                   f"{center(face.center_mm)} mm. Check the selection.")
        if shape_changed and self.cases and len(notices) == count:
            notices.append("PartBody geometry changed. Check the mesh and results.")
        return list(dict.fromkeys(notices))

    def _faces(self, faces):
        if self.part is None:
            raise ValueError("Relink the missing Part first.")
        if isinstance(faces, str):
            faces = _lookup(self.groups, faces)["faces"]
        _check_faces(faces)
        return tuple(self.part.resolve_face(f) for f in faces)

    def indices(self, faces):
        return [f.index for f in self._faces(faces)]

    def mesh_key(self, case):
        if self.part is None:
            raise ValueError("Relink the missing Part first.")
        return mesh_key(self._reference["geometry"], **case["mesh"])

    def matches_shape(self, result):
        """Compare the current CAD with the mesh using the original sizing settings."""
        if self.part is None or "mesh" not in result.study:
            return False
        settings = result.study["mesh"]
        return (isinstance(settings, dict) and type(settings.get("size_mm")) in (int, float)
                and settings.get("order", 2) == 2
                and mesh_key(self._reference["geometry"], settings["size_mm"], settings.get("order", 2))
                == result.metrics.get("mesh_key"))

    def saved_mesh_key(self, case):
        """Return only a matching cached mesh, even if the Part is offline."""
        if self._reference is None:
            return None
        key = mesh_key(self._reference["geometry"], **case["mesh"])
        return key if key in self.meshes else None

    def result_key(self, case):
        mesh = self.mesh_key(case)
        material = _material(case) or self.part.material
        return _digest((mesh, _properties(material), _inputs(case, self.groups)))

    def status(self, case):
        if self.part is None:
            return "Empty PartBody" if self.empty_body else "Missing Part"
        uid = case["id"]
        if self.errors.get(uid):
            return "Error"
        try:
            for entry in case["restraints"] + case["loads"]:
                if "faces" in entry:
                    self.indices(entry["faces"])
        except ValueError:
            return "Needs selection"
        if _material(case) is None and self.part.material is None:
            return "Needs material"
        if not case["restraints"]:
            return "Needs restraints"
        if uid in self.results:
            if self.results[uid].metrics.get("result_key") == self.result_key(case):
                return "Up to date"
            return "Out of date"
        return "Meshed" if self.mesh_key(case) in self.meshes else "Ready"

    def to_dict(self):
        """Definitions only. Persist large arrays separately, once per mesh."""
        data = deepcopy(dict(version=1, source=self.source, cases=self.cases, groups=self.groups,
                             active_id=self.active_id, view=self.view))
        if self._reference is not None:
            data["reference"] = self._reference.copy()
        if self.part is not None:
            # The next open compares against this Part generation, not the
            # initial pick. Never rewrite the undo stack or the solved study.
            for _, records in _selections(data["cases"], data["groups"]):
                for i, record in enumerate(records):
                    records[i] = self.part.refresh_face_record(record)
        return data

    @classmethod
    def from_dict(cls, data):
        doc = cls()
        try:
            if type(data["version"]) is not int or data["version"] != 1:
                raise ValueError("Unsupported simulation format.")
            doc.source = deepcopy(data["source"])
            if not isinstance(doc.source["name"], str) or not doc.source["name"].strip():
                raise ValueError("Missing Part name.")
            for field in ("document_id", "model_revision", "save_revision"):
                if field != "save_revision" or doc.source[field] is not None:
                    UUID(doc.source[field])
            if "reference" in data:
                ref = data["reference"]
                if (not isinstance(ref, dict) or set(ref) != {"geometry", "material"}
                        or any(not isinstance(v, str) or len(v) != 64 or
                               any(c not in "0123456789abcdef" for c in v) for v in ref.values())):
                    raise ValueError("Invalid reference Part fingerprint.")
                doc._reference = ref.copy()
            doc.cases, doc.groups = deepcopy((data["cases"], data["groups"]))
            doc.view = deepcopy(data["view"])
            if not isinstance(doc.view, dict):
                raise ValueError("Invalid simulation view.")
            doc.active_id = data["active_id"]
            _validate(doc.cases, doc.groups, doc.active_id)
        except (AttributeError, KeyError, TypeError, OverflowError, ValueError) as exc:
            raise ValueError(f"Invalid simulation document. {exc}") from exc
        doc._current = doc._state()
        doc.mark_saved()
        return doc

    def study(self, case):
        """Produce a standalone Step 1 study with only the groups it uses."""
        if self.part is None:
            raise ValueError("Relink the missing Part first.")
        study = StaticStudy(self.part, case["name"], material=_material(case))
        study.set_mesh(**case["mesh"])
        study.groups = {}
        reserved = {group["name"] for group in self.groups}
        serial = 0
        for section in _SECTIONS:
            for condition in case[section]:
                item = {k: deepcopy(v) for k, v in condition.items() if k not in _META}
                if "faces" in item:
                    selected = item["faces"]
                    if isinstance(selected, str):
                        name = _lookup(self.groups, selected)["name"]
                    else:
                        serial += 1
                        while f"Faces.{serial}" in reserved:
                            serial += 1
                        name = f"Faces.{serial}"
                    study.groups[name] = self._faces(selected)
                    item["faces"] = name
                getattr(study, section).append(_condition(item, section == "restraints"))
        return study

    def import_study(self, record):
        """Import one Step 1 JSON study. Never replace another study's face group."""
        if self.part is None:
            raise ValueError("Relink the missing Part first.")
        # Step 1 publishes its named groups on the Part. Resolve on a separate
        # namespace so an invalid import cannot partially change this document.
        candidate = copy(self.part)
        candidate.groups = {}
        study = StaticStudy.from_dict(candidate, record)
        names = {}
        groups = list(self.groups)
        for name, group in study.groups.items():
            faces = [face.record() for face in group]
            match = next((g for g in groups if g["name"].strip().casefold() == name.strip().casefold()), None)
            if match and [face_key(s) for s in match["faces"]] == [f.key for f in group]:
                names[name] = match["id"]
            else:
                names[name] = str(uuid4())
                groups.append(dict(id=names[name], name=_name(groups, name) if match else name, faces=faces))
        name = study.name
        if any(c["name"].strip().casefold() == name.strip().casefold() for c in self.cases):
            name = _name(self.cases, name)
        case = dict(id=str(uuid4()), name=name, mesh=dict(size_mm=study.size_mm, order=2),
                    material=materials.to_record(study.material) if study.material else "from_part")
        for section in _SECTIONS:
            case[section] = []
            for i, entry in enumerate(getattr(study, section), 1):
                item = dict(entry, id=str(uuid4()), name=f"{entry['type'].title()}.{i}", visible=True)
                if "faces" in item:
                    item["faces"] = names[item["faces"]]
                case[section].append(item)
        self.groups = groups
        self.cases.append(case)
        self.active_id = case["id"]
        self.commit()
        return case
