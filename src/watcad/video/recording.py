"""A single in-flight frame connects the GUI renderer to the MP4 encoder."""
from time import monotonic

from PySide6.QtCore import QObject, QTimer, Qt, Signal

from .encoder import VideoEncoder
from .manual import FrameClock, ManualCapture, fit
from .timeline import Timeline


def make_timeline(window, path):
    from .scene import can_loop, motion_times
    if path.mode != "motion":
        return Timeline(path)
    return Timeline(path, motion_times(window, path), can_loop(window, path))


class Recording(QObject):
    progress = Signal(int, str)
    done = Signal(str, bool)

    def __init__(self, window, panel, path, *, source=None, crop=None):
        super().__init__(panel)
        self.window, self.panel, self.path = window, panel, path
        self.source, self.crop = source, crop
        self.clock = FrameClock(path.fps, path.frames)
        self.scene = self.capture = self.fitted = None
        self.timeline = make_timeline(window, path) if not source else None
        self.next_frame = QTimer(self, singleShot=True)
        self.next_frame.setTimerType(Qt.PreciseTimer)
        self.next_frame.timeout.connect(self._frame)
        self.encoder = VideoEncoder(self)
        self.encoder.ready.connect(self._frame)
        self.encoder.finished.connect(self._saved)
        self.encoder.failed.connect(self._failed)
        self.encoder.cancelled.connect(self._cancelled)
        self.error = ""
        self.ended = self.finishing = False

    def start(self, target):
        path = self.path
        self.encoder.start(target, path.width, path.height, path.fps, path.codec)

    def _frame(self):
        if self.ended or self.finishing:
            return
        path = self.path
        try:
            if self.timeline:
                if self.scene is None:
                    from .scene import VideoScene
                    self.scene = VideoScene(self.window, path)
                    self.scene.start()
                self.scene.seek(*self.timeline.frame(self.clock.captured))
                frame = self.scene.frame(path.width, path.height)
                self.clock.captured += 1
            else:
                if not self.capture:
                    self.capture = ManualCapture(self.window, self.panel, self.source == "WATCAD Window")
                previous = self.clock.last
                frame = self.clock.next(monotonic(), self.capture)
                if frame is None:
                    if self.clock.paused is not None:
                        self.progress.emit(self.clock.captured, "Paused · Return to a CAD view and close private windows.")
                        self.next_frame.start(80)
                    else:
                        self.next_frame.start(5)
                    return
                if frame is not previous:
                    self.fitted = fit(frame, path.width, path.height, self.crop)
                frame = self.fitted
            i = self.clock.captured
            label = "Recording" if self.source else "Rendering"
            self.progress.emit(i, f"{label}  ·  {i/path.fps:.2f} / {path.frames/path.fps:g} s")
            self.encoder.push(frame)
            if i == path.frames:
                self.finish()
        except Exception as error:
            # This is a Qt slot. Do not unwind an exception into the event loop.
            self.error = str(error) or type(error).__name__
            self.cancel()

    def finish(self):
        if self.ended or self.finishing:
            return
        if not self.clock.captured:
            return self.cancel()
        self.next_frame.stop()
        self.finishing = True
        self.encoder.finish()

    def cancel(self):
        self.next_frame.stop()
        self.encoder.cancel()

    def _saved(self, filename):
        message = f"Saved {self.clock.captured} frames"
        if self.source:
            message += f" · {self.clock.repeats} repeated"
        self._end(message + "\n" + filename, False)

    def _failed(self, error):
        self._end(error, True)

    def _cancelled(self):
        self._end(self.error or "Recording cancelled.", bool(self.error))

    def _end(self, message, failed):
        if self.ended:
            return
        self.ended = True
        self.next_frame.stop()
        try:
            if self.scene is not None:
                self.scene.restore()
            if self.capture is not None:
                self.capture.close()
        finally:
            self.done.emit(message, failed)
            self.deleteLater()
