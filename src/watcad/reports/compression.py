"""Image-only operations on copies of the report library, with no model changes."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
import re

from . import images


def compress(data: bytes, preset="High Quality", **options) -> bytes:
    """Export an optimized copy without replacing the original asset."""
    return images.compress(data, preset, **options).data


def usages(library):
    rows = defaultdict(list)
    for entry in library.items.values():
        for use in entry.usages:
            rows[use.asset].append((entry.uid, use.uid))
    return rows


def embedded(library):
    return library.assets.keys() - {c.asset for c in library.captures.values()}


def bytes_freed(library, remove):
    """Count shared content only if every logical asset pointing to it is removed."""
    removable, kept = {}, set()
    for uid, asset in library.assets.items():
        if uid in remove:
            removable[asset.blob.digest] = asset.blob.size
        else:
            kept.add(asset.blob.digest)
    return sum(size for digest, size in removable.items() if digest not in kept)


def replace_image(library, uid, image, occurrence=None):
    """Use a new logical identity when changing a single occurrence."""
    if uid not in embedded(library):
        raise ValueError("This image is read-only.")
    result = library.copy()
    if occurrence is None:
        result.replace_asset(uid, *image)
        return result, uid
    if occurrence not in usages(library)[uid]:
        raise ValueError("The selected occurrence has changed.")
    new = result.add_asset(library.assets[uid].name, *image, source="File")
    result.replace_usage(*occurrence, new)
    return result, new


def rename(library, uid, name):
    if uid not in embedded(library):
        raise ValueError("This image is read-only.")
    name = name.strip()
    if not name or not name.isprintable() or len(name.encode()) > 512:
        raise ValueError("Enter a single-line name of at most 512 UTF-8 bytes.")
    library.assets[uid] = replace(library.assets[uid], name=name,
                                  modified_at=datetime.now(UTC).isoformat())


@dataclass(frozen=True)
class Optimized:
    library: object
    ids: tuple[str, ...]
    before: int
    after: int


def optimize(library, ids, *, replace_originals=False, cancelled=lambda: False,
             progress=lambda count: None, **options):
    """Compress sequentially. The caller commits the completed copy in one undo step."""
    ids = tuple(dict.fromkeys(ids))
    if not ids or not set(ids) <= embedded(library):
        raise ValueError("Select embedded images to optimize.")
    result = library.copy()
    before = after = 0
    saved = []
    for i, uid in enumerate(ids, 1):
        if cancelled():
            return None
        asset = library.assets[uid]
        image = images.compress(bytes(asset.blob), **options)
        before += asset.blob.size
        after += image.size
        if replace_originals:
            result.replace_asset(uid, *image)
            saved.append(uid)
        else:
            name = asset.name.encode()[:480].decode("utf-8", errors="ignore") + " (optimized)"
            saved.append(result.add_asset(name, *image, source="Optimized"))
        progress(i)
    if cancelled():
        return None
    return Optimized(result, tuple(saved), before, after)


def filename(name, mime):
    # Never treat a display name from a document as an absolute or relative path.
    name = re.sub(r'[^\w\- .()]', "_", name)
    stem = re.sub(r'\.(?:png|jpe?g)$', '', name, flags=re.I)
    stem = stem.strip(" .").encode()[:180].decode("utf-8", errors="ignore")
    return (stem or "Image") + (".jpg" if mime == "image/jpeg" else ".png")


def export_new(directory, name, data):
    """Batch export does not overwrite, including when names collide."""
    image = images.decode(data)
    base = Path(directory) / filename(name, image.mime)
    for i in range(1, 100_001):
        path = base if i == 1 else base.with_stem(f"{base.stem} ({i})")
        try:
            stream = path.open("xb")
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(image.data)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path
    raise ValueError("Choose a different export folder.")
