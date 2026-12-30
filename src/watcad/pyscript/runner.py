"""Asynchronous local script runs with bounded output and per-run artifacts."""

import codecs
import os
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QThread, QTimer, Signal

from .figures import open_artifact, read_figures
from .snapshot import read_report
from .security import MAX_SOURCE_BYTES


_BATCH_BYTES = 8192  # per channel, every 50 ms
_PENDING_BYTES = 1 << 20


def _environment(cache: Path):
    # Never clone the application environment (API tokens, Python paths, ...).
    env = QProcessEnvironment()
    for key in ("HOME", "LANG", "LC_CTYPE", "TMPDIR", "SYSTEMROOT"):
        if key in os.environ:
            env.insert(key, os.environ[key])
    env.insert("PATH", os.path.dirname(sys.executable) + os.pathsep + os.defpath)
    env.insert("MPLBACKEND", "Agg")
    env.insert("MPLCONFIGDIR", str(cache / "matplotlib"))
    env.insert("XDG_CACHE_HOME", str(cache))
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS"):
        env.insert(key, "1")
    return env


class _Prepare(QThread):
    progress = Signal(int, int)

    def __init__(self, parent, snapshot, path):
        super().__init__(parent)
        self.snapshot, self.path, self.error = snapshot, path, None

    def run(self):
        try:
            self.snapshot.prepare(self.path, self.isInterruptionRequested, self.progress.emit)
        except Exception as exc:
            self.error = str(exc)


class ScriptRunner(QObject):
    """One active process. All execution, including plotting, is out of process."""

    stateChanged = Signal(str)
    output = Signal(str, bool)  # plain text, stderr
    finished = Signal(str, object, int)  # status, detached images, editor line (0 = none)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = self._cache = self._prepare = None
        self.report = ([], ())
        self._flush_timer = QTimer(self)
        self._flush_timer.timeout.connect(self._flush)
        self._kill_timer = QTimer(self, singleShot=True, interval=1000)
        self._kill_timer.timeout.connect(self._kill)

    @property
    def running(self):
        return self._process is not None

    def start(self, source: str, folder: Path, snapshot=None):
        if self.running:
            raise ValueError("A Python script is already running.")
        if not folder.is_dir():
            raise ValueError("Working Folder is unavailable. Choose an existing folder.")
        data = source.encode("utf-8")
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("The UTF-8 script exceeds 1 MiB.")
        # Keep Matplotlib's font cache between runs in this editor only.
        if self._cache is None:
            self._cache = TemporaryDirectory(prefix="watcad-python-cache-")
        self._tmp = TemporaryDirectory(prefix="watcad-python-run-")
        self._source = data
        self._lines = source.count("\n") + 1
        self._pgid = self._exit = None
        self._stopping = self._dropped = self._warned = False
        self._pending = [bytearray(), bytearray()]
        self._decoders = [codecs.getincrementaldecoder("utf-8")("replace") for _ in range(2)]
        proc = self._process = QProcess(self)
        if os.name == "posix":
            flags = QProcess.UnixProcessFlag
            proc.setUnixProcessParameters(flags.CreateNewSession | flags.CloseFileDescriptors)
        proc.setProcessEnvironment(_environment(Path(self._cache.name)))
        proc.setWorkingDirectory(str(folder.absolute()))
        proc.started.connect(self._started)
        proc.readyReadStandardOutput.connect(self._stdout)
        proc.readyReadStandardError.connect(self._stderr)
        proc.errorOccurred.connect(self._error)
        proc.finished.connect(self._done)
        self.report = ([], ())
        if snapshot is not None:
            job = self._prepare = _Prepare(self, snapshot, Path(self._tmp.name))
            job.finished.connect(self._prepared)
            job.progress.connect(self._progress)
            self.stateChanged.emit("Preparing Data")
            job.start()
        else:
            self._launch()

    def _progress(self, current, total):
        if self._prepare is not None and not self._stopping:
            self.stateChanged.emit(f"Preparing Data {current}/{total}")

    def _prepared(self):
        job, self._prepare = self._prepare, None
        job.deleteLater()
        if self._stopping:
            self._finish("Cancelled", [], 0)
        elif job.error is not None:
            self.output.emit(f"Cannot prepare script data. {job.error}\n", True)
            self._finish("Failed", [], 0)
        else:
            self._launch()

    def _launch(self):
        self.stateChanged.emit("Starting")
        self._process.start(sys.executable, ["-I", "-u", "-X", "utf8", "-m",
                                             "watcad.pyscript.worker", self._tmp.name])

    def _started(self):
        proc = self._process
        if os.name == "posix":
            self._pgid = proc.processId()
        if self._stopping:
            self._terminate()
            return
        proc.write(self._source)
        self._source = None
        proc.closeWriteChannel()
        self._flush_timer.start(50)
        self.stateChanged.emit("Running")

    def stop(self):
        if self.running and not self._stopping:
            self._stopping = True
            self.stateChanged.emit("Stopping")
            if self._prepare is not None:
                self._prepare.requestInterruption()
            elif self._exit is None and self._process.state() == QProcess.ProcessState.Running:
                self._terminate()

    def _group(self, sig):
        if self._pgid and self._pgid > 1:
            try:
                os.killpg(self._pgid, sig)
            except ProcessLookupError:
                pass  # Already exited.
            except PermissionError:
                self.output.emit("Could not stop a child of the script.\n", True)

    def _terminate(self):
        if self._pgid:
            self._group(signal.SIGTERM)
        else:
            self._process.terminate()
        self._kill_timer.start()

    def _kill(self):
        if self.running:
            if self._pgid:
                self._group(signal.SIGKILL)
            self._process.kill()

    def _stdout(self):
        self._buffer(self._process.readAllStandardOutput(), False)

    def _stderr(self):
        self._buffer(self._process.readAllStandardError(), True)

    def _buffer(self, data, err):
        # Drain both Qt pipes on every notification, even for a script producing
        # an endless line. Paint only a bounded tail at each UI update.
        buf = self._pending[err]
        buf.extend(bytes(data))
        if len(buf) > _PENDING_BYTES:
            del buf[:-_PENDING_BYTES]
            self._decoders[err].reset()
            self._dropped = True

    def _flush(self):
        if self._dropped and not self._warned:
            self._warned = True
            self.output.emit("[Output truncated. The script is printing faster than the display.]\n", True)
        for err, buf in enumerate(self._pending):
            chunk = buf[:_BATCH_BYTES]
            del buf[:_BATCH_BYTES]
            text = self._decoders[err].decode(chunk, final=self._exit is not None and not buf)
            if text:
                self.output.emit(text.replace("\0", "�"), bool(err))
        if self._exit is not None and not any(self._pending):
            self._flush_timer.stop()
            self._read_result(*self._exit)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.output.emit(f"Could not start Python. {self._process.errorString()}\n", True)
            self._finish("Cancelled" if self._stopping else "Failed", [], 0)

    def _done(self, code, exit_status):
        self._kill_timer.stop()
        self._exit = (code, exit_status)
        # An intermediate child may ignore termination even if its parent
        # exited. No run owns processes detached into a different session.
        if self._pgid:
            self._group(signal.SIGKILL)
            self._pgid = None
        self._stdout()
        self._stderr()
        # No more bytes to read. Deliver remaining blocks in event-loop
        # slices, allowing the GUI to process paints and Stop between them.
        self._flush_timer.start(0)

    def _read_result(self, code, exit_status):
        outcome, images, line = "Cancelled", [], 0
        if not self._stopping:
            folder = Path(self._tmp.name)
            try:
                if exit_status != QProcess.ExitStatus.NormalExit:
                    raise ValueError("Python worker crashed.")
                with open_artifact(folder, "status", 4) as stream:
                    raw = stream.read(4)
                if len(raw) != 4 or int.from_bytes(raw, "big") > self._lines:
                    raise ValueError("Invalid script status.")
                if code:
                    outcome = "Failed"
                    line = int.from_bytes(raw, "big")
                else:
                    self.report = read_report(folder)
                    images = read_figures(folder)
                    outcome = "Completed"
            except (OSError, ValueError) as exc:
                outcome = "Crashed"
                message = "Python worker exited without a result." if isinstance(exc, FileNotFoundError) else str(exc)
                self.output.emit(message + "\n", True)
        self._finish(outcome, images, line)

    def _finish(self, outcome, images, line):
        self._flush_timer.stop()
        self._kill_timer.stop()
        self._process.deleteLater()
        self._source = self._process = None
        try:
            self._tmp.cleanup()
        except OSError:
            self.output.emit("Could not remove temporary worker files.\n", True)
        self.finished.emit(outcome, images, line)
