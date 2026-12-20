"""A single isolated modeling process. The GUI never owns native handles."""

import multiprocessing as mp
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path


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
class _BodyJob:
    action: str
    draft: object
    options: dict

    def run(self):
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
            return bodycopy.paste(self.draft, **self.options)
        if self.action == "repair":
            return bodycopy.repair(self.draft, **self.options)
        raise ValueError("Unknown body command.")


def _modeling_loop(connection):
    from .document import evaluate
    from .rebuild import RebuildFailure
    while True:
        try:
            request, (document, recovery_for) = connection.recv()
        except EOFError:
            return
        try:
            if isinstance(document, _BodyJob):
                result = document.run()
            elif isinstance(document, Path):
                from .partfile import load_history
                result = load_history(document)
            else:
                result = evaluate(document, recovery_for=recovery_for)
            connection.send((request, result, None))
        except RebuildFailure as error:
            connection.send((request, None, error.notification()))
        except Exception as error:
            connection.send((request, None, str(error)))


class ModelingProcess:
    """Polled by Qt; at most one running job and one replaceable queued job."""
    def __init__(self, target=_modeling_loop):
        self._target = target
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

    def submit(self, document, callback, *, recovery_for=None):
        return self._submit(document.clone(), callback, recovery_for)

    def open_part(self, path, callback):
        return self._submit(Path(path), callback, None)

    def body_job(self, action, draft, callback, **options):
        return self._submit(_BodyJob(action, draft, options), callback, None)

    def _submit(self, candidate, callback, recovery_for):
        self.counter += 1
        self.pending = (self.counter, (candidate, recovery_for))
        self.callback = callback
        self._send()
        return self.counter

    def _send(self):
        if self.running is None and self.pending is not None:
            if self.connection.closed:
                self._start()
            self.running, document = self.pending
            self.pending = None
            try:
                self.connection.send((self.running, document))
            except (EOFError, OSError):
                self._failed()

    def _failed(self):
        # A native crash during Open must leave the old document editable.
        # Restart on the next request, never replay the failing input.
        callback = self.callback
        self.close()
        self.running = None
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
