"""Simulation command artwork in the Part Design palette's 32-point grid."""
from functools import lru_cache

from ..assemblyicons import _swirl
from ..chrome import _GOLD, _INK, _path, render_icon
from ..materialui import material_icon

LABELS = dict(vertex_displacement="Vertex Displacement", traction="Distributed Traction",
              clamp="Clamp", displacement="Displacement", force="Distributed Force",
              pressure="Pressure", gravity="Gravity", group="Face Group", mesh="Mesh",
              material="Material", compute="Compute", results="Results", compare="Compare",
              section="Section View", case="Static Analysis", groups="Face Groups", loads="Loads", restraints="Restraints")
BLUE, GREEN, RED = "#94ddff", "#58d59d", "#fc6548"


def _arrow(x, y, color):
    return _path(f"M{x-1.5} {y}h3v8h3l-4.5 6-4.5-6h3Z", _INK, 1.25, color)


_BEAM = _path("M3 18L25 21L30 17V23L25 28L3 24Z", _INK, 1.6, "#499ad5")
_BEAM += _path("M3 18L9 14L30 17L25 21Z", _INK, 1.5, BLUE)
_BRACE = _path("M2 4H7V28H2ZM7 22H25V14H7Z", _INK, 1.6, GREEN)
_HEAT = "".join(_path(f"M{x} {y}l7 {d}v12l-7 {-d}Z", _INK, 1, color)
                for x, y, d, color in ((2, 12, 3, "#328bd7"), (9, 15, 1, "#39dbb2"),
                                       (16, 16, -3, "#ffdc55"), (23, 13, -8, RED)))
_NODES = _path("M3 23L14 3L29 18L20 30Z", _INK, 1.6, BLUE) + _path("M3 23L16 17L14 3L20 30M16 17L29 18")
_NODES += "".join(f'<circle cx="{x}" cy="{y}" r="2" fill="#ffcf5c"/>'
                  for x, y in ((14, 3), (3, 23), (29, 18), (20, 29), (16, 17)))
_SHAPES = {
    "Simulation": _HEAT + _arrow(9, 1, "#ffcb49"),
    "case": _BEAM + _arrow(24, 2, RED) + _path("M1 9H6V29H1Z", _INK, 1.4, GREEN),
    "group": _path("M2 9L15 2L29 9L16 16Z", _INK, 1.6, "#ffc756")
             + _path("M2 9V22L16 30V16Z", _INK, 1.6, BLUE)
             + _path("M16 16V30L29 22V9Z", _INK, 1.6, "#ff9049"),
    "section": _path("M3 11L16 4L29 11V24L16 31L3 24Z", _INK, 1.5, BLUE)
               + _path("M3 11L16 18L29 11M16 18V31")
               + _path("M8 2L24 10V29L8 21Z", _INK, 1.4, "#ffbf57")
               + _path("M9 10L14 6M9 17L19 9M12 23L23 14M18 25L23 21", _INK, 1.1),
    "mesh": _NODES,
    "clamp": _BRACE + _path("M10 23L6 29M16 23L12 29M22 23L18 29M28 23L24 29", GREEN, 2.5),
    "displacement": _path("M4 3H9V29H4Z", _INK, 1.6, BLUE)
                    + _path("M10 13H21V7L30 16L21 25V19H10Z", _INK, 1.6, GREEN),
    "vertex_displacement": _path("M1 8L8 16L3 29M8 16L12 2", _INK, 2)
                           + _path("M9 13H21V7L30 16L21 25V19H9Z", _INK, 1.6, GREEN)
                           + f'<circle cx="8" cy="16" r="4.5" fill="#ffca51" stroke="{_INK}" stroke-width="1.5"/>',
    "traction": _BEAM + _arrow(7, 2, RED) + _arrow(16, 4, RED) + _arrow(25, 6, RED),
    "force": _BEAM + _arrow(11, 1, RED) + _arrow(23, 2, RED),
    "pressure": _path("M2 14Q16 25 30 14V21Q16 32 2 21Z", _INK, 1.6, BLUE)
                + "".join(f'<g transform="rotate({angle} 16 1)">{_arrow(16, 1, RED)}</g>'
                          for angle in (-47, 0, 47)),
    "gravity": _path("M13 2H19V15H26L16 27L6 15H13Z", _INK, 1.7, "#b599fa") + _path("M3 30H29"),
    "compute": _path("M7 3L29 16L7 29Z", _INK, 2, GREEN),
    "results": _HEAT,
    "probe": _path("M16 29L7 16A11 11 0 1 1 25 16Z", _INK, 1.5, "#ffb94e")
             + '<circle cx="16" cy="11" r="5" fill="#21374e"/>'
             + '<circle cx="16" cy="11" r="2.2" fill="#ffffff"/>',
    "path": _path("M4 25L11 10L19 18L28 5", _INK, 5) + _path("M4 25L11 10L19 18L28 5", BLUE, 2)
            + "".join(f'<circle cx="{x}" cy="{y}" r="3.3" stroke="{_INK}" fill="#ffc54a"/>'
                      for x, y in ((4, 25), (11, 10), (19, 18), (28, 5))),
    "compare": "".join(f'<g transform="translate(0 {y}) scale(1 .55)">{_HEAT}</g>' for y in (-1, 14)),
}


@lru_cache(maxsize=48)
def sim_icon(name, error=False, *, pending=False):
    if name == "material" and not error:
        return material_icon()
    name = {"groups": "group", "loads": "force", "restraints": "clamp"}.get(name, name)
    shape = _SHAPES.get(name, _SHAPES["Simulation"])
    if pending:
        shape += '<g transform="translate(9 10) scale(.74)">' + _swirl(_GOLD) + '</g>'
    return render_icon(shape, error=error)
