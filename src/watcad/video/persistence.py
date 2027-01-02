"""Inert camera paths, independent of CAD geometry and solver inputs."""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .model import CameraPath

SCHEMA = (
    "CREATE TABLE camera_paths (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL) STRICT",
)
_MAX_TEXT = 8 * 1024**2
_MODES = {"part": ("part",), "product": ("product",),
          "static": ("setup", "mesh", "results"), "motion": ("motion",)}


def validate(paths: "tuple[CameraPath, ...]", owner: str):
    """A deleted case can leave a broken link. Never retarget it on load."""
    if not isinstance(paths, tuple):
        raise ValueError("Invalid camera path collection.")
    if not paths:
        return
    from .model import CameraPath
    ids, names = set(), set()
    for item in paths:
        if not isinstance(item, CameraPath) or item.mode not in _MODES[owner]:
            raise ValueError("The camera path is incompatible with this document.")
        if item.id in ids or item.name in names:
            raise ValueError("Choose a unique camera path name and ID.")
        ids.add(item.id)
        names.add(item.name)


def write(db, paths, owner):
    from ..storage import _encode
    validate(paths, owner)
    if not paths:
        raise ValueError("Missing camera paths.")
    payload = _encode([path.to_dict() for path in paths])
    if len(payload.encode()) > _MAX_TEXT:
        raise ValueError("Camera paths exceed the 8 MiB document limit.")
    db.execute("INSERT INTO camera_paths VALUES (1,?)", (payload,))


def read(db, owner):
    from ..storage import _decode
    from .model import CameraPath
    row = db.execute("SELECT payload FROM camera_paths WHERE id=1 AND length(CAST(payload AS BLOB))<=?",
                     (_MAX_TEXT,)).fetchone()
    if not row:
        raise ValueError("Missing or oversized camera paths.")
    records = _decode(row[0])
    if not isinstance(records, list) or not records or not all(isinstance(r, dict) for r in records):
        raise ValueError("Invalid camera paths.")
    try:
        paths = tuple(CameraPath.from_dict(r) for r in records)
        validate(paths, owner)
    except (TypeError, KeyError, IndexError, AttributeError, OverflowError) as error:
        raise ValueError("Invalid camera path settings.") from error
    return paths
