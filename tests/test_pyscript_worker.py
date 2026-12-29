"""Exercise the actual isolated interpreter. No Qt application or display."""

import os
import subprocess
import sys

import pytest


def _invoke(directory, source):
    out = directory / "ipc"
    out.mkdir()
    env = {"MPLBACKEND": "Agg", "MPLCONFIGDIR": str(out / "mpl"),
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1",
           "PATH": os.defpath}
    cmd = [sys.executable, "-I", "-u", "-X", "utf8", "-m", "watcad.pyscript.worker", str(out)]
    result = subprocess.run(cmd, cwd=directory, env=env, input=source, capture_output=True,
                            encoding="utf-8", timeout=15)
    status = out / "status"
    assert status.exists(), result.stderr
    return result, int.from_bytes(status.read_bytes(), "big")


def test_scientific_script_and_relative_paths(tmp_path):
    result, line = _invoke(tmp_path, """
from pathlib import Path
import numpy as np
import scipy.linalg
import sys
import warnings

assert __name__ == "__main__"
assert sys.flags.isolated and sys.stdin.read() == ""
assert str(Path.cwd()) not in sys.path
assert "watcad.pyscript.runner" not in sys.modules
assert "PySide6" not in sys.modules
assert "matplotlib.pyplot" not in sys.modules
m, k = 2., 1000.
omega2 = scipy.linalg.eigvalsh([[k]], [[m]])[0]
print(f"固有振動数 {np.sqrt(omega2) / (2 * np.pi):.3f} Hz")
Path("計算.txt").write_text("完了", encoding="utf-8")
warnings.warn("example")
""")
    assert (result.returncode, line) == (0, 0), result.stderr
    assert result.stdout == "固有振動数 3.559 Hz\n"
    assert "UserWarning: example" in result.stderr
    assert (tmp_path / "計算.txt").read_text(encoding="utf-8") == "完了"


@pytest.mark.parametrize(("source", "message", "expected"), [
    ("\n\n\nif True", "SyntaxError", 4),
    ("def f():\n    raise RuntimeError('失敗')\nf()", "RuntimeError: 失敗", 2),
    ("\ninput('value?')", "input() is unavailable", 2),
    ("\nraise SystemExit(2)", "SystemExit: 2", 2),
])
def test_errors_refer_to_original_editor_line(tmp_path, source, message, expected):
    result, line = _invoke(tmp_path, source)
    assert result.returncode and message in result.stderr
    assert f'File "<WATCAD Script>", line {expected}' in result.stderr
    assert line == expected
