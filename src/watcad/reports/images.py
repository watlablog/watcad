"""Bounded PNG/JPEG import and export. Never use a file name from the document."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import re
import struct
from typing import NamedTuple
from zlib import crc32

from PIL import Image

MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 40 * 1024**2
MAX_SIDE = 16_384
PRESETS = ("Original", "Lossless", "High Quality", "Standard", "Compact", "Custom")
_LIMITS = {"High Quality": 2560, "Standard": 1920, "Compact": 1280}
_PNG = b"\x89PNG\r\n\x1a\n"


class EncodedImage(NamedTuple):
    mime: str
    width: int
    height: int
    data: bytes

    @property
    def format(self):
        return self.mime.split("/")[-1].upper()

    @property
    def size(self):
        return len(self.data)


def _dimensions(width, height):
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE and width * height <= MAX_PIXELS):
        raise ValueError("Image exceeds 16,384 pixels per side or 40 Mi pixels in total.")


def _size(size):
    if not 0 < size <= MAX_BYTES:
        raise ValueError("An image must be nonempty and at most 128 MiB.")


def _orientation(data):
    # Only consult the orientation tag. Never re-emit EXIF (GPS, camera IDs, etc.).
    exif = Image.Exif()
    exif.load(data)
    return exif.get(274, 1)


def _png(data):
    """Filter metadata before Pillow reads even compressed text or ICC chunks."""
    parts = [memoryview(data)[:8]]
    i, orientation = 8, 1
    for _ in range(65536):
        if i + 12 > len(data):
            break
        length, kind = struct.unpack_from(">I4s", data, i)
        end = i + 12 + length
        chunk = memoryview(data)[i:end]
        if end > len(data) or crc32(chunk[4:-4]) != int.from_bytes(chunk[-4:], "big"):
            raise ValueError("Corrupt PNG image.")
        if i == 8:
            if kind != b"IHDR" or length != 13:
                raise ValueError("Invalid PNG header.")
            _dimensions(*struct.unpack_from(">II", chunk, 8))
        # Preserve compressed pixels, palette, transparency and standard colour data.
        if kind in (b"sRGB", b"gAMA", b"cHRM") and length not in (1, 4, 32):
            raise ValueError("Corrupt PNG colour metadata.")
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"sRGB", b"gAMA", b"cHRM"):
            parts.append(chunk)
        elif kind == b"eXIf" and length <= 65535:
            orientation = _orientation(bytes(chunk[8:-4]))
        elif kind == b"acTL":
            raise ValueError("Animated images are not supported.")
        elif kind[0] & 32 == 0:
            raise ValueError("Unsupported PNG data.")
        if kind == b"IEND" and length == 0:
            return b"".join(parts), orientation
        i = end
    raise ValueError("Invalid or incomplete PNG image.")


def _jpeg(data):
    """Keep compressed scans, including progressive scans, without a lossy transcode."""
    parts = [memoryview(data)[:2]]
    i, orientation = 2, 1
    for _ in range(65536):
        if i + 1 >= len(data) or data[i] != 0xff:
            break
        while i + 1 < len(data) and data[i + 1] == 0xff:
            i += 1
        if i + 1 >= len(data):
            break
        marker = data[i + 1]
        if marker == 0xd9:
            parts.append(b"\xff\xd9")
            return b"".join(parts), orientation
        length = int.from_bytes(data[i + 2:i + 4], "big")
        end = i + 2 + length
        if length < 2 or end > len(data):
            break
        payload = data[i + 4:i + 9]
        if marker == 0xda:  # SOS. FF00 and restart markers belong to the scan.
            next_marker = _SCAN_END.search(data, end)
            if not next_marker:
                break
            end = next_marker.start()
        if marker == 0xe1 and payload == b"Exif\0":
            orientation = _orientation(data[i + 4:end])
        elif (marker == 0xe0 and payload == b"JFIF\0" and length == 16
              or marker == 0xee and payload == b"Adobe" and length == 14
              or not 0xe0 <= marker <= 0xef and marker != 0xfe):
            parts.append(memoryview(data)[i:end])
        i = end
    raise ValueError("Invalid or incomplete JPEG image.")


_SCAN_END = re.compile(rb"\xff[^\x00\xff\xd0-\xd7]")
_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE, 8: Image.Transpose.ROTATE_90,
}


def _encode(image, fmt="PNG", *, level=6, quality=92):
    out = BytesIO()
    options = {"compress_level": level} if fmt == "PNG" else {"quality": quality, "subsampling": 0}
    image.save(out, format=fmt, **options)
    _size(out.tell())
    return EncodedImage(f"image/{fmt.lower()}", image.width, image.height, out.getvalue())


def _read(data):
    _size(len(data))
    try:
        if data.startswith(_PNG):
            clean, orientation = _png(data)
        elif data.startswith(b"\xff\xd8"):
            clean, orientation = _jpeg(data)
        else:
            raise ValueError("Choose a static PNG or JPEG image.")
        image = Image.open(BytesIO(clean), formats=("PNG", "JPEG"))
        _dimensions(*image.size)
        image.load()
        if orientation in _TRANSPOSE:
            image = image.transpose(_TRANSPOSE[orientation])
            if image.mode == "CMYK":
                image = image.convert("RGB")
            return _encode(image), image
        return EncodedImage(f"image/{image.format.lower()}", *image.size, clean), image
    except (Image.DecompressionBombError, OSError, EOFError, SyntaxError, IndexError,
            TypeError, OverflowError, KeyError, struct.error) as exc:
        raise ValueError("Invalid or oversized PNG or JPEG image.") from exc


def decode(data: bytes) -> EncodedImage:
    """Validate pixels and remove private metadata before use, even for Original."""
    return _read(data)[0]


def read_image(path) -> EncodedImage:
    path = Path(path)
    try:
        if not path.is_file():
            raise ValueError("Choose a local image file.")
        _size(path.stat().st_size)
        with path.open("rb") as stream:
            return decode(stream.read(MAX_BYTES + 1))
    except OSError as exc:
        raise ValueError("Unable to read the image file.") from exc


def from_rgba(width, height, data) -> EncodedImage:
    _dimensions(width, height)
    if memoryview(data).nbytes != width * height * 4:
        raise ValueError("Unexpected RGBA buffer size.")
    return _encode(Image.frombytes("RGBA", (width, height), data))


def png_rgba(width, height, data) -> bytes:
    return from_rgba(width, height, data).data


def from_qimage(image) -> EncodedImage:
    from PySide6.QtGui import QImage, QPixmap
    if isinstance(image, QPixmap):
        image = image.toImage()
    if not isinstance(image, QImage) or image.isNull():
        raise ValueError("Invalid clipboard image.")
    _dimensions(image.width(), image.height())
    pixels = image.convertToFormat(QImage.Format.Format_RGBA8888)
    # Even a RGBA image can have padding on each row.
    if pixels.bytesPerLine() != pixels.width() * 4:
        pixels = pixels.copy()
    return from_rgba(pixels.width(), pixels.height(), pixels.constBits())


def compress(data: bytes, preset="High Quality", *, max_width=None, max_height=None,
             format="Original", quality=92, level=9, keep_aspect=True, preserve_alpha=True,
             resampling="Lanczos") -> EncodedImage:
    """Transform an export copy. No preset enlarges images or flattens transparency."""
    if preset not in PRESETS or format not in ("Original", "PNG", "JPEG"):
        raise ValueError("Invalid compression preset or format.")
    if not (1 <= quality <= 100 and 0 <= level <= 9):
        raise ValueError("JPEG quality or PNG compression level is invalid.")
    original, image = _read(data)
    if preset == "Original":
        return original
    limit = _LIMITS.get(preset, MAX_SIDE)
    bounds = (min(limit, max_width or limit), min(limit, max_height or limit))
    if preset == "Lossless":
        if original.format == "JPEG" or original.data[24] == 16:
            return original
        bounds = image.size
        format, preserve_alpha = "Original", True
    if min(bounds) < 1:
        raise ValueError("Maximum dimensions must be positive.")
    target = original.format if format == "Original" else format
    smaller = image.width > bounds[0] or image.height > bounds[1]
    if not smaller and original.format == target == "JPEG" and format == "Original":
        return original
    if image.mode == "CMYK":
        image = image.convert("RGB")
    if image.mode in ("P", "LA", "PA") or "transparency" in image.info:
        image = image.convert("RGBA" if image.has_transparency_data else "RGB")
    if image.mode == "RGBA":
        if preserve_alpha and target == "JPEG" and image.getextrema()[3][0] < 255:
            raise ValueError("For JPEG, turn off Preserve Transparency to use a white background.")
        if not preserve_alpha or target == "JPEG":
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.getchannel("A"))
            image = background
    if smaller:
        try:
            method = Image.Resampling[resampling.upper()]
        except KeyError as exc:
            raise ValueError("Invalid resampling method.") from exc
        if keep_aspect:
            image.thumbnail(bounds, method)
        else:
            image = image.resize(tuple(map(min, image.size, bounds)), method)
    if target == "JPEG" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    result = _encode(image, target, level=level, quality=quality)
    # Do not spend more bytes for an equivalent file. Custom is explicit.
    if (preset != "Custom" and not smaller and target == original.format
            and result.size >= original.size):
        return original
    return result
