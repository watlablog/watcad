"""Clipboard definitions and transactional Body paste. No Qt or kernel handles."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import math

import numpy as np

from . import codehistory
from .dependencies import DependencyGraph
from .limits import SIDES, issue_slot, planes, set_plane
from .document import MEASURE_NAMES, PartDocument, evaluate
from .external import CIRCLE_POINTS
from .geohistory import group_body
from .graphics import TOPOLOGY
from .partcodec import _plain, decode_pending, decode_result_appearance, encode_document, prune_solids, region_key
from .pyscript import records
from .pyscript.library import owners as script_owners
from .reports.library import owners as report_owners
from .references import LINEAR


@dataclass(frozen=True)
class BodyClipboard:
    document: PartDocument
    groups: dict[int, tuple[int, ...]]
    links: tuple
    results: dict
    metrics: dict

    @property
    def bodies(self):
        return tuple(b for b in self.document.bodies if b["id"] in self.groups)

    @property
    def can_result(self):
        return len(self.results) == len(self.bodies)

    @property
    def issues(self):
        selected = {b["id"] for b in self.document.bodies}
        return tuple(issue["label"] for source, issue in self.links if source not in selected)


def _groups(document, selected):
    """Normalize selected roots and include each consumed operand exactly once."""
    consumers = document.consumers()
    children = {}
    for tool, feature in consumers.items():
        children.setdefault(feature["body_id"], []).append(tool)
    # Read the same preorder as the tree. A tool may have been created
    # before its owner, and parent + child can both be in the selection.
    todo = [(i, None) for kind, i in reversed(document.tree_roots()) if kind == "body"]
    groups = {}
    while todo:
        owner, root = todo.pop()
        if root is None and owner in selected:
            root = owner
            groups[root] = []
        if root is not None:
            groups[root].append(owner)
        todo.extend((child, root) for child in reversed(children.get(owner, ())))
    return {root: tuple(ids) for root, ids in groups.items()}


def _members(document, ids):
    """Keep even unused sketches. Profiles shared by several features occur once."""
    sketches = [s for s in document.sketches if s.get("body_id", 0) in ids]
    features = [f for f in document.features if f.get("body_id", 0) in ids]
    groups = [g for g in document.geometry_groups if group_body(document, "group", g["id"]) in ids]
    gids = {g["id"] for g in groups}
    geometry = [g for g in document.geometry_features if g["group_id"] in gids]
    owned = ids | gids | {s["id"] for s in (*sketches, *geometry)}
    styles = {k: v for k, v in document.appearance.items() if k[1] in owned}
    result = PartDocument(name=document.name, sketches=deepcopy(sketches), features=deepcopy(features),
                          next_id=document.next_id, bodies=deepcopy([b for b in document.bodies if b["id"] in ids]),
                          name_counters=document.name_counters.copy(), appearance=deepcopy(styles),
                          geometry_groups=deepcopy(groups), geometry_features=deepcopy(geometry),
                          active_geometry_group_id=groups[0]["id"] if groups else None,
                          order=document.order.copy(),
                          solids={f["solid_id"]: document.solids[f["solid_id"]] for f in features if "solid_id" in f})
    result.retain_order()
    result.source_versions = codehistory.transfer(document, result)
    return result


def _links(graph, owner, snapshot, geometry_owners):
    """The fallback is the resolved geometric input at the consuming history step."""
    seen = set()
    for link in graph.parents(("body", owner)):
        if link.source[0] in ("global", "plane"):
            continue
        entry, target = link.target
        if entry == "geometry":
            from .construction import isolate
            # A primitive can freeze its evaluated definition. Never approximate
            # a derived surface using display triangles.
            if link.source[0] == "body":
                parent = link.source[1]
            elif link.source[0] == "geometry":
                parent = geometry_owners.get(link.source[1])
            else:
                parent = graph.nodes[link.source].get("body_id", 0)
            if parent == owner or (parent, target) in seen:
                continue
            seen.add((parent, target))
            value = snapshot.get("geometries", {}).get(target)
            yield parent, dict(id=f"{target}/geometry", kind="geometry", target=target,
                               label=f"{graph.label(link.target)} · {link.role} from {graph.label(link.source)}",
                               fallback=deepcopy(isolate(value)) if value else None, projection=None, frame=None)
            continue
        # Boolean operands travel inside their root group. They are never
        # treated as axes or replaced by a detached geometric reference.
        if (entry != "sketch" and "sketch_id" not in graph.nodes[link.target]
                and graph.nodes[link.target].get("kind") != "CircularPattern"):
            continue
        rid = link.projection
        if (target, rid) in seen:
            continue  # An edge or vertex can have multiple generating features.
        seen.add((target, rid))
        frame = fallback = None
        if rid in SIDES:
            kind = rid
            limit = snapshot.get("resolved_limits", {}).get(target, {}).get(kind)
            if limit:
                fallback = {"isolated": limit}
            rid = None
        elif rid is not None:
            kind = "projection"
            frame = snapshot.get("frames", {}).get(target)
            solved = snapshot.get("resolved_sketches", {}).get(target, graph.nodes[link.target])
            record = solved["external_refs"][rid]
            if record.get("geometry"):
                fallback = dict(record, key=None, isolated=True)
        elif entry == "sketch":
            kind = "support"
            if target in snapshot.get("frames", {}):
                fallback = {"isolated": snapshot["frames"][target]}
        else:
            kind = "direction" if graph.nodes[link.target]["kind"] in LINEAR else "axis"
            if target in snapshot.get("resolved_refs", {}):
                ref = snapshot["resolved_refs"][target]
                fallback = dict(kind="isolated", o=list(ref["o"]), d=list(ref["d"]))
        label = f"{graph.label(link.target)} · {link.role} from {graph.label(link.source)}"
        yield (geometry_owners.get(link.source[1]) if link.source[0] == "geometry"
               else graph.nodes[link.source].get("body_id", 0)), dict(
            id=f"{target}/{kind}/{rid or 0}", kind=kind, target=target, label=label,
            fallback=deepcopy(fallback), projection=rid, frame=deepcopy(frame))


def _result(snapshot, owner, styles):
    """Retag appearances by native exported face roles. ID 1 is a local placeholder."""
    export = snapshot.get("exports", {}).get(owner)
    if not export:
        return None
    appearance = {k: v for k, v in styles.items() if k == ("body", owner)}
    for kind in TOPOLOGY:
        styled = {k for k in styles if k[:2] == (kind, owner)}
        if not styled:
            continue
        # Even a uniquely selectable edge can touch one half of a split
        # face. Use exact incidences recorded during export, never tag guesses.
        if kind == "face":
            owners = (f["body_id"] for f in snapshot["faces"])
            roles = ((r,) for r in export["roles"])
        elif kind == "point":
            # A circle point belongs to the rim's two faces. A real
            # vertex uses its own exported incidences, including tangencies.
            owners = snapshot["point_body_ids"]
            if "point_roles" not in export or "edge_roles" not in export:
                return None
            roles = (export["edge_roles" if shape in CIRCLE_POINTS else "point_roles"][i]
                     for body, (shape, i) in zip(owners, snapshot["point_sources"], strict=True)
                     if body == owner)
        else:
            owners = snapshot[kind + "_body_ids"]
            roles = export.get(kind + "_roles")
            if roles is None:
                return None
        keys = (k for b, k in zip(owners, snapshot["topology_keys"][kind], strict=True) if b == owner)
        for key, adjacent in zip(keys, roles, strict=True):
            if key in styled:
                if not adjacent or len(adjacent) != len(key[3]):
                    return None
                styled.remove(key)
                new = kind, owner, key[2], tuple((1, r) for r in sorted(adjacent))
                appearance[new] = styles[key]
        if styled:
            return None
    return export["data"], appearance


def _resolved_inputs(source, snapshot):
    """Capture solved profiles and the roles used by downstream references."""
    for sketch in source.sketches:
        solved = snapshot.get("resolved_sketches", {}).get(sketch["id"])
        if solved:
            for key in ("points", "entities", "external_refs", "constraints"):
                sketch[key] = deepcopy(solved[key])
    for feature in source.features:
        if "targets" in feature:
            feature["role_map"] = deepcopy(snapshot["role_maps"][feature["id"]])
        elif "tool_body_id" in feature:
            feature["role_map"] = deepcopy(snapshot["boolean_role_maps"][feature["id"]])
        elif feature["kind"] == "CircularPattern" and feature["seed_id"] is None:
            feature["role_map"] = deepcopy(snapshot["pattern_role_maps"][feature["id"]])


def capture(document, snapshot, ids):
    """Freeze the selected bodies in tree order, independent of the open source file."""
    ids = set(ids)
    groups = _groups(document, ids)
    members = {owner for group in groups.values() for owner in group}
    source = _members(document, members)
    anchors = report_owners(source) - {("root", None)}
    source.scripts = document.scripts.subset(anchors)
    source.reports = document.reports.subset(anchors)
    if not ids or not ids <= members or any("pending" in b for b in source.bodies):
        raise ValueError("Select one or more healthy bodies to copy.")
    by_id = {b["id"]: b for b in source.bodies}
    source.bodies = [by_id[i] for group in groups.values() for i in group]
    _resolved_inputs(source, snapshot)
    graph = DependencyGraph(document)
    geometry_owners = {g["id"]: group_body(document, "geometry", g["id"]) for g in document.geometry_features}
    links, metrics, results = [], {}, {}
    for item in source.bodies:
        owner = item["id"]
        links.extend(_links(graph, owner, snapshot, geometry_owners))
        values = snapshot["bodies"][owner]["metrics"]
        metrics[owner] = ({k: deepcopy(values[k]) for k in ("volume", "centroid", "bounds", "face_count")}
                          if values else None)
        if values and (values["solid_count"] != 1 or values["void_count"]):
            metrics[owner].update(solid_count=values["solid_count"], void_count=values["void_count"])
        if owner in groups and values and (result := _result(snapshot, owner, source.appearance)):
            results[owner] = result
    return BodyClipboard(source, groups, tuple(links), results, metrics)


def _history(draft, source, bodies, *, repair=False, replacing=(), before=None,
             parent_group=None, parent_body=None, loose_group=None, profiles=None, same_part=False):
    """Allocate in global history order, independently of the tree insertion point."""
    ids = dict(bodies)
    profiles = profiles or {}
    by_id = {}
    legacy = {}
    draft.solids.update(source.solids)
    # Boolean-generated roles depend on the ordering of their parent tags.
    # Keep ID order stable even for an edit inserted before its consumer.
    prefix = draft.step_ids()
    # Body-owned ShapeSets are independent of solid order. Allocate every
    # parent first, including cases where reparenting inverted the ID order.
    for group in source.geometry_groups:
        ids[group["id"]] = draft.allocate()
    active = draft.active_geometry_group_id
    for group in source.geometry_groups:
        parent = group["parent_id"]
        owner = group.get("body_id")
        item = deepcopy(group)
        name = item["name"]
        if any(g["name"] == name for g in draft.geometry_groups):
            name = draft._name("ShapeSet")
        item.update(id=ids[group["id"]], name=name, parent_id=ids.get(parent, parent_group if owner is None else None))
        item.pop("body_id", None)
        if item["parent_id"] is None:
            owner = bodies[owner] if owner is not None else parent_body
            if owner is not None:
                item["body_id"] = owner
            elif draft.tree_order:
                draft.tree_order.append(item["id"])
        elif item["parent_id"] == parent_group:
            parent = draft.group(parent_group)
            if "child_order" in parent:
                parent["child_order"].append(item["id"])
        draft.geometry_groups.append(item)
        by_id[group["id"]] = item
    if active is None and source.geometry_groups:
        draft.active_geometry_group_id = ids[source.geometry_groups[0]["id"]]
    for original in sorted(source.sketches + source.features + source.geometry_features, key=lambda obj: obj["id"]):
        item = deepcopy(original)
        old = original["id"]
        by_id[old] = item
        item["id"] = ids[old] = draft.allocate()
        if "group_id" in item:
            item["group_id"] = ids.get(item["group_id"], loose_group)
            if any(g["name"] == item["name"] for g in draft.geometry_features):
                item["name"] = draft._name(item["kind"])
            if item["group_id"] == loose_group:
                group = draft.group(loose_group)
                if "child_order" in group:
                    group["child_order"].append(item["id"])
            draft.geometry_features.append(item)
            continue
        item["body_id"] = bodies[item.get("body_id", 0)]
        if not repair:
            item["name"] = draft._name(item.get("kind", "Sketch"))
        if "support" in item:
            # V2 points, curves, constraints and projections are sketch-local.
            # Legacy entities share the document counter and encode wall roles.
            if item.get("version") != 2:
                mapping = legacy[old] = {}
                for entity in item["entities"]:
                    old_id = entity["id"]
                    entity["id"] = mapping[old_id] = draft.allocate()
            draft.sketches.append(item)
        else:
            draft.features.append(item)

    insert = prefix.index(before) if before is not None else len(prefix)
    draft.set_order(prefix[:insert] + [ids[old] for old in source.step_ids()] + prefix[insert:])
    for original in source.measures:
        item = deepcopy(original)
        item["id"] = ids[original["id"]] = draft.allocate()
        item["name"] = draft._name(MEASURE_NAMES[item["kind"]])
        draft.measures.append(item)
        by_id[original["id"]] = item
    walls = {f["id"]: legacy[f["sketch_id"]] for f in source.features if f.get("sketch_id") in legacy}
    patterned = {f["id"]: f["seed_id"] for f in source.features if f.get("seed_id") in walls}

    def entity_id(mapping, old):
        # Fixed or broken annotations can outlive the original sketch curve.
        # Reserve a missing local identity rather than rebinding a recycled
        # foreign number to an unrelated new curve or sweep wall.
        if old not in mapping:
            mapping[old] = draft.allocate()
        return mapping[old]

    def face(pair):
        fid, role = pair
        if not fid:  # untagged face, distinct from the PartBody ID
            return fid, role
        seed = patterned.get(fid, fid)
        wall = role >> 9 if fid in patterned else role
        if seed in walls and wall >= 1100:
            entity, segment = divmod(wall - 100, 1000)
            wall = 100 + entity_id(walls[seed], entity) * 1000 + segment
            role = (wall << 9) | (role & 511) if fid in patterned else wall
        return ids.get(fid, fid), role

    def topology(key):
        if key and key[0] == "geometry":
            return "geometry", ids.get(key[1], key[1])
        if not key or key[1] not in bodies or not all(fid in ids for fid, _ in key[3]):
            return key
        kind, owner, shape, adjacent = key
        return kind, bodies[owner], shape, tuple(sorted(map(face, adjacent)))

    def region(key):
        prefix, faces = region_key(key)
        tags = sorted(map(face, faces))
        return prefix + "/" + ",".join(f"{fid}:{role}" for fid, role in tags)

    def reference(ref):
        if "geometry" in ref:
            ref["geometry"] = ids.get(ref["geometry"], ref["geometry"])
        if ref.get("kind") == "center_axis":
            remap_target(ref["target"])
        if "feature" in ref:
            ref["feature"], ref["role"] = face((ref["feature"], ref["role"]))
        if "faces" in ref:
            ref["faces"] = sorted(list(face(pair)) for pair in ref["faces"])
        if "sketch_id" in ref:
            sid = ref["sketch_id"]
            ref["sketch_id"] = ids.get(sid, profiles.get(sid, sid))
            if "entity_id" in ref and sid in legacy:
                ref["entity_id"] = entity_id(legacy[sid], ref["entity_id"])

    # Fixed annotations retain their original reading, even when the
    # referenced element is not present in the destination. Reserve local
    # IDs for these inert references to avoid binding a foreign identity.
    tombstones = {}

    def fixed_id(old):
        if old in ids:
            return ids[old]
        if same_part:
            return old
        if old not in tombstones:
            tombstones[old] = draft.allocate()
        return tombstones[old]

    copied_bodies = {b["id"] for b in source.bodies}

    def remap_target(ref, fixed=False):
        if "id" in ref:
            old = ref["id"]
            if ref["kind"] == "body" and old not in copied_bodies and not fixed:
                return  # Partial histories do not include their owner Body.
            ref["id"] = fixed_id(old) if fixed else ids.get(old, old)
            if ref["kind"] == "sketch" and old in legacy:
                role, eid = ref["ref"]
                ref["ref"] = [role, entity_id(legacy[old], eid)]
        elif "body" in ref:
            tags = ref["key"][1] if "key" in ref else ()
            if fixed:
                ref["body"] = fixed_id(ref["body"])
            elif all(fid in ids for fid, _ in tags):
                ref["body"] = bodies.get(ref["body"], ref["body"])
            if tags:
                ref["key"][1] = sorted([fixed_id(fid), role] if fixed and fid not in ids else list(face((fid, role)))
                                       for fid, role in tags)

    def construction(value):
        if isinstance(value, (tuple, list)):
            for v in value:
                construction(v)
        elif isinstance(value, dict):
            if value.get("kind") in ("face", "point", "edge") and "body" in value:
                remap_target(value)
            elif "sketch" in value:
                old = value["sketch"]
                value["sketch"] = ids.get(old, old)
                if old in legacy and "entity" in value:
                    value["entity"] = entity_id(legacy[old], value["entity"])
            elif "geometry" in value and isinstance(value["geometry"], int):
                value["geometry"] = ids.get(value["geometry"], value["geometry"])
            elif "solid" in value:
                if value["solid"] in copied_bodies:
                    value["solid"] = bodies[value["solid"]]
            else:
                for v in value.values():
                    construction(v)

    # Pending foreign references may have the very same numbers as local
    # members. Replacements belong to the destination, never remap them.
    for old, item in by_id.items():
        if "parent_id" in item:
            if "child_order" in item:
                item["child_order"] = [ids[i] for i in item["child_order"]]
        elif "group_id" in item:
            construction(item["params"])
        elif "modes" in item:
            for target in item["targets"]:
                remap_target(target, item["fixed"])
            if "bodies" in item["result"]:
                item["result"]["bodies"] = [fixed_id(i) for i in item["result"]["bodies"]]
        elif "support" in item:
            if (old, None) not in replacing:
                reference(item["support"])
            for rid, record in item.get("external_refs", {}).items():
                if (old, rid) not in replacing:
                    record["key"] = topology(record["key"])
        elif "tool_body_id" in item:
            if item["tool_body_id"] is not None:
                item["tool_body_id"] = bodies[item["tool_body_id"]]
            for field in ("keep", "remove", "fill"):
                item[field] = [region(key) for key in item[field]]
            for record in item.get("role_map", ()):
                record["source"] = list(face(record["source"]))
                record["neighbors"] = sorted(list(face(pair)) for pair in record["neighbors"])
        elif "targets" in item:
            for target in item["targets"]:
                target["key"] = topology(target["key"])
                target["first"] = face(target["first"])
            item["flipped"] = [topology(key) for key in item["flipped"]]
            for entry in item.get("role_map", ()):
                entry["key"] = topology(entry["key"])
        elif "seed_id" in item:
            if item["seed_id"] is not None:
                item["seed_id"] = ids[item["seed_id"]]
            for record in item.get("role_map", ()):
                record["source"] = list(face(record["source"]))
            if (old, None) not in replacing and item["axis_ref"]:
                reference(item["axis_ref"])
        elif "sketch_id" in item:
            sid = item["sketch_id"]
            item["sketch_id"] = profiles[sid] if sid in profiles else ids[sid]
            for side, plane in planes(item):
                if (old, side) not in replacing:
                    reference(plane)
            if (old, None) not in replacing:
                reference(item.get("direction_ref") or item.get("axis_ref") or {})
    for key, props in source.appearance.items():
        key = topology(key) if key[0] in TOPOLOGY else (key[0], ids[key[1]])
        draft.appearance[key] = props.copy()
    draft.source_versions.extend(codehistory.transfer(source, draft, ids))
    if source.scripts or source.reports:
        # Shared with elementcopy: only members of the clipboard were cloned.
        # An implied destination owner in "bodies" is not a copy of the source.
        copied = (("body", source.bodies), ("group", source.geometry_groups),
                  ("geometry", source.geometry_features), ("feature", source.features),
                  ("sketch", source.sketches), ("measure", source.measures))
        mapping = {(kind, item["id"]): (kind, ids[item["id"]]) for kind, items in copied for item in items}
        keys = {f"{kind}:{i}": f"{kind}:{j}" for (kind, i), (_, j) in mapping.items()}
        occupied = {entry.parent for lib in (source.scripts, source.reports) for entry in lib.items.values()}
        mapping = {k: v for k, v in mapping.items() if k in occupied}
        new_scripts = {}
        draft.scripts.import_from(source.scripts, mapping, ids=new_scripts,
                                  remap=lambda ref: records.remap(ref, keys, same=same_part))
        draft.reports.import_from(source.reports, mapping, scripts=new_scripts, same=same_part)
    return by_id


def _assign(target, issue, ref):
    kind = issue["kind"]
    if kind in SIDES:
        set_plane(target, kind, deepcopy(ref))
    elif kind == "projection":
        target["external_refs"][issue["projection"]] = deepcopy(ref)
    elif kind == "geometry":
        target["params"] = deepcopy(ref)
    else:
        field = "support" if kind == "support" else kind + "_ref"
        target[field] = deepcopy(ref)


def _solid(draft, owner, solid_id, styles):
    fid = draft.allocate()
    draft.features.append(dict(id=fid, kind="Solid", name=draft._name("Solid"),
                               body_id=owner, solid_id=solid_id))
    draft.retain_order()
    for key, props in styles.items():
        if key[0] == "body":
            key = ("body", owner)
        else:
            key = key[0], owner, key[2], tuple((fid, role) for _, role in key[3])
        draft.appearance[key] = props.copy()


def _verify(draft, snapshot, owner, metrics):
    current = snapshot["bodies"][owner]["metrics"]
    if current is not None and not (current["valid"] and current["manifold"]):
        raise ValueError("The copied body contains an invalid solid.")
    if metrics is not None:
        if not (current and current["face_count"] == metrics["face_count"]
                and current["solid_count"] == metrics.get("solid_count", 1)
                and ("void_count" not in metrics or current["void_count"] == metrics["void_count"])
                and math.isclose(current["volume"], metrics["volume"], rel_tol=1e-6)
                and all(np.allclose(current[k], metrics[k], atol=1e-5, rtol=0) for k in ("centroid", "bounds"))):
            raise ValueError("The rebuilt solid does not match the copied body.")
    for key in draft.appearance:
        if key[0] in TOPOLOGY and key[1] == owner and key not in snapshot["topology_keys"][key[0]]:
            raise ValueError("A copied graphic property lost its geometric reference.")


def _store_result(draft, data):
    digest = sha256(data).hexdigest()
    draft.solids[digest] = data
    return digest


def _quarantine(draft, owner, members, clipboard, original, issues, failure):
    """Reserve names and IDs but keep unresolved inputs out of the live rebuild."""
    reason, target = failure
    source = _members(draft, members)
    source.bodies.insert(0, dict(id=0, name="PartBody"))
    model, styles = encode_document(source)
    # Pending Part format stores unresolved construction replay as an
    # operation failure. Disallow silently relinking a foreign element ID.
    issues = [dict(issue, kind="rebuild", fallback=None) if issue["kind"] == "geometry"
              else issue for issue in issues]
    if not issues:
        issues.append(dict(id="rebuild", kind="rebuild", target=target, label=reason,
                           fallback=None, projection=None, frame=None))
    result = None
    if original in clipboard.results:
        data, appearance = clipboard.results[original]
        result = dict(solid_id=_store_result(draft, data), appearance=[
            dict(key=(key[0], owner, *key[2:]), properties=value) for key, value in appearance.items()])
    draft.body(owner)["pending"] = _plain(dict(
        model=model, appearance=styles, message=reason, issues=issues,
        result=result, metrics=clipboard.metrics[original]))
    draft.bodies = [b for b in draft.bodies if b["id"] not in members or b["id"] == owner]
    draft.sketches = [s for s in draft.sketches if s.get("body_id", 0) not in members]
    draft.features = [f for f in draft.features if f["body_id"] not in members]
    _remove_groups(draft, source)
    # Pending replay stores geometry only. Keep scripts from unavailable
    # operands or ShapeSets in the document instead of duplicating on repair.
    draft.scripts.rescue(script_owners(draft))
    draft.reports.rescue(report_owners(draft))
    draft.retain_order()
    for key in source.appearance:
        draft.appearance.pop(key)


def _remove_groups(draft, source):
    """Discard a removed subtree's layout and its temporary script bindings."""
    groups = {g["id"] for g in source.geometry_groups}
    draft.geometry_groups = [g for g in draft.geometry_groups if g["id"] not in groups]
    draft.geometry_features = [g for g in draft.geometry_features if g["group_id"] not in groups]
    if draft.active_geometry_group_id in groups:
        draft.active_geometry_group_id = draft.geometry_groups[0]["id"] if draft.geometry_groups else None
    owners = {b["id"] for b in source.bodies if b["id"] != 0}
    geometry = {g["id"] for g in source.geometry_features}
    draft.source_versions = codehistory.transfer(draft, draft, exclude_bodies=owners, exclude_ids=groups | geometry)


def _owner(doc, obj):
    return group_body(doc, "geometry", obj["id"]) if "group_id" in obj else obj["body_id"]


def _failed_item(draft, items, error):
    """Find an anonymous validation failure by replaying chronological prefixes."""
    fid = getattr(getattr(error, "diagnostic", None), "feature_id", None)
    for item in items:
        if item["id"] == fid or str(error).startswith(item["name"] + ":"):
            return item
    ranks = draft.ranks()
    for item in sorted(items, key=lambda item: ranks[item["id"]]):
        try:
            evaluate(draft.through_feature(item["id"]))
        except (RuntimeError, ValueError):
            return item
    raise error


def _evaluate_paste(draft, clipboard, bodies, items, failures, tracking, roots, evaluator):
    # A whole Boolean subtree is either usable, or a pending repair. Only quarantine
    # dependencies among the pasted group. Never detach a destination child.
    origins = {value: roots[key] for key, value in bodies.items()}
    while True:
        blocked = set(failures)
        for source, issue in clipboard.links:
            if roots.get(source) in failures:
                target = items[issue["target"]]
                owner = origins[_owner(draft, target)]
                failures.setdefault(owner, ("A copied parent body needs repair.", target["id"]))
        if blocked != set(failures):
            continue
        trial = draft.clone() if failures else draft
        for original, failure in failures.items():
            owner = bodies[original]
            members = {bodies[i] for i in clipboard.groups[original]}
            issues = {}
            for source, issue in clipboard.links:
                target = items[issue["target"]]
                if (_owner(draft, target) in members and roots.get(source) != original
                        and (source not in bodies or roots[source] in failures)):
                    issues[issue["id"]] = dict(issue, target=target["id"])
            _quarantine(trial, owner, members, clipboard, original, list(issues.values()), failure)
        try:
            snapshot = evaluator(trial)
        except (ValueError, RuntimeError) as error:
            active = (item for item in items.values() if "parent_id" not in item
                      and origins[_owner(draft, item)] not in failures)
            item = _failed_item(trial, list(active), error)
            failures[origins[_owner(draft, item)]] = (str(error), item["id"])
            continue
        for original, owner in bodies.items():
            root = roots[original]
            if root not in failures:
                try:
                    _verify(trial, snapshot, owner, None if root in tracking else clipboard.metrics[original])
                except ValueError as error:
                    failures[root] = (str(error), bodies[root])
        if blocked == set(failures):
            return trial, snapshot, [bodies[root] for root in clipboard.groups]


def _position_in_tree(draft, after, inserted):
    """Mirror the physical paste position in an interleaved or reordered tree."""
    if after is not None and draft.tree_order:
        order = [i for i in draft.tree_order if i not in inserted]
        position = order.index(after) + 1
        order[position:position] = inserted
        draft._set_tree_order(order)


def paste(draft, clipboard, *, after=None, mode="history", isolate=False, same_part=False, evaluator=evaluate):
    """Create a single candidate revision, never mutate the source or clipboard."""
    if mode not in ("history", "result"):
        raise ValueError("Choose With History or As Result.")
    if mode == "result" and not clipboard.can_result:
        raise ValueError("As Result needs a valid exported solid for every selected body.")
    draft = draft.clone()
    position = len(draft.bodies)
    if after is not None:
        consumers = draft.consumers()
        while after in consumers:
            after = consumers[after]["body_id"]
        position = [item["id"] for item in draft.bodies].index(after) + 1
    selected = clipboard.bodies if mode == "result" else clipboard.document.bodies
    bodies = {b["id"]: draft.add_body()["id"] for b in selected}
    new = draft.bodies[-len(bodies):]
    del draft.bodies[-len(bodies):]
    draft.bodies[position:position] = new
    _position_in_tree(draft, after, list(bodies.values()))
    if mode == "result":
        for original, owner in bodies.items():
            data, styles = clipboard.results[original]
            _solid(draft, owner, _store_result(draft, data), styles)
        snapshot = evaluator(draft)
        for original, owner in bodies.items():
            _verify(draft, snapshot, owner, clipboard.metrics[original])
        return draft, snapshot, list(bodies.values())

    items = _history(draft, clipboard.document, bodies, same_part=same_part)
    roots = {member: root for root, group in clipboard.groups.items() for member in group}
    origins = {value: roots[key] for key, value in bodies.items()}
    failures, tracking = {}, set()
    for source, issue in clipboard.links:
        if source in bodies:
            continue
        target = items[issue["target"]]
        if same_part and not isolate:
            tracking.add(origins[_owner(draft, target)])
        elif isolate and issue["fallback"] is not None:
            _assign(target, issue, issue["fallback"])
        else:
            reason = "No isolated geometry is available." if isolate else "Missing external reference."
            failures[origins[_owner(draft, target)]] = (reason, target["id"])
    # A live parent can legitimately change between Copy and Paste. Its
    # downstream bodies must follow the new geometry rather than the old volume.
    if tracking:
        while True:
            count = len(tracking)
            tracking.update(origins[_owner(draft, items[i["target"]])]
                            for s, i in clipboard.links if roots.get(s) in tracking)
            if len(tracking) == count:
                break
    return _evaluate_paste(draft, clipboard, bodies, items, failures, tracking, roots, evaluator)


def repair(draft, body_id, *, replacements=None, auto=False, as_result=False, evaluator=evaluate):
    """Repair one pending Body. A failed trial leaves every original input intact."""
    draft = draft.clone()
    pending = draft.body(body_id).pop("pending", None)
    if not pending:
        raise ValueError("Choose a body with unresolved references.")
    verify_shape = True
    if as_result:
        result = pending["result"]
        if result is None:
            raise ValueError("No copied solid is available.")
        _solid(draft, body_id, result["solid_id"], decode_result_appearance(result["appearance"]))
    else:
        source = decode_pending(pending["model"], pending["appearance"])
        # Insert the repaired members at the current end of history, allowing
        # references to geometry created after the failed paste.
        replacing = {issue_slot(issue) for issue in pending["issues"] if issue["kind"] != "rebuild"}
        # The placeholder root keeps its ID. Its hidden operands have never
        # been live in this document, so allocate new IDs after the undo floor.
        owners = {body_id: body_id}
        position = draft.bodies.index(draft.body(body_id)) + 1
        for body in source.bodies:
            if body["id"] not in (0, body_id):
                owners[body["id"]] = draft.allocate()
                draft.bodies.insert(position, dict(id=owners[body["id"]], name=body["name"]))
                position += 1
        _position_in_tree(draft, body_id, list(owners.values())[1:])
        items = _history(draft, source, owners, repair=True, replacing=replacing)
        replacements = replacements or {}
        if replacements.keys() - {i["id"] for i in pending["issues"] if i["kind"] != "rebuild"}:
            raise ValueError("Unknown repair target.")
        for issue in pending["issues"]:
            if issue["kind"] == "rebuild":
                continue
            ref = replacements.get(issue["id"], issue["fallback"] if auto else None)
            if not ref:
                raise ValueError(f"Choose a replacement for {issue['label']}.")
            if ref != issue["fallback"]:
                verify_shape = False
                if issue["kind"] == "projection":
                    expected = issue["fallback"]
                    if not ref.get("key") or ref["key"][1] == body_id:
                        raise ValueError("Select a projection from an earlier body.")
                    if expected and (ref["center"] != expected["center"]
                                     or ref["geometry"]["kind"] != expected["geometry"]["kind"]):
                        raise ValueError("Choose a compatible projection.")
            _assign(items[issue["target"]], issue, ref)
    prune_solids(draft)
    snapshot = evaluator(draft)
    _verify(draft, snapshot, body_id, pending["metrics"] if verify_shape else None)
    return draft, snapshot, [body_id]
