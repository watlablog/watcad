"""Single-owner state transitions. Workers return records, never mutate state."""
from dataclasses import dataclass, replace
from uuid import uuid4

from .analysis import AnalysisResult, Case, Decision, SolverSupport, assess, case_issues
from .codec import restorable_candidate
from .definition import MeshDefinition, PreShareCache, update_action
from .diagnostics import Diagnostic, fingerprint, require_tuples
from .quality import GeneratedMesh, Run


@dataclass(frozen=True)
class Snapshot:
    definition: MeshDefinition
    cases: tuple[Case, ...] = ()
    committed: GeneratedMesh | None = None
    candidate: GeneratedMesh | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    results: tuple[AnalysisResult, ...] = ()
    pending: bool = True

    def __post_init__(self):
        require_tuples(self.cases, self.diagnostics, self.results)
        if len({c.id for c in self.cases}) != len(self.cases):
            raise ValueError("Duplicate case ID.")
        if len({r.case.id for r in self.results}) != len(self.results):
            raise ValueError("Duplicate case result.")
        if not self.pending and (self.committed is None or self.committed.definition != self.definition
                                 or self.candidate is not None or self.diagnostics):
            raise ValueError("No current, committed mesh.")


class MeshState:
    """Transient execution IDs do not survive serialization or an edit."""

    def __init__(self, snapshot: Snapshot):
        self.snapshot = snapshot
        self._generation = None
        self._analyses = {}

    def edit(self, definition: MeshDefinition):
        if definition == self.snapshot.definition:
            return
        self._generation = None
        self._analyses.clear()
        self.snapshot = replace(self.snapshot, definition=definition, candidate=None,
                                diagnostics=definition.issues(), pending=True)

    def set_case(self, case: Case):
        current = {c.id: c for c in self.snapshot.cases}
        if current.get(case.id) != case:
            self._analyses.pop(case.id, None)
            current[case.id] = case
            self.snapshot = replace(self.snapshot, cases=tuple(current.values()))

    def begin(self, cache: PreShareCache | None = None) -> Run | None:
        """Explicit generation. A forced retry of the same input is a fresh run."""
        state = self.snapshot
        self._generation = None
        self._analyses.clear()
        diagnostics = state.definition.issues()
        self.snapshot = replace(state, pending=True, candidate=None, diagnostics=diagnostics)
        if diagnostics:
            return None
        previous = state.committed
        action = update_action(previous.definition if previous else None, state.definition, cache)
        source = None
        if action == "recheck":
            source = fingerprint(cache)
            # Even matching settings cannot identify a different generation's grids.
            if previous.quality.source_digest != source:
                action, source = "regenerate", None
        if action == "reuse":
            action = "regenerate"
        self._generation = Run(uuid4().hex, state.definition.key, action, source)
        return self._generation

    def cancel(self):
        if self._generation is not None:
            self.fail(self._generation, Diagnostic("cancelled", "generation", (self.snapshot.definition.id,)))
        self._analyses.clear()

    def fail(self, run: Run, reason: Diagnostic) -> bool:
        if self._generation is None or run != self._generation:
            return False
        self._generation = None
        self.snapshot = replace(self.snapshot, pending=True, diagnostics=(reason,))
        return True

    def finish(self, mesh: GeneratedMesh) -> bool:
        run = self._generation
        if run is None or mesh.quality.run.id != run.id:
            return False
        if mesh.quality.run != run or mesh.definition != self.snapshot.definition:
            self.fail(run, Diagnostic("stale_inspection", "generation", (self.snapshot.definition.id,)))
            return False
        errors = mesh.issues()
        if run.action == "recheck" and not errors:
            # A new tolerance may change representatives, never the source
            # facets or the distances measured on the two original grids.
            previous = self.snapshot.committed
            errors += mesh.topology.recheck_inventory_issues(previous.topology)
            if set(previous.quality.measurements) != set(mesh.quality.measurements):
                errors += (Diagnostic("original_measurements_changed", "interface", (mesh.definition.id,)),)
        self._generation = None
        if errors:
            preview = mesh if restorable_candidate(mesh) else None
            self.snapshot = replace(self.snapshot, candidate=preview, diagnostics=errors, pending=True)
            return False
        self.snapshot = replace(self.snapshot, candidate=None, diagnostics=(), committed=mesh, pending=False)
        return True

    def decision(self, case_id: str, support: SolverSupport = SolverSupport()) -> Decision:
        state = self.snapshot
        if state.pending:
            reason = Diagnostic("mesh_not_current", "compute", (state.definition.id,))
            return Decision(state.diagnostics or (reason,), (), (), ())
        case = next((c for c in state.cases if c.id == case_id), None)
        if case is None:
            return Decision((), (), (Diagnostic("missing_case", "case", (case_id,)),), ())
        return assess(state.committed, case, support)

    def begin_analysis(self, case_id: str, support: SolverSupport = SolverSupport()) -> str | None:
        if not self.decision(case_id, support).eligible:
            return None
        token = uuid4().hex
        self._analyses[case_id] = token
        return token

    def finish_analysis(self, token: str, result: AnalysisResult) -> bool:
        state = self.snapshot
        if not token or self._analyses.get(result.case.id) != token or state.pending:
            return False
        del self._analyses[result.case.id]
        # A worker may return a separate copy. Dataclass equality alone can
        # mistake malformed face indices or proof flags for valid evidence.
        if result.case not in state.cases or result.mesh != state.committed:
            return False
        if result.mesh is not state.committed and result.mesh.issues():
            return False
        previous = tuple(r for r in state.results if r.case.id != result.case.id)
        self.snapshot = replace(state, results=(*previous, result))
        return True

    def current_result(self, case_id: str) -> AnalysisResult | None:
        state = self.snapshot
        if state.pending or state.committed.issues():
            return None
        # New evidence can invalidate a rule without changing any node or cell.
        # Solver availability and resource limits only affect new executions.
        case = next((c for c in state.cases if c.id == case_id), None)
        if case is None or case_issues(state.committed, case):
            return None
        return next((result for result in state.results
                     if result.case == case
                     and result.mesh.topology.same_analysis_input(state.committed.topology)
                     and result.valid_inputs()), None)
