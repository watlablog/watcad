"""Construction tools on the same 32-unit canvas as the Part Design icons."""

from .chrome import _BLUE, _GOLD, _INK, _nodes, _path, render_icon, tool_icon


_CYAN = "#9de4ed"
_TEAL = "#2a98a8"
_SHAPES = {
    "ShapeSet": (
        _path("M2 6h10l3 3h13v17H2Z", fill="#ffd681")
        + _path("M2 26 5 12h25l-3 14Z", fill="#ffeab9")
        + _path("M8 22Q12 10 16 19T25 16", _BLUE, 2)
        + _nodes((8, 22), (25, 16))
    ),
    "Plane": (
        _path("M2 25 11 7h19l-9 18Z", fill=_CYAN)
        + _path("M7 16h18M12 25l9-18", _TEAL, 1.4)
        + _path("M16 16V3m-4 4 4-4 4 4", _BLUE, 2.3)
    ),
    "Spline": (
        _path("M3 24C6-7 15 14 17 20S26 31 29 6", _BLUE, 2.7)
        + _nodes((3, 24), (10, 7.8), (17, 20), (29, 6))
    ),
    "Extrude": (
        _path("M3 11Q10 3 16 10T29 9V24Q22 32 16 25T3 26Z", fill=_CYAN)
        + _path("M4 25Q10 18 16 25T28 24", _BLUE, 2.5)
        + _path("M16 20V3m-4 4 4-4 4 4", "white", 4)
        + _path("M16 20V3m-4 4 4-4 4 4", _BLUE, 2.3)
    ),
    "Revolve": (
        _path("M5 9C6 4 26 4 27 9C22 15 22 18 29 24Q16 18 3 24Q11 17 5 9Z", fill=_TEAL)
        + _path("M16 2v28", _INK, 1.4)
        + _path("M5 9Q16 16 27 9Q20 16 29 24Q16 33 3 24Q11 17 5 9Z", fill=_CYAN)
        + _path("M27 9Q20 16 29 24", _BLUE, 2.4)
        + _path("M10 16q-4 4 5 5t6-4m0 5v-5l5 1", _INK, 1.8, _GOLD)
    ),
    "Fill": (
        _path("M2 20 11 6 30 11 24 26Z", fill=_CYAN)
        + _path("M8 19 16 8M13 21l8-11M19 22l7-10", _TEAL, 1.6)
        + _nodes((2.8, 20), (11, 6), (29, 11), (24, 26))
    ),
    "Extract": (
        _path("M3 18 15 12 28 18 16 24Z", fill="#e1eef7")
        + _path("M3 18v6l13 6v-6Z", fill="#8eb6cf")
        + _path("M16 24v6l12-6v-6Z", fill="#5a92b5")
        + _path("M3 9 15 3 28 9 16 15Z", fill=_CYAN)
        + _path("M16 21V9m-4 4 4-4 4 4", _BLUE, 2.3)
    ),
}


def geometry_icon(kind, *, error=False):
    """Reuse the sketch symbols for the shared primitive types."""
    if kind in _SHAPES:
        return render_icon(_SHAPES[kind], error=error)
    return tool_icon(kind, error=error)
