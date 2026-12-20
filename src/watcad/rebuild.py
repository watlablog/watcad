"""Choose kernel operations without changing the user's feature history.

Plans are local to one evaluation of one chronological prefix. No BRep or
display index from a failed attempt is ever supplied to another attempt.
"""

from dataclasses import dataclass, replace
import math

from .dressup import resolve_targets, selected_edges
from .references import ANGLE_TOL, DIST_TOL
from .viewdata import assemble_snapshot


@dataclass(frozen=True)
class RebuildAttempt:
    method: str
    stage: str
    code: int = 0
    detail: str = ""
    location: tuple = ()
    status: int = 0


@dataclass(frozen=True)
class RebuildDiagnostic:
    feature_id: int
    message: str
    related_ids: tuple
    edge_keys: tuple
    attempts: tuple[RebuildAttempt, ...]
    affected_ids: tuple = ()

    def with_dependents(self, graph):
        origin = ("feature", self.feature_id)
        downstream = graph.downstream([origin]) - {origin}
        return replace(self, affected_ids=tuple(sorted(i for _, i in downstream)))


@dataclass(frozen=True)
class RecoveryOption:
    field: str
    value: float | bool
    label: str


class RebuildErrorMessage(str):
    """Pickleable notification compatible with existing status and Delete handlers."""
    diagnostic: RebuildDiagnostic
    options: tuple[RecoveryOption, ...]


class RebuildFailure(RuntimeError):
    def __init__(self, diagnostic, *, counts=None):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic
        self.counts = counts
        self.options = ()

    def notification(self):
        message = RebuildErrorMessage(str(self))
        message.diagnostic = self.diagnostic
        message.options = self.options
        return message


def recovery_options(document, failure, evaluate):
    """Propose independent single-field edits only after a complete rebuild."""
    if not failure.counts:
        return ()
    explicit, expanded = failure.counts
    index = next(i for i, f in enumerate(document.features) if f["id"] == failure.diagnostic.feature_id)
    feature = document.features[index]
    options = []

    def valid(field, value):
        trial = document.clone()
        trial.features[index][field] = value
        try:
            evaluate(trial)
        except (RuntimeError, ValueError):
            return False
        return True

    radius = feature["radius"]
    for fraction in (.99, .98, .95):
        # Use exactly the precision of the editable radius, including on replay.
        candidate = round(radius * fraction, 6)
        if .00008 <= candidate < radius and valid("radius", candidate):
            options.append(RecoveryOption("radius", candidate, f"Radius   {radius:.12g} → {candidate:.12g} mm"))
            break
    if feature["tangent"] and expanded > explicit and valid("tangent", False):
        noun = "edge" if explicit == 1 else "edges"
        options.append(RecoveryOption("tangent", False, f"Selected Only   {expanded} → {explicit} {noun}"))
    return tuple(options)


def verify_properties(document, snapshot):
    """Do not let automatic regrouping silently prune a styled result."""
    diagnostics = snapshot.get("rebuild_diagnostics")
    if not diagnostics or not document.appearance:
        return
    present = {f["id"]: f["name"] for f in document.features}
    owners = {fid: report for report in diagnostics.values() for fid in report.related_ids}
    for key in document.appearance:
        if key[0] not in ("face", "edge", "point") or key in snapshot["topology_keys"][key[0]]:
            continue
        if any(fid not in present for fid, _ in key[3]):
            continue  # A reference belonging to a later step of a partial replay.
        for fid, _ in key[3]:
            if fid in owners:
                report = owners[fid]
                message = (f"{present[report.feature_id]}: A graphic property on {present[fid]} "
                           "would lose its reference. Reset it before rebuilding.")
                raise RebuildFailure(replace(report, message=message))


@dataclass(frozen=True)
class RebuildPlan:
    """Consecutive rounds evaluated together, with independent face owners."""
    first: dict
    first_keys: frozenset
    # For each later operation keep only the stable identities of its
    # original rails. Never expand a later face against the first input.
    operations: tuple
    corners: tuple
    diagnostic: RebuildDiagnostic
    counts: tuple[int, int]

    def prepare(self, snapshot):
        # Resolve the first perimeter again on the pristine input. For the
        # later operations, use only original rails. Propagated intersections
        # are matched to three-way patches by the native face tagger.
        first = resolve_targets(snapshot, self.first)
        if {edge["key"] for edge in first} != self.first_keys:
            raise ValueError("The first fillet boundaries changed during the rebuild.")
        edges = [{**edge, "owner_id": self.first["id"]} for edge in first]
        for feature, targets in self.operations:
            rails = resolve_targets(snapshot, {**feature, "targets": targets, "tangent": False})
            if len(rails) != len(targets):
                raise ValueError("Some fillet boundaries cannot be identified uniquely.")
            edges.extend({**edge, "owner_id": feature["id"]} for edge in rails)
        return {**self.operations[-1][0], "edges": edges, "joint_corners": list(self.corners)}


def _end_arc_corner(edge, prior, original, rails, snapshot, current):
    """Match an earlier straight fillet's end arc to the two new rails.

    If the old rail joined faces A and B, its arc on plane P replaces the
    vertex shared by the original edges (P,A), (P,B) and (A,B). Require
    both adjoining edges on this actual perimeter before rolling back.
    """
    key = edge["key"]
    if any(t["key"] == key for t in current["targets"]):
        return None
    support, = [face for face in key[3] if face != prior]
    i = edge["index"]
    arc = snapshot["boundary_refs"][i]
    ref = snapshot["dressup_refs"][i]
    if (original["kind"] != "line" or ref["surfaces"][key[3].index(support)] != "plane"
            or not math.isclose(arc["radius"], current["radius"], abs_tol=DIST_TOL, rel_tol=0)
            or not math.isclose(math.radians(edge["beta"]), math.pi / 2, abs_tol=ANGLE_TOL, rel_tol=0)):
        return None
    # A tangent chain can contain many edges. Check the actual endpoints
    # as well as the two supporting face pairs to avoid a distant match.
    meeting = [original["role"]]
    endpoints = set()
    for side in original["key"][3]:
        matches = [r for r in rails if r["kind"] == "line" and r["index"] in ref.get("chain", ())
                   and set(r["key"][3]) == {support, side}]
        if len(matches) != 1:
            return None
        line = matches[0]
        points = snapshot["boundary_refs"][line["index"]]["points"]
        ends = [j for j in (0, -1) if any(math.dist(arc["points"][j], p) <= DIST_TOL for p in points)]
        if len(ends) != 1 or ends[0] in endpoints:
            return None
        endpoints.add(ends[0])
        meeting.append(line["role"])
    return {"meeting": sorted(meeting), "role": edge["role"], "owner_id": current["id"],
            "arc_owner": original["role"]}


def _extend_plan(previous, prefix, current, resolved, snapshot, failure, diagnostic, explicit):
    """Extend only an adjacent, proven solve. The two faces at a junction
    may have been created several steps before the last successful round.
    """
    if (failure["stage"] not in ("surface", "corner") or not previous
            or previous.get("kind") != "EdgeFillet" or not current["tangent"]
            or previous["body_id"] != current["body_id"] or previous["radius"] != current["radius"]):
        return None
    prior_id, fid = previous["id"], current["id"]
    prior_ids = prefix.diagnostic.related_ids if prefix else (prior_id,)
    old = {(e.get("owner_id", prior_id), e["role"]): e for e in resolved[prior_id]}
    rails, intersections, arcs = [], [], []
    for edge in resolved[fid]:
        faces = edge["key"][3]
        generated = [face for face in faces if face[0] in prior_ids]
        if not generated:
            rails.append(edge)
        elif all(face in old for face in faces):
            intersections.append(edge)
        elif edge["kind"] == "arc" and len(generated) == 1 and generated[0] in old:
            arcs.append((edge, generated[0]))
        else:
            return None
    if not (intersections or arcs) or not rails:
        return None
    # Account for every selected boundary. A perimeter arc stays associated
    # with its own patch, even though it is absent on the original solid.
    corners = list(prefix.corners) if prefix else []
    for edge, prior in arcs:
        joint = _end_arc_corner(edge, prior, old[prior], rails, snapshot, current)
        if joint is None:
            return None
        corners.append(joint)
    for edge in intersections:
        if edge["key"] in explicit:
            return None
        left, right = edge["key"][3]
        # At a trihedral corner the old rails share one support face. The
        # third rail is uniquely defined by the two remaining support faces.
        pair = set(old[left]["key"][3]) ^ set(old[right]["key"][3])
        chain = snapshot["dressup_refs"][edge["index"]].get("chain", ())
        matching = [r["role"] for r in rails if set(r["key"][3]) == pair and r["index"] in chain]
        if len(matching) != 1:
            return None
        corners.append({"meeting": sorted((left[1], right[1], matching[0])),
                        "role": edge["role"], "owner_id": fid})
    if failure["roles"] and not set(failure["roles"]).intersection(
            c["role"] for c in corners if c["owner_id"] == fid):
        return None
    first = prefix.first if prefix else previous
    first_keys = prefix.first_keys if prefix else frozenset(e["key"] for e in old.values())
    operations = prefix.operations if prefix else ()
    targets = tuple({"key": e["key"], "first": e["first"]} for e in rails)
    partners = first["name"]
    if prefix:
        joiner = "and" if len(prior_ids) == 2 else "through"
        partners = f"{partners} {joiner} {previous['name']}"
    message = (f"{current['name']} rebuilt with {partners} to resolve a fillet junction. "
               "Radius and selections preserved.")
    recovered = replace(diagnostic, related_ids=(*prior_ids, fid), message=message,
                        attempts=diagnostic.attempts + (RebuildAttempt("combined", "complete"),))
    return RebuildPlan(first, first_keys, (*operations, (current, targets)), tuple(corners),
                       recovered, (len(explicit), len(resolved[fid])))


def _diagnose(feature, edges, failure, earlier=None):
    stage = failure["stage"]
    reason = {"surface": "Could not create a fillet surface.", "corner": "Could not form a fillet corner.",
              "merge": "Could not join the fillet to the body.", "input": "Check the radius and selection.",
              "validation": "Could not verify the combined fillet geometry."}
    message = f"{feature['name']}: {reason.get(stage, 'Cannot fillet these edges.')}"
    attempt = RebuildAttempt("combined" if earlier else "sequential", stage, failure["code"],
                             failure["message"], tuple(failure.get("location") or ()), failure.get("status", 0))
    if earlier:
        return replace(earlier, message=message, attempts=earlier.attempts[:-1] + (attempt,))
    keys = tuple(edge["key"] for edge in edges if edge["role"] in failure["roles"])
    return RebuildDiagnostic(feature["id"], message, (feature["id"],), keys, (attempt,))


def rebuild(features, sketches, *, export_bodies=(), measure_pairs=None, measure_context=None):
    """Try normal evaluation first. Each failed step can extend a plan once."""
    from . import _watcad_native

    steps = sorted(features + sketches, key=lambda step: step.get("_rank", step["id"]))
    ranks = {s["id"]: i for i, s in enumerate(steps)}
    previous = {b["id"]: a for a, b in zip(steps, steps[1:])}
    plans = {}
    deferred = {}
    role_maps = {}
    while True:
        resolved = {}
        last_input = None

        def prepare(feature, body):
            nonlocal last_input
            last_input = assemble_snapshot({"bodies": {feature["body_id"]: body}, "ranks": ranks})
            fid = feature["id"]
            item = (plans[fid].prepare(last_input) if fid in plans else
                    {**feature, "edges": resolve_targets(last_input, feature)})
            resolved[fid] = item["edges"]
            # Record the original perimeter before any grouped fillet solve
            # replaces an arc by a three-way junction. Copies need both.
            if fid not in plans:
                role_maps[fid] = [{"key": e["key"], "role": e["role"]} for e in item["edges"]]
            return item

        # The native model owns and can mutate its input, even on failure.
        # Start a new evaluation, never continue from partially modified solids.
        schedule = [{**f, "defer_to": deferred[f["id"]]} if f["id"] in deferred else f for f in features]
        options = {"export_bodies": tuple(export_bodies)} if export_bodies else {}
        if measure_pairs is not None:
            options["measure_pairs"] = measure_pairs
        if measure_context is not None:
            options["measure_context"] = measure_context
        result = _watcad_native.evaluate_document(schedule, sketches, prepare, **options)
        if "failure" not in result:
            result["role_maps"] = role_maps
            result["rebuild_diagnostics"] = {fid: plan.diagnostic for fid, plan in plans.items()}
            return result
        failure = result["failure"]
        fid = failure["feature_id"]
        feature = next(f for f in features if f["id"] == fid)
        earlier = plans.get(fid)
        # Validation can reject a grouped input before the resolver has
        # produced its rails. Its original failed edge identities still apply.
        diagnostic = _diagnose(feature, resolved.get(fid, ()), failure, earlier.diagnostic if earlier else None)
        if failure["stage"] == "input":
            raise RebuildFailure(diagnostic)
        if earlier:
            raise RebuildFailure(diagnostic, counts=earlier.counts)
        explicit = {e["key"] for e in selected_edges(last_input, {**feature, "tangent": False})}
        prior = previous.get(fid)
        if prior:
            plan = _extend_plan(prior, plans.get(prior["id"]), feature, resolved,
                                last_input, failure, diagnostic, explicit)
            if plan:
                plans[fid] = plan
                # Retain the earlier reports for Rebuild Details, but run
                # just the longest proven group on this fresh body.
                deferred.update(dict.fromkeys(plan.diagnostic.related_ids[:-1], fid))
                continue
        raise RebuildFailure(diagnostic, counts=(len(explicit), len(resolved[fid])))
