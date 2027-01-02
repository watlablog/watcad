"""Silent MP4 output via the FFmpeg backend distributed with Qt Multimedia.

Only the current frame is held by the producer. The recorder drives requests,
so expensive rendering never has to run in lockstep with the encoder's clock.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage

from .model import validate_output


def _verify_mp4(path: Path, codec: str, count: int) -> None:
    """Check the single video track before replacing an existing file.

    Inspect just the ISO BMFF sample description and count. Some systems can
    advertise a codec and still fail at initialization or substitute another.
    """
    with path.open("rb") as file:
        def box(name, start, end):
            while start + 8 <= end:
                file.seek(start)
                size = int.from_bytes(file.read(4), "big")
                kind = file.read(4)
                if size == 1:
                    size = int.from_bytes(file.read(8), "big")
                if size < file.tell() - start or start + size > end:
                    break
                if kind == name:
                    return file.tell(), start + size
                start += size
            raise ValueError("Incomplete MP4 file.")

        region = (0, path.stat().st_size)
        for name in (b"moov", b"trak", b"mdia", b"minf", b"stbl"):
            region = box(name, *region)
        start, end = box(b"stsd", *region)
        box(b"avc1" if codec == "H.264" else b"mp4v", start + 8, end)
        start, end = box(b"stsz", *region)
        file.seek(start + 8)
        if end < start + 12 or int.from_bytes(file.read(4), "big") != count:
            raise ValueError("The MP4 frame count does not match the recording.")


class VideoEncoder(QObject):
    """Use start, then push exactly one QImage per ready (possibly delayed).

    finish flushes the last frame. A run emits precisely one terminal signal.
    Cancelled or failed recordings never replace the destination.
    """

    ready = Signal()
    finished = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._session = None
        self._temp = None
        self._timeout = QTimer(self, singleShot=True, interval=30_000)
        self._timeout.timeout.connect(lambda: self._abort("Video encoder timed out."))

    def start(self, path: Path, width: int, height: int, fps: int, codec: str):
        if self._session is not None:
            raise RuntimeError("A recording is already in progress.")
        self._codec = codec
        self._dest = Path(path).absolute()
        self._fps = fps
        try:
            validate_output(width, height, fps, 1, codec)
            self._size = QSize(width, height)
            if self._dest.suffix.lower() != ".mp4":
                raise ValueError("Select a file with an .mp4 extension.")
            self._temp = TemporaryDirectory(dir=self._dest.parent, prefix=".watcad-video-")
            self._begin(probe=True)
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            self._abort(str(exc))

    def _begin(self, *, probe: bool):
        # Keep Multimedia optional at CAD startup on minimal Linux desktops.
        from PySide6.QtMultimedia import (
            QMediaCaptureSession, QMediaFormat, QMediaRecorder, QVideoFrameInput,
        )

        fmt = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        codecs = QMediaFormat.VideoCodec
        fmt.setVideoCodec(codecs.H264 if self._codec == "H.264" else codecs.MPEG4)
        # Qt 6.8's isSupported() can reject a video-only format because
        # audioCodec is Unspecified. Check the actual video codec list.
        if fmt.videoCodec() not in fmt.supportedVideoCodecs(QMediaFormat.ConversionMode.Encode):
            raise ValueError(f"{self._codec} encoding is unavailable.")
        session = QMediaCaptureSession(self)
        self._session = session
        self._probe = probe
        self._file = Path(self._temp.name) / ("test.mp4" if probe else "result.mp4")
        self._count = 0
        self._waiting = self._finishing = False
        self._pending = None
        # Qt 6.8.0 may never request a frame when given a format hint. Both
        # preflight and recording provide RGB32 at the requested resolution.
        self._input = QVideoFrameInput(session)
        recorder = self._recorder = QMediaRecorder(session)
        session.setVideoFrameInput(self._input)
        session.setRecorder(recorder)
        recorder.setMediaFormat(fmt)
        recorder.setVideoResolution(self._size)
        recorder.setVideoFrameRate(self._fps)
        recorder.setQuality(QMediaRecorder.Quality.HighQuality)
        recorder.setOutputLocation(QUrl.fromLocalFile(str(self._file)))
        # Queued connections prevent recursion when the backend frees a slot
        # synchronously or when the preflight transitions to real recording.
        queued = Qt.ConnectionType.QueuedConnection
        self._input.readyToSendVideoFrame.connect(self._request, queued)
        recorder.errorOccurred.connect(self._error, queued)
        recorder.recorderStateChanged.connect(self._state_changed, queued)
        self._timeout.start()
        recorder.record()

    @Slot()
    def _request(self):
        if self._session is None or self.sender() is not self._input or self._waiting:
            return
        if self._pending is not None:
            self._drain()
        elif not self._finishing:
            self._waiting = True
            self._timeout.stop()  # The producer can pause for any length of time.
            if self._probe:
                image = QImage(self._size, QImage.Format.Format_RGB32)
                image.fill(Qt.GlobalColor.black)
                self.push(image)
                self._flush()
            else:
                self.ready.emit()

    def push(self, image: QImage):
        if self._session is None or self._finishing:
            return
        if not self._waiting or image.size() != self._size:
            self._abort("Unexpected frame or recording size.")
            return
        from PySide6.QtMultimedia import QVideoFrame

        self._waiting = False
        frame = QVideoFrame(image.convertToFormat(QImage.Format.Format_RGB32))
        frame.setStreamFrameRate(self._fps)
        frame.setStartTime(round(self._count * 1_000_000 / self._fps))
        frame.setEndTime(round((self._count + 1) * 1_000_000 / self._fps))
        self._pending = frame
        self._timeout.start()
        self._drain()

    def _drain(self):
        # sendVideoFrame can return False even after ready. Keep this frame
        # and retry it on the next signal instead of dropping or retiming it.
        if self._input.sendVideoFrame(self._pending):
            self._pending = None
            self._count += 1
            if self._finishing:
                self._recorder.stop()

    def finish(self):
        if self._session is not None and self._probe:
            self.cancel()
            return
        self._flush()

    def _flush(self):
        if self._session is None or self._finishing:
            return
        if not self._count and self._pending is None:
            self._abort("No frames were recorded.")
            return
        self._finishing = True
        self._timeout.start()
        if self._pending is None:
            self._recorder.stop()

    @Slot()
    def _state_changed(self):
        if self._session is None or self.sender() is not self._recorder:
            return
        from PySide6.QtMultimedia import QMediaRecorder

        if self._recorder.recorderState() != QMediaRecorder.RecorderState.StoppedState:
            return
        if not self._finishing or self._recorder.error() != QMediaRecorder.Error.NoError:
            self._abort(self._recorder.errorString() or "Recording stopped unexpectedly.")
            return
        try:
            self._dispose_session()
            _verify_mp4(self._file, self._codec, self._count)
            if self._probe:
                self._begin(probe=False)
                return
            self._file.replace(self._dest)
        except (OSError, ValueError, RuntimeError, ImportError) as exc:
            self._abort(str(exc))
            return
        self._cleanup()
        self.finished.emit(str(self._dest))

    @Slot()
    def _error(self):
        if self._session is not None and self.sender() is self._recorder:
            self._abort(self._recorder.errorString() or "Video encoding failed.")

    def cancel(self):
        if self._session is not None:
            self._cleanup()
            self.cancelled.emit()

    def _abort(self, reason):
        self._cleanup()
        if self._codec == "H.264":
            reason = reason.rstrip(". ") + ". You can try MPEG-4 instead."
        self.failed.emit(reason)

    def _dispose_session(self):
        self._timeout.stop()
        if self._session is not None:
            self._recorder.stop()
            self._session.deleteLater()
            self._session = self._recorder = self._input = self._pending = None

    def _cleanup(self):
        self._dispose_session()
        if self._temp is not None:
            self._temp.cleanup()
            self._temp = None
