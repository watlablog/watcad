"""Build the flat WAT / CAD symbol and horizontal logo from local face dimensions.

Run with Python 3.12. No fonts, browser or CAD kernel are needed.
"""
from dataclasses import dataclass, replace
from math import cos, radians, sin, sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src/watcad/assets"
BRAND = ROOT / "docs/brand"


@dataclass(frozen=True)
class Design:
    # All distances use the same units as one unprojected cube edge.
    cube_size: float = 100
    projection_angle: float = 30
    frame_width: float = 14.4
    letter_width: float = 12.6
    face_gap: float = 9
    inner_margin: float = 7.4
    chamfer_size: float = 18
    a_triangle_size: float = 44       # projected base
    a_rim_width: float = 12
    a_bar_width: float = 10
    w_width: float = 60
    t_stem_width: float = 13.5
    primary_color: str = "#16BFB5"
    secondary_color: str = "#243443"


def number(value):
    # Round only when emitting SVG. Never use serialized points in construction.
    return f"{value:.8f}".rstrip("0").rstrip(".") or "0"


def polygon(points):
    return "M" + " ".join(f"{number(x)},{number(y)}" for x, y in points) + "Z"


def path(name, color, *loops):
    data = " ".join(polygon(loop) for loop in loops)
    return f'<path id="{name}" fill="{color}" fill-rule="evenodd" d="{data}"/>'


def symbol(d=Design()):
    """Return the viewBox side, visible half-width and paths centred at zero."""
    size, angle, gap = d.cube_size, radians(d.projection_angle), d.face_gap
    c, s = cos(angle), sin(angle)
    if min(c, s, gap, size) <= 0:
        raise ValueError("Expected positive size and gap, and an angle between 0 and 90 degrees")
    x, y = size * c, size * s
    slope = s / c
    # Move the side faces out by gap/2. For the sloping seams the dot product
    # with the unit normal is sin(angle) * gap/2 + cos(angle) * 2*lift.
    lift = gap * (1 - s / 2) / (2 * c)
    half = gap / 2
    centre = -y - lift

    def left(u, v):
        return -half + (u - size) * c, lift + (u - size) * s + v

    def right(u, v):
        return half + u * c, lift - u * s + v

    def face(name, color, project, *loops):
        return path(name, color, *[[project(u, v) for u, v in loop] for loop in loops])

    ink, teal = d.secondary_color, d.primary_color
    # Back the counters and seams in white even on a dark Dock. Follow the
    # chamfered corners of D and inset under the ink to avoid pale fringes.
    edge_x = x + half
    bottom = size + lift
    q = d.chamfer_size
    inset = d.frame_width / 3
    hull = [(0, centre - y + d.a_rim_width / 2), (x, centre), right(size-q, 0),
            right(size-inset, q), right(size-inset, size-q), right(size-q, size-inset),
            right(0, size), left(size, size), left(inset, size-inset), left(0, 0), (-x, centre)]
    shapes = [path("paper", "#FFFFFF", hull)]

    # The A's sloping sides and its counter use the same angles as the rhombus.
    top = [(0, centre - y), (x, centre), (0, centre + y), (-x, centre)]
    radius = x - d.a_rim_width / s
    tri = d.a_triangle_size / 2
    base = centre - d.a_bar_width * .54
    bar = base + d.a_bar_width
    inner = .35 * x
    foot = (radius + inner - (bar - centre) / slope) / 2
    heel = centre + (radius - foot) * slope
    counter = [(-tri, base), (0, base - tri * slope), (tri, base)]
    if not 0 < tri < inner < foot < radius or counter[1][1] <= centre - radius * slope:
        raise ValueError("A counter or feet exceed the top face")
    opening = [(-radius, centre), (0, centre - radius * slope), (radius, centre),
               (foot, heel), (inner, bar), (-inner, bar), (-foot, heel)]
    shapes += [path("A", teal, top, opening), path("counter", ink, counter)]

    # Across either family of face edges, a local offset f projects to f*cos(a).
    f = d.frame_width / c
    m = (d.frame_width + d.inner_margin) / c
    h = size - 2 * m
    tip = size - .65 * f
    lip = f + .34 * f
    if h <= 0 or m + d.w_width >= tip or lip >= m:
        raise ValueError("C leaves insufficient space for W")
    outer_c = [(0, 0), (size, 0), (size, lip), (tip, lip), (tip, f), (f, f),
               (f, size-f), (tip, size-f), (tip, size-lip), (size, size-lip),
               (size, size), (0, size)]
    shapes.append(face("C", ink, left, outer_c))

    # Mirror the W about its local centre. Short flats on both tips preserve
    # the E4 silhouette. Relieve the middle join to avoid a dense dark spot.
    w = d.w_width
    stroke = .86 * d.letter_width / c
    mid = m + w / 2
    arm = [(m, m), (m+stroke, m), (m+.30*w, m+.55*h),
           (mid-.38*stroke, m), (mid+.38*stroke, m), (mid+.20*w, m+.55*h),
           (mid+.5*w-stroke, m), (mid+.5*w, m)]
    lower = [(mid+.26*w, m+h), (mid+.16*w, m+h), (mid, m+.43*h),
             (mid-.16*w, m+h), (mid-.26*w, m+h)]
    shapes.append(face("W", teal, left, arm + lower))

    # D has equal local cuts on the outside. The two inside cuts differ because
    # the normals of u-v and u+v scale differently under oblique projection.
    upper = max(0, q + f * (sqrt(2 * (1 - s)) - 2))
    lower = max(0, q + f * (sqrt(2 * (1 + s)) - 2))
    if not 0 < q < size/2 or upper + lower >= size - 2*f:
        raise ValueError("Invalid D chamfer")
    outer_d = [(0, 0), (size-q, 0), (size, q), (size, size-q), (size-q, size), (0, size)]
    inner_d = [(f, f), (size-f-upper, f), (size-f, f+upper), (size-f, size-f-lower),
               (size-f-lower, size-f), (f, size-f)]
    shapes.append(face("D", ink, right, outer_d, inner_d))

    stem = d.t_stem_width / (2*c)
    cap = m + d.letter_width / c
    mid = size / 2
    if 2*stem >= h or cap >= size-m or upper >= 2*(m-f):
        raise ValueError("Invalid T or insufficient clearance in D")
    t = [(m, m), (size-m, m), (size-m, cap), (mid+stem, cap), (mid+stem, size-m),
         (mid-stem, size-m), (mid-stem, cap), (m, cap)]
    shapes.append(face("T", teal, right, t))
    side = 2 * (max(edge_x, bottom, y - centre) + .035 * size)
    return side, edge_x, "\n".join(shapes)


def svg(box, content):
    coords = " ".join(number(x) for x in box)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{coords}">\n{content}\n</svg>\n'


# Custom uppercase outlines shared by the screen wordmark and horizontal logo.
GLYPHS = {
    "W": "M0 0H27L42 63 59 0H79L96 63 111 0H138L109 100H84L69 46 54 100H29Z",
    "A": "M0 100 40 0H69L109 100H81L74 81H35L28 100ZM43 60H66L54.5 29Z",
    "T": "M0 0H91V23H59V100H32V23H0Z",
    "C": "M96 22 76 37Q67 22 52 22C18 22 18 78 52 78Q67 78 76 63L96 78Q80 102 51 102C-17 102 -17 -2 51 -2Q80 -2 96 22Z",
    "D": "M0 0H41C111 0 111 100 41 100H0ZM26 23V77H40C74 77 74 23 40 23Z",
}


def generate(d=Design()):
    side, edge_x, drawing = symbol(d)
    icon = svg((-side/2, -side/2, side, side), drawing)
    letters = "\n".join(f'  <path transform="translate({at} 0)" d="{GLYPHS[k]}"/>'
                          for k, at in zip("WATCAD", (0, 129, 226, 325, 424, 542), strict=True))

    def layers(colors):
        return (f'<g fill="{colors.primary_color}" transform="translate(7 5.25)">\n{letters}\n</g>\n'
                f'<g fill="{colors.secondary_color}">\n{letters}\n</g>')

    x, y, width, height = 0, -2, 642, 109.25
    word = svg((x, y, width, height), f'<g fill-rule="evenodd">\n{layers(d)}\n</g>')
    scale = (side * .69) / height
    word_x = side * 1.16 - x*scale
    word_y = side * .5 - (y+height/2)*scale
    right = word_x + width * scale

    def horizontal(mark, colors):
        return (f'<g transform="translate({number(side/2)} {number(side/2)})">\n{mark}\n</g>\n'
                f'<g fill-rule="evenodd" transform="translate({number(word_x)} {number(word_y)}) '
                f'scale({number(scale)})">\n{layers(colors)}\n</g>')

    padding = .16 * side
    logo = svg((-padding, -padding, right + 2*padding, side + 2*padding), horizontal(drawing, d))
    # Centre the visible artwork in the workspace, excluding the icon's left margin.
    gray = replace(d, primary_color="#777777", secondary_color="#303030")
    _, _, gray_mark = symbol(gray)
    left = side / 2 - edge_x
    workspace = svg((left, 0, right - left, side), horizontal(gray_mark, gray))
    return {ASSETS / "app-icon.svg": icon, ASSETS / "wordmark.svg": word,
            ASSETS / "workspace.svg": workspace, BRAND / "watcad.svg": logo}


if __name__ == "__main__":
    for target, content in generate().items():
        target.write_text(content, encoding="utf-8")
        print(target.relative_to(ROOT))
