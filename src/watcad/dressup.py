"""Resolve edge dress-ups against the solid immediately before their operation."""

import hashlib
import math

import numpy as np

from .external import topology_key


def _dimension(value, label):
    if not math.isfinite(value) or value < 8e-5:
        raise ValueError(f"{label} must be at least 0.00008 mm.")
    return value


def distances(feature, beta):
    """Normal-section triangle, with beta at the old edge and angle at Length 1."""
    if not 0 < beta < 180:
        raise ValueError("The adjacent faces must form a corner.")
    beta_rad = math.radians(beta)
    first = _dimension(feature["length1"], "Length 1")
    if feature["mode"] == "angle":
        angle = feature["angle"]
        if not 0 < angle < 180 - beta - 1e-10:
            raise ValueError(f"Angle must be greater than 0° and less than {180 - beta:.6g}° on this edge.")
        second = first * math.sin(math.radians(angle)) / math.sin(math.radians(beta + angle))
    elif feature["mode"] == "lengths":
        second = _dimension(feature["length2"], "Length 2")
        angle = math.degrees(math.atan2(second * math.sin(beta_rad), first - second * math.cos(beta_rad)))
    else:
        raise ValueError("Select Length and Angle or Two Lengths.")
    return first, _dimension(second, "Length 2"), angle


def _role(key):
    # A new hole in a selected face must not renumber any existing chamfer
    # faces. Keep the top two bits of a native long free for corner roles.
    digest = hashlib.blake2b(repr(key).encode("ascii"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % ((1 << 62) - 1) + 1


class _Boundaries:
    """Keep display indices local to this snapshot, including tangent chains."""

    def __init__(self, snapshot, feature):
        self.feature = feature
        self.owner = feature.get("body_id", 0)
        self.ranks = snapshot.get("ranks", {})
        # Copies have different document IDs. Retain the generated face roles
        # referenced by later operations, including tangent and corner patches.
        self.roles = {record["key"]: record["role"] for record in feature.get("role_map", ())}
        self.keys = snapshot["topology_keys"]
        self.refs = snapshot["dressup_refs"]
        self.local = [i for i, body in enumerate(snapshot["edge_body_ids"]) if body == self.owner]
        self.indices = {key: i for kind in ("face", "edge")
                        for i, key in enumerate(self.keys[kind]) if key is not None}

    def _boundary(self, i):
        key = self.keys["edge"][i]
        ref = self.refs[i]
        if not ref or "rays" not in ref:
            raise ValueError("Select a sharp edge between two faces, away from smooth joins and seams.")
        if key is None or any(("face", self.owner, "face", (face,)) not in self.indices for face in key[3]):
            raise ValueError("The boundary is missing or ambiguous. Select another edge.")
        step = self.ranks.get(self.feature.get("id"))
        if step is not None and any(self.ranks.get(fid, step) >= step for fid, _ in key[3]):
            raise ValueError("Select an edge earlier than this feature.")
        return key, ref

    def _first(self, i, side):
        key, ref = self._boundary(i)
        if side is not None:
            if tuple(side) not in key[3]:
                raise ValueError("The first side must be a face of the selected edge.")
            return tuple(side)
        # Without a cursor-side hint, prefer the flat side of a rim. Ties
        # use stable face-role order, independent of the kernel edge sense.
        surfaces = ref["surfaces"]
        return key[3][surfaces.index("plane") if "plane" in surfaces else 0]

    def seeds(self, target):
        key = target["key"]
        if key[1] != self.owner:
            raise ValueError("Select edges and faces from the target body only.")
        if key not in self.indices:
            raise ValueError("The selected edge or face is missing or ambiguous. Select it again.")
        if key[0] == "edge":
            i = self.indices[key]
            return {i: self._first(i, target.get("first"))}
        # Re-scan the whole face on each rebuild, including all inner loops.
        side = key[3][0]
        perimeter = {i: self._first(i, side) for i in self.local
                     if self.refs[i] and list(side) in self.refs[i]["faces"]}
        if not perimeter:
            raise ValueError("The selected face has no sharp boundary edges.")
        return perimeter

    def propagate(self, seeds):
        result = seeds.copy()
        for seed, side in seeds.items():
            chain = [self.local[j] for j in self.refs[seed].get("chain", ())]
            if seed not in chain:
                raise ValueError("Tangent propagation failed. Try Selected Only.")
            pivot = chain.index(seed)
            for branch in (chain[pivot + 1:], reversed(chain[:pivot])):
                pair, first = self.keys["edge"][seed][3], side
                for i in branch:
                    key, _ = self._boundary(i)
                    # Follow the same side of the chain, even if the wall
                    # changes from a plane to a cylinder at a tangent join.
                    if first not in key[3]:
                        second = pair[1 - pair.index(first)]
                        first = (key[3][1 - key[3].index(second)] if second in key[3]
                                 else self._first(i, None))
                    pair = key[3]
                    result.setdefault(i, first)
        return result

    def describe(self, i, side):
        key, ref = self._boundary(i)
        first = key[3].index(side)
        if bool(self.feature.get("reverse")) != (key in self.feature.get("flipped", ())):
            first = 1 - first
        rays = np.asarray(ref["rays"], dtype=float)
        lengths = np.linalg.norm(rays, axis=1)
        if not np.isfinite(lengths).all() or np.any(lengths < 1e-9):
            raise ValueError("Cannot determine the sides of this edge.")
        u, v = (rays / lengths[:, None])[[first, 1 - first]]
        beta = math.degrees(math.acos(float(np.clip(u @ v, -1., 1.))))
        if not 1e-4 < beta < 180 - 1e-4:
            raise ValueError("Select a sharp edge between two faces.")
        role = self.roles[key] if key in self.roles else _role(key)
        info = dict(key=key, index=i, kind=key[2], role=role, faces=ref["faces"],
                    first=list(key[3][first]), origin=ref["origin"], u=u.tolist(), v=v.tolist(), beta=beta)
        if self.feature["kind"] == "Chamfer":
            sides = sorted(ref["surfaces"])
            flat = key[2] == "line" and sides == ["plane", "plane"]
            rim = (key[2] in ("arc", "circle") and sides == ["plane", "ruled"]
                   and abs(beta - 90) < 1e-4)
            if not (flat or rim):
                raise ValueError("Select an edge between planes or a perpendicular cylindrical rim.")
        return info


def candidate(snapshot, feature, kind, index, side=None):
    """A persistent seed, with a first side chosen before any display reversal."""
    if kind not in ("edge", "face"):
        raise ValueError("Select an edge or face.")
    key = topology_key(snapshot, kind, index)
    if key is None:
        raise ValueError("Select a uniquely identified edge or face, away from seams.")
    target = {"key": key, "first": side if kind == "edge" else key[3][0]}
    boundaries = _Boundaries(snapshot, feature)
    seeds = boundaries.seeds(target)
    if kind == "edge":
        target["first"] = seeds[index]
    for i, first in seeds.items():
        boundaries.describe(i, first)
    return target


def selected_edges(snapshot, feature):
    """Expand explicit selections first, then add previously unselected tangencies."""
    if not feature.get("targets"):
        raise ValueError("Select one or more edges or faces.")
    boundaries = _Boundaries(snapshot, feature)
    seeds = {}
    for target in feature["targets"]:
        for index, side in boundaries.seeds(target).items():
            seeds.setdefault(index, side)
    if feature.get("tangent", True):
        seeds = boundaries.propagate(seeds)
    resolved = [boundaries.describe(i, side) for i, side in seeds.items()]
    if len({edge["role"] for edge in resolved}) != len(resolved):
        raise ValueError("A generated face has an ambiguous reference.")
    return resolved


def sized_edges(edges, feature):
    """Keep selection and side arrows available even while editing invalid dimensions."""
    if feature["kind"] == "EdgeFillet":
        _dimension(feature["radius"], "Radius")
        return edges
    result = []
    for edge in edges:
        d1, d2, _ = distances(feature, edge["beta"])
        result.append({**edge, "d1": d1, "d2": d2})
    return result


def resolve_targets(snapshot, feature):
    return sized_edges(selected_edges(snapshot, feature), feature)
