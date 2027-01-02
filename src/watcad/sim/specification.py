"""Unit-explicit tetrahedron specifications. No mesh arrays or display IDs persist here."""
from copy import deepcopy
from math import isfinite
import re
from uuid import uuid4

import numpy as np

from ..external import topology_key
from .part import Face

TYPES = {"size": "Local Size", "sag": "Local Sag", "edge": "Edge Distribution",
         "hole": "Hole Distribution", "refinement": "Local Refinement"}
SUPPORTS = {"size": {"body", "face", "edge"}, "sag": {"face", "edge"},
            "edge": {"edge"}, "hole": {"face", "edge"}, "refinement": {"face", "edge", "point"}}
_GLOBAL = dict(size_mm=5., order=2, geometry="curved", sag_mm=None, min_size_mm=None,
               max_size_mm=None, growth=1.3, curvature=True)


def defaults(part=None):
    settings = dict(_GLOBAL, local=[])
    if part is not None:
        metrics = part.snapshot["bodies"][0]["metrics"]
        spans = np.ptp(metrics["bounds"], axis=0)
        proposed = min(spans.max() / 40, spans.min() / 2)
        floor = max((metrics["volume"] / 20000)**(1/3), (metrics["area"] / 35000)**.5,
                    spans.max() / 20000)
        settings["size_mm"] = float(f"{max(proposed, 1.02*floor):.6g}")
    return settings


def legacy(size_mm):
    return dict(defaults(), size_mm=float(size_mm), geometry="straight")


def _lists(value):
    return [_lists(x) for x in value] if isinstance(value, (tuple, list)) else value


def target(part, kind, index):
    if kind == "body" and index == 0:
        return dict(kind=kind, key=0)
    if kind not in ("face", "edge", "point") or type(index) is not int:
        raise ValueError("Choose a PartBody face, edge or point.")
    key = topology_key(part.snapshot, kind, index)
    if not key or key[1] != 0:
        raise ValueError("Choose an unambiguous PartBody reference.")
    record = dict(kind=kind, key=_lists(key))
    if kind == "face":
        record["shape"] = next(f.kind for f in part.faces if f.index == index)
    return record


def resolve(part, saved):
    if part is None:
        raise ValueError("Relink the Part before resolving mesh references.")
    kind = saved["kind"]
    if kind == "body" and saved["key"] == 0:
        return 0
    for i, key in enumerate(part.snapshot["topology_keys"].get(kind, ())):
        if key and key[1] == 0 and _lists(key) == saved["key"] and target(part, kind, i) == saved:
            return i
    raise ValueError(f"Broken Reference: PartBody {kind} is missing, split or ambiguous. Reselect it.")


def _metadata(part, kind, index):
    # Picking uses scene indices, while the native CAD arrays are body-local.
    if kind == "face":
        local = next(i for i, face in enumerate(part.faces) if face.index == index)
    else:
        local = sum(owner == 0 for owner in part.snapshot["edge_body_ids"][:index])
    return part.snapshot["bodies"][0]["measure_items"][kind][local]


def closed(part, saved):
    if saved["kind"] != "edge":
        return False
    meta = _metadata(part, "edge", resolve(part, saved))
    pts = meta.get("points", [])
    return meta.get("kind") == "circle" or (len(pts) > 1 and np.linalg.norm(np.subtract(pts[0], pts[-1])) < 1e-8)


def select(part, label, default="face"):
    if isinstance(label, Face):
        part._checked_group("Mesh", [label])
        return target(part, "face", label.index)
    if isinstance(label, dict):
        resolve(part, label)
        return deepcopy(label)
    if label == "PartBody":
        return target(part, "body", 0)
    match = re.fullmatch(r"(F|E|P|Face\.|Edge\.|Point\.)([1-9][0-9]*)", str(label))
    if match:
        default = dict(F="face", E="edge", P="point")[match[1][0]]
        return target(part, default, int(match[2]) - 1)
    raise ValueError("Use F1, E1, P1 or PartBody to select a mesh support.")


def _positive(x, name, *, optional=False, integer=False):
    if optional and x is None:
        return
    if type(x) not in ((int,) if integer else (float, int)) or not isfinite(x) or x <= 0:
        raise ValueError(f"{name} must be a positive {'integer' if integer else 'number'}.")


def _valid_support(t, allowed):
    """Check persisted structure even when the source Part is unavailable."""
    if not isinstance(t, dict) or not isinstance(t.get("kind"), str) or t["kind"] not in allowed:
        return False
    key, kind = t.get("key"), t["kind"]
    if kind == "body":
        return type(key) is int and key == 0 and set(t) == {"kind", "key"}
    if kind == "face":
        if set(t) != {"kind", "key", "shape"} or not isinstance(t["shape"], str) or not t["shape"]:
            return False
    elif set(t) != {"kind", "key"}:
        return False
    return (isinstance(key, list) and len(key) == 4 and key[0] == kind
            and type(key[1]) is int and key[1] == 0 and isinstance(key[2], str)
            and isinstance(key[3], list) and bool(key[3])
            and all(isinstance(role, list) and len(role) == 2
                    and all(type(v) is int and v > 0 for v in role) for role in key[3]))


def validate(settings):
    if not isinstance(settings, dict) or set(settings) != set(_GLOBAL) | {"local"}:
        raise ValueError("Provide the complete global mesh settings.")
    if type(settings["order"]) is not int or settings["order"] not in (1, 2):
        raise ValueError("Choose linear (1) or parabolic (2).")
    if settings["geometry"] not in ("straight", "curved") or (
            settings["order"] == 1 and settings["geometry"] != "straight"):
        raise ValueError("Linear tetrahedra require straight geometry.")
    if type(settings["curvature"]) is not bool or not isinstance(settings["local"], list):
        raise ValueError("Invalid curvature flag or local specifications.")
    for key in ("size_mm", "min_size_mm", "max_size_mm", "sag_mm", "growth"):
        _positive(settings[key], key, optional=key not in ("size_mm", "growth"))
    if not (settings["min_size_mm"] or 0) <= settings["size_mm"] <= (settings["max_size_mm"] or float("inf")):
        raise ValueError("Element size must lie between minimum and maximum size.")
    if settings["growth"] <= 1:
        raise ValueError("Growth rate must be greater than 1.")
    ids, names = set(), set()
    for item in settings["local"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid local specification.")
        kind, uid, name = item.get("type"), item.get("id"), item.get("name")
        if (not isinstance(kind, str) or kind not in TYPES or not isinstance(uid, str) or not uid or uid in ids
                or not isinstance(name, str) or not name.strip() or not name.isprintable()
                or name.strip().casefold() in names or type(item.get("enabled")) is not bool):
            raise ValueError("Use unique local names and identifiers and a valid specification type.")
        names.add(name.strip().casefold())
        ids.add(uid)
        targets = item.get("targets")
        if not isinstance(targets, list) or not targets:
            raise ValueError(f"{name}: select a support.")
        for i, t in enumerate(targets):
            if not _valid_support(t, SUPPORTS[kind]) or t in targets[:i]:
                raise ValueError(f"{name}: invalid or repeated support.")
        if kind in ("edge", "hole"):
            _positive(item.get("divisions"), "Divisions", integer=True)
            if kind == "hole" and item["divisions"] < 3:
                raise ValueError("A hole needs at least three divisions.")
            if item.get("priority") not in ("ask", "distribution", "sag"):
                raise ValueError("Choose how to resolve distribution conflicts.")
            if kind == "hole":
                for key in ("axial_size_mm", "distance_mm", "growth"):
                    _positive(item.get(key), key, optional=True)
                if item.get("growth") is not None and item["growth"] <= 1:
                    raise ValueError("Growth rate must exceed 1.")
        elif kind == "refinement":
            _positive(item.get("level"), "Level", integer=True)
            if item["level"] > 12:
                raise ValueError("Local refinement exceeds 12 levels.")
            _positive(item.get("distance_mm"), "Influence distance")
        else:
            _positive(item.get(kind + "_mm"), TYPES[kind])


def physical(settings):
    """Inputs affecting generation, independent of display names, UUIDs and hidden rules."""
    data = deepcopy(settings)
    data["local"] = [{k: v for k, v in entry.items() if k not in ("id", "name", "enabled")}
                     for entry in data["local"] if entry["enabled"]]
    return data


def resolved_targets(part, entry):
    """Resolve a single control for both tree diagnostics and mesh generation."""
    supports = []
    for t in entry["targets"]:
        kind, i = t["kind"], resolve(part, t)
        if kind in ("face", "edge"):
            shape = _metadata(part, kind, i)["kind"]
            if entry["type"] == "hole" and shape not in ("cylinder", "circle", "arc"):
                raise ValueError("Select a cylindrical through-hole wall or its circular rim.")
            if entry["type"] == "sag" and shape in ("plane", "line"):
                raise ValueError("Select a curved edge or surface for Local Sag.")
            if entry["type"] == "edge" and closed(part, t) and entry["divisions"] < 3:
                raise ValueError("A closed edge needs at least three divisions.")
        supports.append(dict(kind=kind, index=i))
    return supports


def resolved(part, settings):
    validate(settings)
    result = deepcopy(settings)
    result["local"] = [entry for entry in result["local"] if entry["enabled"]]
    for entry in result["local"]:
        try:
            entry["targets"] = resolved_targets(part, entry)
        except ValueError as exc:
            raise ValueError(f"{entry['name']}: {exc}") from exc
    return result


def conflicts(part, settings):
    from .meshing import conflicts as check
    return check(part, resolved(part, settings))


def local_rule(settings, kind, targets, *, name=None, **values):
    names = {x["name"].casefold() for x in settings["local"]}
    i = 1
    while f"{TYPES[kind]}.{i}".casefold() in names:
        i += 1
    return dict(type=kind, id=str(uuid4()), name=name or f"{TYPES[kind]}.{i}",
                enabled=True, targets=targets, **values)
