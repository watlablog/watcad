"""Script files and relative paths. The GUI process never changes directory."""

from importlib import metadata
from pathlib import Path
import platform
import shutil
import sys
import tempfile

from .. import __version__
from .security import MAX_SOURCE_BYTES


def environment_text():
    lines = [f"Python         {platform.python_version()}",
             f"Executable     {sys.executable}",
             f"WATCAD         {__version__}"]
    for package in ("NumPy", "SciPy", "Matplotlib"):
        try:
            version = metadata.version(package)
        except metadata.PackageNotFoundError:
            version = "Unavailable"
        lines.append(f"{package:<15}{version}")
    lines.append(f"OS             {platform.system()} {platform.release()} ({platform.machine()})")
    return "\n".join(lines)


def read_script(path: Path):
    if path.suffix.lower() != ".py" or not path.is_file():
        raise ValueError("Choose a Python source file (.py).")
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("The Python file exceeds 1 MiB.")
    if b"\0" in data:
        raise ValueError("Python source must be UTF-8 text without null characters.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Save this Python file as UTF-8 before importing it.") from exc


class WorkingFolder:
    """Keep temporary user outputs separate from disposable process artifacts."""

    def __init__(self):
        self.manual = None
        self.temporary = Path(tempfile.mkdtemp(prefix="watcad-script-files-")).resolve()
        info = self.temporary.stat()
        self._identity = info.st_dev, info.st_ino

    def current(self, document_path):
        if self.manual is not None:
            return self.manual
        return Path(document_path).absolute().parent if document_path else self.temporary

    def has_outputs(self):
        try:
            info = self.temporary.lstat()
        except FileNotFoundError:
            return False
        if (info.st_dev, info.st_ino) != self._identity or not self.temporary.is_dir():
            raise ValueError("The temporary working folder has been replaced.")
        return any(self.temporary.iterdir())

    def is_temporary(self, path):
        # Check filesystem identity as well as spelling on case-insensitive volumes.
        path = path.resolve()
        return any(p.exists() and (p.stat().st_dev, p.stat().st_ino) == self._identity
                   for p in (path, *path.parents))

    def copy_outputs(self, destination):
        # A new directory protects existing output even on case-insensitive volumes.
        if self.is_temporary(destination):
            raise ValueError("Choose a location outside the temporary folder.")
        if not self.has_outputs():
            raise ValueError("The temporary folder is empty.")
        for item in self.temporary.rglob("*"):
            if item.is_symlink() or not (item.is_dir() or item.is_file()):
                raise ValueError("Only regular files and folders can be copied. Check the temporary folder.")
        target = Path(tempfile.mkdtemp(prefix="WATCAD-Output-", dir=destination))
        shutil.copytree(self.temporary, target, symlinks=True, dirs_exist_ok=True)
        return target

    def cleanup(self):
        if self.temporary.exists():
            self.has_outputs()  # Do not remove a replacement directory.
            shutil.rmtree(self.temporary)
