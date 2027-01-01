"""Per-user runtime files. Never require a writable launch directory."""
import os
from pathlib import Path
import sys


def _directory(*, logs=False):
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / ("Logs" if logs else "Caches") / "WATCAD"
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", ""))
        if not root.is_absolute():
            root = home / "AppData" / "Local"
        return root / "WATCAD" / ("Logs" if logs else "Cache")
    root = Path(os.environ.get("XDG_STATE_HOME" if logs else "XDG_CACHE_HOME", ""))
    if not root.is_absolute():
        root = home / (".local/state" if logs else ".cache")
    return root / "watcad"


def configure_cache():
    os.environ.setdefault("MPLCONFIGDIR", str(_directory() / "matplotlib"))


def log_modeling_error(message):
    try:
        folder = _directory(logs=True)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (folder / "modeling-errors.log").open("a", encoding="utf-8") as stream:
            stream.write(message + "\n")
    except OSError:
        # Showing the original CAD error must still work if logging is unavailable.
        pass
