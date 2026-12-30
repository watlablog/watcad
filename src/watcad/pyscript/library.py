"""Inert, ordered annotations shared by Part, Product and Simulation documents."""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from uuid import UUID, uuid4

from . import persistence, records
from .records import Reference, SavedResult
from .security import MAX_SOURCE_BYTES

ROOT = ("root", None)
_MAX_ENTRIES = 10000
_MAX_DEPTH = 64
_MAX_BYTES = 64 * 1024 * 1024
_UNCHANGED = object()


def owners(doc):
    """Local display anchors only. References into linked files are never followed."""
    anchors = {ROOT}
    if hasattr(doc, "bodies"):
        anchors.update(("body", b["id"]) for b in doc.bodies)
        anchors.update(("group", g["id"]) for g in doc.geometry_groups)
    elif hasattr(doc, "nodes"):
        anchors.update(("node", n["id"]) for n in doc.nodes)
    else:
        anchors.update(("spec", m["id"]) for m in doc.specs)
        anchors.update((kind, c["id"]) for c in doc.cases for kind in ("case", "results"))
    return anchors


def _now():
    return datetime.now(UTC).isoformat()


def _check_text(value, limit):
    if not isinstance(value, str) or "\0" in value or len(value.encode()) > limit:
        raise ValueError(f"Invalid Python script text. Limit: {limit:,} UTF-8 bytes.")


def _name(value):
    _check_text(value, 512)
    if not value.strip() or value != value.strip() or not value.isprintable():
        raise ValueError("Enter a non-empty, single-line name.")
    return value


def _digest(source):
    _check_text(source, MAX_SOURCE_BYTES)
    return sha256(source.encode()).hexdigest()


def _text_bytes(entry):
    return sum(len(s.encode()) for s in (entry.name, entry.description, entry.source))


@dataclass(frozen=True)
class Entry:
    uid: str
    kind: str
    parent: tuple
    position: int
    name: str
    description: str = ""
    source: str = ""
    revision: int = 1
    created_at: str = ""
    updated_at: str = ""
    digest: str = ""
    references: tuple[Reference, ...] = ()
    keep_results: bool = False
    result: SavedResult | None = None


@dataclass
class ScriptLibrary:
    items: dict[str, Entry] = field(default_factory=dict)

    def __bool__(self):
        return bool(self.items)

    @property
    def extended(self):
        """Use the previous file format for scripts containing only code."""
        return any(e.references or e.keep_results for e in self.items.values())

    def __deepcopy__(self, memo):
        # Strings and immutable entries may be shared across undo states.
        return self.copy()

    def copy(self):
        return ScriptLibrary(self.items.copy())

    def children(self, parent):
        return sorted((e for e in self.items.values() if e.parent == parent), key=lambda e: e.position)

    def _folder(self, uid):
        if uid not in self.items or self.items[uid].kind != "folder":
            raise ValueError("Choose an existing Python Scripts folder.")
        return self.items[uid]

    def unique(self, parent, name, *, exclude=None):
        used = {e.name.casefold() for e in self.children(parent) if e.uid != exclude}
        if name.casefold() not in used:
            return name
        i = 2
        while True:
            suffix = f" ({i})"
            base = name.encode()[:512-len(suffix)].decode(errors="ignore").rstrip()
            candidate = base + suffix
            if candidate.casefold() not in used:
                return candidate
            i += 1

    def _add(self, kind, parent, name, source="", description="", *,
             references=(), keep_results=False, result=None):
        if parent[0] == "folder":
            self._folder(parent[1])
        if kind == "script" and parent[0] != "folder":
            raise ValueError("A Python script needs a folder.")
        _check_text(description, 16384)
        name = self.unique(parent, _name(name.strip()))
        uid, now = str(uuid4()), _now()
        entry = Entry(uid, kind, parent, len(self.children(parent)), name, description,
                      source, 1, now, now, _digest(source) if kind == "script" else "",
                      references, keep_results, result)
        persistence.validate(entry)
        self.items[uid] = entry
        return uid

    def add_folder(self, parent=ROOT, name="Python Scripts"):
        return self._add("folder", parent, name)

    def add_script(self, folder_id, name, source, description="", *,
                   references=(), keep_results=False, result=None):
        return self._add("script", ("folder", folder_id), name, source, description,
                         references=references, keep_results=keep_results, result=result)

    def edit(self, uid, *, name=None, source=None, description=None, references=None,
             keep_results=None, result=_UNCHANGED):
        old = self.items[uid]
        new = old
        if name is not None:
            name = _name(name.strip())
            if name != self.unique(old.parent, name, exclude=uid):
                raise ValueError("This name is already in use in this folder.")
            new = replace(new, name=name)
        if description is not None:
            _check_text(description, 16384)
            new = replace(new, description=description)
        if source is not None and source != old.source:
            if old.kind != "script":
                raise ValueError("A folder cannot contain source text.")
            new = replace(new, source=source, digest=_digest(source))
        if references is not None:
            new = replace(new, references=references)
        if keep_results is not None:
            new = replace(new, keep_results=keep_results, result=new.result if keep_results else None)
        if result is not _UNCHANGED:
            new = replace(new, result=result)
        if new.source != old.source or new.references != old.references:
            new = replace(new, revision=old.revision + 1)
        persistence.validate(new)
        if new != old:
            self.items[uid] = replace(new, updated_at=_now())

    def roots(self, ids):
        selected = set(ids)
        result = []
        for uid in dict.fromkeys(ids):
            parent = self.items[uid].parent
            while parent[0] == "folder" and parent[1] not in selected:
                parent = self._folder(parent[1]).parent
            if parent[0] != "folder":
                result.append(uid)
        return result

    def _index(self):
        index = defaultdict(list)
        for entry in self.items.values():
            index[entry.parent].append(entry)
        for children in index.values():
            children.sort(key=lambda e: e.position)
        return index

    def branch(self, ids):
        index = self._index()
        stack = self.roots(ids)[::-1]
        while stack:
            uid = stack.pop()
            yield self.items[uid]
            stack.extend(e.uid for e in reversed(index["folder", uid]))

    def _renumber(self, parents):
        for parent, children in self._index().items():
            if parent in parents:
                for i, e in enumerate(children):
                    if e.position != i:
                        self.items[e.uid] = replace(e, position=i)

    def remove(self, ids):
        removed = list(self.branch(ids))
        for entry in removed:
            del self.items[entry.uid]
        self._renumber({e.parent for e in removed})

    def move(self, ids, parent, before=None):
        ids = self.roots(ids)
        target = parent
        while target[0] == "folder":
            if target[1] in ids:
                raise ValueError("Cannot move a folder inside itself or its descendants.")
            target = self._folder(target[1]).parent
        if parent[0] != "folder" and any(self.items[i].kind == "script" for i in ids):
            raise ValueError("Drop scripts into a Python Scripts folder.")
        siblings = [e.uid for e in self.children(parent) if e.uid not in ids]
        if before is not None and before not in siblings:
            raise ValueError("Choose a gap between other items.")
        pos = len(siblings) if before is None else siblings.index(before)
        siblings[pos:pos] = ids
        previous = {self.items[i].parent for i in ids}
        for i in ids:
            old = self.items[i]
            if old.parent != parent:
                self.items[i] = replace(old, parent=parent, name=self.unique(parent, old.name))
        for i, uid in enumerate(siblings):
            self.items[uid] = replace(self.items[uid], position=i)
        self._renumber(previous - {parent})

    def rescue(self, valid):
        orphaned = [e.uid for e in self.items.values() if e.parent[0] != "folder" and e.parent not in valid]
        if orphaned:
            self.move(orphaned, ROOT)

    def subset(self, anchors):
        roots = [e.uid for e in self.items.values() if e.parent in anchors]
        return ScriptLibrary({e.uid: e for e in self.branch(roots)})

    def paste(self, entries, parent, *, remap=None, ids=None):
        """Copy a preordered forest from the in-app clipboard. No trust is transferred."""
        mapping, added = {}, []
        for entry in entries:
            folder = mapping.get(entry.parent)
            destination = ("folder", folder) if folder else parent
            refs = tuple(map(remap, entry.references)) if remap else entry.references
            uid = self._add(entry.kind, destination, entry.name, entry.source, entry.description,
                            references=refs, keep_results=entry.keep_results)
            if ids is not None:
                ids[entry.uid] = uid
            if entry.kind == "folder":
                mapping["folder", entry.uid] = uid
            if not folder:
                added.append(uid)
        return added

    def import_from(self, other_library, mapping, *, remap=None, ids=None):
        if other_library:
            if remap is None:
                keys = {f"{s}:{i}": f"{d}:{j}" for (s, i), (d, j) in mapping.items()}
                remap = partial(records.remap, mapping=keys)
            for src, dst in mapping.items():
                roots = [e.uid for e in other_library.children(src)]
                if roots:
                    self.paste(other_library.branch(roots), dst, remap=remap, ids=ids)

    def validate(self, valid=None):
        total = 0
        budget = persistence.Budget()
        if len(self.items) > _MAX_ENTRIES:
            raise ValueError("Too many Python script entries.")
        for uid, e in self.items.items():
            if not isinstance(uid, str) or str(UUID(uid)) != uid or e.uid != uid:
                raise ValueError("Invalid Python script ID.")
            if (e.kind not in ("folder", "script") or type(e.position) is not int
                    or type(e.revision) is not int or not 1 <= e.revision < 2**63):
                raise ValueError("Invalid Python script attributes.")
            _name(e.name)
            _check_text(e.description, 16384)
            _check_text(e.source, MAX_SOURCE_BYTES)
            total += _text_bytes(e)
            if total > _MAX_BYTES:
                raise ValueError("The Python Scripts collection is too large.")
            persistence.validate(e, budget)
            for stamp in (e.created_at, e.updated_at):
                if not isinstance(stamp, str) or len(stamp) > 64 or datetime.fromisoformat(stamp).tzinfo is None:
                    raise ValueError("Invalid Python script date.")
            if e.kind == "script":
                if e.parent[0] != "folder" or e.digest != _digest(e.source):
                    raise ValueError("Invalid Python script parent or source checksum.")
            elif e.source or e.digest or e.revision != 1:
                raise ValueError("Invalid Python Scripts folder.")
            parent = e.parent
            seen = {uid}
            while parent[0] == "folder":
                if parent[1] in seen or len(seen) > _MAX_DEPTH:
                    raise ValueError("Invalid nesting of Python Scripts folders.")
                seen.add(parent[1])
                parent = self._folder(parent[1]).parent
            if valid is not None and parent not in valid:
                raise ValueError("Unknown Python Scripts location.")
        for children in self._index().values():
            if (any(e.position != i for i, e in enumerate(children))
                    or len({e.name.casefold() for e in children}) != len(children)):
                raise ValueError("Invalid Python Scripts order or duplicate name.")


# STRICT ANY preserves Part integer IDs, Product / Simulation UUIDs and a NULL root.
_FOLDERS = (
    "CREATE TABLE python_folders (uid TEXT PRIMARY KEY, parent_kind TEXT NOT NULL, parent_id ANY, "
    "position INTEGER NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, "
    "created_at TEXT NOT NULL, updated_at TEXT NOT NULL) STRICT"
)
_SCRIPTS = (
    "CREATE TABLE python_scripts (uid TEXT PRIMARY KEY, folder_id TEXT NOT NULL REFERENCES python_folders(uid), "
    "position INTEGER NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, source TEXT NOT NULL, "
    "revision INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, digest TEXT NOT NULL"
)
LEGACY_SCHEMA = (_FOLDERS, _SCRIPTS + ") STRICT")
SCHEMA = (
    _FOLDERS,
    _SCRIPTS + ", keep_results INTEGER NOT NULL CHECK(keep_results IN (0,1)), "
    "ref_count INTEGER NOT NULL, has_result INTEGER NOT NULL CHECK(has_result IN (0,1))) STRICT",
    *persistence.SCHEMA,
)


def write(db, scripts, *, extended=True):
    scripts.validate()
    if not extended and scripts.extended:
        raise ValueError("This document needs the current Python Scripts format.")
    for e in scripts.items.values():
        if e.kind == "folder":
            db.execute("INSERT INTO python_folders VALUES (?,?,?,?,?,?,?,?)",
                       (e.uid, *e.parent, e.position, e.name, e.description, e.created_at, e.updated_at))
    for e in scripts.items.values():
        if e.kind == "script":
            row = (e.uid, e.parent[1], e.position, e.name, e.description, e.source, e.revision,
                   e.created_at, e.updated_at, e.digest)
            if extended:
                db.execute("INSERT INTO python_scripts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (*row, e.keep_results, len(e.references), e.result is not None))
                persistence.write(db, e)
            else:
                db.execute("INSERT INTO python_scripts VALUES (?,?,?,?,?,?,?,?,?,?)", row)


def read(db, *, extended=True):
    library = ScriptLibrary()
    size = 0
    budget = persistence.Budget()
    if extended and db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Orphaned Python script data.")
    for kind, table in (("folder", "python_folders"), ("script", "python_scripts")):
        for row in db.execute(f"SELECT * FROM {table}"):
            uid = row[0]
            if uid in library.items or len(library.items) >= _MAX_ENTRIES:
                raise ValueError("Duplicate ID or excessive Python script data.")
            if kind == "folder":
                _, p, key, pos, name, description, created, updated = row
                if (type(key) not in (int, str, type(None)) or len(p) > 32
                        or isinstance(key, str) and len(key) > 128):
                    raise ValueError("Invalid Python Scripts anchor.")
                e = Entry(uid, kind, (p, key), pos, name, description, created_at=created, updated_at=updated)
            else:
                extras = persistence.read(db, uid, budget, *row[10:]) if extended else ()
                e = Entry(uid, kind, ("folder", row[1]), *row[2:10], *extras)
            if (len(uid) != 36 or len(e.digest) > 64 or len(e.created_at) > 64 or len(e.updated_at) > 64
                    or e.kind == "script" and len(e.parent[1]) != 36):
                raise ValueError("Invalid Python script metadata.")
            size += _text_bytes(e)
            if size > _MAX_BYTES:
                raise ValueError("The Python Scripts collection is too large.")
            library.items[uid] = e
    library.validate()
    return library
