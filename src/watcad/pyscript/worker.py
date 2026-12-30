"""One non-interactive Python invocation, launched only by ScriptRunner."""

import builtins
import linecache
from pathlib import Path
import sys
import traceback
from types import ModuleType

from .api import ScriptAPI
from .figures import install_capture
from .security import MAX_SOURCE_BYTES


_SCRIPT = "<WATCAD Script>"


def _no_input(prompt=""):
    raise EOFError("input() is unavailable in Python Script Editor. Set the value in your code.")


def _run(source, folder):
    # Make import __main__, dataclasses, inspect and tracebacks see the user's
    # own script. This process has normal OS permissions, not sandboxed exec.
    main = sys.modules["__main__"] = ModuleType("__main__")
    sys.argv[:] = [_SCRIPT]
    builtins.input = _no_input
    linecache.cache[_SCRIPT] = (len(source), None, source.splitlines(keepends=True), _SCRIPT)
    finish = install_capture(folder)
    api = main.wcad = ScriptAPI(folder)
    try:
        exec(compile(source, _SCRIPT, "exec"), main.__dict__)
    except SystemExit as exc:
        if exc.code not in (0, None):
            raise
    finish()
    api._finish()


def main():
    folder = Path(sys.argv[1])
    code = line = 0
    try:
        data = sys.stdin.buffer.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("The UTF-8 script exceeds 1 MiB.")
        _run(data.decode("utf-8"), folder)
    except BaseException as exc:
        code = 1
        tb = exc.__traceback__
        while tb and tb.tb_frame.f_code.co_filename == __file__:
            tb = tb.tb_next
        if isinstance(exc, SyntaxError) and exc.filename == _SCRIPT:
            line = exc.lineno or 0
        for frame, lineno in traceback.walk_tb(tb):
            if frame.f_code.co_filename == _SCRIPT:
                line = lineno
        traceback.print_exception(type(exc), exc, tb)

    # The GUI requires this fixed-size marker even for exit code zero (e.g.
    # os._exit() can skip the figure flush). stdout/stderr are text only.
    with (folder / "status").open("xb") as status:
        status.write(line.to_bytes(4, "big"))
    return code


if __name__ == "__main__":
    sys.exit(main())
