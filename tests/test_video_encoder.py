"""Real encoder smoke tests using synthetic images, without windows or capture."""
from pathlib import Path
import json
import shutil
import subprocess

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
from PySide6.QtGui import QColor, QImage
import pytest

from watcad.video.encoder import VideoEncoder, _verify_mp4


@pytest.fixture(scope="module", autouse=True)
def _app():
    existing = QCoreApplication.instance()
    app = existing or QCoreApplication([])
    yield app
    if not existing:
        app.shutdown()


def _record(path, action, *, fps=30, codec="MPEG-4"):
    encoder = VideoEncoder()
    loop = QEventLoop()
    timer = QTimer(singleShot=True, interval=10_000)
    timer.timeout.connect(loop.quit)
    result = []
    sent = 0

    def stop(*args):
        result.append(args)
        loop.quit()

    def next_frame():
        nonlocal sent
        sent += 1
        action(encoder, sent)

    encoder.ready.connect(next_frame)
    encoder.finished.connect(lambda name: stop("done", name))
    encoder.failed.connect(lambda message: stop("failed", message))
    encoder.cancelled.connect(lambda: stop("cancelled"))
    timer.start()
    encoder.start(path, 160, 90, fps, codec)
    if not result:
        loop.exec()
    assert len(result) == 1, "no terminal event or multiple events"
    assert set(path.parent.iterdir()) == {path}
    return result[0], sent


def _image(n):
    image = QImage(160, 90, QImage.Format.Format_RGBA8888)
    image.fill(QColor(n, n + 20, n + 40))
    return image


@pytest.mark.parametrize("fps", [24, 25, 30, 50, 60])
def test_encoding_with_delayed_producer_and_atomic_replace(tmp_path, fps):
    path = tmp_path / "動画.mp4"
    path.write_bytes(b"original")

    def send(encoder, i):
        def later():
            if path.read_bytes() == b"original":
                encoder.push(_image(i))
                if i == fps:
                    encoder.finish()

        QTimer.singleShot(2 if i % 3 == 0 else 0, later)

    result, sent = _record(path, send, fps=fps)
    assert result == ("done", str(path))
    assert sent == fps
    _verify_mp4(path, "MPEG-4", fps)
    with pytest.raises(ValueError, match="count"):
        _verify_mp4(path, "MPEG-4", fps - 1)
    with pytest.raises(ValueError):
        _verify_mp4(path, "H.264", fps)
    # Optional independent decode on developer machines with ffprobe.
    if probe := shutil.which("ffprobe"):
        report = subprocess.check_output([
            probe, "-v", "error", "-count_frames", "-of", "json",
            "-show_entries", "stream=codec_name,width,height,duration,r_frame_rate,nb_read_frames",
            str(path),
        ], timeout=10)
        assert json.loads(report)["streams"] == [{
            "codec_name": "mpeg4", "width": 160, "height": 90, "r_frame_rate": f"{fps}/1",
            "duration": "1.000000", "nb_read_frames": str(fps),
        }]


@pytest.mark.parametrize("action,expected", [
    (lambda encoder, i: encoder.cancel(), "cancelled"),
    (lambda encoder, i: encoder.push(_image(i)) if i < 4 else encoder.cancel(), "cancelled"),
    (lambda encoder, i: encoder.finish(), "failed"),
    (lambda encoder, i: encoder.push(QImage()), "failed"),
])
def test_cancel_or_failure_preserves_destination(tmp_path, action, expected):
    path = tmp_path / "saved.mp4"
    path.write_bytes(b"original")
    result, _ = _record(path, action)
    assert result[0] == expected
    assert path.read_bytes() == b"original"


def test_format_error_before_capture(tmp_path):
    path = tmp_path / "design.watPart"
    path.write_bytes(b"original")
    result, sent = _record(path, lambda e, i: e.cancel())
    assert result[0] == "failed" and ".mp4" in result[1]
    assert path.read_bytes() == b"original"
    assert not sent


def test_corrupt_output_fails_before_capture(tmp_path, monkeypatch):
    path = tmp_path / "saved.mp4"
    path.write_bytes(b"original")
    verify = _verify_mp4

    def corrupt(file: Path, codec, count):
        file.write_bytes(b"broken")
        verify(file, codec, count)

    monkeypatch.setattr("watcad.video.encoder._verify_mp4", corrupt)
    result, sent = _record(path, lambda e, i: e.cancel())
    assert result == ("failed", "Incomplete MP4 file.")
    assert not sent
    assert path.read_bytes() == b"original"
