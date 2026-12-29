"""Resolve assembly links once per source, independent of the number of occurrences."""

from copy import copy, deepcopy
from dataclasses import dataclass, field
from pathlib import Path


def signature(path):
    try:
        s = Path(path).stat()
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns
    except OSError:
        return None


def external_nodes(doc):
    return (n for n in doc.nodes if n["kind"] != "Internal")


def link_key(node):
    return node["document_id"], node["path"]


def history_key(history):
    return history.session.document_id, str(history.session.path or "")


@dataclass
class Reference:
    """Hold a specific generation even if the original tab is closed or edited."""
    history: object
    view: dict | None = None
    stamp: tuple | None = None

    @classmethod
    def capture(cls, history, view=None):
        frozen = copy(history)
        frozen.session = deepcopy(history.session)
        frozen.undo_stack, frozen.redo_stack = [], []
        frozen.document = history.document.clone()
        if hasattr(history, "hidden_bodies"):
            frozen.hidden_bodies = history.hidden_bodies.copy()
            frozen.hidden_planes = history.hidden_planes.copy()
            frozen.hidden_geometry = history.hidden_geometry.copy()
        return cls(frozen, view, signature(history.session.path) if history.session.path else None)

    def editable(self):
        """Reopening a closed source must not mutate an applied generation."""
        return self.capture(self.history).history


@dataclass
class ReadComponents:
    paths: list
    known: dict = field(default_factory=dict)

    def run(self, cache):
        from .partfile import load_history
        from .productfile import read_product

        # A failed link belongs to the tree, not to the other files in this batch.
        loaded, failed = {}, {}
        todo = list(reversed(self.paths))
        seen = set()
        while todo:
            path = Path(todo.pop()).absolute()
            name = str(path)
            if name in seen:
                continue
            seen.add(name)
            if len(seen) > 4096:
                raise ValueError("The external reference graph is too large.")
            if name in self.known:
                # None means an open tab. Its current model wins over disk.
                stamp, children = self.known[name]
                if stamp is None or signature(path) == stamp:
                    todo.extend(children)
                    continue
            try:
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Missing original file. Use Relink.")
                if path.suffix.lower() == ".watpart":
                    history, view = load_history(path, evaluator=cache.evaluate)
                elif path.suffix.lower() == ".watproduct":
                    history, view = read_product(path)
                    todo.extend(n["path"] for n in external_nodes(history.document))
                else:
                    raise ValueError("Select a .watPart or .watProduct file.")
                loaded[name] = Reference(history, view, signature(path))
            except (OSError, ValueError, RuntimeError) as exc:
                failed[name] = str(exc)
        return loaded, failed


@dataclass
class UpdateAssembly:
    document: object
    parts: dict

    def run(self, cache):
        from .assembly import AssemblyError, solve_product
        try:
            return solve_product(self.document, self.parts), {}
        except AssemblyError as exc:
            return None, exc.problems or {"root": str(exc)}


@dataclass
class Resolved:
    # Every key starts with a local instance. Only external descendants need a path.
    parts: dict = field(default_factory=dict)
    labels: dict = field(default_factory=dict)
    visible: set = field(default_factory=set)
    errors: dict = field(default_factory=dict)
    stale: set = field(default_factory=set)
    sources: dict = field(default_factory=dict)
    ancestors: dict = field(default_factory=dict)


class Catalog:
    """Keep immutable generations for Undo. A filename alone never identifies a Part."""

    def __init__(self):
        self.current = {}
        self.versions = {}
        self.failed = {}
        self.saved_paths = {}

    def register(self, ref):
        h = ref.history
        key = history_key(h)
        self.current[key[1] or key] = ref
        self.versions[key, h.session.model_revision] = ref
        self.failed.pop(key[1], None)

    def accept(self, loaded, failed):
        for ref in loaded.values():
            self.register(ref)
        for name in failed:
            self.current.pop(name, None)
        self.failed.update(failed)

    def watch(self, documents, requested=()):
        """Refresh candidates, keeping the last applied revision on screen."""
        tabs = {}
        for tab in documents:
            key = history_key(tab.history)
            tabs[key[1] or key] = tab
        # A linked Product can have acquired another (even unsaved) child in
        # its own tab since the last Update. Follow only relevant open tabs.
        queue = set(requested) | self.current.keys() | self.failed.keys()
        opened = set()
        while queue:
            name = queue.pop()
            if name in opened or name not in tabs:
                continue
            opened.add(name)
            tab = tabs[name]
            h = tab.history
            key = history_key(h)
            if hasattr(h.document, "nodes"):
                inherited = False
                for child in external_nodes(h.document):
                    source = child["path"] or link_key(child)
                    if source in tabs:
                        queue.add(source)
                    elif (not inherited and source not in self.current and source not in self.failed
                          and source in tab.catalog.current):
                        # An unsaved Product has no path for the file worker to follow.
                        # A newly added child may itself have closed descendants.
                        self._inherit(tab.catalog.branch(h.document))
                        inherited = True
                    elif not child["path"] and source in tab.catalog.current:
                        self.register(tab.catalog.current[source])
            old = self.current.get(name)
            if (old is None or history_key(old.history) != key
                    or old.history.session.model_revision != h.session.model_revision
                    or old.history.session.save_revision != h.session.save_revision
                    or old.history.revision != h.revision
                    or getattr(old.history, "hidden_bodies", None) != getattr(h, "hidden_bodies", None)
                    or getattr(old.history, "hidden_geometry", None) != getattr(h, "hidden_geometry", None)):
                self.register(Reference.capture(h))
        return opened

    def known(self, documents, paths):
        opened = self.watch(documents, set(paths))
        result = {}
        for name, ref in self.current.items():
            if isinstance(name, str) and (name in opened or ref.stamp and not ref.history.dirty):
                doc = ref.history.document
                children = [n["path"] for n in external_nodes(doc) if n["path"]] if hasattr(doc, "nodes") else []
                result[name] = None if name in opened else ref.stamp, children
        return result

    def normalize(self, doc):
        # First Save binds an unsaved link permanently. Undo must retain that binding.
        for node in external_nodes(doc):
            if not node["path"] and node["document_id"] in self.saved_paths:
                node["path"] = self.saved_paths[node["document_id"]]

    def _dependencies(self, doc):
        """Walk both the applied revisions and those that the next Update would use."""
        pending, visited = [doc], set()
        while pending:
            model = pending.pop()
            if id(model) in visited:
                continue
            visited.add(id(model))
            for node in external_nodes(model):
                key = link_key(node)
                current = self.current.get(node["path"] or key)
                if current is None or history_key(current.history) != key:
                    yield key, None, None
                    continue
                applied = self.versions.get((key, node["revision"]), current)
                yield key, current, applied
                if node["kind"] == "Product":
                    pending.extend(ref.history.document for ref in (current, applied)
                                   if hasattr(ref.history.document, "nodes"))

    def branch(self, doc):
        """Carry only reachable sources, sharing immutable snapshots across occurrences."""
        result = Catalog()
        for key, current, applied in self._dependencies(doc):
            if current:
                result.register(current)
                result.versions[key, applied.history.session.model_revision] = applied
            elif key[1] in self.failed:
                result.failed[key[1]] = self.failed[key[1]]
        return result

    def _inherit(self, links):
        for name, ref in links.current.items():
            if name not in self.current and name not in self.failed:
                self.register(ref)
        for version, ref in links.versions.items():
            self.versions.setdefault(version, ref)

    def bind_first_save(self, history):
        """Bind closed subassemblies as well as direct links, without editing shared copies."""
        uid, path = history_key(history)
        self.saved_paths[uid] = path
        old = self.current.get((uid, ""))
        if old is None:
            return
        self.register(Reference.capture(history, old.view))
        for ref in list(self.current.values()):
            doc = ref.history.document
            if not hasattr(doc, "nodes") or not any(link_key(n) == (uid, "") for n in external_nodes(doc)):
                continue
            updated = ref.editable()
            self.normalize(updated.document)
            updated.initial = updated.initial.clone()
            self.normalize(updated.initial)
            self.register(Reference(updated, ref.view, ref.stamp))

    def resolve(self, doc, root_id, *, update=False, latest=False):
        from .assembly import compose, IDENTITY, world_poses
        result = Resolved()
        self.normalize(doc)
        stamps, placements = {}, {}

        def visit(node, outer, path, pose, visible, stack, parents):
            key = outer, path
            result.ancestors[key] = parents
            result.labels[key] = node
            if len(result.labels) > 50000 or len(stack) > 96:
                raise ValueError("Too many nested assembly components.")
            visible = visible and node["visible"]
            if node["kind"] == "Internal":
                return
            uid, name = link_key(node)
            if uid in stack:
                result.errors[outer] = "Circular Product reference."
                return
            ref = self.current.get(name or (uid, name))
            if ref is None or history_key(ref.history) != (uid, name):
                reason = self.failed.get(name, "Reference missing or document ID changed. Use Relink.")
                result.errors.setdefault(outer, reason)
                return
            if (node["kind"] == "Product") != hasattr(ref.history.document, "nodes"):
                result.errors.setdefault(outer, "Incorrect document type. Use Relink.")
                return
            if name and name not in stamps:
                stamps[name] = signature(name)
            if (ref.history.session.model_revision != node["revision"]
                    or name and ref.stamp != stamps[name]):
                if update and not path:
                    node["revision"] = ref.history.session.model_revision
                else:
                    result.stale.add(outer)
                    if not latest or path:
                        ref = self.versions.get(((uid, name), node["revision"]), ref)
            h = ref.history
            result.sources[key] = ref
            if node["kind"] == "Part":
                result.parts[key] = h.document, h.snapshot, pose
                if visible:
                    result.visible.add(key)
                return
            if h.document.pending:
                result.stale.add(outer)
            if uid not in placements or placements[uid][0] is not h.document:
                placements[uid] = (h.document, world_poses(h.document))
            walk(h.document, outer, path, pose, visible, stack | {uid}, parents, placements[uid][1])

        def walk(model, outer, path, pose, visible, stack, parents, poses):
            # Resolve an internal hierarchy iteratively, once per occurrence.
            by_parent = {"root": (path, parents, visible)}
            for child in model._walk(model._children(), "root"):
                prefix, ancestors, shown = by_parent[child["parent"]]
                ident = child["id"]
                if outer is None:
                    subpath, relative = (), IDENTITY
                    owners = ancestors + (ident,)
                else:
                    subpath = prefix + (ident,)
                    relative = compose(pose, poses[ident])
                    owners = ancestors
                visit(child, outer or ident, subpath, relative, shown, stack, owners)
                if child["kind"] == "Internal":
                    by_parent[ident] = subpath, owners, shown and child["visible"]

        walk(doc, None, (), IDENTITY, True, {root_id}, (), {})
        for c in doc.constraints:
            if c["enabled"] and any(t["node"] in result.errors or
                                    (t.get("path") and (t["node"], tuple(t["path"])) not in result.labels)
                                    for t in c["targets"]):
                result.errors[c["id"]] = "A component of this constraint is missing."
        return result


@dataclass
class ProductClipboard:
    """An assembly reference plus the models needed if the original tabs close."""
    root: Reference
    links: Catalog

    @classmethod
    def capture(cls, history, catalog, view=None):
        return cls(Reference.capture(history, view), catalog.branch(history.document))

    def bind_first_save(self, history):
        if history_key(self.root.history) == (history.session.document_id, ""):
            self.root = Reference.capture(history, self.root.view)
        else:
            self.links.bind_first_save(history)
            self.links.normalize(self.root.history.document)

    def stage(self, target, destination_id, documents):
        """Check links in a private catalog before committing a single new occurrence."""
        key = history_key(self.root.history)
        if key[0] == destination_id:
            raise ValueError("A Product cannot reference itself.")
        # A tab may have been edited since Copy. Save As creates a different key.
        documents = tuple(documents)
        source = next((ws for ws in documents if history_key(ws.history) == key), None)
        clip = self.capture(source.history, source.catalog, self.root.view) if source else self
        staged = copy(target)
        staged.current = target.current.copy()
        staged.versions = target.versions.copy()
        staged.failed = target.failed.copy()
        staged.saved_paths = target.saved_paths.copy()
        staged._inherit(clip.links)
        name = key[1] or key
        if name not in staged.current:
            staged.register(clip.root)
        staged.watch(documents)
        root = staged.current[name]
        if history_key(root.history) != key or (
                name in target.current and history_key(target.current[name].history) != key):
            raise ValueError("The Product at this path has a different document ID. Use Relink first.")
        for (uid, _), current, _applied in staged._dependencies(root.history.document):
            if uid == destination_id:
                raise ValueError("Circular Product reference.")
            if current is None:
                raise ValueError("A component is missing or its document ID changed. Use Relink in the source Product.")
        return staged, root
