"""WATCAD's small, declarative Python vocabulary. No Python evaluation."""

import ast
from dataclasses import dataclass
import math
import re

from . import scriptfeatures, scriptsketch, scripthistory, scriptgeometry

MAX_BYTES = 16_384
MAX_CALLS = 96
MAX_NUMBER = 1_000_000
MAX_ITEMS = 32


@dataclass(frozen=True)
class Call:
    name: str
    line: int
    args: dict


@dataclass(frozen=True)
class Command:
    parameters: str
    summary: str
    defaults: dict

    def signature(self, name):
        args = [f"{p}={self.defaults[p]!r}" if p in self.defaults else p
                for p in self.parameters.split()]
        return f"{name}({', '.join(args)})"

    def bind(self, node, aliases=()):
        names = self.parameters.split()
        values = {}
        if len(node.args) > len(names):
            raise ValueError("Too many arguments.")
        def argument(key, node_value):
            if (node.func.id == "new_group" and key == "name" and isinstance(node_value, ast.Constant)
                    and isinstance(node_value.value, str)):
                label = node_value.value.strip()
                if not re.fullmatch(r"[\w .-]{1,64}", label):
                    raise ValueError("Use 1–64 letters, digits, spaces, underscores, periods or hyphens.")
                return label
            if (key == "selected" and node.func.id in ("projection", "intersection", "boundary")
                    and isinstance(node_value, (ast.List, ast.Tuple))):
                # Repeated curve types have a coordinate suffix such as
                # Point@1.000000,0.000000,0.000000. Never widen ordinary references.
                if not 1 <= len(node_value.elts) <= MAX_ITEMS or not all(
                        isinstance(v, ast.Constant) and type(v.value) is str
                        and re.fullmatch(r"[a-zA-Z0-9_.@,-]{1,512}", v.value) for v in node_value.elts):
                    raise ValueError("Use a list of result keys.")
                return tuple(v.value for v in node_value.elts)
            return _literal(node_value, aliases=aliases)

        for name, value in zip(names, node.args):
            values[name] = argument(name, value)
        for keyword in node.keywords:
            if keyword.arg not in names or keyword.arg in values:
                raise ValueError("Unknown or repeated argument.")
            values[keyword.arg] = argument(keyword.arg, keyword.value)
        missing = [n for n in names if n not in values and n not in self.defaults]
        if missing:
            raise ValueError("Required arguments missing: " + ", ".join(missing))
        return self.defaults | values


def _cmd(parameters, summary, **defaults):
    return Command(parameters, summary, defaults)


SWEEPS = scriptfeatures.sweep_commands(_cmd)
COMMANDS = {
    **SWEEPS,
    "new_body": _cmd("alias", "Create and activate an empty Body. Give it a unique local alias like bolt.", alias=None),
    "use_body": _cmd("body", "Activate an existing bID, selected Body or alias for subsequent edits."),
    "simple_bolt": _cmd("hole diameter length head_diameter head_height reverse",
                        "In empty Body create an unthreaded shank and head on a hole rim or wall. "
                        "Omit unspecified sizes for provisional dimensions. reverse chooses opposite opening.",
                        hole="s1", diameter=None, length=None, head_diameter=None, head_height=None, reverse=False),
    "measure_item": _cmd("target exact keep", "Report geometry properties, including radius, area or length.",
                         target="s1", exact=False, keep=False),
    "measure_between": _cmd("a b mode1 mode2 exact supplement keep",
                            "Distance/angle. Modes any, point, center, axis, edge, surface or infinite.",
                            a="s1", b="s2", mode1="any", mode2="any", exact=False, supplement=False, keep=False),
    "measure_inertia": _cmd("targets density keep", "Volume, mass, area, centroid and inertia for Part or Body IDs. "
                            "Uses Part density (fallback 1000 kg/m³). A trial density requires keep=False.",
                            targets=("part",), density=None, keep=False),
    "measure_hole": _cmd("hole", "Read bore diameter, depth, axis and seating position.", hole="s1"),
    "edit_measure": _cmd("target targets mode1 mode2 exact supplement visible",
                         "Edit saved mID. Replace references, change measurement modes or show/hide it.",
                         targets=None, mode1=None, mode2=None, exact=None, supplement=None, visible=None),
    "find_element": _cmd("alias kind body shape position", "Bind a geometric candidate to an alias. "
                         "kind face/edge/point; shape hole/plane/cylinder/line/circle/any; position top/bottom/left/right/front/back.",
                         body=None, shape="any", position=None),
    "appearance": _cmd("targets color transparency", "Body, selected objects or sketches. Six hex digits without #, transparency 0-100.",
                       color=None, transparency=None),
    "reset_property": _cmd("targets", "Clear overrides on targets and their children."),
    "plate": _cmd("width height thickness", "Empty body, XY at origin, +Z."),
    "corner_holes": _cmd("d offset support body", "Four equal through holes, offset to each adjacent edge.",
                         d=6, offset=10, support="top", body=None),
    "hole_pattern": _cmd("centers d support depth", "Equal holes at [(x,y),...] in support UV. None = through.",
                         d=6, support="top", depth=None),
    "stepped_shaft": _cmd("sections", "Empty body. [(diameter,axial_length),...] along +X."),
    "bracket": _cmd("width height depth thickness", "Empty body. L profile in XY, legs at x=0 and y=0, extrude +Z."),
    "sketch": _cmd("support", "Begin a sketch on XY, YZ, ZX, top (+Z), or a selected planar face.",
                   support="XY"),
    "line": _cmd("x1 y1 x2 y2 construction", "Two endpoints.", construction=False),
    "rectangle": _cmd("x y width height", "Lower left, +U and +V. Adds four edges starting at the bottom."),
    "circle": _cmd("x y d", "Center and diameter."),
    "arc": _cmd("x y r start end", "Center, radius and CCW angles. 0 < end-start < 360."),
    "dimension": _cmd("kind refs value", "Driving length, distance, dx, dy, radius, diameter or angle."),
    "coincident": _cmd("a b", "Constrain two references."),
    "parallel": _cmd("a b", "Constrain two lines."),
    "equal": _cmd("a b", "Equal lengths or radii."),
    "symmetry": _cmd("a b axis", "Mirror the first pair about a line."),
    "constraint": _cmd("kind refs", "horizontal, vertical, perpendicular, tangent, concentric, midpoint, fix or above."),
    "set_parameter": _cmd("feature length angle radius", "Edit fID or selected feature. Supply one named parameter.",
                          length=None, angle=None, radius=None),
    "set_dimension": _cmd("sketch dimension value", "Edit driving dimension by ID on kID or selected sketch."),
}

# The same registry drives validation, the builder, console help and AI context.
MODULES = {
    "3D Geometry": (scriptgeometry, "平面|3D|基準|サーフェス|曲面|曲線|直線|空間|スプライン|円弧|接線|法線|点|幾何|グループ|"
                   "押し出し面|押出面|回転面|面の抽出|面を抽出|円周|円筒面|フィル|ワイヤ|"
                   "投影|交線|交点|断面|境界|抽出|結合|分割|トリム|projection|intersection|boundary|extract|join|split|trim3d|"
                   "plane|surface|spline|curve|point3d|line3d|circle3d|arc3d|geometr|group|shapeset|シェイプセット"),
    "History": (scripthistory, "参照|親子|依存|複製|コピー|修復|削除|貼|消し|タブ|copy|paste|repair|replace|delete|parent|children"),
    "Sketch editing": (scriptsketch, "スケッチ|寸法|拘束|削除|補助|点|折れ線|トリム|移動|軸|sketch|trim|point|profile|edit|move|constraint"),
    "Part operations": (scriptfeatures, r"ブーリアン|結合|引き算|重な|干渉|足し|フィレット|面取|外周|[Rr]\s*\d|boolean|add|remove|intersect|assemble|trim|chamfer|fillet"),
}
HANDLERS = dict.fromkeys(SWEEPS, scriptfeatures)
EXTRA_GROUPS = []
for title, (module, pattern) in MODULES.items():
    entries = module.commands(_cmd)
    if COMMANDS.keys() & entries.keys():
        raise RuntimeError("Repeated CAD command.")
    COMMANDS.update(entries)
    HANDLERS.update(dict.fromkeys(entries, module))
    EXTRA_GROUPS.append((title, " ".join(entries), pattern))

GROUPS = (
    *EXTRA_GROUPS,
    ("Bodies", "new_body use_body simple_bolt find_element",
     "ボディ|ボデー|ボルト|ねじ|ネジ|はまる|挿入|別体|作図先|body|bolt|screw|find|軸|右側|左側"),
    ("Measure", "measure_item measure_between measure_inertia measure_hole edit_measure",
     "測|重さ|質量|体積|面積|慣性|重心|距離|隙間|いくつ|何mm|measure|volume|mass|inertia|distance"),
    ("Appearance", "appearance reset_property", "色|透明|プロパティ|color|transparency|property"),
    ("Primitives", "plate corner_holes hole_pattern stepped_shaft bracket",
     "板|穴|孔|軸|シャフト|ブラケット|プレート|段付|plate|hole|shaft|bracket"),
    ("Sketcher", "sketch line rectangle circle arc dimension coincident parallel equal symmetry constraint",
     "スケッチ|拘束|線|矩形|長方形|四角|円|対称|平行|一致|sketch|line|circle|arc|rectangle|constraint|dimension"),
    ("Part Design", " ".join(SWEEPS),
     r"押し出|押出|ポケット|切り|削|回転|溝|フィレット|面取|外周|[Rr]\s*\d|角|pad|pocket|shaft|groove|fillet|chamfer"),
    ("Edit", "set_parameter set_dimension",
     "修正|変更|変え|編集|直し|寸法|厚み|厚さ|板厚|径|移動|動か|オフセット|面.{0,32}(?:外|内|ずら|伸ば)|move|edit|set_|change|update|modify"),
)
GUIDE = ("WATCAD Python v3. One direct call per line. Literals or previously assigned 3D references. mm, degrees. "
         "One Part per edit. s1,s2 = ordered selections. fID=feature, kID=sketch, bID=body, mID=measurement. "
         "gID=3D geometry, tID=ShapeSet. Use existing IDs or declared aliases. For a bolt: new_body('bolt') then simple_bolt('s1'). "
         "Use measure_* for read-only questions. A sweep consumes the current sketch unless sketch='kID'.")
REFS = ("Sketch refs: 'e1','e2' in creation order, 'e1.start','e1.end','e1.center', "
        "'O','H','V', 's1' for projected 3D edge/point. refs is a list.")
EXAMPLES = (
    "plate(100,60,10)\ncorner_holes(d=6,offset=10)",
    "sketch('XY')\nrectangle(0,0,60,30)\npad(8)\nsketch('top')\ncircle(30,15,6)\npocket()",
    "stepped_shaft(\n    sections=[(20,30),(30,50),(20,30)]\n)",
    "bracket(80,60,30,6)",
    "sketch('XY')\nline(0,0,10,0)\nconstraint('horizontal',['e1'])\ndimension('length',['e1'],20)",
    "plate(100,60,10)\ncorner_holes(d=6,offset=10)\n"
    "find_element('bore','edge',shape='hole',position='top')\nmeasure_hole('bore')\n"
    "new_body('bolt')\nsimple_bolt('bore')\nappearance('bolt',color='1357cd')",
    scriptgeometry.EXAMPLE,
)


def reference(query=None):
    """Extract locally relevant docs, with a function index for other tasks."""
    selected = [group for group in GROUPS if not query or re.search(group[2], query, re.I)] or GROUPS
    lines = [GUIDE]
    for title, names, pattern in GROUPS:
        if (title, names, pattern) in selected:
            if title == "3D Geometry":
                lines.append("Use name = point3d(0,0,0) style only for new_group and 3D creation commands. "
                             "Use assigned names, sN, gID, tID, kID, XYZ triples or 'X','Y','Z','XY','YZ','ZX'. "
                             "Example: p1 = point3d(0,0,0) then l = line3d(method='point_direction',point=p1,"
                             "direction='X',end=30). A profile is a curve, sketch ID, list, or omit for current sketch. "
                             "Use sN for a picked component, edge or face. Omit selected for all results. "
                             "For split/trim3d use keep or remove = list of XYZ points inside the regions. "
                             "join/split/trim3d hide processed inputs unless keep_inputs=True. "
                             "Example: sec = intersection('b0','XY') then rim = boundary(sec,mode='outer').")
            if title == "Sketcher":
                lines.append(REFS)
            for name in names.split():
                cmd = COMMANDS[name]
                lines.append(cmd.signature(name) + " " + cmd.summary)
        else:
            lines.append(title + " functions: " + names)
    return "\n".join(lines)


def _literal(node, depth=0, aliases=()):
    if isinstance(node, ast.Name) and node.id in aliases:
        return node.id
    if isinstance(node, (ast.Tuple, ast.List)) and depth < 2:
        if not 1 <= len(node.elts) <= MAX_ITEMS:
            raise ValueError(f"Lists need 1–{MAX_ITEMS} entries.")
        return tuple(_literal(child, depth + 1, aliases) for child in node.elts)
    if isinstance(node, ast.Constant):
        value = node.value
        if type(value) in (bool, type(None)):
            return value
        if type(value) is str and re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", value):
            return value
    elif (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd))
          and isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float)):
        value = node.operand.value * (-1 if isinstance(node.op, ast.USub) else 1)
    else:
        raise ValueError("Use literals or earlier 3D references. Expressions and nested calls are not supported.")
    if type(value) not in (int, float) or not -MAX_NUMBER <= value <= MAX_NUMBER or not math.isfinite(value):
        raise ValueError(f"Use a finite number between -{MAX_NUMBER} and {MAX_NUMBER}, or a short reference.")
    return value


def parse(code, *, registry=None):
    """Translate direct calls and construction handles. Never evaluate Python."""
    commands = COMMANDS if registry is None else registry
    if not isinstance(code, str) or len(code) > MAX_BYTES or len(code.encode("utf-8", "replace")) > MAX_BYTES:
        raise ValueError(f"Line 1: code must fit in {MAX_BYTES} UTF-8 bytes.")
    try:
        tree = ast.parse(code, mode="exec")
    except (SyntaxError, ValueError, RecursionError, OverflowError) as error:
        raise ValueError(f"Line {getattr(error, 'lineno', None) or 1}: invalid Python syntax.") from None
    if not 1 <= len(tree.body) <= MAX_CALLS:
        raise ValueError(f"Line 1: use 1–{MAX_CALLS} WATCAD calls.")
    calls = []
    aliases = set()
    last_end = 0
    for statement in tree.body:
        line = statement.lineno
        target = None
        if (registry is None and isinstance(statement, ast.Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name) and isinstance(statement.value, ast.Call)
                and isinstance(statement.value.func, ast.Name) and statement.value.func.id in scriptgeometry.ASSIGNABLE):
            target = statement.targets[0].id
            if target in aliases or target in commands:
                raise ValueError(f"Line {line}: choose a unique geometry alias.")
        if ((target is None and not isinstance(statement, ast.Expr)) or not isinstance(statement.value, ast.Call)
                or not isinstance(statement.value.func, ast.Name) or statement.value.func.id not in commands):
            raise ValueError(f"Line {line}: expected a direct call from WATCAD Python Docs.")
        if line <= last_end:
            raise ValueError(f"Line {line}: start each call on a separate line.")
        last_end = statement.end_lineno
        name = statement.value.func.id
        try:
            args = commands[name].bind(statement.value, aliases)
            if target is not None:
                if args.get("alias") is not None:
                    raise ValueError("Use one name per geometry result.")
                args["alias"] = target
                aliases.add(target)
            if registry is None:
                _check(name, args)
        except ValueError as error:
            raise ValueError(f"Line {line} · {name}: {error}") from None
        calls.append(Call(name, line, args))
    return calls


def _check(command, args):
    """Validate every argument before requesting even a partial solid."""
    if command in HANDLERS:
        return HANDLERS[command].check(command, args)
    for key, value in args.items():
        if value is None and key in COMMANDS[command].defaults and COMMANDS[command].defaults[key] is None:
            continue
        if key in ("reverse", "construction", "tangent", "keep", "exact", "supplement", "visible"):
            if type(value) is not bool:
                raise ValueError(f"{key} needs True or False.")
        elif key in ("support", "kind", "feature", "body", "sketch", "axis", "a", "b",
                     "alias", "hole", "mode1", "mode2", "target", "color", "shape", "position"):
            if not isinstance(value, str):
                raise ValueError(f"{key} needs a quoted name.")
        elif key == "transparency":
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError("Transparency must be an integer percentage.")
        elif key == "dimension":
            if not ((type(value) is int and value > 0)
                    or (isinstance(value, str) and re.fullmatch(r"d[1-9][0-9]*", value))):
                raise ValueError("Use a dimension ID, for example 12 or 'd12'.")
        elif key in ("refs", "targets"):
            items = (value,) if isinstance(value, str) else value
            if not isinstance(items, tuple) or not all(isinstance(v, str) for v in items):
                raise ValueError(f"{key} needs a list of quoted references.")
            args[key] = items
        elif key in ("sections", "centers"):
            if not isinstance(value, tuple) or any(
                    not isinstance(pair, tuple) or len(pair) != 2 or any(type(n) not in (int, float) for n in pair)
                    for pair in value):
                raise ValueError(f"{key} needs a list of number pairs.")
            if key == "sections" and (len(value) > 12 or any(min(p) < 0.0001 for p in value)):
                raise ValueError("Use up to 12 sections of positive diameter and length.")
        elif type(value) not in (int, float):
            raise ValueError(f"{key} needs a number.")
        elif key not in ("x", "y", "x1", "x2", "y1", "y2", "start", "end", "value") and value < 0.0001:
            raise ValueError(f"{key} must be at least 0.0001.")
        elif key == "angle" and value > 360:
            raise ValueError("Angle must be at most 360 degrees.")
    if command == "set_parameter" and sum(args[k] is not None for k in ("length", "angle", "radius")) != 1:
        raise ValueError("Specify exactly one of length, angle or radius.")
