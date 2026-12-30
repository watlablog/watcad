"""Inert report annotations. Copies share immutable content, never a live CAD object."""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from hashlib import sha256
import json
import re
from uuid import UUID, uuid4

from ..pyscript.library import ROOT, ScriptLibrary, _name, _now, owners as script_owners


def owners(doc):
    anchors = script_owners(doc)
    if hasattr(doc, "bodies"):
        for kind, rows in (("feature", doc.features), ("sketch", doc.sketches),
                           ("geometry", doc.geometry_features)):
            anchors.update((kind, item["id"]) for item in rows)
    return anchors


def unique_id():
    return str(uuid4())


def _chunks(data):
    for offset in range(0, len(data), 1 << 20):
        yield data[offset:offset + (1 << 20)]


@dataclass(frozen=True)
class Blob:
    digest: str
    size: int
    loader: object = field(compare=False, repr=False)

    @classmethod
    def from_bytes(cls, data):
        if len(data) > 1 << 20:
            from .persistence import blob_from_bytes
            return blob_from_bytes(data)
        return cls(sha256(data).hexdigest(), len(data), partial(_chunks, bytes(data)))

    def chunks(self):
        return self.loader()

    def __len__(self):
        return self.size

    def __bytes__(self):
        data = b"".join(self.chunks())
        if len(data) != self.size or sha256(data).hexdigest() != self.digest:
            raise ValueError("Damaged embedded image.")
        return data


@dataclass(frozen=True)
class Asset:
    uid: str
    name: str
    mime: str
    width: int
    height: int
    created_at: str
    blob: Blob
    source: str = "Embedded"
    modified_at: str = ""


@dataclass(frozen=True)
class Capture:
    uid: str
    name: str
    settings: str
    fingerprint: str
    asset: str
    updated_at: str


@dataclass(frozen=True)
class Binding:
    alias: str
    kind: str
    target: str


@dataclass(frozen=True)
class Usage:
    uid: str
    asset: str
    inserted_at: str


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
    bindings: tuple[Binding, ...] = ()
    usages: tuple[Usage, ...] = ()


def _date(value):
    if len(value) > 64 or datetime.fromisoformat(value).tzinfo is None:
        raise ValueError("Invalid report timestamp.")


def _uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("Invalid report identifier.")


def expressions(source):
    from .render import expressions as parse
    return parse(source)


def _keys(source):
    return [expr[8:] for expr in expressions(source)
            if expr.startswith("asset://") and len(expr[8:].encode()) <= 256]


def usage_spans(source):
    """Identify the literal destinations used by the parser, including repeated IDs.

    A text search alone would include code examples, comments in equations and
    ordinary links. Label literal candidates in a single extra parse so that
    replacing the Nth usage never changes those lookalikes.
    """
    matches = {}
    prefix = unique_id() + "-"

    def label(match):
        key = prefix + str(len(matches))
        matches[key] = match.span()
        return "asset://" + key

    marked = re.sub(r"asset://[\w-]{1,256}", label, source)
    keys = _keys(source)
    marks = _keys(marked)
    if len(keys) != len(marks):
        return ((-1, -1),) * len(keys)
    points = []
    for key, tag in zip(keys, marks):
        start, end = matches.get(tag, (-1, -1))
        points.append((start, end) if source[start:end] == "asset://" + key else (-1, -1))
    return tuple(points)


def _retarget(source, targets):
    keys = _keys(source)
    if len(keys) != len(targets):
        raise ValueError("The image occurrences have changed.")
    if keys == targets:
        return source
    changes = {}
    for span, key, new in zip(usage_spans(source), keys, targets):
        if key != new:
            if span[0] < 0:
                raise ValueError("Use a literal asset:// ID for this image.")
            changes[span] = "asset://" + new
    pieces, pos = [], 0
    for (start, end), replacement in sorted(changes.items()):
        pieces.extend((source[pos:start], replacement))
        pos = end
    result = "".join((*pieces, source[pos:]))
    if _keys(result) != targets:
        raise ValueError("This destination is shared. Use a separate asset:// link here.")
    return result


def occurrences(source, previous=(), previous_source=None, *, suffix_length=None):
    """A repeated image has independent insertion dates, even after replacement."""
    keys = _keys(source)
    old = [u.asset for u in previous]
    if keys == old:
        return tuple(previous)
    # When a second use is inserted above a previous use, preserve the latter's
    # timestamp. The same rule applies when deleting one of several uses.
    kept = {}
    if previous_source and keys and old:
        counts, before = Counter(keys), Counter(old)
        if any(counts[k] != before[k] for k in counts.keys() & before.keys()):
            suffix = suffix_length
            if suffix is None:
                # Plain text edits do not record insertion positions. Prefer
                # appending when two identical occurrences are indistinguishable.
                suffix = 0
                if not (source.startswith(previous_source) or previous_source.startswith(source)):
                    while (suffix < min(len(source), len(previous_source))
                           and source[-1 - suffix] == previous_source[-1 - suffix]):
                        suffix += 1
            if suffix:
                for i, (start, _) in enumerate(usage_spans(source)):
                    j = i + len(old) - len(keys)
                    if start >= len(source) - suffix and 0 <= j < len(old) and keys[i] == old[j]:
                        kept[i] = previous[j]
    reserved = {u.uid for u in kept.values()}
    pool = defaultdict(deque)
    for use in previous:
        if use.uid not in reserved:
            pool[use.asset].append(use)
    result = []
    for i, key in enumerate(keys):
        if i in kept:
            result.append(kept[i])
        else:
            result.append(pool[key].popleft() if pool[key] else Usage(unique_id(), key, _now()))
    return tuple(result)


@dataclass
class Library:
    items: dict[str, Entry] = field(default_factory=dict)
    assets: dict[str, Asset] = field(default_factory=dict)
    captures: dict[str, Capture] = field(default_factory=dict)

    # Same ordered folder operations as Python Scripts, disjoint tree keys.
    _index = ScriptLibrary._index
    children = ScriptLibrary.children
    unique = ScriptLibrary.unique
    roots = ScriptLibrary.roots
    branch = ScriptLibrary.branch
    _renumber = ScriptLibrary._renumber
    remove = ScriptLibrary.remove
    rescue = ScriptLibrary.rescue

    def __bool__(self):
        return bool(self.items or self.assets or self.captures)

    def __deepcopy__(self, memo):
        return self.copy()

    def copy(self):
        return Library(self.items.copy(), self.assets.copy(), self.captures.copy())

    def _folder(self, uid):
        entry = self.items.get(uid)
        if not entry or entry.kind != "folder":
            raise ValueError("Choose a Markdown Documents folder.")
        return entry

    def move(self, ids, parent, before=None):
        ids = self.roots(ids)
        if parent[0] != "folder" and any(self.items[i].kind == "document" for i in ids):
            raise ValueError("Move reports into a Markdown Documents folder.")
        ScriptLibrary.move(self, ids, parent, before)

    def _add(self, parent, name, kind, **kwargs):
        if parent[0] == "folder":
            self._folder(parent[1])
        uid, now = unique_id(), _now()
        self.items[uid] = Entry(uid, kind, parent, len(self.children(parent)),
                                self.unique(parent, _name(name.strip())), created_at=now,
                                updated_at=now, **kwargs)
        return uid

    def add_folder(self, parent=ROOT, name="Markdown Documents", description=""):
        return self._add(parent, name, "folder", description=description)

    def add_document(self, folder_id, name, source="", description="", *, bindings=(), usages=None):
        return self._add(("folder", folder_id), name, "document", source=source, description=description,
                         bindings=tuple(bindings), usages=occurrences(source) if usages is None else tuple(usages))

    def attach_images(self, draft, assets):
        """Stage scratch images, including unused imports, without overwriting shared originals."""
        collisions = {key: unique_id() for key in self.assets.keys() & assets.keys()}
        uses = tuple(replace(use, uid=unique_id(), asset=collisions.get(use.asset, use.asset))
                     for use in draft.usages)
        source = _retarget(draft.source, [u.asset for u in uses]) if collisions else draft.source
        for key, asset in assets.items():
            uid = collisions.get(key, key)
            self.assets[uid] = replace(asset, uid=uid) if key != uid else asset
        return replace(draft, source=source, usages=uses)

    def edit(self, uid, **changes):
        old = self.items[uid]
        if "name" in changes:
            name = changes["name"] = _name(changes["name"].strip())
            if self.unique(old.parent, name, exclude=uid) != name:
                raise ValueError("This name is already in use.")
        if "source" in changes and "usages" not in changes:
            changes["usages"] = occurrences(changes["source"], old.usages, old.source)
        updated = replace(old, **changes)
        if old != updated:
            self.items[uid] = replace(updated, updated_at=_now(), revision=old.revision + 1)

    def _intern(self, data):
        digest = sha256(data).hexdigest()
        for a in self.assets.values():
            if a.blob.digest == digest:
                if data != bytes(a.blob):
                    raise ValueError("Conflicting image content.")
                return a.blob
        return Blob.from_bytes(data)

    def add_asset(self, name, mime, width, height, data, source="Embedded"):
        uid, now = unique_id(), _now()
        self.assets[uid] = Asset(uid, _name(name), mime, width, height, now, self._intern(data), source, now)
        return uid

    def replace_asset(self, uid, mime, width, height, data):
        if any(c.asset == uid for c in self.captures.values()):
            raise ValueError("Update this Capture View from its source.")
        self.assets[uid] = replace(self.assets[uid], mime=mime, width=width, height=height,
                                   modified_at=_now(), blob=self._intern(data))

    def remove_asset(self, uid):
        if (any(c.asset == uid for c in self.captures.values())
                or any(u.asset == uid for e in self.items.values() for u in e.usages)):
            raise ValueError("This image is still in use.")
        del self.assets[uid]

    def replace_usage(self, doc_uid, usage_uid, new_asset_uid):
        e = self.items[doc_uid]
        i = next((i for i, u in enumerate(e.usages) if u.uid == usage_uid), None)
        if i is None or new_asset_uid not in self.assets:
            raise ValueError("The image occurrence has changed.")
        uses = list(e.usages)
        uses[i] = replace(uses[i], asset=new_asset_uid)
        source = _retarget(e.source, [u.asset for u in uses])
        self.edit(doc_uid, source=source, usages=tuple(uses))

    def subset(self, anchors):
        rows = {e.uid: e for e in self.branch([e.uid for e in self.items.values() if e.parent in anchors])}
        needed = {u.asset for e in rows.values() for u in e.usages}
        return Library(rows, {k: a for k, a in self.assets.items() if k in needed})

    def paste(self, other, ids, parent, *, same=False, scripts=None):
        mapped, assets, added = {}, {}, []
        for item in list(other.branch(ids)):
            destination = mapped.get(item.parent, parent)
            if item.kind == "folder":
                uid = self.add_folder(destination, item.name, item.description)
                mapped["folder", item.uid] = ("folder", uid)
            else:
                source, usages, links = item.source, [], []
                for link in item.bindings:
                    target = (scripts or {}).get(link.target) if link.kind == "script" else None
                    links.append(replace(link, target=target or (link.target if same else "")))
                for use in item.usages:
                    key = use.asset
                    if key not in assets and key in other.assets:
                        if same and key in self.assets:
                            assets[key] = key
                        else:
                            new = assets[key] = unique_id()
                            self.assets[new] = replace(other.assets[key], uid=new)
                    usages.append(Usage(unique_id(), assets.get(key, key), _now()))
                source = _retarget(source, [u.asset for u in usages])
                uid = self.add_document(destination[1], item.name, source, item.description,
                                        bindings=links, usages=usages)
            if item.parent not in mapped:
                added.append(uid)
        return added

    def import_from(self, other, mapping, *, scripts=None, same=False):
        for src, dst in mapping.items():
            self.paste(other, [e.uid for e in other.children(src)], dst, same=same, scripts=scripts)

    def validate(self, valid=None):
        if len(self.items) + len(self.assets) + len(self.captures) > 100000:
            raise ValueError("Too many report objects.")
        total, seen = 0, set()
        for group in (self.items, self.assets, self.captures):
            for uid, obj in group.items():
                _uuid(uid)
                _name(obj.name)
                if uid != obj.uid or uid in seen:
                    raise ValueError("Duplicate or mismatched report ID.")
                seen.add(uid)
        for e in self.items.values():
            _date(e.created_at)
            _date(e.updated_at)
            total += len(e.source.encode()) + len(e.description.encode())
            if (total > 64 << 20 or len(e.source.encode()) > 8 << 20 or len(e.description.encode()) > 16384
                    or "\0" in e.source + e.description or type(e.revision) is not int or e.revision < 1
                    or e.kind not in ("folder", "document") or type(e.position) is not int
                    or e.kind == "document" and e.parent[0] != "folder"
                    or e.kind == "folder" and (e.source or e.bindings or e.usages)):
                raise ValueError("Invalid or oversized Markdown document.")
            parent, visited = e.parent, {e.uid}
            while parent[0] == "folder":
                if parent[1] in visited or len(visited) > 64:
                    raise ValueError("Invalid Markdown folder nesting.")
                visited.add(parent[1])
                parent = self._folder(parent[1]).parent
            if valid is not None and parent not in valid:
                raise ValueError("Unknown Markdown Documents location.")
            aliases = set()
            for b in e.bindings:
                if (b.kind not in ("capture", "script") or not b.alias.isidentifier()
                        or len(b.alias) > 128 or b.alias in aliases):
                    raise ValueError("Invalid or duplicate report alias.")
                if b.target:
                    _uuid(b.target)
                aliases.add(b.alias)
            for u in e.usages:
                _uuid(u.uid)
                _date(u.inserted_at)
                if u.uid in seen or len(u.asset.encode()) > 256:
                    raise ValueError("Invalid embedded image usage.")
                seen.add(u.uid)
            if [u.asset for u in e.usages] != _keys(e.source):
                raise ValueError("Image usage records do not match the report.")
        for rows in self._index().values():
            if (any(e.position != i for i,e in enumerate(rows))
                    or len({e.name.casefold() for e in rows}) != len(rows)):
                raise ValueError("Invalid Markdown order or duplicate name.")
        for a in self.assets.values():
            _date(a.created_at)
            if a.modified_at:
                _date(a.modified_at)
            if (a.mime not in ("image/png", "image/jpeg") or not 0 < a.width <= 16384
                    or not 0 < a.height <= 16384 or a.width * a.height > 40 << 20
                    or not 0 < a.blob.size <= 128 << 20 or not re.fullmatch("[a-f0-9]{64}", a.blob.digest)
                    or len(a.source.encode()) > 512):
                raise ValueError("Invalid embedded image metadata.")
        for c in self.captures.values():
            _date(c.updated_at)
            _uuid(c.asset)
            if (len(c.settings.encode()) > 1 << 20 or not isinstance(json.loads(c.settings), dict)
                    or len(c.fingerprint) > 128):
                raise ValueError("Invalid Capture View.")
