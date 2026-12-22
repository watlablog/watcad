"""Assembly commands, workbenches and tree glyphs on the shared 32-unit grid."""
from functools import lru_cache

from .chrome import _BLUE, _GOLD, _INK, _path, render_icon


def _cube(x, y, size, top, left, right):
    return (f'<g transform="translate({x} {y}) scale({size / 16})">'
            + _path("M0 4 8 0 16 4 8 8Z", _INK, 1.35, top)
            + _path("M0 4 8 8V17L0 13Z", _INK, 1.35, left)
            + _path("M16 4 8 8V17L16 13Z", _INK, 1.35, right)
            + '</g>')


_CYAN = "#83d7f4"
_A = ("#e3f7ff", _CYAN, "#3287bb")
_B = ("#fff4bb", _GOLD, "#e48c28")
_PRODUCT = (_cube(9, 1, 14, *_A) + _cube(2, 13, 14, *_B)
            + _cube(16, 13, 14, "#ddffe8", "#72ddb6", "#299e90"))
_PART = (_cube(3, 2, 26, *_A) + '<ellipse cx="16" cy="8.6" rx="5" ry="2.65" fill="#34698c"/>')


def _swirl(color):
    spiral = "M16 18C20 20 23 15 19 12C14 8 7 14 10 21C14 31 29 27 28 15C27 1 7 0 4 14"
    return (_path(spiral, _INK, 5.1) + _path(spiral, color, 2.2)
            + _path("M1 12L4 21L10 13Z", _INK, 1.5, color))


_SHAPES = {
    "Part": _PART, "Part Design": _PART, "Product": _PRODUCT, "Assembly Design": _PRODUCT,
    "Internal": _cube(2, 5, 16, *_A) + _cube(13, 11, 16, *_B),
    "Fix": ('<circle cx="16" cy="6" r="4" fill="#ebf9ff" stroke-width="2.3"/>'
            + _path("M14 10H18V12H24V15H18V25Q24 24 26 20L23 19L30 15L30 24L28 22Q25 28 16 30"
                    "Q7 28 4 22L2 24V15L9 19L6 20Q8 24 14 25V15H8V12H14Z", _INK, 1.55, _GOLD)),
    "Fix Together": ('<g transform="rotate(-36 16 16)">'
                     + _path("M12 22H8a6 6 0 0 1 0-12h4M20 10h4a6 6 0 0 1 0 12h-4", _INK, 6)
                     + _path("M12 22H8a6 6 0 0 1 0-12h4M20 10h4a6 6 0 0 1 0 12h-4", _GOLD, 3)
                     + _path("M10 16H22", _INK, 6) + _path("M10 16H22", _CYAN, 3) + '</g>'),
    "Coincidence": ('<g transform="rotate(-30 16 16)">'
                    '<path d="M1 16H31" stroke-dasharray="2 2" fill="none"/>'
                    '<ellipse cx="9" cy="16" rx="5.5" ry="10" fill="#82dcff" fill-opacity=".65"/>'
                    '<ellipse cx="23" cy="16" rx="5.5" ry="10" fill="#ffd268" fill-opacity=".68"/>'
                    + _path("M9 16H23M13 13L9 16 13 19M19 13L23 16 19 19", _INK, 1.8) + '</g>'),
    "Contact": (_path("M3 23V6L16 2V19Z", _INK, 1.7, _CYAN)
                + _path("M16 19L29 15V26L16 30Z", _INK, 1.7, _GOLD)
                + _path("M16 2L29 6V15L16 19Z", _INK, 1.7, "#fff1b3")
                + _path("M16 3V19L29 15", "#e44a29", 3)),
    "Offset": (_path("M2 10L8 5V22L2 27Z", _INK, 1.5, _CYAN)
               + _path("M24 10L30 5V22L24 27Z", _INK, 1.5, _GOLD)
               + _path("M8 16H24M12 13L8 16 12 19M20 13L24 16 20 19", _BLUE, 2.4)),
    "Angle": (_path("M4 27L20 3M4 27H30", _INK, 3)
              + _path("M11 15Q20 17 20 27", _BLUE, 2.3)
              + _path("M15 12L10 15 13 20M16 23L20 27 24 23", _BLUE, 2)
              + '<circle cx="4" cy="27" r="3" fill="#ffca5d"/>'),
    "Manipulation": (_path("M2 16H30M16 2V30M12 6L16 2 20 6M12 26L16 30 20 26"
                           "M6 12L2 16 6 20M26 12L30 16 26 20", _BLUE, 2.2)
                     + _cube(10, 9, 12, *_B)),
    "Update": _swirl("#56c8e4"),
    "Pending": _swirl(_GOLD),
    "Constraints": (_path("M2 7H30V27H2ZM2 7V4H13L17 7", _INK, 1.6, _GOLD)
                    + _path("M7 15L11 20 18 11M17 20L21 24 27 15", _INK, 2.3)),
}


@lru_cache(maxsize=48)
def icon(name, *, error=False):
    return render_icon(_SHAPES[name], error=error)
