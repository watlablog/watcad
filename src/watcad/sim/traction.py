"""Spatial tractions in MPa. A small arithmetic grammar, never compiled or executed as Python."""
import ast
from functools import lru_cache
from math import isfinite

import numpy as np

_VARIABLES = ("x", "y", "z", "nx", "ny", "nz")
_BINARY = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply,
           ast.Div: np.divide, ast.Pow: np.power}
_FUNCTIONS = {"sin": np.sin, "cos": np.cos, "sqrt": np.sqrt, "abs": np.abs, "atan2": np.arctan2}


def _parse(node, depth=0):
    if depth > 64:
        raise ValueError("Traction expression is too deeply nested.")

    def child(n):
        return _parse(n, depth + 1)

    if isinstance(node, ast.Constant) and type(node.value) in (float, int) and isfinite(node.value):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id in _VARIABLES:
        return node.id
    if isinstance(node, ast.Name) and node.id == "pi":
        return np.pi
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return (np.negative if isinstance(node.op, ast.USub) else np.positive, child(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        return _BINARY[type(node.op)], child(node.left), child(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        func = _FUNCTIONS.get(node.func.id)
        if func is not None and len(node.args) == func.nin:
            return (func, *(child(n) for n in node.args))
    raise ValueError("Use arithmetic, x, y, z (mm), nx, ny, nz, pi, sin, cos, sqrt, abs or atan2.")


@lru_cache(maxsize=128)
def _formula(text):
    if not text or len(text) > 4096:
        raise ValueError("Each traction expression must contain 1–4096 characters.")
    try:
        tree = ast.parse(text, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 1536:
            raise ValueError("Traction expression is too complex.")
        return _parse(tree.body)
    except (SyntaxError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid traction expression.") from exc


def validate(vector):
    if not isinstance(vector, (list, tuple)) or len(vector) != 3:
        raise ValueError("Provide three traction components in MPa.")
    for item in vector:
        if isinstance(item, str):
            _formula(item.strip())
        elif type(item) not in (float, int) or not isfinite(item):
            raise ValueError("Expected a finite number or a traction expression.")
    return list(vector)


def traction_values(vector, xyz_mm, normals):
    """Input arrays have leading XYZ dimension followed by arbitrary sampling dimensions."""
    env = dict(zip(_VARIABLES, (*xyz_mm, *normals), strict=True))

    def evaluate(item):
        if isinstance(item, tuple):
            op, *args = item
            return op(*(evaluate(arg) for arg in args))
        return env[item] if isinstance(item, str) else item

    try:
        with np.errstate(invalid="raise", divide="raise", over="raise"):
            out = [evaluate(_formula(v.strip())) if isinstance(v, str) else float(v) for v in validate(vector)]
            values = np.stack([np.broadcast_to(v, np.shape(xyz_mm)[1:]) for v in out])
    except FloatingPointError as exc:
        raise ValueError("Undefined traction on the selected surface. Check coordinates and expressions.") from exc
    if not np.isfinite(values).all():
        raise ValueError("Non-finite traction on the selected surface.")
    return values
