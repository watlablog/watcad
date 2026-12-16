"""A single isolated modeling process. The GUI never owns native handles."""

import multiprocessing as mp
from copy import deepcopy


def _sketch_loop(connection):
    from .sketch import solve
    while True:
        try:
            request, (sketch, drag) = connection.recv()
        except EOFError:
            return
        try:
            connection.send((request, solve(sketch, drag), None))
        except Exception as error:
            connection.send((request, None, str(error)))


def _modeling_loop(connection):
    from .document import evaluate
    while True:
        try:
            request, document = connection.recv()
        except EOFError:
            return
        try:
            result = evaluate(document)
            connection.send((request, result, None))
        except Exception as error:
            connection.send((request, None, str(error)))


class ModelingProcess:
    """Polled by Qt; at most one running job and one replaceable queued job."""
    def __init__(self, target=_modeling_loop):
        context = mp.get_context("spawn")
        self.connection, child = context.Pipe()
        self.process = context.Process(target=target, args=(child,), daemon=True)
        self.process.start()
        child.close()
        self.counter = 0
        self.running = None
        self.pending = None
        self.callback = None

    def submit(self, document, callback):
        self.counter += 1
        self.pending = (self.counter, document.clone())
        self.callback = callback
        self._send()
        return self.counter

    def _send(self):
        if self.running is None and self.pending is not None:
            self.running, document = self.pending
            self.pending = None
            self.connection.send((self.running, document))

    def poll(self):
        try:
            if self.connection.poll():
                request, snapshot, error = self.connection.recv()
                self.running = None
                if request == self.counter and self.callback:
                    callback, self.callback = self.callback, None
                    callback(snapshot, error)
                self._send()
            elif not self.process.is_alive():
                raise EOFError
        except (EOFError, OSError, BrokenPipeError):
            if self.callback:
                callback, self.callback = self.callback, None
                callback(None, "The modeling process stopped. Close and reopen this window.")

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

    def submit(self, sketch, callback, drag=None):
        self.counter += 1
        self.pending = (self.counter, (deepcopy(sketch), deepcopy(drag)))
        self.callback = callback
        self._send()
        return self.counter
