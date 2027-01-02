"""Stage and verify both documents before publishing an editable Part and its simulation."""
import os

from .. import storage
from ..saveexec import digest as _digest, execute
from ..saveplan import SavePlan, DocumentGraph
from .storage import read_sim, write_sim


def open_sim(path):
    storage._check_path(path, "Sim")
    before = path.stat()
    doc, part_path = read_sim(path)
    doc.path = path
    doc.stamp = storage.FileStamp(doc.document_id, doc.save_revision, _digest(path))
    after = path.stat()
    if not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns:
        raise ValueError("The simulation changed while opening. Try again.")
    return doc, part_path


def inspect_sim(path):
    storage._check_path(path, "Sim")
    return open_sim(path)[0].stamp if path.exists() else None


def stage_sim(temp, doc, part_path, source, uid):
    """Verify the reference before publishing any file in the transaction."""
    write_sim(temp, doc, part_path, source, uid)
    restored, link = read_sim(temp, snapshot=False)
    if restored.document_id != uid or link != part_path or restored.source != source:
        raise ValueError("The simulation reference could not be verified.")
    if restored.scripts != doc.scripts:
        raise ValueError("The simulation Python Scripts could not be verified.")
    if restored.reports != doc.reports:
        raise ValueError("The simulation reports could not be verified.")
    if restored.camera_paths != doc.camera_paths:
        raise ValueError("The simulation camera paths could not be verified.")
    with temp.open("rb") as stream:
        os.fsync(stream.fileno())
    return storage.FileStamp(uid, restored.save_revision, _digest(temp))


def save_pair(history, doc, part_path, sim_path, view, expected_part, expected_sim):
    """Compatibility API using the same transaction as Save Management."""
    graph = DocumentGraph()
    part = graph.add(history, view)
    sim = graph.add_sim(doc, part)
    plan = SavePlan(graph)
    plan.save(part, part_path)
    plan.save(sim, sim_path)
    if plan.fork(part):
        plan.redirect(sim, part)
    saved = execute(plan, {part: expected_part, sim: expected_sim})
    return saved[part].record, saved[part].stamp, saved[sim].record, saved[sim].stamp
