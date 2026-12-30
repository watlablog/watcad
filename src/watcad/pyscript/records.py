"""Immutable, inert script data shared by the document codecs and interpreter."""

from dataclasses import dataclass, replace
from hashlib import sha256
import json
import math

from .figures import _checked_bytes


@dataclass(frozen=True)
class Reference:
    alias: str
    key: str
    document: str = ""  # relative to owner for local records, linked identity otherwise
    numerical: bool = False


@dataclass(frozen=True)
class SavedResult:
    metadata: str
    output: str
    values: tuple[tuple[str, float, str], ...] = ()
    plots: tuple[tuple[int, int, bytes], ...] = ()


def _text(s, size, *, empty=False):
    return isinstance(s, str) and (empty or bool(s.strip())) and s.isprintable() and len(s.encode()) <= size


def validate_references(refs):
    names = set()
    if not isinstance(refs, tuple) or len(refs) > 1024:
        raise ValueError("Too many Python references.")
    for ref in refs:
        if (not isinstance(ref, Reference) or not _text(ref.alias, 128)
                or ref.alias in names or not _text(ref.key, 4096)
                or not _text(ref.document, 8192, empty=True) or type(ref.numerical) is not bool):
            raise ValueError("Invalid or duplicate Python reference.")
        names.add(ref.alias)


def validate_values(values):
    names = set()
    if not isinstance(values, tuple) or len(values) > 4096:
        raise ValueError("Publish at most 4096 values per run.")
    for row in values:
        if not isinstance(row, tuple) or len(row) != 3:
            raise ValueError("Invalid Python result row.")
        name, number, unit = row
        if (not _text(name, 256) or name in names or not _text(unit, 64, empty=True)
                or type(number) not in (int, float) or not math.isfinite(float(number))):
            raise ValueError("Publish a unique name, a finite number and a short unit.")
        names.add(name)


def validate_result(result):
    if (not isinstance(result, SavedResult) or not isinstance(result.metadata, str)
            or len(result.metadata.encode()) > 4 * 1024**2 or not isinstance(result.output, str)
            or len(result.output.encode()) > 1024**2 or "\0" in result.output
            or not isinstance(result.plots, tuple)):
        raise ValueError("Invalid or oversized Python result.")
    try:
        meta = json.loads(result.metadata)
    except RecursionError as exc:
        raise ValueError("Invalid Python metadata.") from exc
    if not isinstance(meta, dict):
        raise ValueError("Invalid Python metadata.")
    if "outputs" in meta:
        mapping = meta["outputs"]
        if not isinstance(mapping, dict) or set(mapping) != {"values", "figures"}:
            raise ValueError("Invalid published output names.")
        for kind, rows in (("values", result.values), ("figures", result.plots)):
            indices = mapping[kind]
            if (not isinstance(indices, dict) or len(indices) > len(rows)
                    or any(not _text(k, 512 if kind == "values" else 256)
                           or kind == "values" and (not k.isidentifier() or len(k) > 128)
                           or type(i) is not int or not 0 <= i < len(rows) for k, i in indices.items())
                    or len(set(indices.values())) != len(indices)):
                raise ValueError("Invalid published output index.")
    validate_values(result.values)
    total = 0
    for i, (width, height, data) in enumerate(result.plots):
        if type(width) is not int or type(height) is not int or not isinstance(data, bytes):
            raise ValueError("Invalid Python plot.")
        size = _checked_bytes(width, height, total, i)
        if len(data) != size:
            raise ValueError("Invalid Python plot size.")
        total += size


def encode(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(encode(value).encode()).hexdigest()


def remap(ref, mapping, *, same=True):
    """Copy only known identities. Numeric IDs in separate Parts can coincide."""
    if not ref.document and ref.key in mapping:
        return replace(ref, key=mapping[ref.key])
    return ref if same else replace(ref, document="unresolved")


def redirect(library, ids=None, *, occurrences=None):
    """Follow explicitly cloned external documents (never implicit relinks)."""
    if not library or not (ids or occurrences):
        return library

    def redirect_id(identity):
        if ids:
            return ids.get(identity, identity)
        # Product placements can point at two Finder copies with the same
        # document ID. Follow the chosen route, never a global UUID substitution.
        parts = identity.split("/")
        routes = occurrences
        for i, part in enumerate(parts):
            node, _, document = part.partition(":")
            if not document:  # An internal node does not cross a file boundary.
                continue
            if (node, document) not in routes:
                break
            new_id, routes = routes[node, document]
            parts[i] = f"{node}:{new_id}"
        return "/".join(parts)

    copy = library.copy()
    for uid, entry in library.items.items():
        refs = tuple(replace(r, document=redirect_id(r.document)) for r in entry.references)
        if refs != entry.references:
            copy.items[uid] = replace(entry, references=refs)
    return copy
