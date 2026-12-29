"""Agg snapshots for the script worker. Only the parent imports Qt.

The private file contains (width, height, RGBA) records and a zero-size
terminator. The reader treats all bytes from the worker as untrusted.
"""

import os
from pathlib import Path
import stat
import struct
import sys

_FILE = "plots.rgba"
_SIZE = struct.Struct(">II")
_MAX_SIDE = 4096
_MAX_BYTES = 64 * 1024**2
_MAX_COUNT = 10


def _checked_bytes(width, height, total, count):
    if not (0 < width <= _MAX_SIDE and 0 < height <= _MAX_SIDE):
        raise ValueError(f"Plot dimensions must be between 1 and {_MAX_SIDE} pixels per side.")
    size = width * height * 4
    if count >= _MAX_COUNT or total + size > _MAX_BYTES:
        raise ValueError(f"Plots exceed the limit of {_MAX_COUNT} figures or 64 MiB per run.")
    return size


def __getattr__(name):
    # Matplotlib imports the backend's FigureCanvas on the first figure.
    # Numerical scripts pay no Matplotlib import or font cache cost.
    if name == "FigureCanvas":
        global FigureCanvas
        from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas
        return FigureCanvas
    raise AttributeError(name)


def install_capture(folder: Path):
    """Install a nonblocking pyplot backend in a fresh worker only."""
    global show
    os.environ["MPLBACKEND"] = f"module://{__name__}"
    stream = None
    count = total = 0

    def show(*, block=None):
        nonlocal stream, count, total
        plt = sys.modules.get("matplotlib.pyplot")
        if plt is None:
            return
        for number in plt.get_fignums():
            fig = plt.figure(number)
            # Match pyplot's usual blocking show lifecycle without a GUI loop.
            # Users may keep a Figure and save it again at its original DPI.
            dpi = fig.dpi
            try:
                fig.set_dpi(max(dpi, 180))
                canvas = fig.canvas
                width, height = canvas.get_width_height()
                size = _checked_bytes(width, height, total, count)
                canvas.draw()
                pixels = canvas.buffer_rgba()
                if pixels.nbytes != size:
                    raise ValueError("The figure changed size during rendering.")
                if stream is None:
                    stream = (folder / _FILE).open("xb")
                stream.write(_SIZE.pack(width, height))
                stream.write(pixels)
                total += size
                count += 1
            finally:
                fig.set_dpi(dpi)
            plt.close(fig)

    def finish():
        show()
        if stream is not None:
            stream.write(_SIZE.pack(0, 0))
            stream.close()

    return finish


def open_artifact(folder, name, max_size):
    """Open a fixed-name worker output without following links or blocking on FIFOs."""
    if not name or Path(name).name != name or name == "..":
        raise ValueError("Invalid script output name.")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    directory = os.open(folder, flags | os.O_DIRECTORY)
    try:
        fd = os.open(name, flags, dir_fd=directory)
    finally:
        os.close(directory)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > max_size:
        os.close(fd)
        raise ValueError("Invalid script output file.")
    return os.fdopen(fd, "rb")


def read_figures(folder: Path) -> list:
    """Return detached images, only after validating a complete run."""
    try:
        stream = open_artifact(folder, _FILE, _MAX_BYTES + _SIZE.size * (_MAX_COUNT + 1))
    except FileNotFoundError:
        return []
    from PySide6.QtGui import QImage

    images = []
    total = 0
    with stream:
        while True:
            header = stream.read(_SIZE.size)
            if len(header) != _SIZE.size:
                raise ValueError("Incomplete plot file.")
            width, height = _SIZE.unpack(header)
            if width == height == 0:
                if stream.read(1):
                    raise ValueError("Unexpected data after last plot.")
                return images
            size = _checked_bytes(width, height, total, len(images))
            pixels = stream.read(size)
            if len(pixels) != size:
                raise ValueError("Incomplete plot image.")
            image = QImage(pixels, width, height, 4 * width, QImage.Format.Format_RGBA8888).copy()
            if image.isNull():
                raise ValueError("Could not load plot image.")
            images.append(image)
            total += size
