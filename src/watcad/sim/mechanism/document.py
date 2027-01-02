"""Product-linked Simulation document. Only the Simulation owns the mechanisms."""
from copy import copy, deepcopy
from uuid import UUID, uuid4

from ...pyscript import records
from ...pyscript.library import ROOT, owners
from ...video import persistence as cameras
from .session import MechanismSession


def reconcile(state, copied=None):
    """Treat case annotations as part of the same duplication or deletion step."""
    anchors = {ROOT} | {(kind, uid) for uid in state.studies for kind in ("case", "results")}
    if copied:
        old, new = copied
        mapping = {(k, old): (k, new) for k in ("case", "results")}
        keys = {f"{k}:{old}": f"{k}:{new}" for k in ("case", "results")}
        scripts = {}
        state.scripts.import_from(state.scripts.subset(set(mapping)), mapping, ids=scripts,
                                  remap=lambda ref: records.remap(ref, keys))
        state.reports.import_from(state.reports.subset(set(mapping)), mapping, scripts=scripts, same=True)
    for library in (state.scripts, state.reports):
        library.rescue(anchors)
        library.validate(anchors)


def product_info(history):
    return dict(kind="Product", document_id=history.session.document_id,
                model_revision=history.session.model_revision, name=history.document.name)


def validate_source(source):
    if (set(source) != {"kind", "document_id", "model_revision", "name"}
            or source["kind"] != "Product" or not isinstance(source["name"], str)
            or not source["name"].strip() or "\0" in source["name"]):
        raise ValueError("Invalid kinematics reference Product.")
    UUID(source["document_id"])
    UUID(source["model_revision"])


class MotionDocument:
    is_motion = True
    specs = ()

    def __init__(self, source, session):
        validate_source(source)
        self.document_id = str(uuid4())
        self.path = self.stamp = self.save_revision = None
        self.view = {}
        self.session = session
        self.source = source
        self.missing = self.relinked = False

    @classmethod
    def create(cls, history, source):
        if source.document_id != history.session.document_id:
            raise ValueError("Choose the Product used to define this mechanism.")
        return cls(product_info(history), MechanismSession(source))

    @property
    def cases(self):
        return [dict(id=c.id, name=c.name) for c in self.session.studies.values()]

    @property
    def scripts(self):
        return self.session.scripts

    @property
    def reports(self):
        return self.session.reports

    @property
    def camera_paths(self):
        return self.session.camera_paths

    @property
    def dirty(self):
        return self.relinked or self.session.dirty

    def mark_saved(self):
        self.relinked = False
        self.session.mark_saved()

    def bind(self, source, *, relink=False):
        if source and source.document_id != self.source["document_id"]:
            raise ValueError("Choose the original Product. The document IDs do not match.")
        self.session.refresh(source)
        self.relinked |= relink

    def _commit(self, name, library):
        library.validate(owners(self))
        if library == getattr(self, name):
            return False
        with self.session._edit() as state:
            setattr(state, name, library.copy())
        return True

    def commit_scripts(self, scripts):
        return self._commit("scripts", scripts)

    def commit_reports(self, reports, label=""):
        return self._commit("reports", reports)

    def commit_camera_paths(self, paths):
        cameras.validate(paths, "motion")
        if paths == self.camera_paths:
            return False
        with self.session._edit() as state:
            state.camera_paths = paths
        return True

    def scripts_only_step(self, redo=False):
        stack = self.session._redo if redo else self.session._undo
        return bool(stack and stack[-1].key()[:3] == self.session._state.key()[:3])

    def undo(self):
        return self.session.undo()

    def redo(self):
        return self.session.redo()

    def staged(self, original, target, source, previous, camera, *, occurrences=None):
        """Move only verified occurrences across an explicit Save As boundary."""
        if original.session.document_id != self.source["document_id"] or self.missing:
            raise ValueError("Relink the original Product before saving.")
        doc = copy(self)
        doc.view = deepcopy(self.view)
        if camera:
            doc.view["camera"] = deepcopy(camera)
        doc.session = self.session.detached()
        doc.source = product_info(target)
        if previous is None:
            doc.bind(source)
        else:
            from .codec import remap
            doc.session.refresh(previous)
            routes = {(o.node, o.path): uid for uid, o in source.occurrences.items()}
            if routes.keys() != {(o.node, o.path) for o in previous.occurrences.values()}:
                raise ValueError("Product placements changed. Update the assembly before Save As.")
            mapping = {uid: routes[o.node, o.path] for uid, o in previous.occurrences.items()}
            doc.session = remap(doc.session, source, mapping)
            ids = {previous.document_id: source.document_id}
            for state in [doc.session._state, *doc.session._undo, *doc.session._redo]:
                library = records.redirect(state.scripts, ids)
                state.scripts = records.redirect(library, occurrences=occurrences)
        return doc
