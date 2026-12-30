"""Read-only analysis records and opt-in numerical snapshots for user scripts.

Only the modeling process resolves CAD references. A worker gets a copy of the
requested solution fields, never a live history, a database or solver handles.
"""
from copy import copy, deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType

import numpy as np

from ..sim.document import _material
from ..sim.evaluations import evaluate
from ..sim.result import Result, _check
from ..sim.storage import _Arrays, _MAX_ARRAY, _MAX_DATASET, _solution_fields
from ..sim.study import FIELDS, resolve_vertex

_LOCAL_FIELDS = ("name", "type", "id", "enabled", "size_mm", "sag_mm", "divisions", "priority",
                 "axial_size_mm", "distance_mm", "growth", "level")


def _current(doc, history):
    """Part Design can advance while the Simulation workbench is inactive."""
    if history is None:
        return doc
    if (doc.part is not None and doc.part.snapshot is history.snapshot
            and doc.part.material == history.document.material
            and doc.source["document_id"] == history.session.document_id):
        return doc
    view = copy(doc)
    # bind() can update these dictionaries in place. Keep the user's pending
    # workbench notifications, diagnostic state and undo history unchanged.
    view.errors, view.mesh_errors, view.source = doc.errors.copy(), doc.mesh_errors.copy(), doc.source.copy()
    if view.source and history.session.document_id != view.source["document_id"]:
        view.bind(None)
    else:
        view.bind(history)
    return view


def _ref(kind, uid):
    return {"$ref": f"{kind}:{uid}"}


def _refs(kind, items):
    return [_ref(kind, item["id"]) for item in items]


def _material_record(doc, case):
    material = _material(case) or (doc.part and doc.part.material)
    if material is None:
        return {"$error": "No material is assigned to this study. Check the Part or set an override."}
    return dict(name=material.name, density_kg_m3=material.density,
                young_modulus_mpa=1000. * material.young_modulus_gpa,
                poisson_ratio=material.poisson_ratio)


def _faces(doc, selected):
    try:
        return [dict(face.record(), name=face.label) for face in doc._faces(selected)]
    except ValueError as exc:
        return {"$error": str(exc)}


def _condition(doc, item):
    data = dict(id=item["id"], name=item["name"], type=item["type"])
    field = FIELDS[item["type"]]
    if field:
        value = item[field]
        if field in ("vector_N", "vector_m_s2"):
            data[field] = {"$array": list(value)}
        else:
            # Keep free displacement components as None and traction expressions as text.
            data[field] = deepcopy(value)
    if "faces" in item:
        faces = item["faces"]
        data["face_group"] = _ref("facegroup", faces) if isinstance(faces, str) else None
        data["faces"] = _faces(doc, faces)
    if "vertex" in item:
        try:
            data["point_mm"] = {"$array": list(resolve_vertex(doc.part, item["vertex"]))}
        except ValueError as exc:
            data["point_mm"] = {"$error": str(exc)}
    return data


def _unavailable(case, status):
    hint = "Relink the Part first." if status == "Missing Part" else "Check the setup and run the study."
    return f"{case['name']} has no current result ({status}). {hint}"


def _summary(metrics):
    # Recomputing the same setup leaves result_key unchanged.
    stamp = metrics.get("created") or (metrics.get("assembly_s"), metrics.get("solve_s"))
    summary = {"$revision": f"{metrics['result_key']}:{stamp}"}
    for name in ("max_displacement_mm", "max_von_mises_mpa", "dofs", "elements", "nodes"):
        if type(metrics.get(name)) in (float, int):
            summary[name] = metrics[name]
    for name in ("reaction_N", "force_N", "reaction_moment_Nmm", "force_moment_Nmm"):
        if name in metrics:
            summary[name] = {"$array": list(metrics[name])}
    return summary


def simulation_records(doc, history=None):
    """Collect metadata without decompressing any solution or mesh arrays."""
    doc = _current(doc, history)
    records = {"sim": dict(name=doc.path.name if doc.path else "Simulation", kind="Simulation",
                           studies=_refs("case", doc.cases), meshes=_refs("spec", doc.specs),
                           face_groups=_refs("facegroup", doc.groups),
                           active_study=_ref("case", doc.active_id) if doc.active_id else None)}
    for group in doc.groups:
        records["facegroup:" + group["id"]] = dict(id=group["id"], name=group["name"],
                                                  faces=_faces(doc, group["faces"]))
    for spec in doc.specs:
        settings = spec["settings"]
        # Local rule records can carry extra properties. Expose their validated
        # numeric controls and target kinds only, without internal topology keys.
        local = [dict({k: rule[k] for k in _LOCAL_FIELDS if k in rule},
                      targets=[t["kind"] for t in rule["targets"]]) for rule in settings["local"]]
        records["spec:" + spec["id"]] = dict(settings, id=spec["id"], name=spec["name"],
                                              local=local, status=doc.mesh_status(spec["id"]))
    for case in doc.cases:
        uid, status = case["id"], doc.status(case)
        study = dict(id=uid, name=case["name"], status=status, material=_material_record(doc, case),
                     mesh=_ref("spec", case["mesh_id"]), loads=_refs("load", case["loads"]),
                     restraints=_refs("restraint", case["restraints"]), probes=[], paths=[])
        records["case:" + uid] = study
        for kind in ("load", "restraint"):
            for item in case[kind + "s"]:
                records[kind + ":" + item["id"]] = _condition(doc, item)

        result = {"name": f"{case['name']} Results", "$case": uid}
        records["results:" + uid] = result
        if status == "Up to date":
            study["result"] = _ref("results", uid)
            result.update(_summary(doc.results[uid].metrics), probes=study["probes"], paths=study["paths"])
        else:
            reason = _unavailable(case, status)
            study["result"] = {"$error": reason}
            result["$error"] = reason
        for item in case["evaluations"]:
            kind = item["type"]
            study[kind + "s"].append(_ref(kind, item["id"]))
            records[kind + ":" + item["id"]] = {**deepcopy(item), "$evaluation": deepcopy(item),
                                                 "$case": uid}
    return records


def selected_results(doc, case_ids, history=None):
    """Select only requested, still-current solutions before background export."""
    doc = _current(doc, history)
    cases = {case["id"]: case for case in doc.cases}
    selected = {}
    for uid in case_ids:
        if uid not in cases:
            raise ValueError("The selected study no longer exists.")
        status = doc.status(cases[uid])
        if status != "Up to date":
            raise ValueError(_unavailable(cases[uid], status))
        selected[uid] = doc.results[uid]
    return selected


def _write_array(path, value, shared, mesh_key, order):
    """Share only identical geometry from this run, never solution fields."""
    key = None
    if shared is not None and mesh_key and path.stem in ("triangles", "tetra4", "tetra10", "nodes"):
        signature = sha256(np.ascontiguousarray(value)).digest()
        key = mesh_key, order, path.stem, value.shape, value.dtype.str, signature
        if key in shared:
            try:
                path.hardlink_to(shared[key])
                return
            except OSError:
                # Some temporary filesystems have no hard-link support.
                pass
    with path.open("xb") as stream:
        np.save(stream, value, allow_pickle=False)
    if key is not None:
        shared[key] = path


def export_result(result, directory, cancelled, *, shared=None):
    """Write fixed-name NPYs for read-only mapping. Publish metadata last."""
    directory = Path(directory)

    def check_stop():
        if cancelled():
            raise InterruptedError("Result export stopped.")

    check_stop()
    mesh, fields = result.mesh, result.arrays
    # Lazy SQLite readers cache decompressed data and drop their DB handles.
    # Keep the worker's cache local, even if the GUI opens Results concurrently.
    if isinstance(mesh, _Arrays):
        mesh = copy(mesh)
    if isinstance(fields, _Arrays):
        fields = copy(fields)
        fields._mesh = mesh
    order = mesh["quality"].get("order", 2)
    material = result.metrics["material"]
    info = dict(order=order, corners=len(mesh["points"]),
                material={k: material[k] for k in ("young_modulus_gpa", "poisson_ratio")})
    total = 0
    for name in ["triangles", *sorted(_solution_fields(info))]:
        check_stop()
        value = mesh[name] if name == "triangles" else fields[name]
        total += value.nbytes
        if value.nbytes > _MAX_ARRAY or total > _MAX_DATASET:
            raise ValueError("The selected solution exceeds the script transfer size limit.")
        check_stop()
        _write_array(directory / f"{name}.npy", value, shared, result.metrics.get("mesh_key"), order)
    check_stop()
    with (directory / "result.json").open("x", encoding="utf-8") as stream:
        json.dump(info, stream, allow_nan=False)


class NumericalResult:
    """Worker-side numerical view. Positions and displacements in mm, stress in MPa."""

    def __init__(self, directory):
        directory = Path(directory)
        info = json.loads((directory / "result.json").read_text(encoding="utf-8"))

        def load(name):
            return np.load(directory / f"{name}.npy", mmap_mode="r", allow_pickle=False)

        if info["order"] not in (1, 2):
            raise ValueError("Unsupported element order.")
        fields = {key: load(key) for key in _solution_fields(info)}
        corners = info["corners"]
        n = len(fields["nodes"])
        tet, width = ("tetra4", 4) if info["order"] == 1 else ("tetra10", 10)
        count = len(fields[tet])
        if not 0 < corners <= n:
            raise ValueError("Invalid number of corner nodes.")
        _check(fields, tet, (count, width), n)
        for key in ("nodes", "displacement_mm", "reaction_N", "load_N"):
            _check(fields, key, (n, 3))
        _check(fields, "stress_MPa", (count, 6))
        _check(fields, "stress_xx_corners_MPa", (count, 4))
        _check(fields, "von_mises_MPa", (count,))
        # Surface-aware circle and arc sampling need the boundary triangles.
        mesh = dict(points=fields["nodes"][:corners], triangles=load("triangles"))
        _check(mesh, "triangles", (len(mesh["triangles"]), 3), corners)
        self._result = Result({}, info, MappingProxyType(mesh), MappingProxyType(fields))

    @property
    def arrays(self):
        return self._result.arrays

    @property
    def path(self):
        return self._result.path

    def probe(self, point, *, element=None, axes=None):
        return self._result.probe(point, element=element, axes=axes)

    def centroids(self):
        return self._result.centroids()

    def evaluate(self, item, *, element=None):
        return evaluate(self._result, item, element=element)
