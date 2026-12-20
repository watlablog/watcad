"""WATCAD's small, declarative Python vocabulary. No Python evaluation."""

import ast
from dataclasses import dataclass
import math
import re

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

    def bind(self, node):
        names = self.parameters.split()
        values = {}
        if len(node.args) > len(names):
            raise ValueError("Too many arguments.")
        for name, value in zip(names, node.args):
            values[name] = _literal(value)
        for keyword in node.keywords:
            if keyword.arg not in names or keyword.arg in values:
                raise ValueError("Unknown or repeated argument.")
            values[keyword.arg] = _literal(keyword.value)
        missing = [n for n in names if n not in values and n not in self.defaults]
        if missing:
            raise ValueError("Required arguments missing: " + ", ".join(missing))
        return self.defaults | values


def _cmd(parameters, summary, **defaults):
    return Command(parameters, summary, defaults)


COMMANDS = {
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
    "pad": _cmd("length reverse sketch", "Extrude profile.", reverse=False, sketch=None),
    "pocket": _cmd("depth reverse sketch", "Cut profile. None = through.", depth=None, reverse=False, sketch=None),
    "shaft": _cmd("angle axis reverse sketch", "Revolve around H, V, X, Y or Z.",
                  angle=360, axis="V", reverse=False, sketch=None),
    "groove": _cmd("angle axis reverse sketch", "Revolved cut.",
                   angle=360, axis="V", reverse=False, sketch=None),
    "fillet": _cmd("radius targets tangent", "Targets for fillet/chamfer: selected edges/faces, 'top' incl. holes, 'top_outer' rectangular perimeter only.",
                   targets=("s1",), tangent=True),
    "chamfer": _cmd("length angle targets tangent reverse", "First length and angle on selected edges or faces.",
                    angle=45, targets=("s1",), tangent=True, reverse=False),
    "set_parameter": _cmd("feature length angle radius", "Edit fID or selected feature. Supply one named parameter.",
                          length=None, angle=None, radius=None),
    "set_dimension": _cmd("sketch dimension value", "Edit driving dimension by ID on kID or selected sketch."),
}

GROUPS = (
    ("Primitives", "plate corner_holes hole_pattern stepped_shaft bracket",
     "板|穴|孔|軸|シャフト|ブラケット|プレート|段付|plate|hole|shaft|bracket"),
    ("Sketcher", "sketch line rectangle circle arc dimension coincident parallel equal symmetry constraint",
     "スケッチ|拘束|線|矩形|長方形|四角|円|対称|平行|一致|sketch|line|circle|arc|rectangle|constraint|dimension"),
    ("Part Design", "pad pocket shaft groove fillet chamfer",
     r"押し出|押出|ポケット|切り|削|回転|溝|フィレット|面取|外周|[Rr]\s*\d|角|pad|pocket|shaft|groove|fillet|chamfer"),
    ("Edit", "set_parameter set_dimension",
     "修正|変更|変え|編集|直し|寸法|厚み|厚さ|板厚|径|移動|動か|オフセット|面.{0,32}(?:外|内|ずら|伸ば)|move|edit|set_|change|update|modify"),
)
GUIDE = ("WATCAD Python v1. Start each direct call on a separate line. Literals only. mm, degrees. "
         "One target body. s1,s2 = ordered selections. fID=feature, kID=sketch, bID=body. "
         "Use existing IDs only. A sweep consumes the current sketch unless sketch='kID'.")
REFS = ("Sketch refs: 'e1','e2' in creation order, 'e1.start','e1.end','e1.center', "
        "'O','H','V', 's1' for projected 3D edge/point. refs is a list.")
EXAMPLES = (
    "plate(100,60,10)\ncorner_holes(d=6,offset=10)",
    "sketch('XY')\nrectangle(0,0,60,30)\npad(8)\nsketch('top')\ncircle(30,15,6)\npocket()",
    "stepped_shaft(\n    sections=[(20,30),(30,50),(20,30)]\n)",
    "bracket(80,60,30,6)",
    "sketch('XY')\nline(0,0,10,0)\nconstraint('horizontal',['e1'])\ndimension('length',['e1'],20)",
)


def reference(query=None):
    """Extract locally relevant docs, with a function index for other tasks."""
    selected = [group for group in GROUPS if not query or re.search(group[2], query, re.I)] or GROUPS
    lines = [GUIDE]
    for title, names, pattern in GROUPS:
        if (title, names, pattern) in selected:
            if title == "Sketcher":
                lines.append(REFS)
            for name in names.split():
                cmd = COMMANDS[name]
                lines.append(cmd.signature(name) + " " + cmd.summary)
        else:
            lines.append(title + " functions: " + names)
    return "\n".join(lines)


def _literal(node, depth=0):
    if isinstance(node, (ast.Tuple, ast.List)) and depth < 2:
        if not 1 <= len(node.elts) <= MAX_ITEMS:
            raise ValueError(f"Lists need 1–{MAX_ITEMS} entries.")
        return tuple(_literal(child, depth + 1) for child in node.elts)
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
        raise ValueError("Use literals only. Expressions, names and nested calls are not supported.")
    if type(value) not in (int, float) or not -MAX_NUMBER <= value <= MAX_NUMBER or not math.isfinite(value):
        raise ValueError(f"Use a finite number between -{MAX_NUMBER} and {MAX_NUMBER}, or a short reference.")
    return value


def parse(code):
    """Translate only free-standing calls. Never compile or resolve Python names."""
    if not isinstance(code, str) or len(code) > MAX_BYTES or len(code.encode("utf-8", "replace")) > MAX_BYTES:
        raise ValueError(f"Line 1: code must fit in {MAX_BYTES} UTF-8 bytes.")
    try:
        tree = ast.parse(code, mode="exec")
    except (SyntaxError, ValueError, RecursionError, OverflowError) as error:
        raise ValueError(f"Line {getattr(error, 'lineno', None) or 1}: invalid Python syntax.") from None
    if not 1 <= len(tree.body) <= MAX_CALLS:
        raise ValueError(f"Line 1: use 1–{MAX_CALLS} WATCAD calls.")
    calls = []
    last_end = 0
    for statement in tree.body:
        line = statement.lineno
        if (not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call)
                or not isinstance(statement.value.func, ast.Name) or statement.value.func.id not in COMMANDS):
            raise ValueError(f"Line {line}: expected a direct call from WATCAD Python Docs.")
        if line <= last_end:
            raise ValueError(f"Line {line}: start each call on a separate line.")
        last_end = statement.end_lineno
        name = statement.value.func.id
        try:
            args = COMMANDS[name].bind(statement.value)
            _check(name, args)
        except ValueError as error:
            raise ValueError(f"Line {line} · {name}: {error}") from None
        calls.append(Call(name, line, args))
    return calls


def _check(command, args):
    """Validate every argument before requesting even a partial solid."""
    for key, value in args.items():
        if value is None and key in COMMANDS[command].defaults and COMMANDS[command].defaults[key] is None:
            continue
        if key in ("reverse", "construction", "tangent"):
            if type(value) is not bool:
                raise ValueError(f"{key} needs True or False.")
        elif key in ("support", "kind", "feature", "body", "sketch", "axis", "a", "b"):
            if not isinstance(value, str):
                raise ValueError(f"{key} needs a quoted name.")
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
