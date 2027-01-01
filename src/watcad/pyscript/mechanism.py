"""Kinematics study records and opt-in SI histories for the Python worker."""

from dataclasses import replace
import json


def _product(doc, history, catalog, records):
    """Observe pending assembly edits without changing the displayed Product or study."""
    if (history is None or doc.missing
            or history.session.document_id != doc.source.get("document_id")):
        return None
    from ..productlinks import Catalog
    from ..sim.mechanism.product import ProductSource
    from .models import product_records

    model = history.document
    model = replace(model, nodes=[n.copy() for n in model.nodes])
    resolved = (catalog or Catalog()).resolve(model, history.session.document_id)
    records.update(product_records(history, resolved=resolved))
    records["product"]["$document"] = history.session.document_id
    try:
        return ProductSource(model, resolved, history.session.document_id)
    except ValueError:
        # A stale external component can be detected while editing a different tab.
        return None


def _status(doc, case, live):
    if doc.missing:
        return "Missing Product"
    status = doc.session.status(case)
    if status != "Up to date":
        return status
    before = doc.session.source
    if live is None or before is None:
        return "Update Required"
    for body in case.model.bodies.values():
        uid = body.instance_id
        if uid is not None and (
                uid not in before.occurrences or uid not in live.occurrences
                or before.occurrences[uid].signature != live.occurrences[uid].signature):
            return "Update Required"
    return status


def _names(items):
    return [dict(name=obj.name, id=obj.id) for obj in items]


def motion_records(doc, history, catalog):
    """Lightweight records. Never copy solution arrays while updating tree badges."""
    session = doc.session
    records = {"sim": dict(name=doc.path.name if doc.path else "Simulation", kind="Simulation",
                           studies=[{"$ref": "case:" + uid} for uid in session.studies],
                           active_study={"$ref": "case:" + session.active_id} if session.active_id else None)}
    live = _product(doc, history, catalog, records) if history is not None else session.source
    for uid, case in session.studies.items():
        status = _status(doc, case, live)
        record = records["case:" + uid] = dict(
            name=case.name, id=uid, kind="Kinematics", status=status,
            mechanism=dict(name=case.model.name, id=case.mechanism_id),
            start_s=case.start_s, end_s=case.end_s, output_step_s=case.output_step_s,
            max_step_s=case.max_step_s,
            drives=[dict(name=d.name, id=d.id, joint_id=d.joint_id, enabled=d.enabled,
                         rates=d.rates) for d in case.drives.values()])
        result = records["results:" + uid] = {"name": case.name + " Results", "$case": uid}
        if status != "Up to date":
            message = (f"{case.name} has no current result ({status}). "
                       "Check the reference Product and run Kinematics in Simulation.")
            record["result"] = {"$error": message}
            result["$error"] = message
            continue
        solved = case.last_result
        record["result"] = {"$ref": "results:" + uid}
        # The creation timestamp identifies the solved generation even when
        # a pair Save As remaps Product IDs in otherwise identical inputs.
        result["$revision"] = solved.provenance["created"]
        result.update(samples=len(solved.time), units=dict(solved.units), bodies=_names(solved.bodies),
                      markers=_names(solved.markers), joints=_names(solved.joints))
    return records


def export_motion(result, directory, cancelled):
    """Use the motion document codec with generated filenames, never model names."""
    import numpy as np
    from ..sim.mechanism.codec import pack_result
    from ..sim.storage import _MAX_ARRAY, _MAX_DATASET

    if cancelled():
        raise InterruptedError
    metadata, arrays = pack_result(result)
    total = 0
    for index, value in enumerate(arrays.values()):
        if cancelled():
            raise InterruptedError
        total += value.nbytes
        if value.nbytes > _MAX_ARRAY or total > _MAX_DATASET:
            raise ValueError("The selected motion exceeds the script transfer size limit.")
        with (directory / f"{index}.npy").open("xb") as stream:
            np.save(stream, value, allow_pickle=False)
    with (directory / "motion.json").open("x", encoding="utf-8") as stream:
        json.dump((metadata, list(arrays)), stream, allow_nan=False)


def load_motion(directory):
    import numpy as np
    from ..sim.mechanism.codec import unpack_result

    metadata, keys = json.loads((directory / "motion.json").read_text(encoding="utf-8"))
    arrays = {key: np.load(directory / f"{index}.npy", mmap_mode="r", allow_pickle=False)
              for index, key in enumerate(keys)}
    return unpack_result(metadata, arrays)
