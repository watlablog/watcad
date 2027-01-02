"""Asynchronous, sequential GUI runs. Every job owns an isolated worker process."""
from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from ..session import prepare_save
from ..storage import write_part
from .result import load_result, read_mesh, write_mesh
from .study import write_json


def _snapshot(history, path):
    # prepare_save would fork the identity if given a new path for an existing
    # Part. Prepare against its current location, then write only a private copy.
    view = dict(active_body=0, hidden_bodies=[], visible_sketches=[], style="edges",
                position=[0, 0, 200], focal_point=[0, 0, 0], up=[0, 1, 0],
                parallel_scale=100, rotation_center=[0, 0, 0])
    record = prepare_save(history, history.session.path or path, view, include_scripts=False)
    write_part(path, record, None)


class ComputeQueue(QObject):
    """Run selected studies in order; never replace a result with a failed attempt."""

    progress = Signal(int, int, str)
    finished = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = False
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._next)
        self._process = None

    def start(self, doc, history, case_ids, mesh_only=False, *, mesh_ids=None):
        if self.running:
            raise ValueError("An analysis is already running.")
        cases = {c["id"]: c for c in doc.cases}
        ids = list(dict.fromkeys(case_ids))
        self._standalone = set(mesh_ids or ())
        if self._standalone and not mesh_only:
            raise ValueError("Standalone meshes can only use Mesh Only.")
        for uid in dict.fromkeys(mesh_ids or ()):
            cases[uid] = doc.mesh_case(uid)
            ids.append(uid)
        if not ids or not set(ids) <= cases.keys():
            raise ValueError("Select at least one existing study.")
        if doc.part is None or history is None:
            raise ValueError("Relink the Part before computing a study.")
        session = history.session
        if (doc.source["document_id"] != session.document_id
                or doc.source["model_revision"] != session.model_revision
                or doc.part.material != history.document.material):
            raise ValueError("Update the Simulation reference before computing.")
        self._tmp = TemporaryDirectory(prefix="watcad-analysis-")
        self._source = Path(self._tmp.name) / "Reference.watPart"
        try:
            _snapshot(history, self._source)
        except Exception:
            self._tmp.cleanup()
            raise
        self._doc = doc
        self._history = history
        self._mesh_only = mesh_only
        self._jobs = []
        for key in ids:
            case = cases[key]
            try:
                study = doc.study(dict(case, loads=[], restraints=[]) if mesh_only else case)
                self._jobs.append((key, doc.mesh_key(case), None if mesh_only else doc.result_key(case),
                                   study.to_dict(), None))
            except (ValueError, KeyError, TypeError) as exc:
                self._jobs.append((key, None, None, None, str(exc)))
        self._mesh_ids = {key: cases[key]["mesh_id"] for key in ids}
        doc.generating.update(self._mesh_ids.values())
        self._index = 0
        self._stopping = False
        self.running = True
        self._timer.start(0)

    def stop(self):
        if self.running:
            self._stopping = True
            if self._process is not None:
                self._process.kill()

    def _update(self, message):
        self.progress.emit(self._index + 1, len(self._jobs), message)

    def _next(self):
        if self._stopping or self._index == len(self._jobs):
            self._tmp.cleanup()
            self._jobs.clear()
            self._doc.generating.clear()
            self._doc = self._history = None
            self.running = False
            self.finished.emit(self._stopping)
            return
        key, mesh_key, _, record, error = self._jobs[self._index]
        if error:
            self._advance(error)
            return
        self._folder = self._source.parent / str(self._index)
        self._cached = self._doc.meshes.get(mesh_key)
        self._lines = []
        args = ["-u", "-m", "watcad.sim.worker", str(self._source), str(self._folder), "--snapshot"]
        if self._mesh_only:
            args.append("--mesh-only")
        try:
            self._folder.mkdir()
            write_json(self._folder / "study.json", record)
            write_json(self._folder / "mesh-key.json", dict(id=self._mesh_ids[key], key=mesh_key))
            if self._cached is not None:
                write_mesh(self._folder, self._cached)
                args.append("--reuse")
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self._advance(str(exc))
            return
        proc = self._process = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read)
        proc.finished.connect(self._done)
        proc.errorOccurred.connect(self._process_error)
        proc.start(sys.executable, args)
        self._update("Starting analysis worker")

    def _read(self):
        while self._process.canReadLine():
            line = bytes(self._process.readLine()).decode("utf-8", errors="replace")
            self._lines.append(line)
            self._update(line.rstrip())

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._advance(self._process.errorString())

    def _done(self, code, status):
        self._read()
        if self._stopping:
            self._advance()
            return
        doc = self._doc
        key, mesh_key, result_key, _, _ = self._jobs[self._index]
        case = next((case for case in doc.cases if case["id"] == key), None)
        try:
            if key in self._standalone and any(s["id"] == key for s in doc.specs):
                case = doc.mesh_case(key)
            session = self._history.session
            if (case is None or doc.part is None or doc.mesh_key(case) != mesh_key
                    or doc.source["document_id"] != session.document_id
                    or doc.source["model_revision"] != session.model_revision
                    or doc.part.material != self._history.document.material
                    or (not self._mesh_only and doc.result_key(case) != result_key)):
                self._update("Discarding a run whose inputs changed.")
                self._advance(discard=True)
                return
            mesh = self._cached
            if mesh is None and (self._folder / "quality.json").is_file():
                mesh = read_mesh(self._folder)
                doc.meshes[mesh_key] = mesh
            if mesh is not None:
                doc.last_mesh[case["mesh_id"]] = mesh_key
                doc.mesh_errors.pop(case["mesh_id"], None)
            if status != QProcess.ExitStatus.NormalExit:
                raise ValueError("Analysis worker stopped unexpectedly. Try a larger mesh size.")
            if code:
                raise ValueError(self._lines[-1].strip() if self._lines else f"Worker exited with code {code}.")
            if mesh is None:
                raise ValueError("The analysis worker returned no mesh.")
            if not self._mesh_only:
                result = load_result(self._folder, mesh=mesh)
                result.log = "".join(self._lines)
                result.metrics.update(mesh_key=mesh_key, result_key=result_key)
                # Condition records in a Step 1 study are deliberately physics-only.
                # Retain names and identities separately for the last successful result.
                result.metrics["condition_display"] = [
                    {k: item[k] for k in ("id", "name", "visible")}
                    for item in case["restraints"] + case["loads"]]
                doc.results[key] = result
        except (OSError, ValueError, KeyError, TypeError, BadZipFile) as exc:
            self._advance(str(exc))
            return
        self._advance()

    def _advance(self, error=None, *, discard=False):
        if self._process is not None:
            self._process.deleteLater()
            self._process = None
        if not self._stopping and not discard:
            key = self._jobs[self._index][0]
            mesh_id = self._mesh_ids[key]
            if error:
                requested = self._jobs[self._index][1]
                if (requested is not None and requested not in self._doc.meshes) or key in self._standalone:
                    self._doc.mesh_errors[mesh_id] = error
                if key not in self._standalone:
                    self._doc.errors[key] = error
                self._update(error)
            else:
                self._doc.errors.pop(key, None)
            self._doc.computed()
        self._index += 1
        self._cached = None
        self._timer.start(0)
