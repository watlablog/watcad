"""Shared Sketcher operations for saved scripts and in-progress Model proposals."""

from copy import deepcopy
import math
import re

from . import external, sketch as sk
from .sketchdrag import SketchDrag
from .sketchpriority import solve_selected


def commands(cmd):
    return {
        "edit_sketch": cmd("sketch", "Open an existing sketch kID or selected sketch."),
        "end_sketch": cmd("", "Solve and close the sketch without creating a solid."),
        "point": cmd("x y", "Standalone construction point."),
        "axis": cmd("x1 y1 x2 y2", "Straight construction axis."),
        "profile": cmd("points closed construction", "Connected [(x,y),...] in drawing order.",
                       closed=True, construction=False),
        "construction": cmd("refs enabled", "Switch sketch curves to construction or standard.",
                            enabled=True),
        "trim": cmd("target x y", "Quick Trim the segment containing this point in sketch UV."),
        "remove_elements": cmd("refs", "Delete sketch elements and their dependent constraints."),
        "move": cmd("target x y", "Move a point/center or line/arc midpoint to UV. On a circle resize to UV."),
        "remove_constraint": cmd("dimension", "Remove a constraint or dimension by dID or selected sN."),
        "change_dimension": cmd("dimension value", "Change a driving dimension in the open sketch."),
        "reference_dimension": cmd("kind refs", "Place a read-only measured dimension."),
        "label_dimension": cmd("dimension x y", "Place a dimension label at UV."),
    }


NAMES = tuple(commands(lambda *args, **kwargs: None))
_DRAW = {"line", "rectangle", "circle", "arc", "coincident", "parallel", "equal",
         "constraint", "symmetry", "dimension"}
_ACTIVE = _DRAW | (set(NAMES) - {"edit_sketch", "end_sketch"})


def check(name, args):
    """Called after literal parsing and command signature validation."""
    for key, value in args.items():
        if key == "points":
            if (not isinstance(value, tuple) or len(value) < (3 if args["closed"] else 2)
                    or any(not isinstance(p, tuple) or len(p) != 2
                           or any(type(n) not in (int, float) for n in p) for p in value)):
                raise ValueError("Use at least two coordinate pairs, three for a closed profile.")
        elif key == "refs":
            refs = (value,) if isinstance(value, str) else value
            if not refs or not isinstance(refs, tuple) or not all(isinstance(v, str) for v in refs):
                raise ValueError("Use a list of quoted element references.")
            args[key] = refs
        elif key == "dimension":
            if not (type(value) is int and value > 0 or
                    isinstance(value, str) and re.fullmatch("[ds][1-9][0-9]*", value)):
                raise ValueError("Use a positive constraint ID, dID or sN.")
        elif key in ("enabled", "closed", "construction"):
            if type(value) is not bool:
                raise ValueError(f"{key} needs True or False.")
        elif key in ("sketch", "kind", "target"):
            if not isinstance(value, str):
                raise ValueError(f"{key} needs a quoted name.")
        elif type(value) not in (float, int):
            raise ValueError(f"{key} needs a number.")


def selection_ref(engine, name):
    index = int(name[1:]) - 1
    if not 0 <= index < len(engine.draft_selection):
        raise ValueError(f"Select an element for {name}.")
    return engine.draft_selection[index]


def _constraint(engine, value):
    if isinstance(value, str) and value.startswith("s"):
        if not hasattr(engine, "draft_selection"):
            raise ValueError("Select a constraint in Sketcher first.")
        kind, ident = selection_ref(engine, value)
        if kind != "c":
            raise ValueError("Choose a constraint or dimension.")
    else:
        ident = int(str(value).removeprefix("d"))
    match = next((c for c in engine.current["constraints"] if c["id"] == ident), None)
    if match is None:
        raise ValueError(f"Constraint d{ident} is missing.")
    return match


def _apply(sketch, solved):
    if not solved.success:
        raise sk.SketchError(solved.message, solved.problem)
    sketch.update(solved.sketch)


def relation(engine, kind, refs, value=None, *, reference=False):
    from .cadscript import _DIMS
    item = engine.current
    is_dim = kind in _DIMS
    if is_dim:
        sk.check_selection(item, kind, refs)
        measured = sk.measure(item, kind, refs)
        if reference or sk.reference_measurement(item, kind, refs, measured):
            if not reference and abs(measured - value) > sk.EPS:
                raise ValueError(f"The dimension is already constrained to {measured:g}. "
                                 "Edit the driving dimension instead.")
            value, reference = measured, True
            engine.checks.append(f"Reference {kind} ({value:g})")
    elif reference:
        raise ValueError("Choose a dimension type for a reference measurement.")
    c = sk.add_constraint(item, kind, refs, value, reference=reference)
    if not reference:
        _apply(item, solve_selected(item, [c]))
    role = "dimension" if is_dim else "constraint"
    engine.bind("sketch", item, f"{role}:{c['id']}")


def _profile(item, args):
    points = args["points"]
    if args["closed"] and math.dist(points[0], points[-1]) > sk.DIST_TOL:
        points = (*points, points[0])
    if args["closed"] and len(points) < 4:
        raise ValueError("A closed profile needs at least three distinct vertices.")
    lines = [sk.add_line(item, p, q, args["construction"], auto=False)
             for p, q in zip(points, points[1:])]
    for i in range(0 if args["closed"] else 1, len(lines)):
        sk.add_constraint(item, "coincident",
                          [sk.endpoints(item, lines[i-1])[1], sk.endpoints(item, lines[i])[0]])
    return lines


def _move(item, ref, xy):
    if ref[0] not in ("p", "e", "start", "end"):
        raise ValueError("Choose an editable point or curve.")
    if sk.is_point(item, ref):
        start = sk.position(item, ref)
    else:
        curve = sk.curve(item, ref)
        start = curve["center"] if curve["kind"] == "circle" else sk.midpoint(curve)
    drag = SketchDrag(item, ref, start)
    targets = drag.targets(xy)
    _apply(item, sk.solve(item, drag=targets))
    for target, expected in targets:
        if drag.resize:
            circle = sk.curve(item, target)
            residual = abs(math.dist(circle["center"], expected) - circle["radius"])
        else:
            residual = math.dist(sk.position(item, target), expected)
        if residual > sk.EPS:
            raise ValueError("Existing constraints prevent the requested move.")


def _retire_bindings(engine, item):
    # Retain source lines for helpers intentionally removed earlier in this
    # same script. Later user deletions must still report Out of Sync.
    present = {str(v["id"]) for name in ("entities", "constraints") for v in item[name]}
    for binding in engine.bindings:
        if binding["kind"] == "sketch" and binding["id"] == item["id"]:
            local_id = binding["role"].partition(":")[2]
            if local_id.isdecimal() and local_id not in present:
                binding["role"] = "removed"


def command(engine, name, args):
    item = engine.current
    if name == "edit_sketch":
        if item is not None:
            raise ValueError("Finish the current sketch first.")
        item = engine.existing("sketch", args["sketch"])
        engine.current = item
        # Re-editing a sketch must not project any of its own downstream features.
        engine.prefix = engine.evaluator(engine.doc.before_sketch(item["id"]))
        return
    if item is None:
        raise ValueError("Start a sketch first.")
    if name == "end_sketch":
        engine.solve(item)
        engine.current = engine.prefix = None
        return
    if name == "reference_dimension":
        relation(engine, args["kind"], [engine.reference(r) for r in args["refs"]], reference=True)
        return
    role = name
    if name == "point":
        _, pid = sk.point(item, [args["x"], args["y"]])
        eid = sk.allocate(item)
        item["entities"].append(dict(id=eid, kind="point", point=pid, construction=True))
        role = f"point:{eid}"
    elif name == "axis":
        ref = sk.add_line(item, [args["x1"], args["y1"]], [args["x2"], args["y2"]], True, auto=False)
        sk.entity(item, ref)["axis"] = True
        role = f"axis:{ref[1]}"
    elif name == "profile":
        for ref in _profile(item, args):
            engine.bind("sketch", item, f"profile:{ref[1]}")
        return
    elif name in ("construction", "remove_elements"):
        refs = [engine.reference(r) for r in args["refs"]]
        if name == "construction":
            for ref in refs:
                if ref[0] != "e" or sk.entity(item, ref)["kind"] == "point":
                    raise ValueError("Choose a line, circle or arc.")
                sk.entity(item, ref)["construction"] = args["enabled"]
        else:
            if any(r[0] not in ("p", "e", "start", "end") for r in refs):
                raise ValueError("Choose editable sketch elements.")
            candidate = sk.remove_elements(item, refs)
            item.clear()
            item.update(candidate)
    elif name in ("trim", "move"):
        ref = engine.reference(args["target"])
        xy = [args["x"], args["y"]]
        if name == "move":
            _move(item, ref, xy)
        else:
            if ref[0] != "e":
                raise ValueError("Choose a line, circle or arc to trim.")
            candidate, _, removed = sk.trim(item, ref, xy)
            if not any(e["id"] == ref[1] for e in candidate["entities"]):
                engine.checks.append(f"Trim removes the entire {args['target']}.")
            if removed:
                engine.checks.append("Trim removes constraints " + ", ".join(map(str, removed)))
            item.clear()
            item.update(candidate)
            external.prune(item)
    elif name in ("remove_constraint", "label_dimension", "change_dimension"):
        c = _constraint(engine, args["dimension"])
        if name == "remove_constraint":
            item["constraints"].remove(c)
            external.prune(item)
        else:
            if "value" not in c:
                raise ValueError("Select a dimension.")
            if name == "label_dimension":
                c["label"] = [args["x"], args["y"]]
            else:
                if c.get("reference"):
                    raise ValueError("A reference dimension is read-only.")
                c["value"] = args["value"]
                _apply(item, solve_selected(item, [c]))
                role = f"dimension:{c['id']}"
    else:
        raise ValueError("Unsupported sketch operation.")
    if name in ("remove_elements", "trim", "remove_constraint"):
        _retire_bindings(engine, item)
    engine.bind("sketch", item, role)


def draft_summary(sketch, selection):
    """Only the local coordinates, constraint data and aliases needed by Sketcher."""
    entities = []
    for i, e in enumerate(sk.materialize(sketch)[:64], 1):
        entry = {"ref": f"e{i}", "id": f"eid{e['id']}", "kind": e["kind"]}
        for field in ("points", "center", "radius", "construction", "axis"):
            if field in e:
                entry[field] = e[field]
        for field in ("start", "end"):
            if field in e:
                entry[field] = math.degrees(e[field])
        entities.append(entry)
    constraints = [{"id": f"d{c['id']}", **{k: c[k] for k in ("kind", "refs", "value", "reference") if k in c}}
                   for c in sketch["constraints"][:96]]
    selected = []
    for i, ref in enumerate(selection, 1):
        entry = {"id": f"s{i}", "ref": ref}
        if ref[0] == "external":
            entry["shape"] = sk.curve(sketch, ref)["kind"]
        elif ref[0] != "c" and sk.is_point(sketch, ref):
            entry["point"] = sk.position(sketch, ref).tolist()
        selected.append(entry)
    return dict(entities=entities, constraints=constraints, selection=selected,
                omitted=len(sketch["entities"])+len(sketch["constraints"])-len(entities)-len(constraints))


def edit_draft(sketch, selection, code, snapshot=None):
    """Compute one isolated Sketcher draft. Only the caller can commit to its session."""
    from .cadscript import _Builder, parse
    from .document import PartDocument
    calls = parse(code)
    if any(c.name not in _ACTIVE for c in calls):
        raise ValueError("Only drawing and editing operations are available in an open sketch.")
    item = deepcopy(sketch)
    doc = PartDocument()
    engine = _Builder(doc, 0, (), lambda _: snapshot)
    engine.current = item
    engine.prefix = snapshot
    table = item.get("external_refs", {})
    temporary = {i: table.pop(i) for i in list(table) if i < 0}
    engine.draft_selection = [
        external.attach(item, temporary[i]) if k == "external" and i < 0 else (k, i)
        for k, i in selection]
    for call in calls:
        engine.line = call.line
        try:
            if call.name in NAMES:
                command(engine, call.name, call.args)
            else:
                engine.sketch_command(call.name, call.args)
        except (ValueError, TypeError, KeyError, IndexError, StopIteration, ArithmeticError) as exc:
            raise ValueError(f"Line {call.line}: {exc or 'Check the selected references.'}") from exc
    external.prune(item)
    result = sk.solve(item)
    _apply(item, result)
    return item, "\n".join([*engine.checks, f"Remaining sketch degrees of freedom   {result.dof}"])
