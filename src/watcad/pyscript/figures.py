"""Agg snapshots and NumPy images for the script worker. Only the parent imports Qt.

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


class ImageWriter:
    """Use one ordered stream and one pixel budget for all image sources."""

    def __init__(self, folder):
        self.path = folder / _FILE
        self.stream = None
        self.count = self.total = 0

    def _write(self, width, height, pixels):
        size = _checked_bytes(width, height, self.total, self.count)
        if pixels.nbytes != size:
            raise ValueError("The figure changed size during rendering.")
        if self.stream is None:
            self.stream = self.path.open("xb")
        self.stream.write(_SIZE.pack(width, height))
        self.stream.write(pixels)
        self.total += size
        self.count += 1

    def publish_image(self, image):
        import numpy as np

        if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[-1] not in (3, 4):
            raise ValueError("Expected a NumPy RGB or RGBA array of shape (height, width, 3 or 4).")
        height, width, channels = image.shape
        _checked_bytes(width, height, self.total, self.count)
        image = np.asarray(image)
        if image.dtype == np.uint8 and channels == 4:
            rgba = np.ascontiguousarray(image)
        else:
            if image.dtype != np.uint8 and image.dtype.kind != "f":
                raise ValueError("Expected uint8 or floating-point pixel values.")
            rgba = np.empty((height, width, 4), dtype=np.uint8)
            if channels == 3:
                rgba[..., 3] = 255
            if image.dtype == np.uint8:
                rgba[..., :3] = image
            else:
                # Limit temporary allocations even for large, strided float64 images.
                for row in range(0, height, 64):
                    block = image[row:row + 64]
                    if not (block.min() >= 0 and block.max() <= 1):
                        raise ValueError("Floating-point pixels must be finite and between 0 and 1.")
                    rgba[row:row + 64, :, :channels] = np.rint(block.astype(np.float64, copy=False) * 255)
        self._write(width, height, rgba)

    def show(self, *, block=None):
        plt = sys.modules.get("matplotlib.pyplot")
        if plt is None:
            return
        for number in plt.get_fignums():
            self.publish_figure(plt.figure(number))

    def publish_figure(self, fig):
        import matplotlib.pyplot as plt
        # Match pyplot's usual blocking show lifecycle without a GUI loop.
        # Users may keep a Figure and save it again at its original DPI.
        dpi = fig.dpi
        try:
            fig.set_dpi(max(dpi, 180))
            canvas = fig.canvas
            width, height = canvas.get_width_height()
            _checked_bytes(width, height, self.total, self.count)
            canvas.draw()
            self._write(width, height, canvas.buffer_rgba())
        finally:
            fig.set_dpi(dpi)
        plt.close(fig)

    def finish(self):
        if self.stream is not None:
            self.stream.write(_SIZE.pack(0, 0))
            self.stream.close()


def install_capture(folder: Path, writer=None):
    """Install a nonblocking pyplot backend in a fresh worker only."""
    global show
    os.environ["MPLBACKEND"] = f"module://{__name__}"
    writer = writer or ImageWriter(folder)
    show = writer.show

    def finish():
        writer.show()
        writer.finish()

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
