"""Allowlisted workbench actions. Never replay UI effects from a saved Part."""
import re
import math

from .cadscript_api import _cmd, parse
from .document import KINDS, DRESS_UP_KINDS, BOOLEAN_KINDS
from .viewdata import VIEW_MODES
from .geohistory import KINDS as GEOMETRY_KINDS


PANELS = (*KINDS, *GEOMETRY_KINDS, *DRESS_UP_KINDS, *BOOLEAN_KINDS, "Sketch", "MeasureBetween", "MeasureItem",
          "MeasureInertia", "Properties", "Parents", "Edit", "Repair", "RebuildDetails", "Console")
CAMERAS = ("iso", "top", "bottom", "left", "right", "front", "back", "fit", "normal")
LAYOUTS = ("tabs", "windowed", "horizontal", "vertical", "tile", "minimize", "maximize", "restore")
FILES = ("new", "sample", "open", "save", "save_as", "close", "close_all", "exit")
SETTINGS = ("grid", "auto", "show_constraints", "show_dimensions")
SKETCH_TOOLS = ("select", "line", "profile", "rectangle", "circle", "arc", "point", "axis",
                "dimension", "constraints", "trim", "numeric")
FIELDS = ("length", "length1", "length2", "radius", "angle", "reverse", "through_all")
COMMANDS = {
    "view": _cmd("name", ", ".join(CAMERAS)),
    "style": _cmd("name", ", ".join(VIEW_MODES)),
    "select": _cmd("refs", "Select ordered sN or tree references. None clears.", refs=None),
    "visibility": _cmd("refs visible", "Show/hide Body, sketch, datum plane, geometry, ShapeSet or tree."),
    "selection_mode": _cmd("name", "all, face, edge, point"),
    "layout": _cmd("name", ", ".join(LAYOUTS)),
    "activate": _cmd("", "Activate the target Part."),
    "window": _cmd("x y width height", "Move and resize the target child window in logical px."),
    "pan": _cmd("x y", "Logical px."),
    "rotate": _cmd("x y", "Horizontal/vertical degrees."),
    "zoom": _cmd("factor", "Positive magnification factor."),
    "pivot": _cmd("x y z", "World center, mm."),
    "sketch_setting": _cmd("name enabled", ", ".join(SETTINGS)),
    "sketch_tool": _cmd("name repeat", "Hand off in an open Sketcher: " + ", ".join(SKETCH_TOOLS), repeat=False),
    "panel": _cmd("name target", "Hand over to " + ", ".join(PANELS) + ". Give Edit a tree ID.", target=None),
    "set_field": _cmd("name value", "Open definition draft only: " + ", ".join(FIELDS)),
    "undo": _cmd("", "Request Undo with confirmation."),
    "redo": _cmd("", "Request Redo with confirmation."),
    "file": _cmd("name", "Native dialogs. " + ", ".join(FILES)),
}
_OPTIONS = {"view": CAMERAS, "style": VIEW_MODES, "layout": LAYOUTS, "panel": PANELS,
            "selection_mode": ("all", "face", "edge", "point"), "file": FILES,
            "sketch_setting": SETTINGS, "sketch_tool": SKETCH_TOOLS, "set_field": FIELDS}


def reference(query=None):
    intro = ("For propose_actions.actions only (never code), after any modeling. "
             "One string per call. panel/file last, undo/redo alone. ")
    if query and not re.search("表示|色|選択|切替|設定|開|窓|画面|ウィンドウ|タブ|保存|閉じ|ズーム|拡大|縮小|視点|"
                               "非表示|取り消|やり直|戻|起動|パネル|プロパティ|編集|用意|長さ|view|show|hide|panel|"
                               "open|undo|redo|save|window|layout|tab|field|zoom|select|style", query, re.I):
        return intro + " ".join(c.signature(n) for n, c in COMMANDS.items())
    return intro + "\n" + "\n".join(c.signature(n) + " " + c.summary for n, c in COMMANDS.items())


def validate(actions, *, with_code=False, editing=False, sketching=False):
    if not actions:
        return []
    if len(actions) > 32 or any(not isinstance(s, str) or len(s.splitlines()) != 1 for s in actions):
        raise ValueError("Use at most 32 single-line actions.")
    calls = parse("\n".join(actions), registry=COMMANDS)
    if len(calls) != len(actions):
        raise ValueError("Each action must contain exactly one command.")
    for i, c in enumerate(calls):
        name, a = c.name, c.args
        if name in _OPTIONS and a["name"] not in _OPTIONS[name]:
            raise ValueError(f"Unknown {name} option.")
        if name in ("undo", "redo") or name == "file" and a["name"] not in ("save", "save_as"):
            if with_code or len(calls) > 1 or editing and not (sketching and name in ("undo", "redo")):
                raise ValueError(f"Request {name} separately after finishing the current operation.")
        if name in ("file", "panel", "sketch_tool") and i+1 < len(calls):
            raise ValueError("Open a panel or file dialog at the end of the plan.")
        if editing and name not in ("view", "pan", "rotate", "zoom", "pivot", "sketch_setting",
                                    "sketch_tool", "set_field", "undo", "redo"):
            raise ValueError("Finish or cancel the current editor first.")
        if name == "sketch_tool" or name == "view" and a["name"] == "normal":
            if not sketching:
                raise ValueError("Open Sketcher first.")
        if name == "sketch_tool" and a["repeat"] and a["name"] in ("select", "constraints", "numeric"):
            raise ValueError("This tool cannot be repeated.")
        if name == "panel" and a["target"] is not None and not isinstance(a["target"], str):
            raise ValueError("Specify a target ID.")
        if name == "set_field" and (not editing or with_code):
            raise ValueError("Choose a field on the open definition panel.")
        if name in ("visibility", "select"):
            refs = a["refs"]
            if refs is None and name == "select":
                refs = ()
            elif isinstance(refs, str):
                refs = (refs,)
            if not isinstance(refs, tuple) or not all(isinstance(s, str) for s in refs):
                raise ValueError("Specify quoted target IDs.")
            a["refs"] = refs
        for k in ("visible", "enabled", "repeat"):
            if k in a and type(a[k]) is not bool:
                raise ValueError("Use True or False.")
        if name in ("window", "pan", "rotate", "zoom", "pivot"):
            if not all(type(v) in (float, int) for v in a.values()):
                raise ValueError("Use numeric coordinates.")
            if name == "zoom" and a["factor"] <= 0:
                raise ValueError("Zoom factor must be positive.")
            if name == "window" and min(a["width"], a["height"]) < 100:
                raise ValueError("Use at least 100 px for child windows.")
    return calls


def resolve(calls, doc, owner, aliases, selection, snapshot):
    from types import SimpleNamespace
    from .scriptops import object_key
    lookup = SimpleNamespace(doc=doc, body=owner, aliases=aliases, selection=selection)
    def key_for(ref):
        key = object_key(lookup, ref)
        kind, ident = key[:2]
        if kind in ("face", "edge", "point") and key not in snapshot["topology_keys"][kind]:
            raise ValueError("A selected element no longer exists.")
        if kind in ("body", "feature", "sketch", "measure", "element", "geometry", "group"):
            table = {"body": doc.bodies, "feature": doc.features, "sketch": doc.sketches,
                     "measure": doc.measures, "element": doc.sketches,
                     "geometry": doc.geometry_features, "group": doc.geometry_groups}[kind]
            if not any(item["id"] == ident for item in table):
                raise ValueError(f"Target {ref} no longer exists.")
        return key

    for c in calls:
        a = c.args
        if c.name in ("select", "visibility"):
            if c.name == "visibility" and a["refs"] == ("tree",):
                continue
            a["keys"] = [key_for(n) for n in a["refs"]]
            for key in a["keys"]:
                if c.name == "visibility" and key[0] not in ("body", "sketch", "plane", "group", "geometry"):
                    raise ValueError("Show or hide a body, sketch, plane or tree. Use edit_measure for a saved measure.")
        if c.name == "panel":
            key = key_for(a["target"]) if a["target"] else None
            kinds = {"Edit": ("sketch", "feature", "measure", "body", "part", "geometry"),
                     "Repair": ("body",), "RebuildDetails": ("feature",),
                     "Parents": ("body", "sketch", "feature", "plane", "measure", "geometry", "group"),
                     "Properties": ("part", "body", "sketch", "feature", "measure", "geometry", "group")}
            if a["name"] in kinds:
                if a["name"] == "Properties" and not key:
                    key = ("part", None)
                if not key or key[0] not in kinds[a["name"]]:
                    raise ValueError(f"Choose a compatible tree target for {a['name']}.")
            if a["name"] == "Repair" and "pending" not in doc.body(key[1]):
                raise ValueError("Choose a Body with unresolved references.")
            if a["name"] == "RebuildDetails":
                warning = snapshot.get("boolean_warnings", {}).get(key[1])
                diagnostics = snapshot.get("rebuild_diagnostics", {})
                a["detail"] = warning or next((d for d in diagnostics.values() if key[1] in d.related_ids), None)
                if not a["detail"]:
                    raise ValueError("No rebuild details for this feature.")
            a["key"] = key


def select(w, keys):
    if not keys:
        w.part_selection.forget()
        w.viewport.select(None)
        w.tree.clearSelection()
    elif all(k in w.items for k in keys):
        w.part_tree.select_keys(keys)
    else:
        picks = [(("sketch", k[1]), None, k[2]) if k[0] == "element" else (k, None, None) for k in keys]
        w.part_selection.restore(picks)
        if w.part_selection.capture() != tuple(picks):
            raise ValueError("Some selection targets are hidden or unavailable.")


def panel(w, name, key, detail=None):
    if key:
        select(w, [key])
    if name == "Sketch":
        w.start_sketch()
    elif name in GEOMETRY_KINDS:
        w.start_geometry(name)
    elif name == "Edit":
        w._edit_item(w.items[key])
    elif name == "Parents":
        w.show_parents(key)
    elif name == "RebuildDetails":
        w.rebuild_warning.display(detail, reopen=True)
    elif name == "Repair":
        w.body_commands.repair(key[1])
    elif name == "Properties":
        if key and key[0] in ("feature", "sketch", "measure", "geometry", "group"):
            from .codeconsole import element_properties
            element_properties(w, key)
        else:
            w.properties(key[1] if key and key[0] == "body" else None)
    elif name == "Console":
        w.model_bridge.show_console()
    elif name.startswith("Measure"):
        w.start_measure(name[7:].lower())
    else:
        w.start_feature(name)


def perform(w, calls):
    """After any modeling transaction, with the standard GUI command guards restored."""
    for c in calls:
        n, a, v = c.name, c.args, w.viewport
        option = a.get("name")
        if n == "view":
            if option == "normal":
                if not v.sketch_editor:
                    raise ValueError("Normal View requires Sketcher.")
                v.normal_view()
            elif option == "fit":
                v.fit()
            else:
                v.set_view(option)
        elif n == "style":
            w.set_render_style(option)
        elif n == "selection_mode":
            w.mode_combo.setCurrentIndex(w.mode_combo.findData(option))
        elif n == "select":
            select(w, a["keys"])
        elif n == "visibility":
            if a["refs"] == ("tree",):
                if w.settings.tree_visible != a["visible"]:
                    w.toggle_tree()
            elif w.part_tree.visibility_states(a["keys"]):
                w.part_tree.set_visibility(a["keys"], a["visible"])
            else:
                raise ValueError("These elements have no common visibility setting.")
        elif n == "panel":
            panel(w, option, a["key"], a.get("detail"))
        elif n == "sketch_tool":
            if option == "numeric":
                w.panel.numeric()
            else:
                w.set_sketch_tool("Select" if option == "select" else option, repeat=a["repeat"])
        elif n == "sketch_setting":
            action = next(a for a in w.sketch_tools.settings.actions() if a.data() == option)
            action.setChecked(c.args["enabled"])
        elif n in ("layout", "window"):
            area = w.workspace
            area.set_windowed(option != "tabs")
            if n == "window":
                area.windows[w.active_key].setGeometry(*(int(a[k]) for k in ("x","y","width","height")))
            elif option in area.layouts:
                area.arrange(option)
            elif option in ("minimize", "maximize", "restore"):
                child = area.windows[w.active_key]
                {"minimize": child.showMinimized, "maximize": child.showMaximized,
                 "restore": child.showNormal}[option]()
        elif n == "pan":
            v.pan(a["x"], a["y"])
        elif n == "zoom":
            v.zoom(math.log(a["factor"]))
        elif n == "rotate":
            v.rotate(-2*a["x"], -2*a["y"])
        elif n == "pivot":
            import numpy as np
            center = np.array([a["x"], a["y"], a["z"]], dtype=float)
            v.camera.position = np.array(v.camera.position) + center - v.camera.focal_point
            v.camera.focal_point = center.copy()
            v.rotation_center = center
            v.redraw()
