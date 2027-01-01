"""Compact, self-contained schematics for the fixed KIN fixtures."""
from html import escape


def schematic(number, name):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 156" '
        'style="width:100%;max-width:400px" role="img" aria-label="' + escape(name) + '">',
        '<rect width="320" height="156" rx="6" fill="#f1f7fa"/>',
        '<g fill="none" stroke="#344e61" stroke-width="3" stroke-linejoin="round">',
    ]

    def path(d, color="#344e61", dash=False):
        style = ' stroke-dasharray="5,4"' if dash else ""
        parts.append(f'<path d="{d}" stroke="{color}"{style}/>')

    def circle(x, y, r=5, color="#344e61"):
        parts.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="white" stroke="{color}"/>')

    def label(x, y, text):
        parts.append(f'<text x="{x}" y="{y}" font-size="13" font-family="sans-serif" '
                     f'fill="#173548" stroke="none" text-anchor="middle">{escape(text)}</text>')

    def block(x, y):
        parts.append(f'<rect x="{x-18}" y="{y-12}" width="36" height="24" fill="white"/>')

    def bearing(x, y):
        path(f"M{x} {y}l-10 16h20Z")
        circle(x, y)

    drive = "#00857f"
    marker = "#d47413"
    if number == 1:
        path("M32 86H287 M32 94H287")
        block(94, 73)
        path("M120 73H239l-9 -6m9 6l-9 6", drive)
        label(185, 59, "125 mm/s")
        label(282, 119, "X")
    elif number in (2, 3, 13):
        path("M96 114L225 42" if number == 3 else "M146 128V22", drive, True)
        parts.append('<ellipse cx="146" cy="78" rx="65" ry="28" stroke="#00857f" '
                     f'transform="rotate({60 if number == 3 else 0} 146 78)"/>')
        x, y = (113.5, 21.7) if number == 3 else (211, 78)
        path(f"M146 78L{x} {y}")
        circle(146, 78)
        circle(x, y, color=marker)
        label(x+24, y+12, "Tip")
        label(222 if number == 3 else 164, 30, "n" if number == 3 else "Z")
        if number == 13:
            path("M66 124V28l-6 9m6 -9l6 9", drive)
            label(52, 144, "+Z")
    elif number in (4, 16):
        path("M45 99H290", "#8b9da9", True)
        path("M63 99V42", drive)
        path("M63 42L249 99 M206 114H292")
        bearing(63, 99)
        block(249, 99)
        circle(63, 42)
        circle(249, 99, color=marker)
        label(40, 72, "r")
        label(155, 55, "L")
        label(63, 133, "O")
        label(63, 28, "B")
        label(250, 133, "C")
        if number == 16:
            path("M231 72H279l-8 -5m8 5l-8 5", drive)
    elif number in (5, 15):
        path("M135 107H176", drive)
        path("M176 107L277 37L285 107")
        bearing(135, 107)
        bearing(285, 107)
        if number == 15:
            path("M176 107L91 30L36 107")
            bearing(36, 107)
            circle(91, 30, color=marker)
            label(68, 34, "C₂")
            label(36, 141, "D₂")
        circle(176, 107)
        circle(277, 37, color=marker)
        label(255, 33, "C₁")
        label(135, 141, "O")
        label(176, 131, "B")
        label(285, 141, "D₁")
    elif number == 6:
        for x, r, teeth, color in ((94, 26, 20, drive), (172, 52, 40, "#344e61")):
            circle(x, 78, r, color)
            label(x, 82, f"{teeth}T")
        path("M99 42Q72 39 58 65l-1 -11m1 11l10 -2", drive)
        path("M177 15Q224 21 235 68l-9 -6m9 6l4 -11")
    elif number == 7:
        circle(163, 61, 37, drive)
        circle(163, 61)
        path("M163 61V98 M42 98H282V112H42Z")
        path("M160 131H59l9 -6m-9 6l9 6", drive)
        label(179, 81, "r")
        label(204, 137, "−X")
    elif number == 8:
        path("M40 64H277V92H40Z")
        for x in range(44, 265, 18):
            path(f"M{x} 64l10 28", drive)
        block(142, 78)
        path("M142 41H236l-10 -6m10 6l-10 6", drive)
        label(252, 45, "+Z")
        label(142, 122, "8 mm/rev")
    elif number == 9:
        path("M32 106H160", drive)
        path("M160 106L274 40 M150 90L170 122")
        path("M160 106H279", "#8b9da9", True)
        circle(160, 106, color=marker)
        label(84, 91, "θ")
        label(250, 34, "ψ")
        label(245, 92, "30°")
    elif number == 10:
        path("M49 108L146 65L236 83L272 25")
        bearing(49, 108)
        for x, y, axis in ((49, 108, "Z"), (146, 65, "Y"), (236, 83, "X")):
            circle(x, y, color=drive)
            label(x, y-16, axis)
        circle(272, 25, color=marker)
        label(295, 32, "Tip")
    elif number in (11, 12):
        path("M125 98L213 30", drive, True)
        path("M125 98L75 28 M125 98L210 116")
        circle(125, 98, 10, drive)
        circle(75, 28, color=marker)
        circle(210, 116, color=marker)
        label(56, 34, "P₁")
        label(227, 122, "P₂")
        label(222, 29, "n")
        if number == 12:
            path("M142 98L254 72l-10 -4m10 4l-8 8", drive)
            label(272, 76, "v")
    elif number == 14:
        circle(83, 92, 38, drive)
        path("M83 92H121V52 M121 92H160 M239 116V23l-6 10m6 -10l6 10", drive)
        path("M121 92L239 64", "#8b9da9", True)
        circle(121, 92)
        circle(239, 64, color=marker)
        label(121, 40, "Observer")
        label(276, 68, "Target")
    else:
        raise ValueError("Unknown KIN schematic.")
    return "".join(parts) + "</g></svg>"
