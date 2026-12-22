"""A single isolated modeling process. The GUI never owns native handles."""

import multiprocessing as mp
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from .productlinks import ReadComponents, UpdateAssembly


def _sketch_loop(connection):
    from .constraintchoices import choices
    from .sketch import solve
    from .sketchpriority import solve_selected
    operations = {"solve": solve, "relations": choices, "selected": solve_selected}
    while True:
        try:
            request, (operation, args) = connection.recv()
        except EOFError:
            return
        try:
            result = operations[operation](*args)
            connection.send((request, result, None))
        except Exception as error:
            connection.send((request, None, str(error)))


@dataclass
class _MeasureJob:
    token: str
    query: dict
    restore: object = None


@dataclass
class _GeometryUpdate:
    """On a cache hit, send only new shapes across the process boundary."""
    shapes: dict
    fields: dict

    def apply(self, base):
        snapshot = dict(base, geometries={**base.get("geometries", {}), **self.shapes}, **self.fields)
        snapshot.pop("_solid_token", None)
        return snapshot


@dataclass
class _GeometryJob:
    document: object
    token: str

    def run(self, cache):
        base = cache.entries.get(self.token)
        snapshot = cache.extend_geometry(self.document, self.token)
        if base is None or snapshot["bodies"] is not base.snapshot["bodies"]:
            return snapshot  # Full rebuild after eviction or a changed input.
        old = base.snapshot.get("geometries", {})
        shapes = {i: g for i, g in snapshot["geometries"].items() if old.get(i) is not g}
        updated = ("_measure_token", "ranks", "rebuild_diagnostics", "located_inputs", "measure_results")
        fields = {k: snapshot[k] for k in updated if k in snapshot}
        return _GeometryUpdate(shapes, fields)


@dataclass
class _ScriptJob:
    document: object
    code: str
    options: dict

    def run(self, cache):
        from .cadscript import execute
        from .scriptmodel import verify

        token = self.options.pop("generation", None)
        new = self.options.pop("new")
        generation = None if new else cache.entries.get(token)
        intent = self.options.pop("intent")

        def evaluator(document):
            if generation is not None:
                if document == generation.document:
                    return generation.snapshot
                if document.geometry_features:
                    return cache.extend_geometry(document, token)
            return cache.evaluate(document)

        # A local Point-Point line may only have the earlier solid token.
        # Resolve the new geometry before using it for a read-only query.
        current = generation.snapshot if generation and generation.snapshot["ranks"] == self.document.ranks() else None
        initial = evaluator(self.document) if new else None
        before = self.document.clone()
        draft, snapshot, bindings, report = execute(
            self.document, self.code, evaluator=evaluator, measure_pair=cache.measure,
            initial_snapshot=current, **self.options)
        verify(before, draft, snapshot, bindings, report, self.options, intent)
        return draft, snapshot, bindings, report, initial


@dataclass
class _BodyJob:
    action: str
    draft: object
    options: dict

    def run(self, evaluator):
        from . import bodycopy
        from .document import evaluate
        if self.action == "copy":
            ids = self.options["ids"]
            export = self.options["solids"]
            error = None
            try:
                source = evaluate(self.draft, export_bodies=export)
            except (ValueError, RuntimeError) as exc:
                if not export:
                    raise
                # A failed SMB conversion must not prevent a history copy.
                source = evaluate(self.draft)
                error = str(exc)
            return bodycopy.capture(self.draft, source, ids), error
        if self.action == "paste":
            return bodycopy.paste(self.draft, evaluator=evaluator, **self.options)
        if self.action == "repair":
            return bodycopy.repair(self.draft, evaluator=evaluator, **self.options)
        raise ValueError("Unknown body command.")


def _modeling_loop(connection):
    from .measurecache import MeasureCache
    from .rebuild import RebuildFailure
    cache = MeasureCache()
    while True:
        try:
            request, (document, recovery_for) = connection.recv()
        except EOFError:
            return
        try:
            if request is None:
                cache.retain(document)
                continue
            if isinstance(document, _MeasureJob):
                result = cache.measure(document.token, document.query, document.restore)
            elif isinstance(document, _GeometryJob):
                result = document.run(cache)
            elif isinstance(document, (_ScriptJob, ReadComponents, UpdateAssembly)):
                result = document.run(cache)
            elif isinstance(document, _BodyJob):
                result = document.run(cache.evaluate)
            elif isinstance(document, Path):
                from .partfile import load_history
                result = load_history(document, evaluator=cache.evaluate)
            else:
                result = cache.evaluate(document, recovery_for=recovery_for)
            connection.send((request, result, None))
        except RebuildFailure as error:
            connection.send((request, None, error.notification()))
        except Exception as error:
            connection.send((request, None, str(error)))
        finally:
            # Do not pin the last result or closed Part between requests.
            document = result = None


class ModelingProcess:
    """Polled by Qt; at most one running job and one replaceable queued job."""
    def __init__(self, target=_modeling_loop):
        self._target = target
        self._retained = frozenset()
        self._start()
        self.counter = 0
        self.running = None
        self.pending = None
        self.callback = None

    def _start(self):
        context = mp.get_context("spawn")
        self.connection, child = context.Pipe()
        self.process = context.Process(target=self._target, args=(child,), daemon=True)
        self.process.start()
        child.close()
        self._prune = bool(self._retained)

    def submit(self, document, callback, *, recovery_for=None):
        return self._submit(document.clone(), callback, recovery_for)

    def extend_geometry(self, document, base, callback):
        token = base.get("_measure_token") or base["_solid_token"]

        def received(value, error):
            if isinstance(value, _GeometryUpdate):
                value = value.apply(base)
            callback(value, error)

        return self._submit(_GeometryJob(document.clone(), token), received, None)

    def read_components(self, paths, known, callback):
        return self._submit(ReadComponents(paths, known), callback, None)

    def solve_assembly(self, document, parts, callback):
        return self._submit(UpdateAssembly(document, parts), callback, None)

    def open_part(self, path, callback):
        return self._submit(Path(path), callback, None)

    def body_job(self, action, draft, callback, **options):
        return self._submit(_BodyJob(action, draft, options), callback, None)

    def script(self, document, code, callback, **options):
        return self._submit(_ScriptJob(document, code, options), callback, None)

    def retain_measures(self, snapshots):
        """Drop obsolete solids without competing with edits for the pending job."""
        self._retained = frozenset(s[k] for s in snapshots for k in ("_measure_token", "_solid_token") if k in s)
        self._prune = True
        self._send()

    def measure(self, snapshot, query, callback, *, document):
        """Send just the selection. Request its source Part lazily after eviction."""
        token = snapshot.get("_measure_token")
        if token is None:
            token = snapshot["_measure_token"] = uuid4().hex
        job = _MeasureJob(token, deepcopy(query))

        def received(value, error):
            if value is not None or error:
                callback(value, error)
                return
            from .measurecache import RestoreGeometry
            try:
                job.restore = RestoreGeometry.capture(document(), snapshot)
            except (KeyError, ValueError, StopIteration) as exc:
                callback(None, str(exc) or "The measured geometry has changed.")
                return
            self._submit(job, callback, None)

        return self._submit(job, received, None)

    def _submit(self, candidate, callback, recovery_for):
        self.counter += 1
        self.pending = (self.counter, (candidate, recovery_for))
        self.callback = callback
        self._send()
        return self.counter

    def _send(self):
        if self.running is not None:
            return
        if self.connection.closed:
            if self.pending is None:
                return
            self._start()
        try:
            if self._prune:
                self.connection.send((None, (self._retained, None)))
                self._prune = False
            if self.pending is not None:
                self.running, document = self.pending
                self.pending = None
                self.connection.send((self.running, document))
        except (EOFError, OSError):
            self._failed()

    def _failed(self):
        # A native crash during Open must leave the old document editable.
        # Restart on the next request, never replay the failing input.
        callback = self.callback
        self.close()
        if callback:
            callback(None, "The modeling process stopped. The last confirmed part was kept.")

    def poll(self):
        if self.connection.closed:
            return
        try:
            if not self.connection.poll():
                if not self.process.is_alive():
                    raise EOFError
                return
            request, snapshot, error = self.connection.recv()
        except (EOFError, OSError):
            self._failed()
            return
        self.running = None
        if request == self.counter and self.callback:
            callback, self.callback = self.callback, None
            callback(snapshot, error)
        self._send()

    def cancel(self):
        self.counter += 1
        self.pending = self.callback = None

    def close(self):
        self.cancel()
        self.running = None
        self.connection.close()
        if self.process.is_alive():
            self.process.terminate()
        self.process.join(timeout=2)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(timeout=1)


class SketchProcess(ModelingProcess):
    def __init__(self):
        super().__init__(_sketch_loop)

    def check_relations(self, sketch, refs, wanted, callback):
        return self._queue("relations", (sketch, refs, wanted), callback)

    def submit(self, sketch, callback, drag=None, *, dimension=None):
        if dimension and not dimension.get("reference") and len(dimension["refs"]) == 2:
            return self._queue("selected", deepcopy((sketch, [dimension])), callback)
        return self._queue("solve", deepcopy((sketch, drag)), callback)

    def _queue(self, operation, args, callback):
        self.counter += 1
        self.pending = (self.counter, (operation, args))
        self.callback = callback
        self._send()
        return self.counter
