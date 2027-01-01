"""Read-only script data from committed CAD snapshots, without a shape rebuild.

The wire format is an allowlist. Never pass through a document, source record,
kernel handle, file path, or the text of a resolver error.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..materials import density_for
from ..measurement import inertia


def _array(value):
    return {"$array": np.asarray(value, dtype=float).tolist()}


def _refs(kind, items):
    return [{"$ref": f"{kind}:{item['id']}"} for item in items]


def _material(doc):
    m = doc.material
    if m is None:
        return {"$error": "No material is assigned to this Part."}
    return dict(name=m.name, density_kg_m3=m.density,
                young_modulus_mpa=m.young_modulus_gpa * 1000, poisson_ratio=m.poisson_ratio)


_TOTALS = ("volume_mm3", "surface_area_mm2", "mass_kg", "center_of_gravity_mm",
           "inertia_kg_mm2", "principal_moments_kg_mm2")


def _unavailable(message, *fields):
    return {key: {"$error": message} for key in (*_TOTALS, *fields)}


def _mass(doc, snapshot, owner=None):
    """Match Measure Inertia's handling of consumed tools and overlap."""
    if any("pending" in b and owner in (None, b["id"]) for b in doc.bodies):
        raise ValueError("Unresolved body.")
    target = dict(kind="part") if owner is None else dict(kind="body", id=owner)
    return inertia(doc, snapshot, [target])


def _properties(doc, snapshot, owner=None):
    try:
        m = _mass(doc, snapshot, owner)
        boxes = np.array([snapshot["bodies"][i]["metrics"]["bounds"] for i in m["bodies"]])
    except (ValueError, KeyError, TypeError):
        return _unavailable("No complete solid metrics. Check for empty or unresolved bodies.",
                            "bounds_mm")
    return dict(volume_mm3=m["volume"], surface_area_mm2=m["area"], mass_kg=m["mass"],
                center_of_gravity_mm=_array(m["centroid"]), inertia_kg_mm2=_array(m["inertia"]),
                principal_moments_kg_mm2=_array(m["principal"]),
                bounds_mm=_array([boxes[:, 0].min(axis=0), boxes[:, 1].max(axis=0)]))


def _limit(limit):
    if limit.get("through_all"):
        return dict(limit="Through All")
    if "limit_plane" in limit:
        return dict(limit="To Plane")
    return dict(limit="Length", length_mm=limit["length"])


def _feature(f):
    # Some raw records contain default dimensions for *other* feature types.
    # Expose only parameters in effect for this feature and limit mode.
    kind = f["kind"]
    result = dict(id=f["id"], name=f["name"], kind=kind, body_id=f.get("body_id", 0))
    if f.get("sketch_id") is not None:
        result.update(sketch={"$ref": f"sketch:{f['sketch_id']}"}, reverse=f["reverse"])
    if kind in ("Pad", "Pocket"):
        result.update(_limit(f))
        if "second_limit" in f:
            result["second_limit"] = _limit(f["second_limit"])
    elif kind in ("Shaft", "Groove"):
        result["angle_deg"] = f["angle"]
    elif kind == "EdgeFillet":
        result["radius_mm"] = f["radius"]
    elif kind == "Chamfer":
        result.update(mode=f["mode"], length1_mm=f["length1"])
        if f["mode"] == "angle":
            result["angle_deg"] = f["angle"]
        else:
            result["length2_mm"] = f["length2"]
    elif kind == "CircularPattern":
        from ..pattern import angles
        result.update(instances=f["instances"], mode=f["mode"], angles_deg=_array(angles(f)))
    elif f.get("tool_body_id") is not None:
        result["tool_body"] = {"$ref": f"body:{f['tool_body_id']}"}
    return result


def _dimensions(sketch):
    dims = []
    for c in sketch.get("constraints", ()):
        if "value" in c:
            dim = dict(id=c["id"], kind=c["kind"], reference=c.get("reference", False))
            dim["value_deg" if c["kind"] == "angle" else "value_mm"] = c["value"]
            dims.append(dim)
    return dims


def _geometry(item, value):
    result = dict(id=item["id"], name=item["name"], kind=item["kind"], group_id=item["group_id"])
    if not value:
        result["resolved"] = False
        return result
    result.update(resolved=True, shape_kind=value["kind"])
    for key, field in (("length", "length_mm"), ("radius", "radius_mm"), ("area", "area_mm2")):
        if key in value:
            result[field] = value[key]
    if "point" in value:
        result["point_mm"] = _array(value["point"])
    if "centroid" in value:
        result["centroid_mm"] = _array(value["centroid"])
    if value.get("frame"):
        frame = value["frame"]
        result["normal"] = _array(np.cross(frame["u"], frame["v"]))
        key = "center_mm" if value["kind"] in ("Arc", "Circle") else "origin_mm"
        result[key] = _array(frame["o"])
    if value["kind"] in ("Line", "Arc", "Spline"):
        result.update(start_mm=_array(value["points"][0]), end_mm=_array(value["points"][-1]))
    return result


_MEASURE_KEY = dict(distance="distance_mm", angle="angle_deg", length="length_mm",
                    radius="radius_mm", major_radius="major_radius_mm", area="area_mm2",
                    perimeter="perimeter_mm", volume="volume_mm3", density="density_kg_m3",
                    mass="mass_kg", approx="approximate")
_MEASURE_VECTOR = dict(point="point_mm", points="points_mm", delta="delta_mm",
                       origin="origin_mm", center="center_mm", centroid="centroid_mm",
                       normal="normal", direction="direction", axis="axis",
                       inertia="inertia_kg_mm2", principal="principal_moments_kg_mm2")


def _values(measure):
    if measure.get("error") or not measure.get("result"):
        return {"$error": "The saved measurement is unresolved. Repair its references."}
    data = measure["result"]
    values = {field: data[k] for k, field in _MEASURE_KEY.items() if k in data}
    values.update({field: _array(data[k]) for k, field in _MEASURE_VECTOR.items() if k in data})
    if measure["kind"] == "inertia":
        values["surface_area_mm2"] = values.pop("area_mm2")
        values["center_of_gravity_mm"] = values.pop("centroid_mm")
    return values


def part_records(history, *, primary=False):
    """Export Part metrics and stable local IDs. Simulation targets PartBody only."""
    doc, snap = history.document, history.snapshot
    bodies = [b for b in doc.bodies if not primary or b["id"] == 0]
    common = dict(material=_material(doc), density_kg_m3=density_for(doc),
                  provisional_density=doc.material is None)
    part = dict(name=doc.name, kind="Part", bodies=_refs("body", bodies), **common)
    records = {"part": part}
    for b in bodies:
        i = b["id"]
        records[f"body:{i}"] = dict(id=i, name=b["name"], kind="Body", **common,
                                    **_properties(doc, snap, i))
    if len(bodies) == 1:
        body = records[f"body:{bodies[0]['id']}"]
        part.update({field: body[field] for field in (*_TOTALS, "bounds_mm")})
    else:
        part.update(_properties(doc, snap))
    if primary:
        return records
    part.update(features=_refs("feature", doc.features), sketches=_refs("sketch", doc.sketches),
                groups=_refs("group", doc.geometry_groups),
                geometries=_refs("geometry", doc.geometry_features), measures=_refs("measure", doc.measures))
    for b in bodies:
        i = b["id"]
        records[f"body:{i}"].update(
            features=_refs("feature", (f for f in doc.features if f.get("body_id", 0) == i)),
            sketches=_refs("sketch", (s for s in doc.sketches if s.get("body_id", 0) == i)))
    for f in doc.features:
        records[f"feature:{f['id']}"] = _feature(f)
    for s in doc.sketches:
        i = s["id"]
        sketch = snap.get("resolved_sketches", {}).get(i, s)
        records[f"sketch:{i}"] = dict(id=i, name=s["name"], kind="Sketch", body_id=s.get("body_id", 0),
                                      dimensions=_dimensions(sketch))
    for group in doc.geometry_groups:
        i = group["id"]
        records[f"group:{i}"] = dict(
            id=i, name=group["name"], kind="ShapeSet",
            groups=_refs("group", (g for g in doc.geometry_groups if g.get("parent_id") == i)),
            geometries=_refs("geometry", (g for g in doc.geometry_features if g["group_id"] == i)))
    for g in doc.geometry_features:
        i = g["id"]
        records[f"geometry:{i}"] = _geometry(g, snap.get("geometries", {}).get(i))
    for m in doc.measures:
        records[f"measure:{m['id']}"] = dict(id=m["id"], name=m["name"], kind=m["kind"],
                                            fixed=m["fixed"], values=_values(m))
    return records


def _attach_part(records, key, local):
    """Namespace references by placement. Numerical values are immutable snapshots
    shared between placements of the same source until serialization.
    """
    def link(ref):
        return {"$ref": key + "/" + ref["$ref"]}

    for name, raw in local.items():
        placed = raw.copy()
        for field, value in raw.items():
            if isinstance(value, dict) and "$ref" in value:
                placed[field] = link(value)
            elif isinstance(value, list) and value and "$ref" in value[0]:
                placed[field] = [link(v) for v in value]
        placed["$owner"] = key
        placed["$document"] = records[key]["$document"]
        records[key + "/" + name] = placed
    records[key]["part"] = {"$ref": key + "/part"}


@dataclass
class _Placed:
    """Mass properties in the root frame, with inertia about the centroid."""

    volume: float
    area: float
    mass: float
    center: np.ndarray
    tensor: np.ndarray
    provisional: bool

    @classmethod
    def part(cls, values, transform):
        rotation = transform[:3, :3]
        return cls(values["volume_mm3"], values["surface_area_mm2"], values["mass_kg"],
                   rotation @ values["center_of_gravity_mm"]["$array"] + transform[:3, 3],
                   rotation @ values["inertia_kg_mm2"]["$array"] @ rotation.T,
                   values["provisional_density"])

    @classmethod
    def combine(cls, components):
        mass = sum(c.mass for c in components)
        center = sum(c.mass * c.center for c in components) / mass
        tensor = np.zeros((3, 3))
        for child in components:
            d = child.center - center
            tensor += child.tensor + child.mass * (np.eye(3) * (d @ d) - np.outer(d, d))
        return cls(sum(c.volume for c in components), sum(c.area for c in components), mass,
                   center, tensor, any(c.provisional for c in components))

    def fields(self, transform):
        # Both matrices are centroidal. Only the basis differs.
        rotation = transform[:3, :3]
        return dict(volume_mm3=self.volume, surface_area_mm2=self.area, mass_kg=self.mass,
                    center_of_gravity_mm=_array(self.center), inertia_kg_mm2=_array(self.tensor),
                    principal_moments_kg_mm2=_array(np.linalg.eigvalsh(self.tensor)),
                    provisional_density=self.provisional,
                    local_center_of_gravity_mm=_array(rotation.T @ (self.center - transform[:3, 3])),
                    local_inertia_kg_mm2=_array(rotation.T @ self.tensor @ rotation))


def product_records(history, catalog=None, *, resolved=None):
    """Resolve the applied assembly. Count every placement, including hidden ones."""
    from ..assembly import matrix
    from ..productlinks import Catalog

    doc = history.document
    # resolve() may normalize paths on the root's nodes. Copy those dictionaries,
    # not scripts, saved output, constraints or the full component histories.
    if resolved is None:
        if catalog is None:
            catalog = Catalog()
        model = replace(doc, nodes=[n.copy() for n in doc.nodes])
        resolved = catalog.resolve(model, history.session.document_id)
    root = dict(name=doc.name, kind="Product", children=[], occurrences=[], pending=doc.pending,
                stale=bool(resolved.stale), resolved=not resolved.errors)
    records = {"product": root}
    transforms = {"product": np.eye(4)}
    totals, cache = {}, {}
    invalid = set()
    if doc.pending or resolved.errors or resolved.stale:
        invalid.add("product")

    # The resolver walks parents first. An external Product may occur twice,
    # with the same child UUIDs and different parent placements.
    for slot, n in resolved.labels.items():
        outer, path = slot
        key = "node:" + "/".join((outer, *path))
        if path:
            parent = "node:" + "/".join((outer, *path[:-1]))
        else:
            parent = "product" if n["parent"] == "root" else "node:" + n["parent"]
        identity = f"{n['id']}:{n['document_id']}"
        if path:
            identity = records[parent]["$document"] + "/" + identity
        t = transforms[key] = transforms[parent] @ matrix(n["pose"])
        linked = n["kind"] == "Internal" or slot in resolved.sources
        node = records[key] = dict(id=n["id"], name=n["name"], kind=n["kind"], children=[],
                                   resolved=linked, stale=outer in resolved.stale,
                                   transform=_array(t), visible=n["visible"])
        node["$document"] = identity
        records[parent]["children"].append({"$ref": key})
        root["occurrences"].append({"$ref": key})
        if not linked or doc.pending or node["stale"]:
            invalid.add(key)
        if n["kind"] == "Part":
            if key in invalid:
                node["part"] = {"$error": "Resolve the Part link and run Update first."}
                continue
            source = id(resolved.sources[slot])
            if source not in cache:
                cache[source] = part_records(resolved.sources[slot].history)
            local = cache[source]
            _attach_part(records, key, local)
            part = local["part"]
            node.update(material=part["material"], density_kg_m3=part["density_kg_m3"])
            if isinstance(part["mass_kg"], dict):
                invalid.add(key)
            else:
                totals[key] = _Placed.part(part, t)

    for key, transform in reversed(transforms.items()):
        record = records[key]
        children = [c["$ref"] for c in record["children"]]
        if any(c in invalid for c in children):
            invalid.add(key)
        if key in invalid:
            reason = "Assembly data incomplete. Check links and solid bodies, then run Update."
        else:
            parts = [totals[c] for c in children if c in totals]
            if parts:
                totals[key] = _Placed.combine(parts)
            if key in totals:
                record.update(totals[key].fields(transform))
                continue
            reason = "No Part occurrences in this assembly."
        record.update(_unavailable(reason, "local_center_of_gravity_mm", "local_inertia_kg_mm2"))
    return records
