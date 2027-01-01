"""Data-only script inputs, access manifests, and bounded worker reports."""

from dataclasses import dataclass, field
from datetime import datetime, UTC
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
import json
import platform

from .. import __version__
from .figures import open_artifact
from .records import (SavedResult, digest, encode, validate_references, validate_result,
                      validate_values)


@lru_cache(maxsize=1)
def environment():
    return dict(python=platform.python_version(), watcad=__version__, api=1,
                os=f"{platform.system()} {platform.release()} {platform.machine()}",
                packages={k: version(k) for k in ("numpy", "scipy", "matplotlib")})


def records_for(owner, history=None, catalog=None):
    """The owner of a registered buffer never follows a change of active tab."""
    if owner is None:
        return {}
    if getattr(owner, "is_motion", False):
        from .mechanism import motion_records
        return motion_records(owner, history, catalog)
    from .models import part_records, product_records
    if hasattr(owner, "cases"):
        from .simulation import simulation_records
        records = simulation_records(owner, history)
        if history and history.session.document_id == owner.source.get("document_id"):
            for key, data in part_records(history).items():
                records[key] = dict(data, **{"$document": history.session.document_id})
        return records
    if hasattr(owner.document, "nodes"):
        return product_records(owner, catalog)
    return part_records(owner)


def case_id(key, record):
    return key.split(":", 1)[1] if key.startswith("case:") else record.get("$case")


def matches(ref, records):
    record = records.get(ref.key)
    return (record is not None and ref.document == record.get("$document", "")
            and (not ref.key.startswith("node:") or record.get("resolved", True)))


def _path_value(records, aliases, path):
    """Only hash values the API exposed, independent of view changes or file revisions."""
    if path == ("*",):
        return aliases, records
    key, *steps = path
    if key == "@refs":
        return aliases[steps[0]] if steps else aliases
    current = records[key]
    for step in steps:
        if step == "@exists":
            return "$error" not in current
        if step == "@order":
            return [i.get("$ref", i.get("id")) if isinstance(i, dict) else i for i in current]
        current = current[step]
    if steps and steps[-1] == "$evaluation" and isinstance(current, dict):
        return {k: v for k, v in current.items() if k not in ("name", "visible")}
    return current


def _check_paths(reads):
    if not isinstance(reads, list) or len(reads) > 8192:
        raise ValueError("Invalid script input report.")
    seen = set()
    for path in reads:
        if (not isinstance(path, list) or not 1 <= len(path) <= 32 or not isinstance(path[0], str)
                or any(type(x) not in (int, str) for x in path)):
            raise ValueError("Invalid input path.")
        if tuple(path) in seen or (path[0] == "*" and reads != [["*"]]):
            raise ValueError("Duplicate or invalid input path.")
        seen.add(tuple(path))


@dataclass
class Snapshot:
    records: dict = field(default_factory=dict)
    references: tuple = ()
    results: dict = field(default_factory=dict)
    documents: tuple = ()

    def __post_init__(self):
        validate_references(self.references)
        self.aliases = {ref.alias: ref.key for ref in self.references if matches(ref, self.records)}
        self.broken = [r.alias for r in self.references if r.alias not in self.aliases]

    @classmethod
    def capture(cls, owner, references, *, history=None, catalog=None, numerical=True):
        records = records_for(owner, history, catalog)
        snapshot = cls(records, references)
        documents = []
        for model in (owner, history):
            if model is None:
                continue
            session = model if getattr(model, "is_motion", False) else getattr(model, "session", model)
            documents.append(dict(id=session.document_id, revision=getattr(session, "model_revision", None),
                                  saved=session.save_revision))
        snapshot.documents = tuple(documents)
        if numerical and hasattr(owner, "cases"):
            ids = {case_id(r.key, records[r.key]) for r in references
                   if r.numerical and r.alias in snapshot.aliases}
            ids = sorted(uid for uid in ids if uid and "$revision" in records.get("results:" + uid, {}))
            if getattr(owner, "is_motion", False):
                snapshot.results = {uid: owner.session.studies[uid].last_result for uid in ids}
            elif ids:
                from .simulation import selected_results
                snapshot.results = selected_results(owner, ids, history)
        return snapshot

    def prepare(self, folder, cancelled=lambda: False, progress=lambda *args: None):
        folders, shared = {}, {}
        for i, (uid, result) in enumerate(self.results.items()):
            directory = folder / f"case{i}"
            directory.mkdir()
            if self.records["case:" + uid].get("kind") == "Kinematics":
                from .mechanism import export_motion
                export_motion(result, directory, cancelled)
            else:
                from .simulation import export_result
                export_result(result, directory, cancelled, shared=shared)
            folders[uid] = directory.name
            progress(i + 1, len(self.results))
        if cancelled():
            raise InterruptedError
        payload = dict(records=self.records, aliases=self.aliases, folders=folders)
        (folder / "inputs.json").write_text(encode(payload), encoding="utf-8")

    def fingerprint(self, reads):
        _check_paths(reads)
        try:
            return digest([_path_value(self.records, self.aliases, tuple(path)) for path in reads])
        except (KeyError, TypeError, IndexError, OverflowError) as exc:
            raise ValueError("The referenced data is no longer available.") from exc

    def saved(self, source, report, output, plots, elapsed):
        from uuid import uuid4
        reads, values, *outputs = report
        meta = dict(environment=environment(), elapsed_s=round(elapsed, 4), status="Completed",
                    time=datetime.now(UTC).isoformat(), source=digest(source), reads=reads,
                    fingerprint=self.fingerprint(reads), documents=self.documents,
                    bindings=[[r.alias, r.key, r.numerical] for r in self.references])
        meta["run_id"] = str(uuid4())
        if outputs:
            meta["outputs"] = outputs[0]
        saved = SavedResult(encode(meta), output, values, plots)
        validate_result(saved)
        return saved

    def status(self, source, saved):
        if self.broken:
            return "Broken Reference"
        if saved is None:
            return "Not Executed"
        try:
            meta = json.loads(saved.metadata)
            # The reference configuration is part of the script. A different
            # alias or data scope can change what the worker may access even
            # when the old value fingerprint still happens to match.
            if "bindings" in meta and meta["bindings"] != [
                    [r.alias, r.key, r.numerical] for r in self.references]:
                return "Update Required"
            if (meta["source"] != digest(source)
                    or meta["fingerprint"] != self.fingerprint(meta["reads"])):
                return "Update Required"
            if meta["environment"] != environment():
                return "Environment Mismatch"
            return "Up to date"
        except (ValueError, TypeError, KeyError, RecursionError):
            return "Update Required"


def read_report(folder):
    with open_artifact(Path(folder), "published.json", 4 * 1024**2) as stream:
        try:
            data = json.load(stream)
            reads = data["reads"]
            _check_paths(reads)
            values = tuple(tuple(row) for row in data["values"])
            validate_values(values)
        except (TypeError, OverflowError, KeyError, RecursionError) as error:
            raise ValueError("Invalid published script values.") from error
    return (reads, values, data["outputs"]) if "outputs" in data else (reads, values)


def plot_bytes(images):
    return tuple((im.width(), im.height(), bytes(im.constBits())) for im in images)


def plot_images(saved):
    from PySide6.QtGui import QImage
    return [QImage(p, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()
            for w, h, p in saved.plots]
