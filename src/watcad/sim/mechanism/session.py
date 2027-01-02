"""Product-based Simulation editing, independent of the GUI and assembly solver.

Each transaction works on detached containers. Body, joint and marker records
are immutable, so the history can share them. Large results live outside Undo.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import copy, deepcopy
from dataclasses import dataclass, field
from types import MappingProxyType
from weakref import WeakSet, ref

from ...pyscript.library import ScriptLibrary
from ...reports.library import Library as ReportLibrary
from .cases import KinematicsStudy
from .model import MechanismModel, MissingReferenceError, _find


def _next(records, prefix):
    names = {obj.name for obj in records.values()}
    return next(f"{prefix}.{n}" for n in range(1, len(names) + 2) if f"{prefix}.{n}" not in names)


def _model(original):
    model = copy(original)
    model._undo, model._redo, model._studies = [], [], WeakSet()
    return model


def _study(original, model):
    study = copy(original)
    study._undo, study._redo = [], []
    study.last_result = study._result_key = study.last_error = study._error_key = None
    # Only the copy registers with the copied model's list of affected cases.
    study._apply({"model": model})
    return study


@dataclass
class _Definitions:
    models: dict = field(default_factory=dict)
    studies: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)
    active_id: str | None = None
    scripts: ScriptLibrary = field(default_factory=ScriptLibrary)
    reports: ReportLibrary = field(default_factory=ReportLibrary)
    camera_paths: tuple = ()

    def clone(self):
        models = {k: _model(m) for k, m in self.models.items()}
        studies = {k: _study(s, models[s.mechanism_id]) for k, s in self.studies.items()}
        return _Definitions(models, studies, {k: dict(v) for k, v in self.links.items()}, self.active_id,
                            self.scripts.copy(), self.reports.copy(), deepcopy(self.camera_paths))

    def key(self):
        # Selection is a view property, not a document edit.
        return ([(m.id, m.version) for m in self.models.values()],
                [(s.id, s.version) for s in self.studies.values()], self.links,
                self.scripts, self.reports, self.camera_paths)

    def validate(self):
        for records in (self.models, self.studies):
            if len({item.name for item in records.values()}) != len(records):
                raise ValueError("Choose a unique name for the mechanism or study.")
        for s in self.studies.values():
            if self.models.get(s.mechanism_id) is not s.model:
                raise MissingReferenceError("Select a mechanism in this Simulation.")
        for model in self.models.values():
            model.validate()
            self.links[model.id] = {uid: pick for uid, pick in self.links[model.id].items()
                                    if uid in model.markers}

    def add_model(self, model):
        if model is None:
            model = MechanismModel(_next(self.models, "Mechanism"))
        else:
            model = _model(model)
            if model.id in self.models:
                raise ValueError("This mechanism is already in the Simulation.")
            if model.name == "Mechanism.1" and any(m.name == model.name for m in self.models.values()):
                model.rename(_next(self.models, "Mechanism"))
        self.models[model.id] = model
        self.links[model.id] = {}
        return model

    def fork(self, model, name=None):
        other, ids = model._fork(name if name is not None else _next(self.models, "Mechanism"))
        self.models[other.id] = other
        self.links[other.id] = {ids[k]: pick for k, pick in self.links[model.id].items() if k in ids}
        return other, ids


class MechanismSession:
    """One Product, shared mechanisms and their independent analysis cases.

    Reacquire objects by ID after edits. Use edit_model, edit_study or
    edit_mechanism to make one undoable change, including reference bindings.
    """

    def __init__(self, source=None):
        self._state = _Definitions()
        self._undo, self._redo = [], []
        self._results, self._pending = {}, {}
        self._errors = {}
        self._source = source
        self._requires_source = source is not None
        self._offline_signatures = {}
        self._editing = None
        self.mark_saved()

    @property
    def source(self):
        return self._source

    @property
    def scripts(self):
        return self._state.scripts

    @property
    def reports(self):
        return self._state.reports

    @property
    def camera_paths(self):
        return self._state.camera_paths

    @property
    def models(self):
        return MappingProxyType(self._state.models)

    @property
    def studies(self):
        return MappingProxyType(self._state.studies)

    @property
    def active_id(self):
        return self._state.active_id

    @property
    def active(self):
        return self.studies.get(self.active_id)

    @property
    def dirty(self):
        return self._save_key() != self._saved

    def _signatures(self):
        ids = {b.instance_id for m in self.models.values() for b in m.bodies.values()
               if b.instance_id is not None}
        if self._source is None:
            return {k: v for k, v in self._offline_signatures.items() if k in ids}
        return {uid: self._source.occurrences[uid].signature for uid in ids if uid in self._source.occurrences}

    def _save_key(self):
        # Keep only a small receipt for a saved solution, never a second set
        # of time histories. Undoing an insertion can restore a clean session.
        results = {uid: (result.provenance["created"] if result is not None else None, key, error, failed)
                   for uid, (result, key, error, failed) in self._results.items() if uid in self.studies}
        return self._state.key(), self._signatures(), results

    def mark_saved(self):
        state, signatures, results = self._save_key()
        self._saved = ((*state[:3], self.scripts.copy(), self.reports.copy(), deepcopy(self.camera_paths)),
                       signatures, results)

    def detached(self):
        """Independent save draft, with history but without pending jobs."""
        other = copy(self)
        other._state = self._state.clone()
        other._undo = [state.clone() for state in self._undo]
        other._redo = [state.clone() for state in self._redo]
        other._results = self._results.copy()
        other._errors = self._errors.copy()
        other._offline_signatures = self._offline_signatures.copy()
        other._pending = {}
        other._editing = None
        for case in other.studies.values():
            if case.id in other._results:
                other._attach(case)
        return other

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def errors(self):
        return MappingProxyType(self._errors)

    def bindings(self, model):
        """Only the model yielded by an edit context has mutable bindings."""
        if self._editing is not None and isinstance(model, MechanismModel):
            if self._editing.models.get(model.id) is model:
                return self._editing.links[model.id]
        return MappingProxyType(self._state.links[_find(self.models, model).id])

    def select(self, study):
        case = _find(self.studies, study)
        self._state.active_id = case.id
        return case

    @contextmanager
    def _edit(self):
        if self._editing is not None:
            raise ValueError("Finish editing the current mechanism or case first.")
        draft = self._editing = self._state.clone()
        try:
            yield draft
            if draft.scripts or draft.reports:
                from .document import reconcile
                reconcile(draft)
            draft.validate()
            if self._state.key() != draft.key():
                # Do not leave a mutable draft in the live state or history.
                state = draft.clone()
                self._undo.append(self._state.clone())
                self._redo.clear()
                self._activate(state)
        finally:
            self._editing = None

    def add_model(self, model=None):
        with self._edit() as draft:
            new = draft.add_model(model)
        return self.models[new.id]

    def add_study(self, model=None, name=None):
        """Insert a new or shared mechanism and its first case in one step."""
        with self._edit() as draft:
            if model is None or isinstance(model, MechanismModel) and model.id not in draft.models:
                model = draft.add_model(model)
            else:
                model = _find(draft.models, model)
            study = KinematicsStudy(model, _next(draft.studies, "Kinematics") if name is None else name)
            draft.studies[study.id] = study
            draft.active_id = study.id
        return self.active

    def duplicate_model(self, model, name=None):
        with self._edit() as draft:
            other, _ = draft.fork(_find(draft.models, model), name)
        return self.models[other.id]

    def duplicate_study(self, study, name=None):
        with self._edit() as draft:
            original = _find(draft.studies, study)
            other = original.duplicate(_next(draft.studies, "Kinematics") if name is None else name)
            draft.studies[other.id] = other
            draft.active_id = other.id
            if draft.scripts or draft.reports:
                from .document import reconcile
                reconcile(draft, (original.id, other.id))
        return self.active

    def delete_model(self, model):
        with self._edit() as draft:
            model = _find(draft.models, model)
            if model.affected_cases:
                names = ", ".join(name for _, name in model.affected_cases)
                raise ValueError(f"This mechanism is still referenced by {names}.")
            del draft.models[model.id], draft.links[model.id]

    def delete_study(self, study):
        with self._edit() as draft:
            study = _find(draft.studies, study)
            del draft.studies[study.id]
            if study.id == draft.active_id:
                draft.active_id = next(iter(draft.studies), None)

    @contextmanager
    def edit_model(self, model):
        """Direct mechanism edits always update all referencing cases."""
        with self._edit() as draft:
            yield _find(draft.models, model)

    @contextmanager
    def edit_study(self, study):
        with self._edit() as draft:
            case = _find(draft.studies, study)
            model = case.model
            version = model.version
            yield case
            if (case.model is not model or model.version != version
                    or draft.links[model.id] != self._state.links[model.id]):
                raise ValueError("Use edit_mechanism with an explicit shared or fork mode.")

    @contextmanager
    def edit_mechanism(self, study, *, mode):
        if mode not in ("shared", "fork"):
            raise ValueError("Choose shared or fork before editing a mechanism.")
        with self._edit() as draft:
            case = _find(draft.studies, study)
            model = case.model
            if mode == "shared":
                yield model
                return
            # Edit with original IDs before generating fresh ones so selected
            # elements, links and Drives all refer to the same edited graph.
            model_copy = _model(model)
            links = draft.links[model.id]
            draft.models[model.id], draft.links[model.id] = model_copy, dict(links)
            yield model_copy
            name = model_copy.name if model_copy.name != model.name else None
            case._redirect_fork(*draft.fork(model_copy, name))
            draft.models[model.id], draft.links[model.id] = model, links

    def _restore(self, source, target):
        if self._editing is not None:
            raise ValueError("Finish editing before changing history.")
        if not source:
            return False
        target.append(self._state.clone())
        self._activate(source.pop())
        return True

    def undo(self):
        return self._restore(self._undo, self._redo)

    def redo(self):
        return self._restore(self._redo, self._undo)

    def refresh(self, source):
        """Re-resolve all links on a new confirmed Product, retaining failed definitions."""
        if self._source is None or source is None or source.signature != self._source.signature:
            if self._editing is not None:
                raise ValueError("The Product changed. Review the edit again.")
            self._offline_signatures = self._signatures()
            self._requires_source |= source is not None
            self._source = source
            self._activate(self._state.clone())
        else:
            # Tree paths can change without moving or modifying a component.
            self._source = source
        return self.errors

    def _activate(self, state):
        # Undo restores the definitions against today's assembly. It must not
        # restore an obsolete copy of the Product along with them.
        errors = {}
        if self._source is not None:
            for model in state.models.values():
                try:
                    self._source.refresh(model, state.links[model.id])
                except ValueError as exc:
                    errors[model.id] = str(exc)
        elif self._requires_source:
            errors = dict.fromkeys(state.models, "Relink the reference Product before running this mechanism.")
        self._state, self._errors = state, errors
        for case in self.studies.values():
            if case.id in self._results:
                self._attach(case)
        for uid in list(self._pending):
            if uid not in self.studies or self._pending[uid][1] != self._key(self.studies[uid]):
                del self._pending[uid]
        if self._results:
            # Keep results of deleted cases only while Undo or Redo can restore them.
            retained = set(state.studies)
            for snapshot in self._undo + self._redo:
                retained.update(snapshot.studies)
            for uid in self._results.keys() - retained:
                del self._results[uid]

    def _key(self, case):
        source = self._source
        if case.mechanism_id in self.errors:
            return None
        geometry = () if source is None else tuple(
            source.occurrences[b.instance_id].signature for b in case.model.bodies.values()
            if b.instance_id is not None)
        return case.fingerprint(), geometry, tuple(sorted(self.bindings(case.model).items()))

    def _attach(self, case):
        result, key, error, failed = self._results[case.id]
        case.last_result = result
        current = self._key(case)
        case._result_key = key[0] if key is not None and key == current else None
        case.last_error = error if failed == current else None
        case._error_key = failed[0] if failed is not None and failed == current else None

    def status(self, study):
        case = _find(self.studies, study)
        return "Missing Reference" if case.mechanism_id in self.errors else case.status

    def _resolved_case(self, study):
        case = _find(self.studies, study)
        if case.mechanism_id in self.errors:
            raise MissingReferenceError(self.errors[case.mechanism_id])
        return case

    def diagnose(self, study):
        return self._resolved_case(study).diagnose()

    def snapshot(self, study):
        """Worker-owned inputs. A later request supersedes this one for this case."""
        case = self._resolved_case(study)
        job = _study(case, _model(case.model))
        self._pending[case.id] = ref(job), self._key(case)
        return job

    def publish(self, job):
        """Apply a successful or failed solve once. Ignore cancelled or stale work."""
        pending = self._pending.get(job.id)
        if not pending or pending[0]() is not job:
            return False
        del self._pending[job.id]
        case = self.studies[job.id]
        key = pending[1]
        if self._key(case) != key or job.fingerprint() != key[0]:
            return False
        if job.status == "Error":
            self._results[job.id] = (case.last_result, self._results.get(job.id, (None, None))[1],
                                     job.last_error, key)
        elif job.status == "Up to date":
            origin = job.last_result.provenance
            if (origin["case_version"], origin["mechanism_version"]) != (job.version, job.model.version):
                # Even a rename between solve and publication would make the
                # retained input snapshot disagree with the recorded version.
                return False
            self._results[job.id] = (job.last_result, key, None, None)
        else:
            return False
        self._attach(case)
        return True

    def solve(self, study, *, cancelled=None):
        job = self.snapshot(study)
        try:
            result = job.solve(cancelled=cancelled)
        except Exception:
            self.publish(job)
            raise
        if not self.publish(job):
            raise ValueError("The study changed during calculation. Run it again.")
        return result
