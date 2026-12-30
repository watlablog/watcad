"""Part tree clipboard, independent of the active window, viewer and Qt.

A proposal owns a private draft. A missing input is never connected by matching
an ID in another document. The caller previews the completed draft before commit.
"""

from copy import deepcopy
from dataclasses import dataclass

from . import bodycopy, codehistory, construction
from .dependencies import DependencyGraph
from .document import BOOLEAN_KINDS, DRESS_UP_KINDS, PartDocument
from .geohistory import SURFACES, references
from .graphics import TOPOLOGY
from .partcodec import prune_solids, region_key
from .pyscript.library import owners as script_owners
from .reports.library import owners as report_owners
from .references import LINEAR, PLANES, feature_reference
from .limits import SIDES, planes


@dataclass(frozen=True)
class ElementClipboard:
    document: PartDocument
    keys: tuple
    inputs: tuple


@dataclass
class PastePlan:
    draft: PartDocument
    keys: tuple
    items: dict
    issues: list
    body_id: int

    def __post_init__(self):
        # Remember what the clipboard added implicitly. Never discard a
        # destination sketch or tool that the user subsequently picks.
        selected = {i for k, i in self.keys if k == "feature"}
        features = [f for f in self.draft.features if f["id"] in selected]
        self.profiles = {f["sketch_id"] for f in features if f.get("sketch_id") in self.items}
        self.tools = {f["tool_body_id"] for f in features if f.get("tool_body_id") in self.items}

    def prune_inputs(self, draft):
        """Remove unused implicit inputs only from a complete evaluation copy."""
        unused = self.profiles - {f.get("sketch_id") for f in draft.features}
        detached = self.tools - draft.consumers().keys()
        if not (unused or detached):
            return
        graph = DependencyGraph(draft)
        unused = {sid for sid in unused if not graph.children(("sketch", sid))}
        if unused:
            draft.sketches = [s for s in draft.sketches if s["id"] not in unused]
            draft.appearance = {k: v for k, v in draft.appearance.items() if k[1] not in unused}
            draft.source_versions = codehistory.transfer(draft, draft, exclude_ids=unused)
            _discard_annotations(draft)
            draft.retain_order()
        for root, subtree in bodycopy._groups(draft, detached).items():
            keys = {("body", i) for i in subtree}
            members = keys.union(*(graph.members[k] for k in keys))
            if not any(link.target not in members for k in keys for link in graph.children(k)):
                remove_unused_tool(draft, root)

    def replace(self, issue, ref):
        """Assign an input in destination coordinates, after ID remapping."""
        if ref is None:
            raise ValueError("Choose a replacement reference.")
        target = self.items[issue["target"]]
        kind = issue["kind"]
        value = deepcopy(ref)
        if kind == "geometry":
            parent = target["params"]
            for field in issue["path"][:-1]:
                parent = parent[field]
            parent[issue["path"][-1]] = value
        elif kind == "measure":
            target["targets"][issue["index"]] = value
        elif kind == "targets":
            target.update(targets=value, flipped=[])
        elif kind == "regions":
            for field in ("keep", "remove", "fill"):
                target[field] = value.get(field, [])
        else:
            bodycopy._assign(target, issue, value)
        issue["resolved"] = True


def _subtrees(document, graph, keys):
    """Include operands, profiles, and nested sets once, even with mixed picks."""
    selected = set(keys)
    members = set()
    for kind, ident in keys:
        if kind == "group":
            members.update(graph.members[kind, ident])
        elif kind == "feature":
            op = graph.nodes[kind, ident]
            if "sketch_id" in op:
                members.add(("sketch", op["sketch_id"]))
            if op.get("tool_body_id") is not None:
                members.add(("body", op["tool_body_id"]))
    bodies = [i for k, i in selected | members if k == "body"]
    for root, subtree in bodycopy._groups(document, bodies).items():
        for i in subtree:
            if i != root:
                members.add(("body", i))
            members.update(graph.members["body", i])
    return tuple(key for key in keys if key not in members), selected | members


def _geometry_inputs(value, path=()):
    if isinstance(value, dict):
        if (type(value.get("geometry")) is int or "solid" in value or "sketch" in value
                or value.get("kind") in TOPOLOGY and "key" in value):
            yield path, value
        else:
            for key, input_value in value.items():
                yield from _geometry_inputs(input_value, (*path, key))
    elif isinstance(value, (list, tuple)):
        for i, input_value in enumerate(value):
            yield from _geometry_inputs(input_value, (*path, i))


def _geometry_fallback(resolver, ref, field):
    """Use exact inline definitions only where the construction API accepts them."""
    try:
        if "solid" in ref:
            return None
        if "role" in ref:
            return resolver.point(ref).tolist()
        value = resolver.get(ref)
        kind = value["kind"]
        if kind == "Point":
            return list(value["point"])
        if (kind == "Plane" or kind == "Face" and field in ("plane", "planes")) and "frame" in value:
            return {"isolated": {"kind": "Plane", "frame": value["frame"]}}
        if kind in ("Line", "Circle", "Arc", "Spline"):
            params = construction.isolate(value)
            if params is not None:
                return {"isolated": {"kind": kind, "params": params}}
    except (ValueError, RuntimeError, IndexError, KeyError, TypeError):
        # A reference may exist only at the original step, not the end of
        # history. The user can reassign it on the destination.
        pass
    return None


def _inputs(document, source, snapshot, selected):
    """Copy the resolved point, plane or axis, never a native/display handle."""
    resolver = construction._Resolver(snapshot.get("geometries", {}), snapshot)
    for obj in source.geometry_features:
        for path, ref in _geometry_inputs(obj["params"]):
            origins = tuple(references(ref))
            if all(key in selected for key in origins):
                continue
            yield dict(target=obj["id"], kind="geometry", path=path, original=ref,
                       sources=origins, fallback=_geometry_fallback(resolver, ref, path[0]))
    for s in source.sketches:
        sid, support = s["id"], s["support"]
        if "feature" in support or "geometry" in support:
            field = "feature" if "feature" in support else "geometry"
            frame = snapshot.get("frames", {}).get(sid)
            yield dict(target=sid, kind="support", original=support, sources=((field, support[field]),),
                       fallback={"isolated": frame} if frame else None)
        for rid, record in s.get("external_refs", {}).items():
            key = record.get("key")
            if key:
                origins = (key,) if key[0] == "geometry" else tuple(("feature", i) for i, _ in key[3])
                fallback = dict(record, key=None, isolated=True) if record.get("geometry") else None
                yield dict(target=sid, kind="projection", original=record, sources=origins,
                           fallback=fallback, projection=rid, frame=snapshot.get("frames", {}).get(sid))
    for f in source.features:
        if "sketch_id" not in f and "seed_id" not in f:
            continue
        for side, plane in planes(f):
            if "feature" in plane or "geometry" in plane:
                field = "feature" if "feature" in plane else "geometry"
                frame = snapshot.get("resolved_limits", {}).get(f["id"], {}).get(side)
                yield dict(target=f["id"], kind=side, original=plane, sources=((field, plane[field]),),
                           fallback={"isolated": frame} if frame else None)
        ref = feature_reference(document, f)
        if ref["kind"] in ("plane", "normal", "global", "isolated"):
            continue
        if "geometry" in ref:
            origins = (("geometry", ref["geometry"]),)
        elif "sketch_id" in ref:
            origins = (("sketch", ref["sketch_id"]),)
        elif "feature" in ref:
            origins = (("feature", ref["feature"]),)
        else:
            tags = ref["faces"] if "faces" in ref else ref["target"]["key"][1]
            origins = tuple(("feature", i) for i, _ in tags)
        value = snapshot.get("resolved_refs", {}).get(f["id"])
        fallback = dict(kind="isolated", o=list(value["o"]), d=list(value["d"])) if value else None
        yield dict(target=f["id"], kind="direction" if f["kind"] in LINEAR else "axis",
                   original=ref, sources=origins, fallback=fallback)
    for m in source.measures:
        if m["fixed"]:
            continue
        for i, ref in enumerate(m["targets"]):
            if ref["kind"] in ("part", "plane"):
                continue
            if "id" in ref:
                origins = ((ref["kind"], ref["id"]),)
            else:
                origins = tuple(("feature", fid) for fid, _ in ref["key"][1])
            yield dict(target=m["id"], kind="measure", index=i, original=ref, sources=origins, fallback=None)


def capture(document, snapshot, keys):
    """Freeze the selected objects, including all implicit children."""
    graph = DependencyGraph(document)
    keys = tuple(dict.fromkeys(keys))
    allowed = ("body", "feature", "sketch", "group", "geometry", "measure", "plane")
    if not keys or any(key not in graph.nodes or key[0] not in allowed for key in keys):
        raise ValueError("Select editable Part elements to copy.")
    keys, selected = _subtrees(document, graph, keys)
    if any("pending" in graph.nodes[k] for k in selected):
        raise ValueError("Repair the selected body before copying it.")
    source = document.clone()
    for kind, collection in (("body", source.bodies), ("feature", source.features),
                             ("sketch", source.sketches), ("geometry", source.geometry_features),
                             ("group", source.geometry_groups), ("measure", source.measures)):
        collection[:] = [obj for obj in collection if (kind, obj["id"]) in selected]
    source.appearance = {k: v for k, v in source.appearance.items() if (k[:2] in selected or
                         k[0] in TOPOLOGY and all(("feature", fid) in selected for fid, _ in k[3]))}
    source.source_versions = codehistory.transfer(document, source)
    source.scripts = document.scripts.subset(selected)
    source.reports = document.reports.subset(selected)
    source.retain_order()
    prune_solids(source)
    bodycopy._resolved_inputs(source, snapshot)
    inputs = tuple(deepcopy(ref) for ref in _inputs(document, source, snapshot, selected))
    return ElementClipboard(source, keys, inputs)


def _group_destination(draft, source, target, keys):
    """A set becomes a child. Loose construction elements need a container."""
    kind, ident = target or (None, None)
    parent = owner = None
    if kind == "group":
        parent = ident
    elif kind == "geometry":
        parent = draft.geometry(ident)["group_id"]
    elif kind == "body":
        owner = ident
    for group in source.geometry_groups:
        if ("group", group["id"]) in keys:
            group["parent_id"] = None
            group.pop("body_id", None)
    loose = None
    if any(k in ("geometry", "plane") for k, _ in keys):
        loose = parent
        if loose is None and kind not in ("body", "part"):
            loose = draft.active_geometry_group_id
        if loose is None:
            loose = draft.add_group(body_id=owner)["id"]
    return parent, owner, loose


def _issue(kind, obj, original):
    return dict(kind=kind, target=obj["id"], original=deepcopy(original), fallback=None, resolved=False)


def _prepare_features(source, keys, target, destination, copied_bodies):
    """Detach operand-specific selections before any foreign identity can bind."""
    features = {o["id"] for o in source.features}
    copied_seed = {}
    issues = []
    for f in source.features:
        if f.get("body_id", 0) in copied_bodies:
            continue
        kind = f["kind"]
        if kind == "CircularPattern":
            if "role_map" in f:
                f["role_map"] = [r for r in f["role_map"] if r["source"][0] in features]
                if not f["role_map"]:
                    del f["role_map"]
            if f["seed_id"] is None or f["seed_id"] not in features:
                f["seed_id"] = None
                if len(keys) == 1 and target and target[0] == "feature":
                    seed = next(item for item in destination.features if item["id"] == target[1])
                    if seed["kind"] not in LINEAR:
                        raise ValueError("Select a Pad, Pocket or Body to repeat.")
                    copied_seed[f["id"]] = target[1]
                    f.pop("role_map", None)
        elif kind in DRESS_UP_KINDS:
            if any(fid not in features for t in f["targets"] for fid, role in t["key"][3]):
                issues.append(_issue("targets", f, f["targets"]))
                f.update(targets=[], flipped=[])
                f.pop("role_map", None)
            else:
                # A face perimeter may include holes that were not selected.
                # Preserve only local references to those propagated edges.
                def local(edge):
                    return all(fid in features for fid, _ in edge[3])
                f["flipped"] = [k for k in f["flipped"] if local(k)]
                f["role_map"] = [r for r in f.get("role_map", ()) if local(r["key"])]
        elif kind in BOOLEAN_KINDS:
            if kind in ("RemoveLump", "UnionTrim"):
                choices = {k: f[k] for k in ("keep", "remove", "fill")}
                if len(keys) == 1 or any(fid not in features for picks in choices.values()
                                         for pick in picks for fid, _ in region_key(pick)[1]):
                    issues.append(_issue("regions", f, choices))
                    f.update(keep=[], remove=[], fill=[])
            if len(keys) == 1:
                f.pop("role_map", None)
            else:
                f["role_map"] = [r for r in f.get("role_map", ()) if r["source"][0] in features
                                 and all(fid in features for fid, _ in r["neighbors"])]
    return copied_seed, issues


def _resolve(plan, clipboard, new, destination, profiles, issues, same_part, isolate, target):
    copied = set(new)
    known = DependencyGraph(destination).nodes if same_part else {}
    for original in clipboard.inputs:
        if original["target"] not in new:
            continue
        origins = original["sources"]
        # A new profile has its own H/V directions. A construction line
        # local to the previous sketch cannot be identified by entity number.
        new_profile = any(i in profiles for k, i in origins)
        if (new_profile and original["original"].get("kind") == "sketch_axis"
                and original["original"]["axis"] in ("H", "V")):
            continue
        if all(i in copied for k, i in origins):
            continue
        if not isolate and not new_profile and not any(i in copied for k, i in origins) and all(k in known for k in origins):
            continue
        issues.append(deepcopy(original))
    for issue in issues:
        old = issue["target"]
        obj = new[old]
        issue["target"] = obj["id"]
        kind = issue["kind"]
        label = kind.title() + (" Limit" if kind in SIDES else "")
        if kind == "geometry":
            label = " / ".join(str(i+1) if type(i) is int else i for i in issue["path"])
        elif kind == "measure":
            label = f"Selection {issue['index'] + 1}"
        elif kind == "projection":
            label = f"External {issue['projection']}"
        issue.update(label=f"{obj['name']} · {label}", resolved=False)
        plan.issues.append(issue)
        if issue["fallback"] is not None:
            plan.replace(issue, issue["fallback"])
        elif kind == "measure":
            if obj["kind"] == "inertia" and len(obj["targets"]) == 1 and target and target[0] == "body":
                plan.replace(issue, {"kind": "body", "id": plan.body_id})
            else:
                obj["targets"][issue["index"]] = None
        elif kind == "geometry":
            parent = obj["params"]
            for field in issue["path"][:-1]:
                parent = parent[field]
            parent[issue["path"][-1]] = None
        elif kind == "projection":
            # Retain the projected shape type for the replacement picker.
            obj["external_refs"][issue["projection"]].update(key=None, isolated=True)
        elif kind in ("axis", "direction", "support", *SIDES):
            bodycopy._assign(obj, issue, None)


def prepare(document, clipboard, *, target=None, body_id=0, same_part=False, isolate=False):
    """Create a private transaction. The caller resolves issues before evaluating."""
    source, keys = clipboard.document.clone(), clipboard.keys
    draft = document.clone()
    kind, ident = target or (None, None)
    if target is not None:
        collections = {"sketch": draft.sketches, "geometry": draft.geometry_features,
                       "group": draft.geometry_groups, "measure": draft.measures}
        if (kind in collections and not any(o["id"] == ident for o in collections[kind])
                or kind == "plane" and ident not in PLANES
                or kind not in (*collections, "part", "measures", "body", "feature", "plane")):
            raise ValueError("Choose an existing paste destination.")
    if kind == "body":
        body_id = ident
    elif kind == "feature":
        selected = next((f for f in draft.features if f["id"] == ident), None)
        if not selected:
            raise ValueError("Choose an existing feature.")
        body_id = selected.get("body_id", 0)
    elif kind == "sketch":
        body_id = draft.sketch(ident).get("body_id", 0)
    if not any(b["id"] == body_id and "pending" not in b for b in draft.bodies):
        raise ValueError("Choose a healthy work body.")
    copied_bodies = {b["id"] for b in source.bodies}
    owners = {i.get("body_id", 0) for i in (*source.features, *source.sketches)} - copied_bodies
    if len(owners) > 1:
        raise ValueError("Copy features from one body, or copy their complete bodies together.")
    if owners and kind in ("group", "measure") and len(keys) == 1:
        raise ValueError("Choose a Body for the pasted solid or profile.")
    if any(f["kind"] == "Solid" and f["body_id"] in owners for f in source.features) and any(
            f.get("body_id", 0) == body_id for f in draft.features):
        raise ValueError("Paste a result solid into an empty body.")
    profiles = {}
    op = next((f for f in source.features if keys == (("feature", f["id"]),)), None)
    support = None
    if len(keys) == 1 and owners and kind in ("plane", "geometry"):
        if keys[0][0] != "sketch" and not (op and "sketch_id" in op):
            raise ValueError("Choose a Body for this operation.")
        if kind == "geometry":
            if draft.geometry(ident)["kind"] not in ("Plane", *SURFACES):
                raise ValueError("Choose a planar support for the sketch.")
            support = {"geometry": ident}
        elif ident in PLANES:
            support = {"plane": ident}
    if op and op["kind"] == "CircularPattern" and body_id not in draft._stock():
        raise ValueError("Choose a Body containing a solid, Pad or Pocket to repeat.")
    if op and kind == "sketch":
        if "sketch_id" not in op:
            raise ValueError("Choose a Body for this operation.")
        sid = op["sketch_id"]
        profiles[sid] = ident
        source.sketches = [s for s in source.sketches if s["id"] != sid]
        source.appearance = {k: v for k, v in source.appearance.items() if k[1] != sid}
        source.retain_order()
    copied_seed, issues = _prepare_features(source, keys, target, document, copied_bodies)
    bodies = {b["id"]: draft.add_body()["id"] for b in source.bodies}
    bodies.update({owner: body_id for owner in owners})
    parent, owner, loose = _group_destination(draft, source, target, keys)
    consumer = draft.consumer(body_id) if owners else None
    new = bodycopy._history(draft, source, bodies, profiles=profiles, parent_group=parent,
                            parent_body=owner, loose_group=loose, same_part=same_part,
                            before=consumer["id"] if consumer else None)
    for i in copied_bodies:
        new[i] = draft.body(bodies[i])
    for i, seed in copied_seed.items():
        new[i]["seed_id"] = seed
    for k, i in keys:
        if k == "plane":
            new[i] = draft.add_geometry("Plane", group_id=loose, method="offset", plane={"plane": i}, offset=0.)
    key_map = tuple(("geometry" if k == "plane" else k, new[i]["id"]) for k, i in keys)
    plan = PastePlan(draft, key_map, {obj["id"]: obj for obj in new.values()}, [], body_id)
    _resolve(plan, clipboard, new, document, profiles, issues, same_part, isolate, target)
    if support is not None:
        s = new[op["sketch_id"] if op else keys[0][1]]
        s["support"] = support
        for issue in plan.issues:
            if issue["target"] == s["id"] and issue["kind"] == "support":
                issue.update(resolved=True, status="Replaced")
    return plan


def _discard_annotations(draft):
    """Only remove entries belonging to inputs dropped from this preview."""
    valid = report_owners(draft)
    unused = [e.uid for e in draft.reports.items.values()
              if e.parent[0] != "folder" and e.parent not in valid]
    draft.reports.remove(unused)


def remove_unused_tool(draft, original_tool):
    """Drop the auto-created operand subtree when a different tool is chosen."""
    deleted = next((set(ids) for ids in bodycopy._groups(draft, {original_tool}).values()), set())
    if not deleted or 0 in deleted:
        raise ValueError("The copied tool is no longer available.")
    source = bodycopy._members(draft, deleted)
    bodycopy._remove_groups(draft, source)
    draft.bodies = [b for b in draft.bodies if b["id"] not in deleted]
    # A replaced provisional tool was never part of the committed document.
    draft.scripts = draft.scripts.subset(script_owners(draft))
    draft.features = [f for f in draft.features if f.get("body_id", 0) not in deleted]
    draft.sketches = [s for s in draft.sketches if s.get("body_id", 0) not in deleted]
    _discard_annotations(draft)
    for key in source.appearance:
        draft.appearance.pop(key, None)
    draft.retain_order()
    prune_solids(draft)
