"""Geometric constraints offered for the current ordered selection."""

from copy import deepcopy

from . import external
from . import sketch as sk
from .sketchdrag import connected
from .sketchpriority import solve_selected

CONSTRAINTS = {
    "coincident": "Coincidence", "horizontal": "Horizontal", "vertical": "Vertical",
    "parallel": "Parallel", "perpendicular": "Perpendicular", "concentric": "Concentricity",
    "tangent": "Tangency", "equal": "Equal Length / Radius", "symmetry": "Symmetry", "fix": "Fix",
}


def matches(c, refs):
    targets = c["refs"]
    if c["kind"] not in CONSTRAINTS or len(targets) != len(refs):
        return False
    # The last symmetry reference is always the axis.
    return targets == refs or (len(refs) > 1 and targets == [refs[1], refs[0], *refs[2:]])


def applicable(sketch, refs):
    if not any(r[0] in ("p", "start", "end", "e") for r in refs):
        return set()
    result = set()
    for kind in CONSTRAINTS:
        try:
            sk.check_selection(sketch, kind, refs)
        except sk.SketchError:
            continue
        result.add(kind)
    return result


def choices(sketch, refs, wanted):
    """Solve a fresh draft from the original for every checkbox combination.

    Called on the sketch worker. Test other potential choices only on the
    affected component, so unrelated profiles do not delay the panel.
    """
    possible = applicable(sketch, refs)
    if not wanted <= possible:
        raise sk.SketchError("This relation is not available for these elements.")
    draft = deepcopy(sketch)
    existing = {c["kind"] for c in sketch["constraints"] if matches(c, refs)}
    draft["constraints"] = [c for c in draft["constraints"]
                            if not (c["kind"] in existing - wanted and matches(c, refs))]
    added = [sk.add_constraint(draft, kind, refs) for kind in CONSTRAINTS if kind in wanted - existing]
    preview = solve_selected(draft, added)
    if not preview.success:
        raise sk.SketchError(preview.message)
    part = connected(preview.sketch, refs)
    base = sk.solve(part)
    enabled = set(wanted)
    # Fix would capture the original coordinates, not the reoriented preview.
    # Keep already applied constraints editable while excluding conflicting additions.
    for group in ({"horizontal", "vertical", "fix"}, {"parallel", "perpendicular"},
                  {"coincident", "parallel", "concentric", "tangent"}):
        if wanted & group:
            possible -= group
    if base.success and base.dof:
        for kind in possible - wanted:
            trial = deepcopy(part)
            try:
                relation = sk.add_constraint(trial, kind, refs)
            except sk.SketchError:
                continue
            solved = solve_selected(trial, [relation], timeout=.25)
            if solved.success and solved.dof < base.dof:
                enabled.add(kind)
    external.prune(preview.sketch)
    return preview, enabled
