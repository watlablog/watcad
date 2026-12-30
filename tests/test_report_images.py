"""Untrusted report images, preserving encoded originals, and non-destructive copies."""
from io import BytesIO
from struct import pack
from zlib import crc32

from PIL import Image, PngImagePlugin
import pytest

from watcad.reports import compression, images
from watcad.reports.library import Capture, Library


def encoded(fmt="PNG", size=(32, 18), *, mode="RGB", **kwargs):
    buffer = BytesIO()
    Image.new(mode, size, "blue").save(buffer, fmt, **kwargs)
    return buffer.getvalue()


@pytest.mark.parametrize(("fmt", "kwargs"), [
    ("PNG", {}), ("JPEG", {}), ("JPEG", {"progressive": True}),
])
def test_clean_original_and_metadata(tmp_path, fmt, kwargs):
    plain = encoded(fmt, **kwargs)
    path = tmp_path / "input"
    path.write_bytes(plain)
    result = images.read_image(path)
    assert result.data == plain and result.format == fmt
    assert images.compress(plain, "Original") == result
    assert images.decode(plain + b"private trailer") == result
    exif = Image.Exif()
    exif[270] = "private information"
    data = encoded(fmt, exif=exif, **kwargs)
    assert b"private" in data
    assert images.decode(data).data == plain
    exif[274] = 6
    rotated = images.decode(encoded(fmt, exif=exif, **kwargs))
    assert (rotated.width, rotated.height) == (18, 32)
    assert rotated.mime == "image/png"
    assert b"private" not in rotated.data
    assert images.decode(rotated.data) == rotated


def test_drop_text_chunks_and_keep_transparency():
    meta = PngImagePlugin.PngInfo()
    meta.add_text("filename", "private")
    meta.add_text("Source", "private", zip=True)
    data = encoded(pnginfo=meta, mode="RGBA")
    assert b"private" in data and images.decode(data).data == encoded(mode="RGBA")
    image = images.from_rgba(2, 1, b"\xff\xff\xff\0\0\0\0\xff")
    assert Image.open(BytesIO(images.compress(image.data).data)).getchannel("A").tobytes() == bytes([0, 255])
    with pytest.raises(ValueError, match="Transparency"):
        images.compress(image.data, "Custom", format="JPEG")
    flattened = images.compress(image.data, "Custom", format="JPEG", preserve_alpha=False)
    assert flattened.mime == "image/jpeg"


@pytest.mark.parametrize(("preset", "length"), [
    ("Original", 3000), ("Lossless", 3000), ("High Quality", 2560),
    ("Standard", 1920), ("Compact", 1280),
])
def test_presets(preset, length):
    original = encoded(size=(3000, 300))
    result = images.compress(original, preset)
    assert (result.width, result.height) == (length, length // 10)
    assert images.compress(encoded(), preset).width == 32
    assert images.decode(compression.compress(original, preset)) == result
    assert images.decode(original).width == 3000
    assert images.compress(encoded("JPEG"), preset).data == encoded("JPEG")


def test_custom_resize_and_premultiplied_transparency():
    original = encoded(size=(2100, 210))
    result = images.compress(original, "Custom", max_width=100, max_height=50, keep_aspect=False)
    assert result.width == 100 and result.height == 50
    jpg = images.compress(original, "High Quality", max_height=80, format="JPEG", quality=88)
    assert jpg.width == 800 and jpg.height == 80 and jpg.format == "JPEG"


@pytest.mark.parametrize("bad", [
    b"", b"<svg/>", b"\xff\xd8\xff\xff", b"\x89PNG\r\n\x1a\n",
    encoded()[:-1], encoded("JPEG")[:-1], encoded("GIF"), encoded()[:30] + b"X" + encoded()[31:],
])
def test_bad_images(bad):
    with pytest.raises(ValueError):
        images.decode(bad)


def test_resource_limits_are_checked_before_decompression(monkeypatch):
    plain = bytearray(encoded())
    for width, height in ((17000, 20), (8000, 8000)):
        plain[16:24] = pack(">II", width, height)
        plain[29:33] = pack(">I", crc32(plain[12:29]))
        with pytest.raises(ValueError, match="pixels"):
            images.decode(bytes(plain))
        with pytest.raises(ValueError, match="pixels"):
            images.from_rgba(width, height, b"")
    with pytest.raises(ValueError):
        images.from_rgba(1, 1, bytes(10))
    monkeypatch.setattr(images, "MAX_BYTES", 32)
    with pytest.raises(ValueError, match="MiB"):
        images.decode(encoded())


def test_batch_cancel_rollback_and_export(tmp_path):
    library = Library()
    ids = [library.add_asset("photo", *images.decode(encoded(size=(300, 10)))) for _ in range(2)]
    before = library.copy()
    assert not compression.bytes_freed(library, ids[:1])
    assert compression.bytes_freed(library, ids) == len(encoded(size=(300, 10)))
    progress = []
    opts = dict(replace_originals=True, preset="Custom", max_width=90)
    assert not compression.optimize(library, ids, cancelled=lambda: progress, progress=progress.append, **opts)
    assert progress == [1] and library == before
    result = compression.optimize(library, ids, **opts)
    assert library == before and result.library.assets[ids[0]].width == 90
    assert result.library.assets[ids[0]].blob is result.library.assets[ids[1]].blob
    copies = compression.optimize(library, ids, preset="Compact")
    assert len(copies.library.assets) == 4 and library == before
    with pytest.raises(ValueError):
        compression.optimize(library, ids, preset="Not supported")
    assert library == before
    new_data = images.decode(encoded(size=(2, 2)))
    changed, uid = compression.replace_image(library, ids[0], new_data)
    assert uid == ids[0] and changed.assets[uid].width == 2
    assert changed.assets[ids[1]].width == 300 and library == before
    for _ in range(2):
        out = compression.export_new(tmp_path, "../../outside.exe", new_data.data)
        assert out.parent == tmp_path and out.suffix == ".png" and out.read_bytes() == new_data.data
    assert len(list(tmp_path.iterdir())) == 2


def test_capture_read_only():
    library = Library()
    asset = library.add_asset("capture", *images.decode(encoded()))
    library.captures["c"] = Capture("c", "Photo", "{}", "", asset, "")
    assert not compression.embedded(library)
    with pytest.raises(ValueError):
        compression.replace_image(library, asset, images.decode(encoded()))
    with pytest.raises(ValueError):
        compression.rename(library, asset, "Name")
    with pytest.raises(ValueError):
        compression.optimize(library, [asset], replace_originals=True)
