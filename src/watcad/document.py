"""CAD definitions and transactions. No Qt, VTK, or native handles here."""

from copy import deepcopy
from dataclasses import dataclass, field
import math

import numpy as np

from .materials import Material
from .limits import validate_limits
from .reports.library import Library as ReportLibrary, owners as report_owners
from .pyscript.library import ScriptLibrary, owners as script_owners
from .references import LINEAR, check_profile_side, fixed_frame, prepare_reference, resolve_geometry
from .session import DocumentSession
from .video import persistence as cameras

TOL = 1e-5
KINDS = ("Pad", "Pocket", "Shaft", "Groove")
DRESS_UP_KINDS = ("EdgeFillet", "Chamfer")
BOOLEAN_KINDS = ("Add", "Remove", "Assemble", "Intersect", "UnionTrim", "RemoveLump")
MEASURE_NAMES = {"between": "MeasureBetween", "item": "MeasureItem", "inertia": "MeasureInertia"}


def _track_material(polarity, feature):
    """Map bodies with stock to their sign. Empty tools cannot seed a body."""
    owner, kind = feature.get("body_id", 0), feature["kind"]
    if owner not in polarity:
        if kind in ("Pad", "Shaft", "Solid"):
            polarity[owner] = False
        elif owner != 0 and kind in ("Pocket", "Groove") and not feature["through_all"]:
            polarity[owner] = True
        elif kind in ("Add", "Assemble") and feature["tool_body_id"] in polarity:
            polarity[owner] = False


def rectangle(x, y, width, height):
    if width <= TOL or height <= TOL:
        raise ValueError("Width and height must be positive.")
    return {"kind": "rectangle", "points": [[x, y], [x + width, y], [x + width, y + height], [x, y + height]]}


def circle(x, y, diameter):
    return {"kind": "circle", "center": [x, y], "radius": diameter / 2}


def profile(points):
    return {"kind": "profile", "points": [list(point) for point in points]}


def outline(entity, samples=72):
    if entity["kind"] in ("line", "arc", "point"):
        from .sketch import samples as sample_curve
        return sample_curve(entity, samples)
    if entity["kind"] == "circle":
        angles = np.linspace(0, 2 * math.pi, samples + 1)
        return np.array(entity["center"]) + entity["radius"] * np.column_stack((np.cos(angles), np.sin(angles)))
    points = np.array(entity["points"], dtype=float)
    return np.vstack((points, points[0]))


def _intersects(a, b, c, d):
    def orient(p, q, r):
        v, w = q - p, r - p
        return v[0] * w[1] - v[1] * w[0]
    values = [orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)]
    if values[0] * values[1] < 0 and values[2] * values[3] < 0:
        return True
    return any(abs(v) < TOL and np.all(p >= np.minimum(u, w) - TOL)
               and np.all(p <= np.maximum(u, w) + TOL)
               for v, p, u, w in ((values[0], c, a, b), (values[1], d, a, b),
                                  (values[2], a, c, d), (values[3], b, c, d)))


def validate_entities(entities):
    for entity in entities:
        if entity["kind"] == "circle":
            values = [*entity["center"], entity["radius"]]
            if entity["radius"] <= TOL:
                raise ValueError("Circle diameter must be positive.")
        else:
            points = np.array(entity["points"], dtype=float)
            if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
                raise ValueError("A closed profile needs at least three vertices.")
            values = points.ravel()
            if np.any(np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1) < TOL):
                raise ValueError("Remove coincident profile vertices.")
            area = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, np.roll(points, -1, axis=0)))
            if abs(area) < TOL ** 2:
                raise ValueError("The profile must enclose an area.")
            for i in range(len(points)):
                for j in range(i + 1, len(points)):
                    if j == i + 1 or (i == 0 and j == len(points) - 1):
                        continue
                    if _intersects(points[i], points[(i + 1) % len(points)], points[j], points[(j + 1) % len(points)]):
                        raise ValueError("The profile intersects itself.")
        if not np.isfinite(values).all():
            raise ValueError("Coordinates and dimensions must be finite numbers.")
    for i, first in enumerate(entities):
        for second in entities[i + 1:]:
            if first["kind"] == second["kind"] == "circle":
                d = np.linalg.norm(np.array(first["center"]) - second["center"])
                if abs(first["radius"] - second["radius"]) - TOL <= d <= first["radius"] + second["radius"] + TOL:
                    raise ValueError("Profiles must not intersect or touch.")
            elif first["kind"] == "circle" or second["kind"] == "circle":
                circ, polygon = (first, second) if first["kind"] == "circle" else (second, first)
                points = outline(polygon)
                for a, b in zip(points[:-1], points[1:]):
                    delta = b - a
                    start = a - circ["center"]
                    roots = np.roots([np.dot(delta, delta), 2 * np.dot(start, delta),
                                      np.dot(start, start) - circ["radius"] ** 2])
                    if any(abs(t.imag) < TOL and -TOL <= t.real <= 1 + TOL for t in roots):
                        raise ValueError("Profiles must not intersect or touch.")
            else:
                a, b = outline(first), outline(second)
                if any(_intersects(p, q, r, s) for p, q in zip(a[:-1], a[1:]) for r, s in zip(b[:-1], b[1:])):
                    raise ValueError("Profiles must not intersect or touch.")


@dataclass
class PartDocument:
    name: str = "Part1"
    sketches: list[dict] = field(default_factory=list)
    features: list[dict] = field(default_factory=list)
    next_id: int = 1
    bodies: list[dict] = field(default_factory=lambda: [{"id": 0, "name": "PartBody"}])
    name_counters: dict[str, int] = field(default_factory=lambda: {"Body": 1})
    appearance: dict[tuple, dict] = field(default_factory=dict)
    # Immutable SMB payloads are shared between revisions. Operations refer
    # to their digest, so copying a solid does not duplicate its bytes.
    solids: dict[str, bytes] = field(default_factory=dict)
    # Empty means the original creation order. In a consumed body a new
    # operation belongs before its consumer, without changing any identity.
    order: list[int] = field(default_factory=list)
    # Annotations share the Part's IDs, but are never steps in a body's history.
    measures: list[dict] = field(default_factory=list)
    # Inert approved scripts travel with the same revision as their outputs.
    source_versions: list[dict] = field(default_factory=list)

    geometry_groups: list[dict] = field(default_factory=list)
    geometry_features: list[dict] = field(default_factory=list)
    # Remember where the next construction element goes, even while the
    # solid Body is the current work object. Switching focus is a view edit.
    active_geometry_group_id: int | None = field(default=None, compare=False)
    # Root rows have a display order independent of modeling history. Retain
    # hidden Boolean operands here so deleting a consumer restores their place.
    tree_order: list[int] = field(default_factory=list)
    material: Material | None = None
    scripts: ScriptLibrary = field(default_factory=ScriptLibrary)
    reports: ReportLibrary = field(default_factory=ReportLibrary)
    camera_paths: tuple = ()

    def _tree_members(self):
        # Older Parts have no explicit order. Pin PartBody ahead of the other
        # bodies even when the file lists them in another order.
        members = {0: "body"} if any(b["id"] == 0 for b in self.bodies) else {}
        members.update((b["id"], "body") for b in self.bodies)
        members.update((g["id"], "group") for g in self.geometry_groups
                       if g["parent_id"] is None and "body_id" not in g)
        return members

    def _set_tree_order(self, ids):
        self.tree_order = [] if ids == list(self._tree_members()) else ids

    def tree_roots(self):
        """Return the Part's visible Body and ShapeSet rows, in display order."""
        members = self._tree_members()
        tools = self.consumers()
        return [(members[i], i) for i in self.tree_order or members if i not in tools]

    def move_to_root(self, keys, *, before=None):
        """Promote or reorder whole subtrees at a visible Part-level gap."""
        from .geohistory import group_body, group_roots
        keys = list(dict.fromkeys(keys))
        visible = set(self.tree_roots())
        if (not keys or any(type(i) is not int or kind not in ("group", "body")
                            or kind == "body" and (i == 0 or (kind, i) not in visible)
                            for kind, i in keys)):
            raise ValueError("Choose ShapeSets or independent Bodies other than PartBody.")
        if before is not None and (before not in visible or type(before[1]) is not int
                                   or before[1] == 0 or before in keys):
            raise ValueError("Choose a position after PartBody and outside the selection.")
        roots = set(group_roots(self, [i for kind, i in keys if kind == "group"]))
        bodies = {i for kind, i in keys if kind == "body"}
        if bodies:
            # A group selected with its Body travels inside that Body, including
            # when a Boolean tool is nested between the two rows.
            consumers = self.consumers()
            for i in roots.copy():
                owner = group_body(self, "group", i)
                while owner in consumers:
                    owner = consumers[owner]["body_id"]
                if owner in bodies:
                    roots.remove(i)
        moving = [i for kind, i in keys if kind == "body" or i in roots]
        selected = set(moving)
        order = [i for i in self.tree_order or self._tree_members() if i not in selected]
        position = len(order) if before is None else order.index(before[1])
        order[position:position] = moving
        for i in roots:
            g = self.group(i)
            g["parent_id"] = None
            g.pop("body_id", None)
        self._set_tree_order(order)
        self._retain_child_orders()

    def group(self, identifier):
        return next(g for g in self.geometry_groups if g["id"] == identifier)

    def geometry(self, identifier):
        return next(g for g in self.geometry_features if g["id"] == identifier)

    def _children(self, identifier):
        # Legacy parts show the groups first, then the construction elements.
        children = {g["id"]: "group" for g in self.geometry_groups if g["parent_id"] == identifier}
        children.update((g["id"], "geometry") for g in self.geometry_features if g["group_id"] == identifier)
        return children

    def group_children(self, identifier):
        """Return mixed ShapeSet children in display order, independent of replay."""
        members = self._children(identifier)
        order = self.group(identifier).get("child_order", members)
        if len(order) != len(members) or set(order) != members.keys():
            raise ValueError("ShapeSet order must list each direct child exactly once.")
        return [(members[i], i) for i in order]

    def set_group_order(self, identifier, ids):
        group = self.group(identifier)
        members = self._children(identifier)
        ids = list(ids)
        if (any(type(i) is not int for i in ids) or len(ids) != len(members)
                or set(ids) != members.keys()):
            raise ValueError("ShapeSet order must list each direct child exactly once.")
        if ids == list(members):
            group.pop("child_order", None)
        else:
            group["child_order"] = ids

    def _retain_child_orders(self):
        """Retain mixed sibling order on deletion, reparenting and prefix evaluation."""
        for g in self.geometry_groups:
            if "child_order" in g:
                members = self._children(g["id"])
                kept = [i for i in g["child_order"] if i in members]
                self.set_group_order(g["id"], dict.fromkeys([*kept, *members]))

    def _group_name(self, name, *, exclude=None):
        name = name.strip() if isinstance(name, str) else ""
        if not name or "\0" in name or any(g["id"] != exclude and g["name"] == name for g in self.geometry_groups):
            raise ValueError("Choose a unique, non-empty ShapeSet name.")
        return name

    def rename_group(self, identifier, name):
        group = next((g for g in self.geometry_groups if g["id"] == identifier), None)
        if group is None or type(identifier) is not int:
            raise ValueError("Select an existing ShapeSet.")
        group["name"] = self._group_name(name, exclude=identifier)

    def rename_geometry(self, identifier, name):
        name = name.strip() if isinstance(name, str) else ""
        if not name or "\0" in name or any(
                g["id"] != identifier and g["name"] == name for g in self.geometry_features):
            raise ValueError("Choose a unique, non-empty geometry name.")
        self.geometry(identifier)["name"] = name

    def add_group(self, name=None, parent_id=None, *, body_id=None):
        from .geohistory import check_destination
        check_destination(self, parent_id, body_id)
        name = self._name("ShapeSet") if name is None else self._group_name(name)
        group = dict(id=self.allocate(), name=name, parent_id=parent_id)
        if body_id is not None:
            group["body_id"] = body_id
        elif parent_id is None and self.tree_order:
            self.tree_order.append(group["id"])
        self.geometry_groups.append(group)
        if parent_id is not None and "child_order" in (parent := self.group(parent_id)):
            parent["child_order"].append(group["id"])
        self.active_geometry_group_id = group["id"]
        return group

    def move_groups(self, ids, *, parent_id=None, body_id=None):
        """Reparent entire subtrees without changing replay order or either work target."""
        from .geohistory import ancestors, check_destination, group_roots
        roots = group_roots(self, ids)
        if not roots:
            raise ValueError("Select a ShapeSet.")
        check_destination(self, parent_id, body_id)
        if parent_id is None and body_id is None:
            self.move_to_root([("group", i) for i in roots])
            return
        if parent_id is not None and set(roots).intersection(ancestors(self, "group", parent_id)):
            raise ValueError("A ShapeSet cannot move inside itself or its descendants.")
        for identifier in roots:
            group = self.group(identifier)
            group["parent_id"] = parent_id
            if body_id is None:
                group.pop("body_id", None)
            else:
                group["body_id"] = body_id
        if self.tree_order:
            self._set_tree_order([i for i in self.tree_order if i not in roots])
        self._retain_child_orders()

    def reorder_nested_groups(self, ids, *, parent_id=None, body_id=None, before_group=None):
        """Place selected ShapeSet subtrees at a gap under a Body or ShapeSet."""
        from .geohistory import group_roots
        if parent_id is None and body_id is None:
            raise ValueError("Select a Body or parent ShapeSet.")
        roots = group_roots(self, ids)
        groups = {g["id"]: g for g in self.geometry_groups}
        if before_group is not None:
            sibling = groups.get(before_group)
            if (type(before_group) is not int or not sibling or before_group in roots
                    or sibling["parent_id"] != parent_id or sibling.get("body_id") != body_id):
                raise ValueError("Choose an unselected ShapeSet at the destination.")
        if parent_id is not None:
            order = [i for _, i in self.group_children(parent_id) if i not in roots]
            at = len(order) if before_group is None else order.index(before_group)
            order[at:at] = roots
        self.move_groups(roots, parent_id=parent_id, body_id=body_id)
        moving = set(roots)
        others = [g for g in self.geometry_groups if g["id"] not in moving]
        position = len(others) if before_group is None else others.index(groups[before_group])
        others[position:position] = [groups[i] for i in roots]
        self.geometry_groups = others
        if parent_id is not None:
            self.set_group_order(parent_id, order)

    def group_sets(self, ids, name=None):
        """Wrap the selected roots under the first root's current parent."""
        from .geohistory import group_roots
        roots = group_roots(self, ids)
        if len(roots) < 2:
            raise ValueError("Select at least two independent ShapeSets.")
        first = self.group(roots[0])
        group = self.add_group(name, first["parent_id"], body_id=first.get("body_id"))
        if first["parent_id"] is None and "body_id" not in first:
            self.move_to_root([("group", group["id"])], before=("group", first["id"]))
        self.move_groups(roots, parent_id=group["id"])
        return group

    def add_geometry(self, kind, *, group_id=None, before=None, **params):
        from .geohistory import KINDS as GEOMETRY_KINDS
        if kind not in GEOMETRY_KINDS:
            raise ValueError("Unknown geometry command.")
        if group_id is None:
            group_id = self.active_geometry_group_id
            if group_id is None:
                group_id = self.add_group()["id"]
        if not any(g["id"] == group_id for g in self.geometry_groups):
            raise ValueError("Select a ShapeSet.")
        item = dict(id=self.allocate(), name=self._name(kind), group_id=group_id,
                    kind=kind, params=deepcopy(params))
        if before is not None:
            order = self.step_ids()
            order.insert(order.index(before), item["id"])
            self.order = order
        elif self.order:
            self.order.append(item["id"])
        self.geometry_features.append(item)
        if "child_order" in (parent := self.group(group_id)):
            parent["child_order"].append(item["id"])
        return item

    def clone(self):
        return deepcopy(self)

    def allocate(self):
        # Allocation order remains monotonic even when editing an operand.
        value = self.next_id
        self.next_id += 1
        return value

    def sketch(self, identifier):
        return next(s for s in self.sketches if s["id"] == identifier)

    def body(self, identifier):
        return next(b for b in self.bodies if b["id"] == identifier)

    def measure(self, identifier):
        return next(m for m in self.measures if m["id"] == identifier)

    def step_ids(self):
        """Return the complete replay order across sketches and features."""
        ids = [s["id"] for s in (*self.sketches, *self.features, *self.geometry_features)]
        if not self.order:
            return sorted(ids)
        if len(self.order) != len(ids) or set(self.order) != set(ids):
            raise ValueError("History must list every sketch and feature exactly once.")
        return self.order.copy()

    def ranks(self):
        return {key: i for i, key in enumerate(self.step_ids())}

    def set_order(self, ids):
        ids = list(ids)
        if sorted(ids) != sorted(item["id"] for item in (*self.sketches, *self.features, *self.geometry_features)):
            raise ValueError("History must list every sketch and feature exactly once.")
        self.order = [] if ids == sorted(ids) else ids

    def retain_order(self):
        """Keep surviving positions when filtering members or appending a paste."""
        self._retain_child_orders()
        if self.order:
            present = {s["id"] for s in (*self.sketches, *self.features, *self.geometry_features)}
            self.set_order([i for i in self.order if i in present] + sorted(present.difference(self.order)))
        if self.tree_order:
            members = self._tree_members()
            self._set_tree_order([i for i in self.tree_order if i in members])

    def consumers(self):
        return {f["tool_body_id"]: f for f in self.features if f.get("tool_body_id") is not None}

    def consumer(self, body_id):
        return self.consumers().get(body_id)

    def work_prefix(self, body_id):
        """Geometry available to a new operation in the selected work body."""
        consumer = self.consumer(body_id)
        return self.before_feature(consumer["id"]) if consumer else self

    def predecessors(self, feature):
        """Earlier steps for a stored feature or a panel's uncommitted insertion."""
        ids = self.step_ids()
        stop = feature["id"]
        if stop not in ids:
            consumer = self.consumer(feature.get("body_id", 0))
            if not consumer:
                return set(ids)
            stop = consumer["id"]
        return set(ids[:ids.index(stop)])

    def _stock(self, before=None):
        ranks = self.ranks()
        polarity = {}
        for feature in sorted(self.features, key=lambda f: ranks[f["id"]]):
            if before is not None and feature["id"] not in before:
                break
            _track_material(polarity, feature)
        return polarity

    def negative_bodies(self):
        """Bodies whose first material was defined by a Pocket or Groove."""
        return {owner for owner, negative in self._stock().items() if negative}

    def negative(self, body_id):
        return body_id in self.negative_bodies()

    def can_use_through_all(self, feature):
        """Only a Pocket cutting an existing positive body has a through limit."""
        return (feature["kind"] == "Pocket" and
                self._stock(self.predecessors(feature)).get(feature.get("body_id", 0)) is False)

    def _append_step(self, collection, item):
        consumer = self.consumer(item["body_id"])
        if consumer:
            order = self.step_ids()
            order.insert(order.index(consumer["id"]), item["id"])
            self.order = order
        elif self.order:
            self.order.append(item["id"])
        collection.append(item)

    def _name(self, kind):
        number = self.name_counters.get(kind, 0) + 1
        names = {item["name"] for item in (*self.bodies, *self.features, *self.sketches, *self.measures,
                                             *self.geometry_groups, *self.geometry_features)}
        while f"{kind}.{number}" in names:
            number += 1
        self.name_counters[kind] = number
        return f"{kind}.{number}"

    def add_body(self):
        body = {"id": self.allocate(), "name": self._name("Body")}
        order = self.tree_order or self._tree_members()
        self.bodies.append(body)
        self._set_tree_order([*order, body["id"]])
        return body

    def add_measure(self, kind, targets, result, *, modes=(), exact=False, supplement=False,
                    fixed=False, offset=(0, 0), hidden=False, error=""):
        """Keep an independent copy of the current measure and its last verified value."""
        name = self._name(MEASURE_NAMES[kind])
        targets = deepcopy(list(targets))
        if kind != "inertia" and not modes:
            modes = ["any"] * len(targets)
        measure = dict(id=self.allocate(), name=name, kind=kind, targets=targets,
                       modes=list(modes), exact=exact, supplement=supplement, fixed=fixed,
                       result=deepcopy(result), offset=list(offset), hidden=hidden, error=error)
        self.measures.append(measure)
        return measure

    def add_sketch(self, support, entities, axis=None, *, body_id=0):
        sketch = {"id": self.allocate(), "name": self._name("Sketch"), "body_id": body_id,
                  "support": deepcopy(support), "entities": deepcopy(entities), "axis": axis}
        self.assign_entity_ids(sketch)
        self._append_step(self.sketches, sketch)
        return sketch

    def assign_entity_ids(self, sketch):
        for entity in sketch["entities"]:
            if "id" not in entity:
                entity["id"] = self.allocate()

    def add_feature(self, kind, sketch_id, *, body_id=None, **parameters):
        if body_id is None:
            body_id = next((s.get("body_id", 0) for s in self.sketches if s["id"] == sketch_id), 0)
        feature = {"id": self.allocate(), "name": self._name(kind), "body_id": body_id,
                   "kind": kind, "sketch_id": sketch_id, "length": 10., "angle": 360.,
                   "reverse": False, "through_all": False, "axis_mode": "V"}
        feature.update(parameters)
        self._append_step(self.features, feature)
        return feature

    def add_pattern(self, seed_id, axis_ref, instances=4, *, mode="complete", angle=90.,
                    reverse=False, body_id=None, variable_pitch=False, pitches=None):
        """Repeat a Pad/Pocket, or the current solid when seed_id is None."""
        if body_id is None:
            body_id = next((f.get("body_id", 0) for f in self.features if f["id"] == seed_id), 0)
        kind = "CircularPattern"
        feature = dict(id=self.allocate(), name=self._name(kind), kind=kind, body_id=body_id,
                       seed_id=seed_id, axis_ref=deepcopy(axis_ref), instances=instances,
                       mode=mode, angle=angle, reverse=reverse)
        if variable_pitch or pitches:
            feature.update(variable_pitch=variable_pitch, pitches=deepcopy(pitches or {}))
        self._append_step(self.features, feature)
        return feature

    def add_dress_up(self, kind, targets=(), *, body_id=0, **parameters):
        """Store the selected objects. Resolve the actual perimeter at each rebuild."""
        if kind not in DRESS_UP_KINDS:
            raise ValueError("Choose Edge Fillet or Chamfer.")
        feature = {"id": self.allocate(), "name": self._name(kind), "body_id": body_id,
                   "kind": kind, "targets": deepcopy(list(targets)), "tangent": True,
                   "reverse": False, "flipped": [], "radius": 1., "length1": 1.,
                   "length2": 1., "angle": 45., "mode": "angle"}
        feature.update(parameters)
        self._append_step(self.features, feature)
        return feature

    def add_boolean(self, kind, tool_body_id=None, *, body_id=0, keep=(), remove=(), fill=()):
        """Store operands and stable region choices, never transient mesh indices."""
        if kind not in BOOLEAN_KINDS:
            raise ValueError("Choose a Boolean operation.")
        # Keep the cleanup policy on each history step. Older operations must
        # rebuild their original split faces, even inside a newly pasted body.
        feature = dict(id=self.allocate(), name=self._name(kind), body_id=body_id, kind=kind,
                       tool_body_id=tool_body_id, keep=list(keep), remove=list(remove), fill=list(fill),
                       refine=True)
        self._append_step(self.features, feature)
        return feature

    def _prefix(self, identifier, *, include):
        ids = self.step_ids()
        boundary = ids.index(identifier) + int(include)
        kept = set(ids[:boundary])
        previous = self.clone()
        previous.measures = []  # Temporary evaluation before a feature has no final part annotations.
        previous.geometry_features = [g for g in previous.geometry_features if g["id"] in kept]
        previous.features = [f for f in previous.features if f["id"] in kept]
        previous.sketches = [s for s in previous.sketches if s["id"] in kept]
        owners = {obj.get("body_id", 0) for obj in (*previous.sketches, *previous.features)}
        owners.update(previous.consumers())
        # A ShapeSet can be moved into a newer Body. Keep that empty container
        # during earlier-step previews without pulling in its later solid steps.
        owners.update(g["body_id"] for g in previous.geometry_groups if "body_id" in g)
        previous.bodies = [b for b in previous.bodies if b["id"] < identifier or b["id"] in owners]
        previous.retain_order()
        return previous

    def before_feature(self, identifier):
        """Replay all bodies up to, but excluding, the edited feature."""
        return self._prefix(identifier, include=False)

    def through_feature(self, identifier):
        return self._prefix(identifier, include=True)

    def before_sketch(self, identifier):
        """A sketch may only reference topology created before its own step."""
        return self.before_feature(identifier)

    def _check_operands(self, ranks, available):
        """Each operand has one owner and cannot receive steps after it is used."""
        consumed = {}
        for feature in self.features:
            kind = feature["kind"]
            if kind not in BOOLEAN_KINDS:
                continue
            target, tool = feature["body_id"], feature["tool_body_id"]
            name = feature["name"]
            if type(feature.get("refine", False)) is not bool:
                raise ValueError(f"{name}: Invalid Boolean boundary cleanup setting.")
            if kind == "RemoveLump":
                if tool is not None:
                    raise ValueError(f"{name}: Remove Lump operates on the target body only.")
            else:
                if type(tool) is not int or tool not in available or tool >= feature["id"]:
                    raise ValueError(f"{name}: Select an earlier, available tool body.")
                if tool == 0 or tool == target:
                    raise ValueError(f"{name}: Choose a different tool body. PartBody can only be a target.")
                if tool in consumed:
                    raise ValueError(f"{name}: The tool body already belongs to another operation.")
                consumed[tool] = feature
            picks = []
            for key in ("keep", "remove", "fill"):
                choices = feature[key]
                if not isinstance(choices, list) or not all(isinstance(s, str) and s for s in choices):
                    raise ValueError(f"{name}: Invalid region selection.")
                if choices and (kind not in ("UnionTrim", "RemoveLump")
                                or key == "fill" and kind != "RemoveLump"):
                    raise ValueError(f"{name}: This operation does not accept those region choices.")
                picks.extend(choices)
            if len(picks) != len(set(picks)):
                raise ValueError(f"{name}: A region cannot be selected more than once.")
        for item in (*self.sketches, *self.features):
            consumer = consumed.get(item.get("body_id", 0))
            if consumer and ranks[item["id"]] >= ranks[consumer["id"]]:
                raise ValueError(f"{consumer['name']}: A tool has later steps or creates a dependency cycle.")

    def payload(self):
        # For preflight only. The worker resolves all associative geometry before
        # handing this payload to SMLib.
        if self.geometry_features or self.geometry_groups:
            from .geohistory import validate
            validate(self)
            for g in self.geometry_groups:
                if "child_order" in g:
                    self.group_children(g["id"])
        seen = set()
        bodies = {b["id"] for b in self.bodies}
        if 0 not in bodies:
            raise ValueError("PartBody must exist.")
        if self.tree_order:
            members = self._tree_members()
            if (self.tree_order[0] != 0 or len(self.tree_order) != len(members)
                    or set(self.tree_order) != set(members)):
                raise ValueError("Tree order must start with PartBody and list each root exactly once.")
        pending = {b["id"] for b in self.bodies if "pending" in b}
        if 0 in pending:
            raise ValueError("PartBody cannot be a pending paste.")
        ids = [e["id"] for e in (*self.bodies, *self.sketches, *self.features, *self.measures,
                                *self.geometry_groups, *self.geometry_features)]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate document identifiers.")
        for item in (*self.sketches, *self.features):
            owner = item.get("body_id", 0)
            if owner in pending:
                raise ValueError("Resolve the pasted body's references before using it.")
            if owner not in bodies or owner >= item["id"]:
                raise ValueError(f"{item['name']}: Select an existing earlier body.")
        ranks = self.ranks()
        self._check_operands(ranks, bodies - pending)
        feature_ids = {f["id"]: f.get("body_id", 0) for f in self.features}
        for sketch in self.sketches:
            if sketch.get("external_refs"):
                from .external import validate_sources
                validate_sources(sketch, feature_ids, ranks)
            support = sketch["support"]
            if "geometry" not in support and fixed_frame(support) is None:
                source = support.get("feature")
                if source not in feature_ids or ranks[source] >= ranks[sketch["id"]] or "role" not in support:
                    raise ValueError(f"{sketch['name']}: Sketch support is missing or creates a dependency cycle.")
            if sketch.get("version") == 2:
                from .sketch import validate, constraint_residual, ANGLE_TOL, DIST_TOL
                validate(sketch)
                for c in sketch["constraints"]:
                    if c.get("reference"):
                        continue
                    tolerance = ANGLE_TOL if c["kind"] in ("parallel", "perpendicular", "angle") else DIST_TOL
                    if np.max(np.abs(constraint_residual(sketch, c))) > tolerance:
                        raise ValueError("Solve the sketch constraints before building the model.")
            else:
                validate_entities(sketch["entities"])
            if sketch["axis"] is not None:
                axis = np.asarray(sketch["axis"], dtype=float)
                if axis.shape != (2, 2) or not np.isfinite(axis).all() or np.linalg.norm(axis[1]-axis[0]) < TOL:
                    raise ValueError("An axis needs two finite, different points.")
        features = []
        polarity = {}
        for feature in sorted(self.features, key=lambda f: ranks[f["id"]]):
            owner = feature.get("body_id", 0)
            if feature["kind"] in BOOLEAN_KINDS:
                prepared = deepcopy(feature)
                if feature["kind"] == "Assemble":
                    prepared["tool_negative"] = polarity.get(feature["tool_body_id"], False)
                _track_material(polarity, feature)
                features.append(prepared)
                seen.add(feature["id"])
                continue
            if feature["kind"] == "CircularPattern":
                from .pattern import prepare_pattern
                if feature["seed_id"] is None and owner not in polarity:
                    raise ValueError(f"{feature['name']}: Select a body with an earlier solid.")
                features.append(prepare_pattern(self, feature, seen, ranks))
                seen.add(feature["id"])
                continue
            if feature["kind"] == "Solid":
                if any(feature_ids[fid] == feature["body_id"] for fid in seen):
                    raise ValueError("A result solid must be the first operation in its body.")
                data = self.solids.get(feature["solid_id"])
                if not data:
                    raise ValueError("Missing result solid data.")
                features.append({**feature, "data": data})
                _track_material(polarity, feature)
                seen.add(feature["id"])
                continue
            if feature["kind"] in DRESS_UP_KINDS:
                if not feature["targets"]:
                    raise ValueError(f"{feature['name']}: Select an edge or a face.")
                owner = feature["body_id"]
                for target in feature["targets"]:
                    kind, body, _, roles = target["key"]
                    if (kind not in ("edge", "face") or body != owner or not roles
                            or any(fid not in seen or feature_ids[fid] != owner for fid, _ in roles)):
                        raise ValueError(f"{feature['name']}: Select earlier geometry in the target body.")
                features.append(deepcopy(feature))
                seen.add(feature["id"])
                continue
            if feature["kind"] not in KINDS:
                raise ValueError("Unknown feature type.")
            try:
                sketch = self.sketch(feature["sketch_id"])
            except StopIteration:
                raise ValueError("Select a valid profile sketch.") from None
            if ranks[sketch["id"]] >= ranks[feature["id"]]:
                raise ValueError("Choose an earlier profile sketch to avoid a dependency cycle.")
            if sketch.get("body_id", 0) != feature.get("body_id", 0):
                raise ValueError("Select a profile in the target body.")
            native_sketch = deepcopy(sketch)
            if sketch.get("version") == 2:
                from .sketch import closed_profiles
                native_sketch["entities"] = closed_profiles(sketch)
            support = sketch["support"]
            if "feature" in support and support["feature"] not in seen:
                raise ValueError("Sketch support is missing or creates a dependency cycle.")
            if not sketch["entities"]:
                raise ValueError("Draw a closed profile before creating a feature.")
            validate_limits(feature, seen, ranks, polarity.get(owner) is False)
            if not math.isfinite(feature["angle"]) or not 0 < feature["angle"] <= 360:
                raise ValueError("Angle must be greater than 0 and no greater than 360 degrees.")
            linear = feature["kind"] in LINEAR
            field_name = "direction_ref" if linear else "axis_ref"
            ref = prepare_reference(self, feature, seen, ranks=ranks)
            local = ref.get("sketch_id") == sketch["id"]
            # Validate references whose frames are known without consulting
            # the solid. The native resolver checks every step again after
            # rebuilding its support, including moving faces and edges.
            if local:
                if linear:
                    raise ValueError("The extrusion direction is parallel to the sketch plane.")
                check_profile_side(native_sketch["entities"], *ref["points"])
            elif (fixed_frame(support) is not None and ref["kind"] not in ("face", "edge", "geometry")
                  and ("support" not in ref or fixed_frame(ref["support"]) is not None)):
                frames = {sketch["id"]: fixed_frame(support)}
                if "support" in ref:
                    frames[ref["sketch_id"]] = fixed_frame(ref["support"])
                resolve_geometry({"frames": frames}, feature, ref, native_sketch["entities"])
            _track_material(polarity, feature)
            features.append({**feature, "sketch": native_sketch, "negative": polarity.get(owner, False), field_name: ref,
                             "axis": ref["points"] if local else [[0, 0], [0, 1]]})
            seen.add(feature["id"])
        sketches = deepcopy(self.sketches)
        for item in (*features, *sketches):
            item["_rank"] = ranks[item["id"]]
        return features, sketches


def sample_document():
    document = PartDocument()
    sketch = document.add_sketch({"plane": "XY"}, [rectangle(0, 0, 100, 60)])
    pad = document.add_feature("Pad", sketch["id"])
    holes = document.add_sketch({"feature": pad["id"], "role": 2},
                                [circle(x, y, 6) for x, y in ((10, 10), (10, 50), (90, 10), (90, 50))])
    document.add_feature("Pocket", holes["id"], through_all=True)
    from .sketch import normalize, add_constraint, solve, ORIGIN
    document.sketches = [normalize(s) for s in document.sketches]
    base, holes = document.sketches
    for e, value in zip(base["entities"][:2], (100, 60)):
        add_constraint(base, "length", [("e", e["id"])], value)
    for e in holes["entities"]:
        center = e["center"]
        for kind, value in zip(("dx", "dy"), holes["points"][center]):
            add_constraint(holes, kind, [ORIGIN, ("p", center)], value)
        add_constraint(holes, "diameter", [("e", e["id"])], 6)
    document.sketches = [solve(s).sketch for s in document.sketches]
    return document


def evaluate(document, *, recovery_for=None, export_bodies=(), measure_context=None, exact_geometry=None):
    """Validate the complete draft, including later consumers of rebuilt faces."""
    from .dependencies import DependencyGraph
    from .rebuild import RebuildFailure, recovery_options, verify_properties
    try:
        if document.geometry_features or document.geometry_groups:
            from .geohistory import replay
            snapshot = replay(document, export_bodies, measure_context, exact_geometry)
        else:
            snapshot = _evaluate_document(document, export_bodies, measure_context)
        verify_properties(document, snapshot)
        if diagnostics := snapshot.get("rebuild_diagnostics"):
            graph = DependencyGraph(document)
            snapshot["rebuild_diagnostics"] = {fid: report.with_dependents(graph)
                                               for fid, report in diagnostics.items()}
        return snapshot
    except RebuildFailure as error:
        error.diagnostic = error.diagnostic.with_dependents(DependencyGraph(document))
        if error.diagnostic.feature_id == recovery_for:
            # Only the active edit can propose a parameter change. Trial
            # evaluations never request further proposals.
            error.options = recovery_options(document, error, evaluate)
        raise


def _evaluate_document(document, export_bodies=(), measure_context=None):
    """Resolve projections in history order before building their consumers."""
    ranks = document.ranks()
    linked = sorted((s["id"] for s in document.sketches if s.get("external_refs")), key=ranks.get)
    if not linked:
        return _evaluate_native(document, export_bodies, measure_context)
    from .external import resolve, validate_sources
    draft = document.clone()
    owners = {f["id"]: f.get("body_id", 0) for f in draft.features}
    resolved = {}
    previous_step = None
    for sid in linked:
        sketch = draft.sketch(sid)
        validate_sources(sketch, owners, ranks)
        if not any(ref.get("key") for ref in sketch["external_refs"].values()):
            continue
        # Adjacent sketches can share a source BRep. Resolving each new
        # prefix after solving earlier sketches also updates any sweep axes.
        step = max(ranks[fid] for fid in owners if ranks[fid] < ranks[sid])
        if step != previous_step:
            prefix = _evaluate_native(draft.before_sketch(sid))
            previous_step = step
        resolved[sid] = resolve(sketch, prefix)
        sketch.update(resolved[sid])
    # Retain only the final solid. Intermediate projection supports are
    # not valid targets for measurements on the finished part.
    snapshot = _evaluate_native(draft, export_bodies, measure_context)
    snapshot["resolved_sketches"] = resolved
    return snapshot


def _evaluate_native(document, export_bodies=(), measure_context=None, *, geometries=None):
    from . import _watcad_native
    from .rebuild import rebuild
    from .viewdata import DisplayData, assemble_snapshot
    features, sketches = document.payload()
    if (any("limit_plane" in f or "second_limit" in f for f in features)
            and not getattr(_watcad_native, "linear_limits", False)):
        raise ValueError("Rebuild the WATCAD native extension for To Plane and Second Limit, then restart WATCAD.")
    build = rebuild if any(f["kind"] in DRESS_UP_KINDS for f in features) else _watcad_native.evaluate_document
    options = {"export_bodies": tuple(export_bodies)} if export_bodies else {}
    if measure_context is not None:
        options["measure_context"] = measure_context
    batch = None
    if any(not m["fixed"] for m in document.measures):
        from .measurement import MeasureBatch
        batch = MeasureBatch(document, [m for m in document.measures if not m["fixed"]], geometries)
        options["measure_pairs"] = batch
    snapshot = build(features, sketches, **options)
    if batch is not None:
        snapshot["measure_results"] = batch.finish(snapshot.pop("measure_pairs"))
    # The UI can write the producing kernel version without importing SMLib.
    snapshot["kernel_commit"] = _watcad_native.kernel_commit
    snapshot["ranks"] = document.ranks()
    snapshot["consumed"] = {owner: feature["id"] for owner, feature in document.consumers().items()
                            if not feature.get("analyze")}
    native = snapshot["bodies"]
    snapshot["bodies"] = {
        b["id"]: native.get(b["id"], {"mesh": None, "metrics": None, "faces": [], "edge_refs": []})
        for b in document.bodies
    }
    # Keep the original single-body interface. A sum of volumes would double
    # count overlapping bodies and is not a volume of the part.
    snapshot["metrics"] = snapshot["bodies"][0]["metrics"] if len(document.bodies) == 1 else None
    snapshot = assemble_snapshot(snapshot)
    if snapshot["mesh"]:
        data = DisplayData.from_snapshot(snapshot)
        if (not np.isfinite(data.points).all() or not np.isfinite(data.normals).all()
                or not all(np.isfinite(edge).all() for edge in data.edges)
                or data.triangles.min() < 0 or data.triangles.max() >= len(data.points)
                or set(data.face_ids) != set(range(len(snapshot["faces"])))):
            raise ValueError("The model did not produce a complete finite display mesh.")
    return snapshot


def _resolved_document(document, snapshot):
    """Clone the actual solved revision including positions from the worker."""
    draft = document.clone()
    for item in draft.geometry_features:
        if item["id"] in snapshot.get("located_inputs", {}):
            item["params"] = deepcopy(snapshot["located_inputs"][item["id"]])
        p = item["params"]
        if item["kind"] == "Plane" and p.get("method") in ("normal", "tangent", "mean", "equation"):
            p.setdefault("basis_hint", deepcopy(snapshot["geometries"][item["id"]]["frame"]))
    if draft.measures:
        from .measurement import update_measures
        update_measures(draft, snapshot)
    if draft.geometry_features:
        from .geohistory import bind_sheet_refs
        bind_sheet_refs(draft, snapshot)
    # Only pasted features need an explicit role map. A replaced tool or a
    # deleted predecessor may have invalidated some of their original sources.
    for feature in draft.features:
        if "role_map" in feature:
            maps = ("boolean_role_maps" if feature["kind"] in BOOLEAN_KINDS else
                    "pattern_role_maps" if feature["kind"] == "CircularPattern" else "role_maps")
            if feature["id"] in snapshot.get(maps, {}):
                feature["role_map"] = deepcopy(snapshot[maps][feature["id"]])
    for sid, resolved in snapshot.get("resolved_sketches", {}).items():
        sketch = draft.sketch(sid)
        for field_name in ("points", "entities", "external_refs", "constraints"):
            sketch[field_name] = deepcopy(resolved[field_name])
    from .graphics import prune_appearance
    prune_appearance(draft, snapshot)
    if draft.solids:
        from .partcodec import prune_solids
        prune_solids(draft)
    return draft


def _consumed_geometry(previous, current):
    """Only whole ShapeSet inputs of newly created operations are hidden."""
    existing = {g["id"] for g in previous.geometry_features}
    for item in current.geometry_features:
        kind, params = item["kind"], item["params"]
        if item["id"] in existing or params.get("keep_inputs"):
            continue
        if kind == "Join":
            inputs = params.get("elements", [])
        elif kind in ("Split", "Trim"):
            inputs = [params.get("target")]
            if kind == "Trim":
                inputs.append(params.get("cutter"))
        else:
            continue
        for ref in inputs:
            if isinstance(ref, dict) and ref.keys() == {"geometry"}:
                yield ref["geometry"]


class History:
    """Only validated documents can enter the global undo stack."""
    def __init__(self, document, snapshot):
        self.document, self.snapshot = _resolved_document(document, snapshot), snapshot
        self.initial = self.document.clone()
        self.session = DocumentSession()
        self.session.remember_ids(self.document)
        self.undo_stack, self.redo_stack = [], []
        self.active_body_id = 0
        self.geometry_work = self.active_geometry_group_id is not None
        self.hidden_bodies = set()
        self.hidden_planes = set()
        self.hidden_geometry = set()
        self.revision = 0

    @property
    def dirty(self):
        return self.document != self.initial

    def draft(self):
        """Create an editable revision without reusing IDs from an undone branch."""
        draft = self.document.clone()
        draft.next_id = self.session.next_id
        for sketch in draft.sketches:
            if "next" in sketch:
                sketch["next"] = self.session.sketch_next[sketch["id"]]
        return draft

    @property
    def active_geometry_group_id(self):
        return self.document.active_geometry_group_id

    @property
    def work_object(self):
        """The one tree row currently in work, independent of the selection."""
        if self.geometry_work and self.active_geometry_group_id is not None:
            return "group", self.active_geometry_group_id
        return "body", self.active_body_id

    def define_work_object(self, kind, identifier):
        """Retain the other destination without creating a modeling operation."""
        from .geohistory import check_destination
        if type(identifier) is not int:
            raise ValueError("Select an existing Body or ShapeSet.")
        if kind == "group":
            check_destination(self.document, identifier, None)
            self.document.active_geometry_group_id = identifier
        elif kind == "body":
            check_destination(self.document, None, identifier)
            self.active_body_id = identifier
        else:
            raise ValueError("Select a Body or a ShapeSet.")
        self.geometry_work = kind == "group"

    def _entry(self, visibility_changes, *, scripts_only=False):
        # Manual Hide/Show is view state. Undo only the visibility changes
        # belonging to this modeling transaction, leaving other rows alone.
        return (self.document, self.snapshot, self.active_body_id,
                self.hidden_bodies.copy(), self.session.model_revision, self.geometry_work,
                {i: i in self.hidden_geometry for i in visibility_changes}, scripts_only)

    def scripts_only_step(self, redo=False):
        stack = self.redo_stack if redo else self.undo_stack
        return bool(stack and stack[-1][-1])

    def commit_scripts(self, scripts: ScriptLibrary):
        """Record a script edit without rebuilding geometry or invalidating linked documents."""
        if scripts == self.document.scripts:
            return False
        scripts.validate(script_owners(self.document))
        updated = self.document.clone()
        updated.scripts = scripts.copy()
        return self._commit_annotation(updated)

    def commit_reports(self, reports: ReportLibrary, label=""):
        """Text and presentation changes share Undo without advancing geometry."""
        if reports == self.document.reports:
            return False
        reports.validate(report_owners(self.document))
        updated = self.document.clone()
        updated.reports = reports.copy()
        return self._commit_annotation(updated)

    def commit_camera_paths(self, paths):
        cameras.validate(paths, "part")
        if paths == self.document.camera_paths:
            return False
        updated = self.document.clone()
        updated.camera_paths = deepcopy(paths)
        return self._commit_annotation(updated)

    def _commit_annotation(self, updated):
        self.session.record("commit", self.document, updated, scripts_only=True)
        self.undo_stack.append(self._entry((), scripts_only=True))
        self.redo_stack.clear()
        self.document = updated
        self.revision += 1
        return True

    def commit(self, document, snapshot, *, activate=None, source=None, hide_geometry=()):
        bodies = {b["id"] for b in document.bodies if "pending" not in b}
        if activate is not None and activate not in bodies:
            raise ValueError("The requested work body does not exist.")
        resolved = _resolved_document(document, snapshot)
        if resolved.scripts:
            # A deleted Body or ShapeSet loses its anchor, never its scripts.
            valid = script_owners(resolved)
            resolved.scripts.rescue(valid)
            resolved.scripts.validate(valid)
        if resolved.reports:
            valid = report_owners(resolved)
            resolved.reports.rescue(valid)
            resolved.reports.validate(valid)
        prior = self.document.source_versions
        if prior and resolved.source_versions[:len(prior)] != prior:
            raise ValueError("A saved Python source cannot be overwritten. Add a new version.")
        if source is not None:
            from .codehistory import add_version
            add_version(self, resolved, source)
        live = {g["id"] for g in (*resolved.geometry_groups, *resolved.geometry_features)}
        hidden = self.hidden_geometry.union(hide_geometry, _consumed_geometry(self.document, resolved)) & live
        entry = self._entry(self.hidden_geometry ^ hidden)
        self.session.record("commit", self.document, resolved)
        self.session.remember_ids(resolved)
        self.undo_stack.append(entry)
        self.hidden_geometry.clear()
        self.hidden_geometry.update(hidden)
        # Keep the user's work object across re-edits, reordering and styling.
        # A new construction or solid operation makes its destination current.
        if (len(resolved.geometry_groups) > len(self.document.geometry_groups)
                or len(resolved.geometry_features) > len(self.document.geometry_features)):
            self.geometry_work = True
        elif (activate is not None or self.active_body_id not in bodies
              or len(resolved.sketches) > len(self.document.sketches)
              or len(resolved.features) > len(self.document.features)
              or resolved.active_geometry_group_id is None):
            self.geometry_work = False
        self.document, self.snapshot = resolved, snapshot
        if activate is not None:
            self.active_body_id = activate
        elif self.active_body_id not in bodies:
            self.active_body_id = 0
        self.hidden_bodies.intersection_update(bodies)
        self.redo_stack.clear()
        self.revision += 1

    def _restore(self, action, source, destination):
        if not source:
            return False
        old_ids = {b["id"] for b in self.document.bodies if "pending" not in b}
        document, snapshot, active, hidden, model_revision, geometry_work, visibility, scripts_only = source[-1]
        live = {g["id"] for g in (*document.geometry_groups, *document.geometry_features)}
        entry = self._entry(visibility.keys() | (self.hidden_geometry - live), scripts_only=scripts_only)
        self.session.record(action, self.document, document, model_revision, scripts_only=scripts_only)
        destination.append(entry)
        source.pop()
        # A Save As changes the name of the entire part, including earlier edits.
        document.name = self.document.name
        self.document, self.snapshot = document, snapshot
        self.hidden_geometry.intersection_update(live - visibility.keys())
        self.hidden_geometry.update(i for i, state in visibility.items() if state and i in live)
        new_ids = {b["id"] for b in self.document.bodies if "pending" not in b}
        # A Boolean can also change the work object and reveal a hidden
        # target. Restore those targets without resetting unrelated views.
        def operations(doc):
            return {(f["id"], f["body_id"], f["tool_body_id"]) for f in doc.features
                    if f["kind"] in BOOLEAN_KINDS}

        changed = operations(entry[0]) ^ operations(document)
        if (old_ids != new_ids or changed or any(len(getattr(entry[0], key)) != len(getattr(document, key))
                for key in ("sketches", "features", "geometry_groups", "geometry_features"))):
            self.geometry_work = geometry_work
        else:
            document.active_geometry_group_id = entry[0].active_geometry_group_id
        if old_ids != new_ids or changed:
            self.active_body_id = active
            targets = {owner for _, owner, _ in changed}
            self.hidden_bodies.intersection_update(new_ids - targets)
            self.hidden_bodies.update(hidden & ((new_ids - old_ids) | targets))
        self.revision += 1
        return True

    def undo(self):
        return self._restore("undo", self.undo_stack, self.redo_stack)

    def redo(self):
        return self._restore("redo", self.redo_stack, self.undo_stack)
