"""One complete editable part per file. Usable from a worker without Qt."""

import math
from pathlib import Path

import numpy as np

from .document import evaluate
from .partcodec import check_rebuild, decode_document, encode_document, replay_signature
from .pyscript.library import owners as script_owners
from .references import PLANES
from .reports.library import owners as report_owners
from .session import prepare_save, restore_history, validate_record
from .storage import read_part, write_part
from .viewdata import VIEW_MODES


def _validate_view(document, view):
    """Validate before passing camera values to VTK or replacing the current document."""
    bodies = {b["id"] for b in document.bodies if "pending" not in b}
    sketches = {s["id"] for s in document.sketches}
    geometry = {g["id"] for g in (*document.geometry_features, *document.geometry_groups)}

    def subset(values, known, item_type=int):
        return (isinstance(values, list) and all(type(i) is item_type and i in known for i in values)
                and len(set(values)) == len(values))

    def number(value):
        return type(value) in (int, float) and abs(value) < 1e100 and math.isfinite(value)

    def vector(key):
        v = view.get(key)
        if not isinstance(v, list) or len(v) != 3 or not all(map(number, v)):
            raise ValueError("Invalid camera coordinates in the part file.")
        return np.asarray(v, float)

    if (not isinstance(view, dict) or type(view.get("active_body")) is not int
            or view["active_body"] not in bodies or not subset(view.get("hidden_bodies"), bodies)
            or view.get("work_kind", "body") not in ("body", "group")
            or (view.get("work_kind") == "group" and document.active_geometry_group_id is None)
            or not subset(view.get("hidden_planes", []), PLANES, str)
            or not subset(view.get("hidden_geometry", []), geometry)
            or not subset(view.get("visible_sketches"), sketches)
            or not isinstance(view.get("style"), str) or view["style"] not in VIEW_MODES):
        raise ValueError("Invalid active body, visibility or display style in the part file.")
    vector("rotation_center")
    direction = vector("focal_point") - vector("position")
    up = vector("up")
    if (not number(view.get("parallel_scale")) or view["parallel_scale"] <= 0
            or np.linalg.norm(direction) < 1e-12 or not math.isclose(np.linalg.norm(up), 1., abs_tol=1e-6)
            or np.linalg.norm(np.cross(direction, up)) < 1e-8 * np.linalg.norm(direction)):
        raise ValueError("Invalid camera orientation or zoom in the part file.")


def _decode(record):
    validate_record(record)
    doc = decode_document(record["document"]["name"], record["model"], record["appearance"],
                          record.get("solids"))
    if "scripts" in record:
        record["scripts"].validate(script_owners(doc))
        doc.scripts = record["scripts"].copy()
    if "reports" in record:
        record["reports"].validate(report_owners(doc))
        doc.reports = record["reports"].copy()
    doc.camera_paths = record.get("camera_paths", ())
    validation = record["validation"]
    if record["metadata"]["schema_version"] >= 3:
        if validation.get("replay") != replay_signature(doc):
            raise ValueError("The history order, operands, material polarity or boundary cleanup changed.")
    elif "replay" in validation:
        raise ValueError("This Part needs version 3.")
    _validate_view(doc, record["view_state"])
    return doc


def prepare_candidate(history, path: Path, view_state):
    """Run off the UI thread with editing suspended. The caller publishes the new identity."""
    record = prepare_save(history, path, view_state)
    doc = _decode(record)
    if (encode_document(doc) != (record["model"], record["appearance"])
            or doc.scripts != history.document.scripts or doc.reports != history.document.reports
            or doc.camera_paths != history.document.camera_paths):
        raise ValueError("Part definitions changed during the file format check.")
    check_rebuild(doc, history.snapshot, record["validation"])
    return record


def save_candidate(history, path: Path, view_state, expected):
    record = prepare_candidate(history, path, view_state)
    stamp = write_part(path, record, expected)
    return record, stamp


def load_history(path: Path, *, evaluator=None):
    """Rebuild inside the modeling worker. Never execute saved operations."""
    record, stamp = read_part(path)
    doc = _decode(record)
    snapshot = (evaluator or evaluate)(doc)
    check_rebuild(doc, snapshot, record["validation"])
    history = restore_history(doc, snapshot, path, record, stamp)
    view = record["view_state"]
    history.active_body_id = view["active_body"]
    if "work_kind" in view:
        history.geometry_work = view["work_kind"] == "group"
    history.hidden_bodies = set(view["hidden_bodies"])
    history.hidden_planes = set(view.get("hidden_planes", []))
    history.hidden_geometry = set(view.get("hidden_geometry", []))
    return history, view
