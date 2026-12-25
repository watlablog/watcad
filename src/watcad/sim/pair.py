"""Stage and verify both documents before publishing an editable Part and its simulation."""
from contextlib import ExitStack, contextmanager, suppress
import hashlib
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from .. import storage
from ..partfile import prepare_candidate
from .storage import read_sim, write_sim


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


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


@contextmanager
def _stage(path):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".watcad-", suffix=path.suffix)
    os.close(fd)
    temp = Path(name)
    try:
        yield temp
    finally:
        with suppress(OSError):
            temp.unlink()


def save_pair(history, doc, part_path, sim_path, view, expected_part, expected_sim):
    """Never change a live session before both publications succeed."""
    record = prepare_candidate(history, part_path, view)
    header = record["document"]
    source = dict(name=part_path.name, **{key: header[key] for key in (
        "document_id", "save_revision", "model_revision")})
    uid = doc.document_id if doc.document_id and doc.path == sim_path else str(uuid4())
    with ExitStack() as stack:
        part = stack.enter_context(_stage(part_path))
        sim = stack.enter_context(_stage(sim_path))
        part.unlink()
        part_stamp = storage.write_part(part, record, None)
        write_sim(sim, doc, part_path, source, uid)
        restored, link = read_sim(sim, snapshot=False)
        if restored.document_id != uid or link != part_path or restored.source != source:
            raise ValueError("The simulation reference could not be verified.")
        with sim.open("rb") as stream:
            os.fsync(stream.fileno())
        stamp = storage.FileStamp(uid, restored.save_revision, _digest(sim))
        # Hard link the previous Part on its own volume. If the second publication
        # fails, roll back only the exact bytes we published.
        backup = None
        if expected_part:
            backup = stack.enter_context(_stage(part_path))
            backup.unlink()
            os.link(part_path, backup)
            if _digest(backup) != expected_part.digest:
                raise ValueError("The Part changed outside WATCAD. Use Save As.")
        storage._publish(part, part_path, expected_part, "Part")
        try:
            storage._publish(sim, sim_path, expected_sim, "Sim")
        except Exception:
            try:
                if _digest(part_path) != part_stamp.digest:
                    raise ValueError("Part changed during rollback.")
                if backup:
                    os.replace(backup, part_path)
                else:
                    part_path.unlink()
            except Exception as exc:
                if backup:
                    recovery = backup.with_suffix(".recovery.watPart")
                    os.rename(backup, recovery)
                    raise RuntimeError(f"Restore the previous Part from {recovery}.") from exc
                raise RuntimeError("Check the newly created Part before saving again.") from exc
            raise
    return record, part_stamp, source, stamp
