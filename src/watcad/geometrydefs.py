"""Names and argument order for the 3D construction definitions."""

# The field order doubles as the order in which picks advance. Keep variable
# length inputs (mean plane, spline and composite profiles) armed for more picks.
_CIRCLES = {
    "center_radius": ("Center and radius", "center plane radius"),
    "center_point": ("Center and point", "center plane point"),
    "two_points_radius": ("Two points and radius", "points plane radius solution"),
    "three_points": ("Three points", "points"),
    "center_axis": ("Center and axis", "center axis radius"),
}
METHODS = {
    "Plane": {
        "offset": ("Offset from plane", "plane offset reverse"),
        "parallel": ("Parallel through point", "plane point"),
        "angle": ("Angle / Normal to plane", "plane axis angle project reverse"),
        "three_points": ("Through three points", "points"),
        "two_lines": ("Through two lines", "lines"),
        "point_line": ("Through point and line", "point line"),
        "planar_curve": ("Through planar curve", "curve"),
        "normal": ("Normal to curve", "curve ratio point"),
        "tangent": ("Tangent to surface", "surface point"),
        "equation": ("Equation", "a b c d"),
        "mean": ("Mean through points", "points"),
        "between": ("Between", "planes ratio reverse"),
    },
    "Point": {
        "coordinates": ("Coordinates", "x y z origin"),
        "on_curve": ("On curve", "curve ratio"),
        "on_plane": ("On plane", "plane h v"),
        "on_surface": ("On surface", "surface u v"),
        "center": ("Circle / Sphere center", "curve"),
        "tangent": ("Tangent on curve", "curve direction solution"),
        "between": ("Between", "points ratio"),
    },
    "Line": {
        "two_points": ("Point-Point", "points"),
        "point_direction": ("Point-Direction", "point direction"),
        "angle": ("Angle / Normal to curve", "curve plane point angle"),
        "tangent": ("Tangent to curve", "curve point"),
        "normal": ("Normal to surface", "surface point"),
        "bisector": ("Bisecting", "lines solution"),
    },
    "Circle": _CIRCLES,
    "Arc": _CIRCLES,
}
SINGLE = {
    "Spline": "points closed start_tangent start_strength end_tangent end_strength",
    "Extrude": "profile direction length reverse",
    "Revolve": "profile axis angle reverse",
    "Fill": "profile",
    "Extract": "surface elements propagation",
    "Projection": "projected support direction nearest selected",
    "Boundary": "source mode selected",
    "Intersection": "first second selected",
    "Join": "elements tolerance connectivity manifold tangency keep_inputs",
    "Split": "target cutter other both keep remove keep_inputs",
    "Trim": "target cutter other other2 keep remove keep_inputs",
}


def parameters(kind, method):
    """Public arguments for a definition, shared by scripts and Part validation."""
    if kind in SINGLE:
        text = SINGLE[kind]
    elif method in METHODS[kind]:
        text = METHODS[kind][method][1]
    else:
        raise ValueError(f"Unknown method for {kind}.")
    if kind == "Line":
        text += " start end symmetric reverse upto"
    if kind == "Arc" and method not in ("three_points", "two_points_radius"):
        text += " start end"
    if (kind, method) in (("Point", "on_curve"), ("Plane", "normal")):
        text += " distance"
    if "surface" in text.split():
        text += " face"
    return text.split()
