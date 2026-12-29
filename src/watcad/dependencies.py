"""Part references and non-destructive deletion planning. No Qt or kernel state."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re

from .document import BOOLEAN_KINDS, _track_material
from .external import feature_ids
from .geohistory import descendants, references
from .limits import SIDES, planes, set_plane
from .references import LINEAR, PLANES, feature_reference


Key = tuple[str, int | str | None]
ORDER = "Body order"
TOOL_RESULT = "Tool result"


@dataclass(frozen=True)
class Link:
    source: Key
    target: Key
    role: str
    # Independent slots for external projections and the two sweep limits.
    projection: int | str | None = None


class DependencyGraph:
    """Direct inputs, independent of which row displays a shared sketch."""

    def __init__(self, document):
        self.nodes = {("body", b["id"]): b for b in document.bodies}
        self.nodes["part", None] = {"name": document.name}
        ranks = document.ranks()
        self.elements = sorted(
            [("sketch", s["id"]) for s in document.sketches]
            + [("geometry", g["id"]) for g in document.geometry_features]
            + [("feature", f["id"]) for f in document.features], key=lambda key: ranks[key[1]])
        self.nodes.update({("sketch", s["id"]): s for s in document.sketches})
        self.nodes.update({("feature", f["id"]): f for f in document.features})
        self.nodes.update({("geometry", g["id"]): g for g in document.geometry_features})
        self.nodes.update({("group", g["id"]): g for g in document.geometry_groups})
        self.nodes.update({("plane", p): {"name": f"{p} plane"} for p in PLANES})
        self.nodes.update({("global", a): {"name": f"{a} Axis"} for a in "XYZ"})
        self.members = defaultdict(list)
        self._parents = defaultdict(list)
        self._children = defaultdict(list)
        for g in document.geometry_groups:
            members = list(descendants(document, g["id"]))
            self.members["group", g["id"]] = members[1:]
            if "body_id" in g:
                self.members["body", g["body_id"]].extend(members)
        previous = {}
        for key in self.elements:
            obj = self.nodes[key]
            if key[0] == "geometry":
                for field, value in obj["params"].items():
                    for source in dict.fromkeys(references({field: value})):
                        self._link(source, key, field.replace("_", " ").title())
                        if source[0] == "body" and source in previous:
                            # The section follows the latest earlier solid. If
                            # deleted, its predecessor may still be sufficient.
                            self._link(previous[source], key, ORDER)
                continue
            owner = ("body", obj.get("body_id", 0))
            self.members[owner].append(key)
            if key[0] == "sketch":
                support = obj["support"]
                if "geometry" in support:
                    self._link(("geometry", support["geometry"]), key, "Support")
                elif "plane" in support:
                    self._link(("plane", support["plane"]), key, "Support")
                elif "feature" in support:
                    self._link(("feature", support["feature"]), key, "Support")
                for identifier, record in obj.get("external_refs", {}).items():
                    if record.get("key") and record["key"][0] == "geometry":
                        self._link(record["key"], key, f"External {identifier} · Geometry", identifier)
                    for fid in sorted(feature_ids(record)):
                        source = "Center" if record["center"] else record["key"][2].title()
                        self._link(("feature", fid), key, f"External {identifier} · {source}", identifier)
                continue
            if obj["kind"] in BOOLEAN_KINDS:
                if obj["tool_body_id"] is not None:
                    tool = ("body", obj["tool_body_id"])
                    self._link(tool, key, "Tool body")
                    if tool in previous:
                        # A change to the tool propagates to the operation.
                        # Removing its last feature can expose a valid prior tool.
                        self._link(previous[tool], key, TOOL_RESULT)
            elif "targets" in obj:
                # A face selection depends on its producer. Holes in its
                # perimeter follow body order and can disappear on rebuild.
                operation = "Fillet" if obj["kind"] == "EdgeFillet" else "Chamfer"
                sources = dict.fromkeys((fid, t["key"][0]) for t in obj["targets"]
                                        for fid, _ in t["key"][3])
                for fid, kind in sources:
                    self._link(("feature", fid), key, f"{operation} · {kind.title()}")
            elif obj["kind"] != "Solid":
                self._profile_links(document, obj, key)
            # Order affects the rebuild, but never forces a cascade.
            if owner in previous:
                self._link(previous[owner], key, ORDER)
            previous[owner] = key
        self.measures = [("measure", m["id"]) for m in document.measures]
        for key, measure in zip(self.measures, document.measures):
            self.nodes[key] = measure
            if not measure["fixed"]:
                self._measure_links(measure, key)

    def _measure_links(self, measure, key):
        """Annotations depend on their sources, never the other way around."""
        for slot, target in enumerate(measure["targets"], 1):
            kind = target["kind"]
            role = f"Selection {slot} · " if measure["kind"] == "between" else ""
            if kind in ("edge", "face", "point"):
                sources = [("feature", fid) for fid, _ in target["key"][1]]
                role += kind.title()
            elif kind == "plane":
                sources = [("plane", target["name"])]
                role += "Plane"
            elif kind == "geometry":
                sources = [("geometry", target["id"])]
                role += "Geometry"
            elif kind == "sketch":
                sources = [("sketch", target["id"])]
                ref, identifier = target["ref"]
                role += {"e": "Entity", "p": "Point", "start": "Arc start", "end": "Arc end"}[ref]
                role += f".{identifier}"
            else:
                # Whole-part inertia follows the changing set of independent
                # bodies. Only an explicitly selected body can lose its link.
                sources = [(kind, target.get("id"))]
                role = "Mass properties"
            for source in dict.fromkeys(sources):
                if source in self.nodes:  # A broken measure may be awaiting repair.
                    self._link(source, key, role)

    def _profile_links(self, document, obj, key):
        if obj["kind"] == "CircularPattern":
            # Current Solid already follows the immediately preceding result
            # via the body order link. A removed step exposes its predecessor.
            if obj["seed_id"] is not None:
                self._link(("feature", obj["seed_id"]), key, "Pattern seed")
        else:
            self._link(("sketch", obj["sketch_id"]), key, "Profile")
        for side, plane in planes(obj):
            for source in ("plane", "geometry", "feature"):
                if source in plane:
                    self._link((source, plane[source]), key, side.title() + " Limit", side)
        ref = feature_reference(document, obj)
        role = "Direction" if obj["kind"] in LINEAR else "Axis"
        kind = ref["kind"]
        if kind == "geometry":
            self._link(("geometry", ref["geometry"]), key, role)
        elif kind == "edge":
            for fid in dict.fromkeys(face[0] for face in ref["faces"]):
                self._link(("feature", fid), key, role + " · Edge")
        elif kind == "face":
            self._link(("feature", ref["feature"]), key, role + " · Face")
        elif kind == "center_axis":
            for fid in dict.fromkeys(pair[0] for pair in ref["target"]["key"][1]):
                self._link(("feature", fid), key, "Axis · Center")
        elif kind == "sketch_circle":
            self._link(("sketch", ref["sketch_id"]), key, "Axis · Circle")
        elif kind in ("sketch_axis", "line"):
            detail = f'Line.{ref["entity_id"]}' if kind == "line" else ref["axis"]
            self._link(("sketch", ref["sketch_id"]), key, role + " · " + detail)
        elif kind == "plane":
            self._link(("plane", ref["plane"]), key, role)
        elif kind == "global":
            self._link(("global", ref["axis"]), key, role)

    def _link(self, source, target, role, projection=None):
        link = Link(source, target, role, projection)
        self._parents[target].append(link)
        self._children[source].append(link)

    def label(self, key):
        obj = self.nodes[key]
        if key[0] not in ("sketch", "feature"):
            return obj["name"]
        body = self.nodes["body", obj.get("body_id", 0)]
        return f'{body["name"]} / {obj["name"]}'

    def parents(self, key, *, solid_history=False):
        if key[0] not in ("body", "group"):
            return self._parents[key]
        items = self.members[key]
        if solid_history:
            # Clipboard copies the solid history. Its construction references
            # must still be isolated or repaired, even for a Body-owned set.
            items = [obj for obj in items if obj[0] in ("feature", "sketch")]
        members = set(items)
        return [link for obj in items for link in self._parents[obj]
                if link.source not in members]

    def children(self, key):
        if key[0] not in ("body", "group"):
            return self._children[key]
        members = set(self.members[key])
        return ([Link(key, obj, "Member") for obj in self.members[key]] + self._children[key] +
                [link for obj in self.members[key] for link in self._children[obj]
                 if link.target not in members and link.role != TOOL_RESULT])

    def downstream(self, keys, *, include_measures=False):
        """Include later material operations, even with no explicit link."""
        found = set(keys)
        pending = list(found)
        while pending:
            for link in self._children[pending.pop()]:
                if link.target[0] == "measure" and not include_measures:
                    continue
                if link.target not in found:
                    pending.append(link.target)
                    found.add(link.target)
        return found


@dataclass(frozen=True)
class Issue:
    key: Key
    reason: str
    can_isolate: bool
    projections: tuple[int | str | None, ...] = (None,)


class Deletion:
    """User decisions on a single committed revision. Never mutate that revision."""

    def __init__(self, document, snapshot, keys):
        self.document = document
        self.snapshot = snapshot
        self.graph = DependencyGraph(document)
        self.selected = set(keys)
        if not self.selected or any(k not in self.graph.nodes or k[0] not in ("body", "sketch", "feature", "measure", "group", "geometry")
                                    or k == ("body", 0) for k in self.selected):
            raise ValueError("Select measures, sketches, features or additional bodies to delete.")
        self.reset()

    def reset(self):
        self.removed = self.selected.copy()
        for key in self.selected:
            if key[0] == "group":
                self.removed.update(self.graph.members[key])
        # Deleting a body includes its nested operand tree. Deleting only
        # the operation leaves its tool intact at the original tree position.
        todo = [key for key in self.selected if key[0] == "body"]
        while todo:
            body = todo.pop()
            for key in self.graph.members[body]:
                self.removed.add(key)
                tool = self.graph.nodes[key].get("tool_body_id")
                if tool is not None and ("body", tool) not in self.removed:
                    self.removed.add(("body", tool))
                    todo.append(("body", tool))
        self.isolated = set()
        self._frozen = defaultdict(set)
        self._check()

    def _can_isolate(self, key, projections=(None,)):
        if self._frozen.get(key, set()).intersection(projections):
            return False
        obj = self.graph.nodes[key]
        if key[0] == "geometry":
            from .construction import isolate
            value = self.snapshot.get("geometries", {}).get(key[1])
            return bool(value and isolate(value) is not None)
        if key[0] == "measure":
            return bool(obj["result"])
        if key[0] == "sketch":
            if None in projections and (not ({"feature", "geometry"} & obj["support"].keys()) or key[1] not in self.snapshot.get("frames", {})):
                return False
            return all(obj.get("external_refs", {}).get(i, {}).get("geometry")
                       for i in projections if i is not None)
        if "sketch_id" not in obj and obj.get("kind") != "CircularPattern":
            return False
        frames = self.snapshot.get("resolved_limits", {}).get(key[1], {})
        if any(slot not in frames for slot in projections if slot in SIDES):
            return False
        if None not in projections:
            return True
        ref = feature_reference(self.document, obj)
        return (ref["kind"] in ("face", "edge", "line", "geometry", "center_axis", "sketch_circle") and
                key[1] in self.snapshot.get("resolved_refs", {}))

    def _check(self):
        self.issues = []
        self.rebuild_error = ""
        polarity = {}
        for key in (*self.graph.elements, *self.graph.measures):
            if key in self.removed:
                continue
            obj = self.graph.nodes[key]
            owner = obj.get("body_id", 0)
            lost = [link for link in self.graph.parents(key) if link.source in self.removed
                    and link.role not in (ORDER, TOOL_RESULT)
                    and (link.projection not in self._frozen.get(key, ())
                         or (key[0] == "feature" and link.role in ("Profile", "Pattern seed")))]
            if key[0] == "feature":
                _track_material(polarity, obj)
            if key[0] == "feature" and any(link.role == "Profile" for link in lost):
                self.issues.append(Issue(key, "The profile sketch will be removed.", False))
            elif key[0] == "feature" and any(link.role == "Pattern seed" for link in lost):
                self.issues.append(Issue(key, "The pattern seed will be removed.", False))
            elif key[0] == "geometry" and any(
                    link.source[0] == "body" and link.source[1] not in polarity
                    for link in self.graph.parents(key)):
                self.issues.append(Issue(key, "No earlier solid remains for the section.", False))
            elif any(link.role == "Tool body" for link in lost):
                self.issues.append(Issue(key, "The Boolean tool body will be removed.", False))
            elif key[0] == "feature" and owner not in polarity and obj["kind"] not in ("Add", "Assemble"):
                operation = "cut" if obj["kind"] in ("Pocket", "Groove") else "modify"
                self.issues.append(Issue(key, f"There is no earlier solid to {operation} in this body.", False))
            elif lost:
                projections = tuple(dict.fromkeys(link.projection for link in lost))
                details = []
                for role in dict.fromkeys(link.role for link in lost):
                    names = ", ".join(self.graph.label(link.source) for link in lost if link.role == role)
                    label = "Support face" if role == "Support" else role
                    details.append(f"{label} depends on {names}.")
                self.issues.append(Issue(key, " ".join(details), self._can_isolate(key, projections), projections))

    def failed(self, message):
        """Handle a split face, missing edge or failed operation after a trial rebuild."""
        self._check()
        message = str(message)
        name, _, reason = message.partition(":")
        key = next((k for k in self.graph.elements if k not in self.removed
                    and self.graph.nodes[k]["name"] == name), None)
        if "SmApi" in message or "SmStatus" in message:
            reason = message = "The remaining geometry could not be built."
        if key is None:
            self.rebuild_error = message
            return
        reason = reason.strip() or message
        match = re.match(r"External (\d+)\b", reason)
        projections = (int(match.group(1)),) if match else (None,)
        for side in SIDES:
            if reason.lower().startswith(side + " limit"):
                projections = (side,)
        can_isolate = self._can_isolate(key, projections)
        if key[0] == "sketch" and not match and "support" not in reason.lower():
            can_isolate = False
        self.issues.append(Issue(key, reason, can_isolate, projections))

    def isolate(self, key):
        issue = next((i for i in self.issues if i.key == key and i.can_isolate), None)
        if not issue:
            raise ValueError("This dependency cannot be isolated.")
        self.isolated.add(key)
        self._frozen[key].update(issue.projections)
        self._check()

    def delete_dependent(self, key):
        if not any(i.key == key for i in self.issues):
            raise ValueError("Choose a dependent element with an error.")
        self.removed.add(key)
        self.isolated.discard(key)
        self._frozen.pop(key, None)
        self._check()

    def summary(self):
        """List selections first, then dependent removals and retained elements."""
        profiles = {("sketch", self.graph.nodes[k]["sketch_id"]) for k in self.removed
                    if k[0] == "feature" and "sketch_id" in self.graph.nodes[k]}
        tools = {("body", self.graph.nodes[k]["tool_body_id"]) for k in self.removed
                 if self.graph.nodes[k].get("tool_body_id") is not None}
        affected = self.graph.downstream(self.removed, include_measures=True)
        for key in sorted(self.removed | self.isolated | profiles | tools | affected,
                          key=lambda k: (k not in self.selected, k not in self.removed, k[1])):
            if key in self.removed:
                reason = "Selected" if key in self.selected else "Dependent element"
                if ("body", self.graph.nodes[key].get("body_id")) in self.removed:
                    reason = "Body member"
                yield key, "Delete", reason
            elif key in self.isolated:
                if key[0] == "measure":
                    yield key, "Isolate", "Keep the last verified measurement as Fixed"
                elif self._frozen[key] - {None}:
                    yield key, "Isolate", "Keep the last valid geometry of the missing references"
                else:
                    yield key, "Isolate", "Keep the current position and orientation"
            elif key in profiles:
                yield key, "Keep", "Input sketch"
            elif key in tools:
                yield key, "Keep", "Restore tool body"
            elif key[0] == "measure":
                yield key, "Update", "Check measured references and values"
            elif key in affected:
                yield key, "Rebuild", "Check remaining references and geometry"

    def draft(self):
        if self.issues or self.rebuild_error:
            raise ValueError("Resolve the dependency errors first.")
        draft = self.document.clone()
        draft.bodies = [b for b in draft.bodies if ("body", b["id"]) not in self.removed]
        draft.sketches = [s for s in draft.sketches if ("sketch", s["id"]) not in self.removed]
        draft.features = [f for f in draft.features if ("feature", f["id"]) not in self.removed]
        draft.geometry_groups = [g for g in draft.geometry_groups if ("group", g["id"]) not in self.removed]
        draft.geometry_features = [g for g in draft.geometry_features if ("geometry", g["id"]) not in self.removed]
        if ("group", draft.active_geometry_group_id) in self.removed:
            draft.active_geometry_group_id = draft.geometry_groups[0]["id"] if draft.geometry_groups else None
        draft.measures = [m for m in draft.measures if ("measure", m["id"]) not in self.removed]
        for geom in draft.geometry_features:
            if ("geometry", geom["id"]) in self.isolated:
                from .construction import isolate
                geom["params"] = isolate(self.snapshot["geometries"][geom["id"]])
        for measure in draft.measures:
            if ("measure", measure["id"]) in self.isolated:
                measure.update(fixed=True, error="")
        draft.retain_order()
        for sketch in draft.sketches:
            frozen = self._frozen.get(("sketch", sketch["id"]), set())
            if None in frozen:
                sketch["support"] = {"isolated": deepcopy(self.snapshot["frames"][sketch["id"]])}
            for identifier in frozen - {None}:
                record = sketch["external_refs"][identifier]
                record.update(key=None, isolated=True)
        for feature in draft.features:
            frozen = self._frozen.get(("feature", feature["id"]), set())
            for side in frozen.intersection(SIDES):
                frame = self.snapshot["resolved_limits"][feature["id"]][side]
                set_plane(feature, side, {"isolated": deepcopy(frame)})
            if None in frozen:
                field = "direction_ref" if feature["kind"] in LINEAR else "axis_ref"
                axis = self.snapshot["resolved_refs"][feature["id"]]
                feature[field] = {"kind": "isolated", "o": list(axis["o"]), "d": list(axis["d"])}
        return draft
