"""Internal JSON snapshot schema. Not a .watSim reader or a migration tool."""
from dataclasses import asdict, fields, is_dataclass
from functools import cache
import json
from math import isfinite
from typing import TYPE_CHECKING, get_args, get_origin, get_type_hints

from .quality import GeneratedMesh

if TYPE_CHECKING:
    from .state import Snapshot


# v1 lacks independent side inventories and relative representative motion.
_VERSION = 2


@cache
def _schema(cls):
    hints = get_type_hints(cls)
    return {field.name: hints[field.name] for field in fields(cls)}


def _restore(kind, value):
    """Decode only the statically declared record tree, with no type names in data."""
    args = get_args(kind)
    if type(None) in args:
        return None if value is None else _restore(args[0], value)
    if is_dataclass(kind):
        schema = _schema(kind)
        if not isinstance(value, dict) or value.keys() != schema.keys():
            raise ValueError(f"Invalid fields for {kind.__name__}.")
        return kind(**{key: _restore(field, value[key]) for key, field in schema.items()})
    if get_origin(kind) is tuple:
        if not isinstance(value, list):
            raise ValueError("Expected an array.")
        if args[-1] is Ellipsis:
            return tuple(_restore(args[0], v) for v in value)
        return tuple(_restore(field, v) for field, v in zip(args, value, strict=True))
    if kind is float and type(value) in (float, int) and isfinite(value):
        return value
    if kind in (bool, str, int) and type(value) is kind:
        return value
    raise ValueError(f"Invalid {kind} field.")


def restorable_candidate(mesh: GeneratedMesh) -> bool:
    """Allow failed inspections to round-trip only when the record itself is sound."""
    try:
        _restore(GeneratedMesh, json.loads(json.dumps(asdict(mesh), allow_nan=False)))
    except (ValueError, TypeError, OverflowError):
        return False
    return True


def dumps(snapshot: "Snapshot") -> str:
    return json.dumps({"schema": _VERSION, "snapshot": asdict(snapshot)}, allow_nan=False, ensure_ascii=False)


def loads(text: str) -> "Snapshot":
    from .state import Snapshot

    data = json.loads(text)
    if (not isinstance(data, dict) or set(data) != {"schema", "snapshot"}
            or type(data["schema"]) is not int or data["schema"] != _VERSION):
        raise ValueError("Unsupported mesh history schema.")
    snapshot = _restore(Snapshot, data["snapshot"])
    if snapshot.committed and snapshot.committed.issues():
        raise ValueError("Invalid committed mesh evidence.")
    if any(not result.valid_inputs() for result in snapshot.results):
        raise ValueError("Invalid result mesh or case evidence.")
    return snapshot
