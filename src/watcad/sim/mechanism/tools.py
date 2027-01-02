"""Commands for Simulation on a Product, independent of Part mesh tools."""
from functools import lru_cache

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QMenu, QToolBar

from ...assemblyicons import icon as assembly_icon
from ...chrome import _path, _INK, render_icon, single_activation
from ..icons import sim_icon

LABELS = {
    "case": "Kinematics…", "bodies": "Add Rigid Bodies…", "marker": "Marker…", "joint": "Joint…",
    "coupling": "Coupling…", "drive": "Drive…", "settings": "Calculation Settings…",
    "diagnose": "Check Mechanism", "compute": "Run Kinematics", "results": "Calculation Summary",
    "playback": "Playback…", "product_link": "Relink Product…",
}
_BLUE, _GOLD, _GREEN = "#85d6f8", "#ffc151", "#63dbb1"


def _circle(x, y, radius, color):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{color}"/>'


def _bar(d, width, color):
    return _path(d, _INK, width+3) + _path(d, color, width)


_LINK = _bar("M6 24L15 7L26 18", 4, _BLUE) + "".join(
    _circle(x, y, 3.5, _GOLD) for x, y in ((6, 24), (15, 7), (26, 18)))
_SHAPES = {
    "playback": _circle(16, 16, 13, "#c9efff") + _path("M12 8L24 16L12 24Z", _INK, 1.7, _GREEN),
    "product_link": _LINK + _bar("M13 11L20 18", 3, _GOLD),
    "case": _LINK + _path("M19 17L30 23L19 30Z", _INK, 1.7, _GREEN),
    "model": _LINK,
    "joint": (_bar("M3 26L15 15", 6, _BLUE) + _bar("M16 15L28 5", 6, _GREEN)
              + _circle(16, 15, 7.5, _GOLD) + _circle(16, 15, 3, "#eef6fc")),
    "marker": (_bar("M13 19L13 4M13 19L28 24M13 19L3 28", 2, _BLUE)
               + _path("M9 8L13 2L17 8Z M23 18L31 25L22 27Z M3 21L1 31L10 28Z", _INK, 1, _GOLD)
               + _circle(13, 19, 3, _GREEN)),
    "drive": (_circle(14, 17, 10, _BLUE) + _circle(14, 17, 4, "#edfaff")
              + _bar("M6 6A14 14 0 0 1 28 15", 2.5, _GOLD)
              + _path("M21 12L27 21L31 11Z", _INK, 1.6, _GOLD)),
    "coupling": (_circle(11, 19, 9.5, _BLUE) + _circle(24, 9, 6.5, _GREEN)
                 + _circle(11, 19, 3.5, _GOLD) + _circle(24, 9, 2.5, _GOLD)
                 + _path("M5 9L10 11L8 6 M22 19L28 17L26 23")),
    "settings": _circle(16, 16, 13, _BLUE) + _path("M16 7V16L23 21", _INK, 3) + _circle(16, 16, 2, _GOLD),
    "diagnose": _LINK + _bar("M12 22L18 28L29 14", 3, _GREEN),
    "results": _path("M5 2H27V30H5Z", _INK, 1.7, "#eef6fc") + _path("M10 9H22M10 16H22M10 23H22", "#177790", 3),
}


@lru_cache(maxsize=40)
def motion_icon(kind, error=False):
    if kind in ("body", "bodies", "ground", "reference"):
        return assembly_icon({"ground": "Fix", "reference": "Product"}.get(kind, "Part"), error=error)
    if kind in _SHAPES:
        return render_icon(_SHAPES[kind], error=error)
    return sim_icon(kind, error)


class MotionTools:
    def __init__(self, window):
        self.w = window
        self.menu = QMenu("Mechanism Analysis", window)
        self.menu.setIcon(motion_icon("model"))
        self.toolbar = bar = QToolBar("Kinematics", window)
        bar.setMovable(False)
        bar.setIconSize(QSize(26, 26))
        window.addToolBar(Qt.ToolBarArea.RightToolBarArea, bar)
        self.actions = {}
        for kind, text in LABELS.items():
            if kind in ("bodies", "drive", "diagnose"):
                self.menu.addSeparator()
                bar.addSeparator()
            action = window._action(text, lambda k=kind: self.invoke(k))
            action.setIcon(motion_icon(kind))
            self.menu.addAction(action)
            bar.addAction(action)
            button = bar.widgetForAction(action)
            button.setAccessibleName(text)
            single_activation(button)
            self.actions[kind] = action
        bar.hide()

    def invoke(self, kind):
        if tab := self.w.active_motion:
            tab.command(kind)

    def refresh(self):
        w = self.w
        tab = w.active_motion
        if not tab:
            return
        available = w.can_switch()
        for kind, action in self.actions.items():
            action.setEnabled(w.can_switch(playback=kind == "playback") and tab.can(kind))
        self.actions["product_link"].setVisible(tab.missing)
        for action, kind in ((w.delete_action, "delete"), (w.properties_action, "edit"),
                             (w.undo_action, "undo"), (w.redo_action, "redo")):
            action.setEnabled(available and tab.can(kind))
