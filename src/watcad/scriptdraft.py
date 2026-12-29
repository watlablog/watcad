"""Stage changes to one already open editor without committing its Part."""

from copy import deepcopy
from dataclasses import dataclass
import math

from .dressuppanel import DressUpPanel
from .panels import FeaturePanel
from .scriptsketch import draft_summary, edit_draft
from .sketchui import SketchEditor


@dataclass
class _Draft:
    panel: object
    before: tuple
    changes: dict
    history_action: str = ""


def supported(w):
    p = w.panel
    if isinstance(p, SketchEditor):
        return not (p.closed or p.solving or p.input or p.pending or p.drag_ref or p.drag_label is not None
                    or p.box_start is not None or p.tool == "constraints" or p.dimensions.active or p.queue)
    return isinstance(p, (FeaturePanel, DressUpPanel))


def _fields(p):
    if isinstance(p, FeaturePanel):
        if not p.linear:
            return ("angle", "reverse")
        if p.first.type.currentText() == "To Plane":
            return ("reverse",)
        if p.feature["kind"] == "Pocket" and p._allow_through_all:
            return ("length", "reverse", "through_all")
        return ("length", "reverse")
    if p.chamfer:
        return ("length1", "reverse", "angle" if p.mode.currentData() == "angle" else "length2")
    return ("radius",)


def context(w):
    p = w.panel
    if isinstance(p, SketchEditor):
        return dict(kind="Sketcher", **draft_summary(p.selection_sketch, p.selection),
                    instruction="Edit this open sketch in local UV, without sketch(), end_sketch() or features. "
                                "s1, s2... are ordered Sketcher picks. The user exits or cancels.")
    fields = {name: (p.first.type.currentText() == "Through All" if name == "through_all"
                     else getattr(p, name).isChecked() if name == "reverse"
                     else getattr(p, name).value()) for name in _fields(p)}
    return dict(kind=p.feature["kind"], fields=fields,
                instruction="Use set_field actions only on listed fields. The user previews and confirms.")


def _stamp(p):
    if isinstance(p, SketchEditor):
        return (p.sketch, p.selection)
    if isinstance(p, FeaturePanel):
        limits = tuple((side, f.type.currentText(), f.length.value(), f.support) for side, f in p.active_limits())
        return (p.feature, p.sketch.currentData(), p.reference(), p.angle.value(), p.reverse.isChecked(), limits)
    return (p.feature,)


def prepare(w, code, actions):
    """No widget mutations before Apply. The normal panel still owns final validation."""
    if not supported(w):
        raise ValueError("Finish the current input or close the active editor first.")
    p = w.panel
    before = deepcopy(_stamp(p))
    fields = [c.args for c in actions if c.name == "set_field"]
    if isinstance(p, SketchEditor):
        if fields:
            raise ValueError("Use Sketcher commands to edit this sketch.")
        if actions and actions[0].name in ("undo", "redo"):
            action = actions[0].name
            stack = p.session.undo_stack if action == "undo" else p.session.redo_stack
            if not stack:
                raise ValueError(f"Nothing to {action} in Sketcher.")
            return _Draft(p, before, stack[-1], action), f"{action.title()} the last Sketcher operation."
        proposed, report = edit_draft(p.selection_sketch, p.selection, code, w.viewport.snapshot)
        return _Draft(p, before, proposed), report + "\nApply to Sketcher, then Exit or Cancel in the workbench."
    if code.strip() or not fields:
        raise ValueError("Use set_field actions for the open definition panel.")
    current = context(w)["fields"]
    changes = {}
    for entry in fields:
        key, value = entry["name"], entry["value"]
        if key not in current or key in changes:
            raise ValueError(f"Choose an available field once: {key}.")
        widget = getattr(p, key, None)
        if type(current[key]) is bool:
            if type(value) is not bool:
                raise ValueError(f"{key} needs True or False.")
        elif (type(value) not in (float, int) or not math.isfinite(value)
              or not widget.minimum() <= value <= widget.maximum() or round(value, widget.decimals()) != value):
            raise ValueError(f"Enter a valid dimension for {key} within the field limits and precision.")
        changes[key] = value
    if "length" in changes and changes.get("through_all", current.get("through_all")):
        raise ValueError("Turn off Through All before specifying Length.")
    report = [f"{key}   {current[key]} → {value}" for key, value in changes.items()]
    report.append("The view shows the existing Part. Apply edits the fields only. Use Preview and OK to finish.")
    return _Draft(p, before, changes), "\n".join(report)


def apply(w, candidate):
    p = w.panel
    if p is not candidate.panel or not supported(w) or _stamp(p) != candidate.before:
        raise ValueError("The editor changed. Prepare a new proposal.")
    if isinstance(p, SketchEditor):
        if candidate.history_action:
            stack = p.session.undo_stack if candidate.history_action == "undo" else p.session.redo_stack
            if not stack or stack[-1] is not candidate.changes:
                raise ValueError("The sketch history changed. Try again.")
            if candidate.history_action == "undo":
                p.undo()
            else:
                p.redo()
            return
        p.session.commit(candidate.changes)
        p.set_tool("Select")
        return
    for key, value in candidate.changes.items():
        if key == "through_all":
            p.first.type.setCurrentText("Through All" if value else "Length")
            continue
        widget = getattr(p, key)
        if type(value) is bool:
            widget.setChecked(value)
            # DressUpPanel listens to clicked, which setChecked does not emit.
            if isinstance(p, DressUpPanel):
                p._change(key, value)
        else:
            widget.setValue(value)


def draw(view, w, candidate):
    if not isinstance(candidate.panel, SketchEditor):
        return
    import numpy as np
    from .cadview import to_world
    from .sketch import materialize, samples

    # Show only the proposed sketch, even if it lies behind the original solid.
    frame = w.viewport.sketch_frame
    view.show_snapshot({"mesh": None})
    view.enter_sketch(frame)
    paths = []
    for e in materialize(candidate.changes):
        path = to_world(frame, samples(e))
        color = "#7ce2ff" if e.get("construction") else "#ffd36b"
        if len(path) == 1:
            view.add_points(path, color=color, point_size=9, pickable=False, render=False)
        else:
            view.polyline(path, color)
        paths.append(path)
    if paths:
        points = np.vstack(paths)
        view.region_bounds = np.stack([points.min(axis=0)-1, points.max(axis=0)+1], axis=1).ravel()
    view.fit()
