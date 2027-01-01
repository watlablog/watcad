"""Plan document saves without touching live sessions, tabs or files."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import os
from pathlib import Path
import unicodedata
from uuid import uuid4

from . import samples, storage
from .productlinks import external_nodes, history_key, link_key


Key = tuple[str, str]  # (identity, path) distinguishes Finder copies with the same ID


def path_key(path):
    """Do not alias case or Unicode normalization variants in a portable plan."""
    return unicodedata.normalize("NFC", str(path.resolve())).casefold()


@dataclass
class Document:
    key: Key
    kind: str
    name: str
    source: object  # History, ProductHistory or SimulationDocument
    view: dict | None = None
    tab: int | None = None
    problem: str = ""
    requires_relink: bool = False
    discarded: bool = False
    pending_script: bool = False

    @property
    def path(self):
        return Path(self.key[1]) if self.key[1] else None

    @property
    def stamp(self):
        if self.source is None:
            return None
        return self.source.stamp if self.kind == "Sim" else self.source.session.stamp

    @property
    def dirty(self):
        return self.source is not None and not self.discarded and (self.source.dirty or self.pending_script)

    @property
    def state(self):
        if self.requires_relink or self.source is None or self.path and not self.path.is_file():
            return "Missing"
        if self.problem:
            return "Conflict"
        if not self.path:
            return "New"
        if not writable(self.path):
            return "Read Only"
        return "Modified" if self.dirty else "Unchanged"


def writable(path):
    try:
        return bool(path.stat().st_mode & 0o222) and os.access(path, os.W_OK)
    except OSError:
        return False


class DocumentGraph:
    """One entry per document, even for several placements and nested assemblies."""

    def __init__(self):
        self.entries = {}
        self.children = defaultdict(list)
        self.parents = defaultdict(list)

    def add(self, history, view=None, tab=None):
        key = history_key(history)
        kind = "Product" if hasattr(history.document, "nodes") else "Part"
        name = history.session.path.name if key[1] else history.document.name + ".wat" + kind
        self.entries[key] = Document(key, kind, name, history, view, tab)
        return key

    def add_sim(self, doc, part, view=None, tab=None):
        key = (doc.document_id or str(uuid4()), str(doc.path or ""))
        name = doc.path.name if doc.path else Path(self.entries[part].name).stem + ".watSim"
        self.entries[key] = Document(key, "Sim", name, doc, view, tab)
        self.link(key, part)
        return key

    def link(self, parent, child):
        if child not in self.children[parent]:
            self.children[parent].append(child)
            self.parents[child].append(parent)

    @classmethod
    def collect(cls, documents, camera):
        graph = cls()
        # Open documents take precedence over the applied versions in an assembly.
        catalogs = {}
        queue = []
        for ws in documents:
            tab = ws.simulation or getattr(ws, "motion", None)
            pending = getattr(ws, "pending_scripts", ())
            if tab and tab.missing:
                source = tab.doc.source
                key = (source["document_id"], str(tab.missing_path))
                graph.entries.setdefault(key, Document(key, source.get("kind", "Part"), source["name"], None))
                sim = graph.add_sim(tab.doc, key, tab=ws.key)
                graph.entries[sim].requires_relink = True
                graph.entries[sim].pending_script = any(owner is tab.doc for owner in pending)
                continue
            view = camera(ws)
            key = graph.add(ws.history, view, ws.key)
            graph.entries[key].pending_script = any(owner is ws.history for owner in pending)
            if tab:
                sim = graph.add_sim(tab.doc, key, view, ws.key)
                graph.entries[sim].pending_script = any(owner is tab.doc for owner in pending)
            if hasattr(ws, "catalog"):
                queue.append(key)
                catalogs[key] = ws.catalog
        for parent in queue:
            catalog = catalogs[parent]
            entry = graph.entries[parent]
            doc = entry.source.initial if entry.discarded else entry.source.document
            for node in external_nodes(doc):
                uid, path = link_key(node)
                key = uid, path or catalog.saved_paths.get(uid, "")
                graph.link(parent, key)
                child = graph.entries.get(key)
                if child and child.source is not None:
                    continue
                ref = catalog.current.get(key[1] or key)
                if ref is None or history_key(ref.history) != key:
                    name = Path(key[1]).name if key[1] else node["name"]
                    graph.entries[key] = Document(key, node["kind"], name, None)
                    continue
                graph.add(ref.history, ref.view)
                # A closed tab can leave its last applied generation in the
                # catalog. Never write discarded edits back over its saved file.
                graph.entries[key].discarded = bool(key[1] and ref.history.dirty)
                if node["kind"] == "Product":
                    queue.append(key)
                    catalogs[key] = catalog
        return graph

    def order(self, roots):
        """Postorder of reachable sources. A broken, unrelated tab is irrelevant."""
        visited, result = set(), []

        def visit(key, stack):
            if key[0] in stack or len(stack) > 96:
                raise ValueError(f"Circular or excessively deep reference at {self.entries[key].name}.")
            if key in visited:
                return
            for child in self.children.get(key, ()):
                visit(child, stack | {key[0]})
            visited.add(key)
            result.append(key)

        for key in roots:
            visit(key, set())
        return result


@dataclass
class SavePlan:
    graph: DocumentGraph
    # None requests Save without an explicit path.
    requested: dict[Key, Path | None] = field(default_factory=dict)
    switches: set[tuple[Key, Key]] = field(default_factory=set)
    reasons: dict[Key, str] = field(default_factory=dict, init=False)
    auto_targets: dict[Key, Path] = field(default_factory=dict, init=False)
    new_folders: set[Path] = field(default_factory=set)
    preserve_tabs: set[Key] = field(default_factory=set)

    @property
    def entries(self):
        return self.graph.entries

    def destination(self, key):
        return self.auto_targets.get(key, self.requested.get(key, self.entries[key].path))

    def fork(self, key):
        current = self.entries[key].path
        return current is not None and self.destination(key) != current

    def follows(self, parent, child):
        return not self.fork(child) or (parent, child) in self.switches

    def save(self, key, target=None):
        """Explicit Save As always wins over requests from a parent."""
        self.requested[key] = Path(target).absolute() if target else self.entries[key].path
        if not self.fork(key):
            self.switches = {(a, b) for a, b in self.switches if b != key}
        self.evaluate()

    def redirect(self, parent, child, value=True):
        if child not in self.graph.children.get(parent, ()) or not self.fork(child):
            raise ValueError("Choose a new path for the linked document first.")
        if value:
            self.switches.add((parent, child))
        else:
            self.switches.discard((parent, child))
        self.evaluate()

    def reset(self, keys=None):
        if keys is None:
            self.requested.clear()
            self.switches.clear()
        else:
            for key in keys:
                self.requested.pop(key, None)
                self.switches = {(a, b) for a, b in self.switches if key not in (a, b)}
        self.evaluate()

    def action(self, key):
        if key in self.reasons:
            return "Save auto"
        if key in self.requested:
            return "Save As" if self.fork(key) or not self.entries[key].path and self.requested[key] else "Save"
        return "None"

    def evaluate(self):
        """Recompute from explicit choices, never accumulate obsolete automatic actions."""
        self.reasons.clear()
        self.auto_targets.clear()
        for parent, child in sorted(self.switches):
            if parent not in self.requested:
                self.reasons[parent] = "Redirect reference to " + str(self.destination(child))
        seen = set()

        def walk(parent):
            if parent in seen:
                return
            seen.add(parent)
            for child in self.graph.children.get(parent, ()):
                if not self.follows(parent, child):
                    continue
                doc = self.entries[child]
                if child not in self.requested and (not doc.path or doc.dirty):
                    self.reasons[child] = "Required by " + self.entries[parent].name
                walk(child)

        for root in list(self.requested) + list(self.reasons):
            walk(root)

        # A first save can take its directory from the analysis. Keep inferred
        # paths separate so changing or resetting Save As also updates the Part.
        # Save All may have already requested the Part with no path.
        for key in self.requested.keys() | self.reasons.keys():
            doc = self.entries[key]
            if doc.kind not in ("Part", "Product") or doc.path or self.requested.get(key) or doc.source is None:
                continue
            folders = {self.requested[parent].parent for parent in self.graph.parents.get(key, ())
                       if self.entries[parent].kind == "Sim" and self.requested.get(parent)}
            if len(folders) == 1 and Path(doc.name).name == doc.name and doc.name not in ("", ".", ".."):
                self.auto_targets[key] = folders.pop() / doc.name
                self.reasons[key] = f"Save the new {doc.kind} beside its Simulation."

    def all_modified(self):
        for key, doc in self.entries.items():
            if doc.tab is not None and (doc.dirty or not doc.path):
                self.requested[key] = doc.path
        self.evaluate()

    def order(self):
        return [key for key in self.graph.order(list(self.requested) + list(self.reasons))
                if self.action(key) != "None"]

    def propagate(self, root, *, flatten=False):
        """Fork reachable dependencies once, preserving links inside this subtree."""
        doc = self.entries[root]
        target = self.destination(root)
        if doc.kind == "Part" or not target or target == doc.path:
            raise ValueError("Choose Save As for a Product or Simulation first.")
        changes, switches = {}, set()
        for parent in self.graph.order([root]):
            for child in self.graph.children.get(parent, ()):
                item = self.entries[child]
                directory = target.parent
                if not flatten:
                    if item.path and doc.path and item.path.is_relative_to(doc.path.parent):
                        directory /= item.path.parent.relative_to(doc.path.parent)
                    elif item.path:
                        directory /= Path("External") / item.path.parent.name
                    else:
                        directory /= "Parts" if item.kind == "Part" else "Products"
                destination = directory / item.name
                if destination.name != item.name or item.name in (".", ".."):
                    raise ValueError("Invalid component name. Set a safe file name first.")
                if item.path and path_key(destination) == path_key(item.path):
                    raise ValueError(f"{item.name} would overwrite the source. Choose a different folder.")
                changes[child] = destination
                if item.path:
                    switches.add((parent, child))
        self.requested.update(changes)
        self.switches.update(switches)
        self.evaluate()

    def validate(self):
        """Check only selected documents and reachable dependencies. Never write."""
        order = self.order()
        if not order:
            raise ValueError("Select a document to save.")
        targets = {}
        protected = {path_key(d.path) for d in self.entries.values() if d.path}
        for key in self.graph.order(order):
            doc = self.entries[key]
            if doc.requires_relink:
                kind = self.entries[self.graph.children[key][0]].kind
                raise ValueError(f"{doc.name} needs its original {kind}. Use Relink first.")
            if doc.source is None:
                raise ValueError(f"{doc.name} is missing. Use Relink before saving its parent.")
            if doc.path and not self.fork(key) and doc.state in ("Missing", "Conflict"):
                raise ValueError(doc.problem or f"{doc.name} is missing. Use Relink or Save As.")
            if self.action(key) == "None":
                continue
            if doc.discarded:
                raise ValueError(f"Reopen {doc.name} before saving or copying it. The cached version differs from the saved document.")
            path = self.destination(key)
            if not path:
                if doc.kind in ("Part", "Product"):
                    for parent in self.graph.parents.get(key, ()):
                        owner = self.entries[parent]
                        if owner.kind == "Sim" and parent in self.requested and not self.destination(parent):
                            raise ValueError(f"Choose Save As for {owner.name} to save "
                                             f"{doc.name} in the same folder.")
                raise ValueError(f"Choose Save As for {doc.name}.")
            storage._check_path(path, doc.kind)
            if not path.stem.strip() or path.name.casefold() == ".wat" + doc.kind.lower() or samples.bundled(path):
                raise ValueError("Choose a valid file name outside the bundled samples.")
            ident = path_key(path)
            if ident in targets or ident in protected and path != doc.path:
                raise ValueError(f"{path} is already open, linked or selected twice. Choose another path.")
            targets[ident] = key
            if path.exists() and (not path.is_file() or not writable(path)):
                raise ValueError(f"{path.name} is read-only. Choose another path.")
            base = next(f for f in path.parents if f.exists())
            if not base.is_dir() or not writable(base):
                raise ValueError(f"Cannot write to {base}.")
            if doc.kind == "Sim":
                part, = self.graph.children[key]
                if not self.follows(key, part) and self.entries[part].dirty:
                    raise ValueError(f"Save the original {self.entries[part].kind} first or redirect the Simulation to the copy.")
        for folder in self.new_folders:
            if folder.exists() or folder.is_symlink():
                raise ValueError(f"{folder.name} already exists. Choose a new folder.")
        return order
