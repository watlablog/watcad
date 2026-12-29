"""Headless QProcess tests. No QWidget, window server, or desktop input."""

import os
import sys
from textwrap import dedent
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from watcad.pyscript.runner import ScriptRunner
from watcad.pyscript.security import MAX_SOURCE_BYTES


@pytest.fixture(scope="module", autouse=True)
def core():
    app = QCoreApplication.instance()
    if app:
        yield app
    else:
        app = QCoreApplication(["watcad-script-tests"])
        yield app
        app.shutdown()


def _run(runner, folder, source, *, on_data=None, before_start=None):
    loop = QEventLoop()
    guard = QTimer(singleShot=True, interval=20000)
    guard.timeout.connect(loop.quit)
    events, outputs, done = [], [], []

    def collect(text, error):
        outputs.append((text, error))
        if on_data:
            on_data(text, error)

    def state(name):
        events.append(name)
        if name == "Starting" and before_start:
            before_start()

    def finish(*result):
        done.append(result)
        loop.quit()

    runner.stateChanged.connect(state)
    runner.output.connect(collect)
    runner.finished.connect(finish)
    guard.start()
    runner.start(dedent(source), folder)
    if not done:
        loop.exec()
    if runner.running:
        runner.stop()
        guard.start(3000)
        loop.exec()
        pytest.fail("ScriptRunner did not finish in time.")
    runner.stateChanged.disconnect(state)
    runner.output.disconnect(collect)
    runner.finished.disconnect(finish)
    assert len(done) == 1
    out = "".join(text for text, err in outputs if not err)
    err = "".join(text for text, err in outputs if err)
    return done[0], events, out, err


def test_isolation_and_restart(tmp_path, monkeypatch):
    runner = ScriptRunner()
    monkeypatch.setenv("WATCAD_DUMMY_SECRET", "fake")
    monkeypatch.setenv("OMP_NUM_THREADS", "77")
    (tmp_path / "numpy.py").write_text("raise RuntimeError('imported working folder')")
    terminal, states, out, err = _run(runner, tmp_path, """\
        import numpy, os, sys
        assert "WATCAD_DUMMY_SECRET" not in os.environ
        assert os.environ["OMP_NUM_THREADS"] == "1"
        assert not sys.stdin.read()
        a = 42
        print("日本語", end="")
        print("注意", file=sys.stderr)
    """)
    assert (terminal, states, out, err) == (("Completed", [], 0), ["Starting", "Running"], "日本語", "注意\n")
    assert os.environ["OMP_NUM_THREADS"] == "77"
    assert os.environ["WATCAD_DUMMY_SECRET"] == "fake"
    terminal, _, _, err = _run(runner, tmp_path, "\n\nprint(a)")
    assert terminal == ("Failed", [], 3) and "NameError" in err
    terminal, _, _, _ = _run(runner, tmp_path, "import os\nos._exit(0)")
    assert terminal == ("Crashed", [], 0)
    terminal, _, out, _ = _run(runner, tmp_path, "print(42)")
    assert terminal == ("Completed", [], 0) and out.strip() == "42"


def test_start_errors_and_cancel_during_start(tmp_path, monkeypatch):
    runner = ScriptRunner()
    with pytest.raises(ValueError, match="1 MiB"):
        runner.start("あ" * (MAX_SOURCE_BYTES // 3 + 1), tmp_path)
    with pytest.raises(ValueError, match="Working Folder"):
        runner.start("pass", tmp_path / "missing")
    terminal, states, _, _ = _run(runner, tmp_path, 'open("unexpected","w")', before_start=runner.stop)
    assert terminal == ("Cancelled", [], 0) and states == ["Starting", "Stopping"]
    assert not (tmp_path / "unexpected").exists()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "executable", str(tmp_path / "unavailable"))
        terminal, _, _, err = _run(runner, tmp_path, "pass")
        assert terminal == ("Failed", [], 0) and "Could not start Python" in err
    assert _run(runner, tmp_path, "pass")[0] == ("Completed", [], 0)


def test_stop_infinite_script_after_partial_line(tmp_path):
    runner = ScriptRunner()
    blocked = []

    def request_stop(text, err):
        if not err and "ready" in text:
            try:
                runner.start("pass", tmp_path)
            except ValueError as exc:
                blocked.append(str(exc))
            runner.stop()
            runner.stop()

    terminal, states, out, _ = _run(runner, tmp_path, """
        import time
        print("ready", end="")
        while True:
            time.sleep(0.1)
    """, on_data=request_stop)
    assert terminal == ("Cancelled", [], 0)
    assert states == ["Starting", "Running", "Stopping"]
    assert out == "ready" and len(blocked) == 1 and "already running" in blocked[0]
    assert _run(runner, tmp_path, "pass")[0] == ("Completed", [], 0)


@pytest.mark.skipif(os.name != "posix", reason="Unix process session")
def test_stop_also_stops_stubborn_child(tmp_path):
    import fcntl
    runner = ScriptRunner()

    def stop(text, err):
        if "ready" in text and not err:
            runner.stop()

    terminal, states, out, err = _run(runner, tmp_path, """
        import os, signal, subprocess, sys, time
        assert os.getpid() == os.getpgrp()
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        child = ("import fcntl,time; lock=open('child.lock','w'); "
                 "fcntl.flock(lock,fcntl.LOCK_EX); print('ready', flush=True); time.sleep(6)")
        subprocess.Popen([sys.executable, "-I", "-c", child])
        time.sleep(6)
    """, on_data=stop)
    assert terminal == ("Cancelled", [], 0) and states[-1] == "Stopping", err
    assert out.strip() == "ready"
    # Test the child's resources rather than whether init has reaped its PID.
    with (tmp_path / "child.lock").open() as lock:
        for _ in range(50):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(.02)
        else:
            pytest.fail("A child of the script is still running.")


def test_throttled_raw_output_and_utf8(tmp_path):
    runner = ScriptRunner()
    terminal, _, out, err = _run(runner, tmp_path, """
        import os, time
        os.write(1, bytes([0xe6]))
        time.sleep(0.12)
        os.write(1, bytes([0x97, 0xa5]))
        os.write(2, b"a" * 2_000_000 + b"-end")
    """)
    assert terminal == ("Completed", [], 0)
    assert out == "日"
    assert "Output truncated" in err and err.endswith("-end") and len(err) < 2_000_000


def test_bursts_are_chunked_without_dropping_normal_output(tmp_path):
    runner = ScriptRunner()
    chunks = []
    terminal, _, out, err = _run(runner, tmp_path, "print('あ' * 100_000)",
                                 on_data=lambda text, _: chunks.append(text))
    assert terminal == ("Completed", [], 0) and err == ""
    assert out == "あ" * 100_000 + "\n"
    assert len(chunks) > 1 and max(map(len, chunks)) <= 8192


def test_reentrant_restart_on_completion(tmp_path):
    runner = ScriptRunner()
    loop = QEventLoop()
    guard = QTimer(singleShot=True, interval=5000)
    guard.timeout.connect(loop.quit)
    done = []

    def finish(status, *_):
        done.append(status)
        if len(done) == 1:
            runner.start("pass", tmp_path)
        else:
            loop.quit()

    runner.finished.connect(finish)
    guard.start()
    runner.start("1 / 0", tmp_path)
    loop.exec()
    assert done == ["Failed", "Completed"] and not runner.running


def test_figure_completion_and_error_after_show(tmp_path):
    runner = ScriptRunner()
    plotting = "import matplotlib.pyplot as plt\nplt.plot([1,2,3])\nplt.show()\n"
    terminal, _, _, err = _run(runner, tmp_path, plotting)
    status, images, line = terminal
    assert (status, line) == ("Completed", 0), err
    assert len(images) == 1 and not images[0].isNull()
    terminal, _, _, _ = _run(runner, tmp_path, plotting + "raise RuntimeError()")
    assert terminal == ("Failed", [], 4)
    assert not list(tmp_path.iterdir())
