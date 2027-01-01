"""Stage an entire save plan on each destination volume before publishing any file."""

from contextlib import ExitStack, suppress
from copy import copy, deepcopy
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from . import partfile, productfile, session, storage
from .productlinks import Reference, external_nodes, link_key
from .pyscript import records


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _inspect(path, kind):
    if kind == "Part":
        return storage.inspect_path(path)
    if kind == "Product":
        return productfile.inspect_path(path)
    from .sim.pair import inspect_sim
    return inspect_sim(path)


def find_conflicts(plan):
    """Digest checks run on the file worker, never from a Qt cell paint callback."""
    for doc in plan.entries.values():
        if doc.path and doc.source is not None and doc.path.is_file():
            try:
                storage._check_path(doc.path, doc.kind)
                if not doc.stamp or digest(doc.path) != doc.stamp.digest:
                    doc.problem = f"{doc.name} changed outside WATCAD. Choose Save As or reopen it."
            except (OSError, ValueError) as exc:
                doc.problem = str(exc)
    return plan


def _verify_sources(plan, order):
    for key in plan.graph.order(order):
        doc = plan.entries[key]
        if not doc.path:
            continue
        # Save As can rescue a document after an external modification. An
        # unchanged link in a parent must still resolve to the expected source.
        if plan.fork(key) and all(plan.follows(parent, key) or parent not in order
                                  for parent in plan.graph.parents.get(key, ())):
            continue
        storage._check_path(doc.path, doc.kind)
        if not doc.stamp or not doc.path.is_file() or digest(doc.path) != doc.stamp.digest:
            raise storage.StorageError(f"{doc.name} changed outside WATCAD. Choose Save As or reopen it.")


def inspect_plan(plan):
    """Return exact destination stamps for the Replace confirmation."""
    order = plan.validate()
    _verify_sources(plan, order)
    expected = {}
    for key in order:
        doc = plan.entries[key]
        target = plan.destination(key)
        expected[key] = doc.stamp if target == doc.path else _inspect(target, doc.kind)
    return expected


@dataclass
class Prepared:
    path: Path
    stamp: storage.FileStamp
    record: dict
    links: dict
    history: object = None
    notices: tuple = ()
    routes: dict = field(default_factory=dict)

    @property
    def identity(self):
        return self.stamp.document_id, str(self.path)


def _stage(path, stack, retained=None):
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".watcad-", suffix=path.suffix)
    os.close(fd)
    name = Path(temp)
    name.unlink()

    @stack.callback
    def cleanup():
        if retained is None or name not in retained:
            name.unlink(missing_ok=True)

    return name


def _part_view(history):
    # A Product may retain an unsaved source after its original tab has closed.
    return dict(active_body=history.active_body_id, hidden_bodies=sorted(history.hidden_bodies),
                hidden_planes=sorted(history.hidden_planes), hidden_geometry=sorted(history.hidden_geometry),
                visible_sketches=[], style="edges", position=[0, 0, 200], focal_point=[0, 0, 0],
                up=[0, 1, 0], parallel_scale=100, rotation_center=[0, 0, 0])


def redirect_product(doc, links, children=None):
    """Rebind only explicitly followed links, including references into child Products."""
    routes = {}
    for node in external_nodes(doc):
        key = link_key(node)
        if key in links:
            nested = children.get(key, {}) if children else {}
            node["document_id"], node["path"] = links[key]
            if node["document_id"] != key[0] or nested:
                routes[node["id"], key[0]] = node["document_id"], nested
    doc.scripts = records.redirect(doc.scripts, occurrences=routes)
    return routes


def _motion_source(plan, root, staged):
    """Resolve one generation from the save graph without changing live catalogs.

    Staged filenames need not exist yet. Only follow a staged ID on a path
    explicitly redirected by the plan, including nested external Products.
    """
    from .productlinks import Catalog
    from .sim.mechanism.product import ProductSource

    catalog = Catalog()
    for key in plan.graph.order([root]):
        item = plan.entries[key]
        if item.discarded:
            raise ValueError(f"Reopen {item.name} and Update the Product before saving the analysis.")
        catalog.register(Reference.capture(item.source))
        if key in staged:
            catalog.register(Reference.capture(staged[key].history))
    h = staged[root].history if root in staged else plan.entries[root].source
    product = h.draft()
    return ProductSource(product, catalog.resolve(product, h.session.document_id), h.session.document_id)


def _prepare(plan, key, temp, prepared):
    item = plan.entries[key]
    path = plan.destination(key)
    children = plan.graph.children.get(key, ())
    links = {child: prepared[child].identity for child in children
             if child in prepared and plan.follows(key, child)}
    if item.kind == "Sim":
        from .sim import pair
        child, = children
        source = plan.entries[child]
        history = source.source
        if child in links:
            history = prepared[child].history
        if getattr(item.source, "is_motion", False):
            current = _motion_source(plan, child, prepared if child in links else {})
            changed = child in links and (child[0] != current.document_id or prepared[child].routes)
            previous = _motion_source(plan, child, {}) if changed else None
            doc = item.source.staged(source.source, history, current, previous,
                                     (item.view or {}).get("camera"),
                                     occurrences=prepared[child].routes if changed else None)
            uid = item.source.document_id if item.path == path else str(uuid4())
            stamp = pair.stage_sim(temp, doc, history.session.path, doc.source, uid)
            return Prepared(path, stamp, doc.source, links, doc, tuple(doc.session.errors.values()))
        # Update a detached definition so Cancel / failed writes do not clear
        # diagnostics or modify the user's current reference and view.
        doc = copy(item.source)
        doc.source, doc.view, doc.errors = doc.source.copy(), deepcopy(doc.view), doc.errors.copy()
        doc.mesh_errors = doc.mesh_errors.copy()
        if child in links:
            doc.redirect_script_source(history.session.document_id)
        notices = doc.bind(history, relink=history.session.document_id != doc.source["document_id"])
        if item.view:
            doc.view["camera"] = {k: item.view[k] for k in (
                "position", "focal_point", "up", "parallel_scale", "rotation_center")}
        uid = item.source.document_id if item.path == path else str(uuid4())
        stamp = pair.stage_sim(temp, doc, history.session.path, doc.source, uid)
        return Prepared(path, stamp, doc.source, links, doc, tuple(notices))

    history = Reference.capture(item.source).history
    routes = {}
    if item.kind == "Part":
        record = partfile.prepare_candidate(history, path, item.view or _part_view(history))
        stamp = storage.write_part(temp, record, None)
        session.mark_saved(history, path, record, stamp)
    else:
        routes = redirect_product(history.document, links, {c: prepared[c].routes for c in links})
        record = productfile.prepare_candidate(history, path, item.view)
        stamp = productfile.write_product(temp, record)
        productfile.mark_saved(history, path, record, stamp)
    return Prepared(path, stamp, record, links, history, routes=routes)


def _mkdir(path, created):
    if path.is_dir():
        return
    if not path.parent.is_dir():
        _mkdir(path.parent, created)
    path.mkdir()
    created.append(path)


def _rollback(published, retained):
    failures = []
    for result, backup in reversed(published):
        path = result.path
        try:
            with storage._publication_lock(path):
                if path.is_symlink() or digest(path) != result.stamp.digest:
                    raise OSError("Changed during rollback")
                if backup:
                    os.replace(backup, path)
                else:
                    path.unlink()
        except (OSError, storage.StorageError):
            if backup and backup.exists():
                # Even if further writes to the directory fail, keep the
                # original inode available after ExitStack unwinds.
                retained.add(backup)
                failures.append(f"Restore {path} from {backup}.")
            else:
                failures.append(f"Check the new file {path}.")
    if failures:
        raise RuntimeError("Rollback incomplete. " + " ".join(failures))


def execute(plan, expected):
    """Never commit session changes here. The GUI binds only the complete result."""
    order = plan.validate()
    _verify_sources(plan, order)
    created, published, retained = [], [], set()
    prepared, staged, backups = {}, {}, {}
    try:
        with ExitStack() as stack:
            for key in order:
                target = plan.destination(key)
                _mkdir(target.parent, created)
                staged[key] = _stage(target, stack)
                prepared[key] = _prepare(plan, key, staged[key], prepared)
                if expected[key]:
                    backup = backups[key] = _stage(target, stack, retained)
                    os.link(target, backup)
                    if digest(backup) != expected[key].digest:
                        raise storage.StorageError(f"{target.name} changed outside WATCAD. Choose Save As.")
            # Check again after the potentially long compression of result arrays.
            _verify_sources(plan, order)
            try:
                for key in order:
                    result = prepared[key]
                    storage._publish(staged[key], result.path, expected[key], plan.entries[key].kind)
                    published.append((result, backups.get(key)))
            except Exception:
                _rollback(published, retained)
                raise
    except Exception:
        for folder in reversed(created):
            with suppress(OSError):
                folder.rmdir()  # never remove files another process may have put there
        raise
    return prepared
