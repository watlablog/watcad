"""Part references and non-destructive deletion planning. No Qt or kernel state."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass

from .references import LINEAR, PLANES, feature_reference


Key = tuple[str, int | str]
ORDER = "Body order"


@dataclass(frozen=True)
class Link:
    source: Key
    target: Key
    role: str


class DependencyGraph:
    """Direct inputs, independent of which row displays a shared sketch."""

    def __init__(self, document):
        self.nodes = {("body", b["id"]): b for b in document.bodies}
        self.elements = sorted(
            [("sketch", s["id"]) for s in document.sketches]
            + [("feature", f["id"]) for f in document.features], key=lambda key: key[1])
        self.nodes.update({("sketch", s["id"]): s for s in document.sketches})
        self.nodes.update({("feature", f["id"]): f for f in document.features})
        self.nodes.update({("plane", p): {"name": f"{p} plane"} for p in PLANES})
        self.nodes.update({("global", a): {"name": f"{a} Axis"} for a in "XYZ"})
        self.members = defaultdict(list)
        self._parents = defaultdict(list)
        self._children = defaultdict(list)
        previous = {}
        for key in self.elements:
            obj = self.nodes[key]
            owner = ("body", obj.get("body_id", 0))
            self.members[owner].append(key)
            if key[0] == "sketch":
                support = obj["support"]
                if "plane" in support:
                    self._link(("plane", support["plane"]), key, "Support")
                elif "feature" in support:
                    self._link(("feature", support["feature"]), key, "Support")
                continue
            self._link(("sketch", obj["sketch_id"]), key, "Profile")
            ref = feature_reference(document, obj)
            role = "Direction" if obj["kind"] in LINEAR else "Axis"
            kind = ref["kind"]
            if kind == "edge":
                for fid in dict.fromkeys(face[0] for face in ref["faces"]):
                    self._link(("feature", fid), key, role + " · Edge")
            elif kind == "face":
                self._link(("feature", ref["feature"]), key, role + " · Face")
            elif kind in ("sketch_axis", "line"):
                detail = f'Line.{ref["entity_id"]}' if kind == "line" else ref["axis"]
                self._link(("sketch", ref["sketch_id"]), key, role + " · " + detail)
            elif kind == "plane":
                self._link(("plane", ref["plane"]), key, role)
            elif kind == "global":
                self._link(("global", ref["axis"]), key, role)
            # Order affects the rebuild, but never forces a cascade.
            if owner in previous:
                self._link(previous[owner], key, ORDER)
            previous[owner] = key

    def _link(self, source, target, role):
        link = Link(source, target, role)
        self._parents[target].append(link)
        self._children[source].append(link)

    def label(self, key):
        obj = self.nodes[key]
        if key[0] not in ("sketch", "feature"):
            return obj["name"]
        body = self.nodes["body", obj.get("body_id", 0)]
        return f'{body["name"]} / {obj["name"]}'

    def parents(self, key):
        if key[0] != "body":
            return self._parents[key]
        members = set(self.members[key])
        return [link for obj in self.members[key] for link in self._parents[obj]
                if link.source not in members]

    def children(self, key):
        if key[0] != "body":
            return self._children[key]
        members = set(self.members[key])
        return ([Link(key, obj, "Member") for obj in self.members[key]] +
                [link for obj in self.members[key] for link in self._children[obj]
                 if link.target not in members])

    def downstream(self, keys):
        """Include later material operations, even with no explicit link."""
        found = set(keys)
        pending = list(found)
        while pending:
            for link in self._children[pending.pop()]:
                if link.target not in found:
                    pending.append(link.target)
                    found.add(link.target)
        return found


@dataclass(frozen=True)
class Issue:
    key: Key
    reason: str
    can_isolate: bool


class Deletion:
    """User decisions on a single committed revision. Never mutate that revision."""

    def __init__(self, document, snapshot, keys):
        self.document = document
        self.snapshot = snapshot
        self.graph = DependencyGraph(document)
        self.selected = set(keys)
        if not self.selected or any(k not in self.graph.nodes or k[0] not in ("body", "sketch", "feature")
                                    or k == ("body", 0) for k in self.selected):
            raise ValueError("Select sketches, features or additional bodies to delete.")
        self.reset()

    def reset(self):
        self.removed = self.selected.copy()
        for key in self.selected:
            if key[0] == "body":
                self.removed.update(self.graph.members[key])
        self.isolated = set()
        self._check()

    def _can_isolate(self, key):
        if key in self.isolated:
            return False
        obj = self.graph.nodes[key]
        if key[0] == "sketch":
            return "feature" in obj["support"] and key[1] in self.snapshot.get("frames", {})
        ref = feature_reference(self.document, obj)
        return (ref["kind"] in ("face", "edge", "line") and
                key[1] in self.snapshot.get("resolved_refs", {}))

    def _check(self):
        self.issues = []
        self.rebuild_error = ""
        solids = set()
        for key in self.graph.elements:
            if key in self.removed:
                continue
            obj = self.graph.nodes[key]
            owner = obj.get("body_id", 0)
            lost = [link for link in self.graph.parents(key) if link.source in self.removed
                    and link.role != ORDER and (key not in self.isolated or link.role == "Profile")]
            if key[0] == "feature" and obj["kind"] in ("Pad", "Shaft"):
                solids.add(owner)
            if any(link.role == "Profile" for link in lost):
                self.issues.append(Issue(key, "The profile sketch will be removed.", False))
            elif key[0] == "feature" and owner not in solids:
                self.issues.append(Issue(key, "There is no earlier solid to cut in this body.", False))
            elif lost:
                names = ", ".join(self.graph.label(link.source) for link in lost)
                role = "Support face" if lost[0].role == "Support" else lost[0].role
                self.issues.append(Issue(key, f"{role} depends on {names}.", self._can_isolate(key)))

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
        self.issues.append(Issue(key, reason, self._can_isolate(key)))

    def isolate(self, key):
        if not any(i.key == key and i.can_isolate for i in self.issues):
            raise ValueError("This dependency cannot be isolated.")
        self.isolated.add(key)
        self._check()

    def delete_dependent(self, key):
        if not any(i.key == key for i in self.issues):
            raise ValueError("Choose a dependent element with an error.")
        self.removed.add(key)
        self.isolated.discard(key)
        self._check()

    def summary(self):
        """List selections first, then dependent removals and retained elements."""
        profiles = {("sketch", self.graph.nodes[k]["sketch_id"]) for k in self.removed if k[0] == "feature"}
        affected = self.graph.downstream(self.removed)
        for key in sorted(self.removed | self.isolated | profiles | affected,
                          key=lambda k: (k not in self.selected, k not in self.removed, k[1])):
            if key in self.removed:
                reason = "Selected" if key in self.selected else "Dependent element"
                if ("body", self.graph.nodes[key].get("body_id")) in self.removed:
                    reason = "Body member"
                yield key, "Delete", reason
            elif key in self.isolated:
                yield key, "Isolate", "Keep the current position and orientation"
            elif key in profiles:
                yield key, "Keep", "Input sketch"
            elif key in affected:
                yield key, "Rebuild", "Check remaining references and geometry"

    def draft(self):
        if self.issues or self.rebuild_error:
            raise ValueError("Resolve the dependency errors first.")
        draft = self.document.clone()
        draft.bodies = [b for b in draft.bodies if ("body", b["id"]) not in self.removed]
        draft.sketches = [s for s in draft.sketches if ("sketch", s["id"]) not in self.removed]
        draft.features = [f for f in draft.features if ("feature", f["id"]) not in self.removed]
        for sketch in draft.sketches:
            if ("sketch", sketch["id"]) in self.isolated:
                sketch["support"] = {"isolated": deepcopy(self.snapshot["frames"][sketch["id"]])}
        for feature in draft.features:
            if ("feature", feature["id"]) in self.isolated:
                field = "direction_ref" if feature["kind"] in LINEAR else "axis_ref"
                axis = self.snapshot["resolved_refs"][feature["id"]]
                feature[field] = {"kind": "isolated", "o": list(axis["o"]), "d": list(axis["d"])}
        return draft
