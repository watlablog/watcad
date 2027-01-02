"""Editable assembly occurrences. Child coordinates are local to their parent."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field, replace
import math
from pathlib import Path
from uuid import uuid4

from .assembly import IDENTITY, KINDS as CONSTRAINTS, compose, inverse
from .partcodec import MAX_COUNTER, _measure_target
from .reports.library import Library as ReportLibrary, owners as report_owners
from .pyscript.library import ScriptLibrary, owners
from .session import DocumentSession, _now
from .video import persistence as cameras

ROOT = "root"
KINDS = ("Part", "Product", "Internal")


def _uid():
    return str(uuid4())


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


def _number(value):
    return type(value) in (int, float) and abs(value) < 1.e100 and math.isfinite(value)


def _pose(pose):
    if (not isinstance(pose, list) or len(pose) != 7 or not all(map(_number, pose))
            or abs(math.hypot(*pose[3:]) - 1) > 1.e-6):
        raise ValueError("An occurrence needs a finite position and a unit quaternion.")


def _ids(values):
    return [values] if isinstance(values, str) else list(dict.fromkeys(values))


def _unique_name(base, siblings, numbered=False):
    used = {n["name"] for n in siblings}
    if not numbered and base not in used:
        return base
    prefix, dot, number = base.rpartition(".")
    if not numbered and dot and number.isdecimal() and prefix:
        base = prefix
    index = 1
    while f"{base}.{index}" in used:
        index += 1
    return f"{base}.{index}"


class MoveConfirmation(ValueError):
    """The draft is unchanged until the user accepts the listed deactivations."""

    def __init__(self, affected):
        self.affected = affected
        super().__init__("Moving these components will deactivate " + ", ".join(affected) + ".")


@dataclass
class ProductDocument:
    """Stable local IDs survive reordering, renaming and movement between levels."""

    name: str = "Product"
    nodes: list = field(default_factory=list)
    constraints: list = field(default_factory=list)
    applied: list = field(default_factory=list)
    pending: bool = False
    scripts: ScriptLibrary = field(default_factory=ScriptLibrary)
    reports: ReportLibrary = field(default_factory=ReportLibrary)
    camera_paths: tuple = ()

    def clone(self):
        return deepcopy(self)

    def node(self, identifier):
        if identifier == ROOT:
            return dict(id=ROOT, name=self.name, parent=None, kind="Internal", pose=list(IDENTITY),
                        visible=True, document_id="", path="", revision="")
        for node in self.nodes:
            if node["id"] == identifier:
                return node
        raise ValueError("Select an existing component.")

    def constraint(self, identifier):
        for item in self.constraints:
            if item["id"] == identifier:
                return item
        raise ValueError("Select an existing assembly constraint.")

    def children(self, parent=ROOT):
        return [n for n in self.nodes if n["parent"] == parent]

    def _children(self):
        result = defaultdict(list)
        for node in self.nodes:
            result[node["parent"]].append(node)
        return result

    @staticmethod
    def _walk(children, parent):
        stack = list(reversed(children.get(parent, ())))
        seen = set()
        while stack:
            node = stack.pop()
            key = node["id"]
            if key in seen:
                raise ValueError("A Product cannot contain itself.")
            seen.add(key)
            yield node
            stack.extend(reversed(children.get(key, ())))

    def descendants(self, identifier):
        return [node["id"] for node in self._walk(self._children(), identifier)]

    def _destination(self, parent):
        if self.node(parent)["kind"] != "Internal":
            raise ValueError("Select the root or an internal Product. Edit a linked Product in its own window.")

    def add_node(self, kind, parent=ROOT, name=None, *, path="", document_id="", revision="",
                 pose=None, visible=True, index=None):
        self._destination(parent)
        if kind not in KINDS:
            raise ValueError("Unknown component type.")
        children = self._children()
        siblings = children[parent]
        label = name or (Path(path).stem if path else "Product" if kind == "Internal" else kind)
        if not _text(label):
            raise ValueError("Enter a component name.")
        pose = list(IDENTITY if pose is None else pose)
        _pose(pose)
        item = dict(id=_uid(), kind=kind, parent=parent, pose=pose, visible=visible,
                    name=_unique_name(label.strip(), siblings, numbered=name is None),
                    path=str(path) if path else "", document_id=document_id, revision=revision)
        siblings.insert(len(siblings) if index is None else index, item)
        self.nodes = list(self._walk(children, ROOT))
        return item

    def rename(self, identifier, name):
        if not _text(name):
            raise ValueError("Enter a name.")
        name = name.strip()
        if identifier == ROOT:
            self.name = name
            return
        node = self.node(identifier)
        if any(other["name"] == name and other is not node for other in self.children(node["parent"])):
            raise ValueError("Choose a unique instance name within this Product.")
        node["name"] = name

    def world_poses(self):
        poses = {ROOT: list(IDENTITY)}
        for item in self._walk(self._children(), ROOT):
            poses[item["id"]] = compose(poses[item["parent"]], item["pose"])
        if len(poses) != len(self.nodes) + 1:
            raise ValueError("The Product hierarchy contains a cycle or missing parent.")
        return poses

    def world_pose(self, identifier):
        poses = self.world_poses()
        if identifier not in poses:
            raise ValueError("Select an existing component.")
        return poses[identifier]

    def branch(self, identifier, parent=ROOT):
        """Return the rigid child of parent which owns this instance."""
        return _branch({n["id"]: n["parent"] for n in self.nodes}, identifier, parent)

    def parent_for(self, target):
        return self.node(target["node"])["parent"]

    def add_constraint(self, kind, targets, parent=ROOT, **options):
        self._destination(parent)
        if kind not in CONSTRAINTS:
            raise ValueError("Unknown assembly constraint.")
        mode = {"Angle": "angle", "Contact": "external"}.get(kind, "")
        item = dict(id=_uid(), parent=parent, kind=kind, targets=deepcopy(list(targets)),
                    name=_unique_name(kind, self.constraints, numbered=True), value=0.,
                    orientation="auto", mode=mode, enabled=True, visible=True)
        item.update(options)
        for target in item["targets"]:
            target.setdefault("path", [])
        self.constraints.append(item)
        self.pending = True
        return item

    def move(self, ids, parent, index=None, *, confirm=False):
        """Move top-level selections, preserving their worlds. Index is a pre-move gap."""
        self._destination(parent)
        requested = set(_ids(ids))
        if not requested or ROOT in requested or not requested <= {n["id"] for n in self.nodes}:
            raise ValueError("Select one or more movable components.")
        children = self._children()
        carried, moving = set(), []
        for n in self._walk(children, ROOT):
            if n["parent"] in carried:
                carried.add(n["id"])
            elif n["id"] in requested:
                moving.append(n)
                carried.add(n["id"])
        if parent in carried:
            raise ValueError("A Product cannot be moved into itself or a descendant.")
        siblings = children[parent]
        if index is None:
            index = len(siblings)
        if type(index) is not int or not 0 <= index <= len(siblings):
            raise ValueError("Choose a valid insertion position.")
        gap = sum(s["id"] not in carried for s in siblings[:index])
        old = {n["id"]: n["parent"] for n in self.nodes}
        new = dict(old)
        new.update((n["id"], parent) for n in moving)
        poses = self.world_poses()
        rebased, affected = [], []
        for table in (self.constraints, self.applied):
            result = deepcopy(table)
            for c in result:
                owner = c["parent"]
                targets = [t["node"] for t in c["targets"]]
                before = [_branch(old, i, owner) for i in targets]
                if before == [_branch(new, i, owner) for i in targets]:
                    continue
                # All rigid participants move together to the same new parent.
                # Moving a leaf out of its rigid child is not equivalent.
                if None not in before and before == [_branch(new, i, parent) for i in targets]:
                    c["parent"] = parent
                    if c["kind"] == "Fix" and c.get("locks"):
                        basis = compose(inverse(poses[parent]), poses[owner])
                        c["locks"] = [compose(basis, pose) for pose in c["locks"]]
                elif c["enabled"]:
                    c["enabled"] = False
                    affected.append(c["name"])
            rebased.append(result)
        affected = list(dict.fromkeys(affected))
        if affected and not confirm:
            raise MoveConfirmation(affected)
        self.constraints, self.applied = rebased
        for n in moving:
            children[n["parent"]].remove(n)
        for n in moving:
            if n["parent"] != parent:
                n["pose"] = compose(inverse(poses[parent]), poses[n["id"]])
                n["parent"] = parent
            n["name"] = _unique_name(n["name"], siblings)
            siblings.insert(gap, n)
            gap += 1
        self.nodes = list(self._walk(children, ROOT))
        if affected:
            self.pending = True
        return affected

    def remove(self, ids):
        """Delete selected subtrees and local relationships, leaving linked files untouched."""
        requested = set(_ids(ids))
        known = {item["id"] for item in (*self.nodes, *self.constraints)}
        if not requested or not requested <= known:
            raise ValueError("Select an existing component or constraint.")
        dropped = set(requested)
        for n in self._walk(self._children(), ROOT):
            if n["parent"] in dropped:
                dropped.add(n["id"])
        self.nodes = [n for n in self.nodes if n["id"] not in dropped]

        def survives(c):
            return c["parent"] not in dropped and not any(t["node"] in dropped for t in c["targets"])

        old_count = len(self.constraints)
        self.constraints = [c for c in self.constraints if c["id"] not in requested and survives(c)]
        self.applied = [c for c in self.applied if survives(c)]
        if len(self.constraints) != old_count:
            self.pending = True
        self.scripts.rescue(owners(self))
        self.reports.rescue(report_owners(self))

    def validate(self):
        if (not _text(self.name) or type(self.pending) is not bool
                or not all(isinstance(rows, list) for rows in (self.nodes, self.constraints, self.applied))):
            raise ValueError("Invalid Product name or update state.")
        parents = {}
        containers = {ROOT}
        products = set()
        names = set()
        for n in self.nodes:
            key, parent = n["id"], n["parent"]
            if (not _text(key) or key == ROOT or key in parents or not _text(parent)
                    or n["kind"] not in KINDS or not _text(n["name"])
                    or type(n["visible"]) is not bool or (parent, n["name"]) in names
                    or any(not isinstance(n[k], str) or "\x00" in n[k] for k in ("path", "document_id", "revision"))):
                raise ValueError("Invalid or duplicate Product component.")
            _pose(n["pose"])
            parents[key] = parent
            names.add((parent, n["name"]))
            if n["kind"] == "Internal":
                if n["path"] or n["document_id"] or n["revision"]:
                    raise ValueError("An internal Product cannot reference an external file.")
                containers.add(key)
            elif n["kind"] == "Product":
                products.add(key)
        if (not set(parents.values()) <= containers
                or len(self.descendants(ROOT)) != len(self.nodes)):
            raise ValueError("The Product hierarchy contains an invalid parent or a cycle.")
        for table in (self.constraints, self.applied):
            seen = set()
            for c in table:
                if (not _text(c["id"]) or c["id"] in seen or c["id"] in parents or c["id"] == ROOT
                        or c["parent"] not in containers):
                    raise ValueError("Invalid or duplicate assembly constraint.")
                seen.add(c["id"])
                _check_constraint(c, parents, products)
        self.scripts.validate(owners(self))
        self.reports.validate(report_owners(self))
        cameras.validate(self.camera_paths, "product")


def _branch(parents, identifier, parent):
    seen = set()
    while identifier in parents and identifier not in seen:
        seen.add(identifier)
        if parents[identifier] == parent:
            return identifier
        identifier = parents[identifier]
    return None


def _check_target(t, parents, products, lock):
    if not isinstance(t, dict):
        raise ValueError("Invalid assembly target.")
    path = t.get("path", [])
    if (not _text(t.get("node")) or t["node"] not in parents or not isinstance(path, list) or not all(map(_text, path))
            or path and t["node"] not in products
            or "index" in t or t.get("mode", "auto") not in ("auto", "point", "axis", "line", "center", "plane", "surface")):
        raise ValueError("Invalid occurrence or transient selection in an assembly constraint.")
    kind = t.get("kind", "node")
    if lock:
        if kind != "node":
            raise ValueError("Fix requires a component.")
        return
    if kind not in ("plane", "geometry", "face", "edge", "point"):
        raise ValueError("Unknown assembly target.")
    # Match the native Part reference format, including 63-bit face roles and
    # persistent circular points. No linked Part needs to be opened here.
    ref = {key: value for key, value in t.items() if key not in ("node", "path", "mode")}
    if "surface_type" in ref and (kind != "face" or not _text(ref.pop("surface_type"))):
        raise ValueError("Invalid assembly surface type.")
    _measure_target(ref, fixed=False, limit=MAX_COUNTER)
    if kind == "geometry" and ("edge" in t or "face" in t) and "signature" not in t:
        raise ValueError("Invalid ShapeSet reference.")


def _check_constraint(c, parents, products):
    kind, targets = c["kind"], c["targets"]
    if (kind not in CONSTRAINTS or not _text(c["name"]) or not isinstance(targets, list)
            or type(c["enabled"]) is not bool or type(c.get("visible", True)) is not bool
            or not _number(c["value"]) or c["orientation"] not in ("auto", "same", "opposite")
            or not isinstance(c["mode"], str)
            or kind == "Angle" and (not 0 <= c["value"] <= 180 or type(c.get("sector", 1)) is not int
                                    or c.get("sector", 1) not in (1, 2, 3, 4)
                                    or c["mode"] not in ("angle", "parallel", "perpendicular"))
            or kind == "Contact" and c["mode"] not in ("external", "internal")):
        raise ValueError("Invalid assembly constraint definition.")
    if kind == "Fix Together":
        valid_count = len(targets) >= 2
    else:
        valid_count = len(targets) == (1 if kind == "Fix" else 2)
    if not valid_count:
        raise ValueError("Select the required number of components.")
    for t in targets:
        _check_target(t, parents, products, kind in ("Fix", "Fix Together"))
    if c["enabled"]:
        branches = {_branch(parents, t["node"], c["parent"]) for t in targets}
        if None in branches or len(branches) != len(targets):
            raise ValueError("Select separate components within the active Product.")
    if "locks" in c:
        if (kind not in ("Fix", "Fix Together") or not isinstance(c["locks"], list)
                or len(c["locks"]) != len(targets)):
            raise ValueError("The constraint does not match its stored positions.")
        for pose in c["locks"]:
            _pose(pose)


def _changes(old, new):
    """Track occurrence and constraint changes without writing local paths into the log."""
    def objects(doc):
        result = {("Product", ROOT): dict(name=doc.name, pending=doc.pending)}
        for kind, items in (("component", doc.nodes), ("constraint", doc.constraints), ("applied", doc.applied)):
            for i, item in enumerate(items):
                result[kind, item["id"]] = dict(item, position=i)
        return result

    before, after = objects(old), objects(new)
    targets, changed = [], False
    for key in sorted(before.keys() | after.keys()):
        a, b = before.get(key), after.get(key)
        if a == b:
            continue
        fields = set(a or ()) | set(b or ())
        fields = sorted(k for k in fields if (a or {}).get(k) != (b or {}).get(k))
        targets.append(dict(kind=key[0], id=key[1], change="create" if not a else "delete" if not b else "update",
                            fields=fields))
        if set(fields) - {"visible", "name", "path", "position"}:
            changed = True
    # Assembly updates depend on geometry and constraints only. Keep even the
    # names of deleted scripts out of the permanent change log.
    before, after = old.scripts.items, new.scripts.items
    for uid in sorted(before.keys() | after.keys()):
        a, b = before.get(uid), after.get(uid)
        if a != b:
            targets.append(dict(kind=(a or b).kind, id=uid,
                                change="create" if not a else "delete" if not b else "update"))
    if old.reports != new.reports:
        targets.append(dict(kind="reports", change="update"))
    if old.camera_paths != new.camera_paths:
        targets.append(dict(kind="camera_paths", change="update"))
    return targets, changed


class ProductHistory:
    """One draft per transaction. The last applied constraints travel with the draft."""

    def __init__(self, document=None):
        self.document = document.clone() if document is not None else ProductDocument()
        self.document.validate()
        self.initial = self.document.clone()
        self.session = DocumentSession()
        self.active_id = ROOT
        self.undo_stack, self.redo_stack = [], []
        self.revision = 0

    @property
    def dirty(self):
        return self.document != self.initial

    def draft(self):
        return self.document.clone()

    def _entry(self):
        return self.document, self.active_id, self.session.model_revision

    def _accept(self, action, doc, revision=None):
        targets, changed = _changes(self.document, doc)
        previous = self.session.model_revision
        current = revision or (_uid() if changed else previous)
        self.session.operations.append(dict(operation_id=_uid(), at=_now(), actor="user", action=action,
                                            before=previous, after=current, targets=targets))
        self.session.model_revision = current
        self.document = doc
        self.revision += 1

    def commit(self, doc):
        if doc == self.document:
            return False
        doc.validate()
        if any(n["document_id"] == self.session.document_id for n in doc.nodes if n["kind"] == "Product"):
            raise ValueError("A Product cannot reference itself.")
        entry = self._entry()
        self._accept("commit", doc.clone())
        self.undo_stack.append(entry)
        self.redo_stack.clear()
        if self.active_id != ROOT and not any(n["id"] == self.active_id and n["kind"] == "Internal"
                                              for n in doc.nodes):
            self.active_id = ROOT
        return True

    def commit_scripts(self, scripts):
        """Store one editor transaction without touching component placement."""
        return self.commit(replace(self.document, scripts=scripts))

    def commit_reports(self, reports, label=""):
        return self.commit(replace(self.document, reports=reports))

    def commit_camera_paths(self, paths):
        return self.commit(replace(self.document, camera_paths=paths))

    def scripts_only_step(self, redo=False):
        source = self.redo_stack if redo else self.undo_stack
        if not source:
            return False
        previous = source[-1][0]
        doc = self.document
        return (previous != doc and replace(previous, scripts=doc.scripts, reports=doc.reports,
                                            camera_paths=doc.camera_paths) == doc)

    def _restore(self, action, source, destination):
        if not source:
            return False
        keep_active = self.scripts_only_step(action == "redo")
        doc, active, revision = source.pop()
        destination.append(self._entry())
        self._accept(action, doc, revision)
        if not keep_active:
            self.active_id = active
        return True

    def undo(self):
        return self._restore("undo", self.undo_stack, self.redo_stack)

    def redo(self):
        return self._restore("redo", self.redo_stack, self.undo_stack)
