"""Render the WATCAD app icon directly from SVG, without a running desktop."""

from pathlib import Path
from struct import pack

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/watcad/assets/app-icon.svg"
OUTPUT = ROOT / "docs/brand/icons"
PNG_SIZES = (16, 32, 64, 128, 256, 512, 1024)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def render_png(renderer, width, *, background=Qt.transparent):
    box = renderer.viewBoxF()
    height = round(width * box.height() / box.width())
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(background)
    with QPainter(image) as painter:
        renderer.render(painter)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise OSError(f"Cannot encode {width}px artwork")
    return bytes(buffer.data())


def icns(images):
    # Each record includes its 8-byte header. Retina and standard records
    # for the same physical resolution contain identical PNG data.
    sizes = {
        b"icp4": 16, b"icp5": 32, b"icp6": 64, b"ic07": 128,
        b"ic08": 256, b"ic09": 512, b"ic10": 1024,
        b"ic11": 32, b"ic12": 64, b"ic13": 256, b"ic14": 512,
    }
    records = b"".join(pack(">4sI", tag, 8 + len(images[size])) + images[size]
                       for tag, size in sizes.items())
    return pack(">4sI", b"icns", 8 + len(records)) + records


def ico(images):
    # The 16-byte directory entries address PNGs by absolute file offset.
    directory = bytearray(pack("<HHH", 0, 1, len(ICO_SIZES)))
    offset = len(directory) + 16 * len(ICO_SIZES)
    for size in ICO_SIZES:
        length = len(images[size])
        side = 0 if size == 256 else size
        directory.extend(pack("<BBBBHHII", side, side, 0, 0, 1, 32, length, offset))
        offset += length
    return directory + b"".join(images[size] for size in ICO_SIZES)


def main():
    renderer = QSvgRenderer(str(SOURCE))
    if not renderer.isValid() or renderer.viewBoxF().width() != renderer.viewBoxF().height():
        raise ValueError(f"Expected a square SVG at {SOURCE}")
    images = {size: render_png(renderer, size) for size in sorted(set(PNG_SIZES + ICO_SIZES))}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for size in PNG_SIZES:
        (OUTPUT / f"watcad-{size}.png").write_bytes(images[size])
    (OUTPUT / "watcad.icns").write_bytes(icns(images))
    (OUTPUT / "watcad.ico").write_bytes(ico(images))
    logo = OUTPUT.parent / "watcad.svg"
    if not renderer.load(str(logo)):
        raise ValueError(f"Cannot load {logo}")
    logo.with_suffix(".png").write_bytes(render_png(renderer, 1120, background=Qt.white))


if __name__ == "__main__":
    main()
