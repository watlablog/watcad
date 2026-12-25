"""Graphic properties for Part Design and Sketcher. No modeling worker calls."""

from copy import deepcopy
from dataclasses import replace

from PySide6.QtCore import QPoint, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QInputDialog, QLabel, QMenu, QSlider, QSpinBox, QToolBar, QToolButton,
)

from .external import topology_key
from .graphics import change, clear_sketch_overrides, reset_targets, style


# Body edits made inside Sketcher share its local undo stack until Exit.
_DRAFT = "_part_appearance"
_CLEARED = "_reset_sketch_appearance"
_PALETTE = (("Silver", "#aec2d0"), ("White", "#ffffff"), ("Charcoal", "#24394d"),
            ("Blue", "#3d82e0"), ("Cyan", "#1bc9d3"), ("Green", "#42ba72"),
            ("Yellow", "#ffda59"), ("Orange", "#fa9036"), ("Red", "#e25750"),
            ("Purple", "#a97ee3"))


def _swatch(color):
    pixmap = QPixmap(32, 24)
    pixmap.fill(QColor(color))
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


class AppearanceController:
    def __init__(self, window):
        self.window = window
        self._rendered = self._bodies = self._selection = None
        self._preview = None
        bar = self.toolbar = QToolBar("Graphic Properties", window)
        bar.setMovable(False)
        bar.setIconSize(QSize(16, 12))
        window.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        self.target = QComboBox()
        self.target.setAccessibleName("Graphic properties target")
        self.target.setMinimumContentsLength(11)
        self.target.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.target)
        self.color = QToolButton()
        self.color.setAccessibleName("Color")
        self.color.setToolTip("Color")
        self.color.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.color.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.color.setMinimumWidth(92)
        colors = QMenu(self.color)
        self.color.setMenu(colors)
        self._add_colors(colors)
        bar.addWidget(self.color)
        bar.addSeparator()
        bar.addWidget(QLabel(" Transparency "))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setFixedWidth(110)
        self.slider.setAccessibleName("Transparency")
        self.slider.valueChanged.connect(self._slide)
        self.slider.sliderReleased.connect(self._release)
        bar.addWidget(self.slider)
        self.percent = QSpinBox()
        self.percent.setAccessibleName("Transparency percentage")
        self.percent.setRange(-1, 100)
        self.percent.setSpecialValueText("Mixed")
        self.percent.setSuffix(" %")
        self.percent.setKeyboardTracking(False)
        self.percent.valueChanged.connect(self._percent_changed)
        bar.addWidget(self.percent)

    @property
    def view(self):
        return self.window.viewport

    @property
    def editor(self):
        return self.view.sketch_editor if self.view is not None else None

    def _properties(self):
        original = self.window.history.document.appearance
        return self.editor.sketch.get(_DRAFT, original) if self.editor else original

    def _can_edit(self):
        w, editor = self.window, self.editor
        if not w.history or w.active_product or w.active_simulation or w.busy or w.state not in ("Idle", "Sketcher"):
            return False
        return (not editor or (not editor.solving and editor.input is None
                               and editor.tool != "constraints"))

    def _sketch_key(self, ref):
        if ref[0] in ("e", "p", "start", "end"):
            return ("element", self.editor.sketch["id"], tuple(ref))
        if ref[0] == "external":
            entry = self.editor.selection_sketch.get("external_refs", {}).get(ref[1])
            return entry.get("key") if entry else None
        return None

    def _tree_targets(self, keys):
        if not keys:
            return ()
        doc = self.window.history.document
        live = {("body", b["id"]) for b in doc.bodies if "pending" not in b}
        live.update(("sketch", s["id"]) for s in doc.sketches)
        live.update(("geometry", g["id"]) for g in doc.geometry_features)
        live.update(("group", g["id"]) for g in doc.geometry_groups)
        return tuple(keys) if all(k in live for k in keys) else ()

    def _selected(self):
        w = self.window
        if self.editor:
            return tuple(self._sketch_key(ref) for ref in self.editor.selection)
        if w.state == "Idle" and w.part_selection.items:
            # Planes have no graphic properties. A boundary without a stable
            # key must not disable the rest of a mixed selection, or cause
            # an edit to fall back to the owning body.
            keys = tuple(item.key for item in w.part_selection.items if item.kind != "plane")
            return tuple(key for key in keys if key is not None) or keys
        if self.view.selection is not None:
            hit = self.view.selection
            return (topology_key(self.view.snapshot, hit.kind, hit.index),)
        # The current row can still be a single member of a multi-selection
        # until Qt delivers the deferred tree selection update.
        keys = w.part_tree.keys() if not w.part_tree.linked else ()
        if not keys and w.selected_key is not None:
            keys = (w.selected_key,)
        return self._tree_targets(keys)

    def targets(self):
        if not self.window.history:
            return ()
        body = self.target.currentData()
        return (("body", body),) if body is not None else self._selected()

    def _style(self, key):
        if key[0] == "element":
            base = style(self._properties(), ("sketch", key[1]))
            return {**base, **self.editor.sketch.get("appearance", {}).get(key[2], {})}
        if key[0] in ("group", "geometry"):
            from .geometryview import properties
            return properties(self.window.history.document, self.view.geometry_layer.values, key, self._properties())
        return style(self._properties(), key)

    def refresh(self, *_):
        w = self.window
        if not w.history:
            self._selection = self._bodies = self._rendered = self._preview = None
            with QSignalBlocker(self.target):
                self.target.clear()
        active = self._can_edit()
        self.target.setEnabled(active)
        if active:
            bodies = [(b["id"], b["name"]) for b in w.history.document.bodies if "pending" not in b]
            selected = self._selected()
            # Even a change involving only datums should leave an explicitly
            # chosen Body and switch the toolbar back to Selection.
            identity = (id(w.history), self.editor, selected, w.part_selection.items)
            if bodies != self._bodies or self._selection != identity:
                with QSignalBlocker(self.target):
                    if bodies != self._bodies:
                        self.target.clear()
                        self.target.addItem("Selection", None)
                        for identifier, name in bodies:
                            self.target.addItem(name, identifier)
                        self._bodies = bodies
                    self.target.setCurrentIndex(0)
                self._selection = identity
            if self.editor and self._properties() != self._rendered:
                self.render()
        keys = self.targets() if active else ()
        enabled = bool(keys and all(keys))
        for widget in (self.color, self.slider, self.percent):
            widget.setEnabled(enabled)
        if self._preview is not None:
            return
        self.target.setToolTip("No stable reference. Select a body instead." if None in keys else "")
        values = [self._style(k) for k in keys] if enabled else []
        colors = {s["color"] for s in values}
        transparencies = {s["transparency"] for s in values}
        self.color.setIcon(_swatch(next(iter(colors))) if len(colors) == 1 else QIcon())
        self.color.setText("Mixed" if len(colors) > 1 else "Color")
        with QSignalBlocker(self.slider), QSignalBlocker(self.percent):
            mixed = len(transparencies) > 1
            value = next(iter(transparencies), 0)
            self.percent.setMinimum(-1 if mixed else 0)
            self.percent.setSpecialValueText("Mixed" if mixed else "")
            self.percent.setValue(-1 if mixed else value)
            self.slider.setValue(50 if mixed else value)

    def render(self, properties=None, *, preview=False):
        if not self.window.history:
            return
        properties = self._properties() if properties is None else properties
        self.view.set_graphics(self.view.snapshot, properties, preview=preview)
        self._rendered = properties
        self.window.sketch_display.set_graphics(properties, preview=preview)
        self.view.geometry_layer.paint(properties)
        self.view.redraw()

    def _preview_value(self, values, keys=None):
        properties = self._properties().copy()
        keys = self.targets() if keys is None else keys
        for key in keys:
            if key and key[0] != "element":
                properties[key] = {**properties.get(key, {}), **values}
        self._preview = values
        if "color" in values:
            self.color.setIcon(_swatch(values["color"]))
        self.render(properties, preview=True)

    def _slide(self, value):
        if self.slider.isSliderDown():
            with QSignalBlocker(self.percent):
                self.percent.setValue(value)
            self._preview_value({"transparency": value})
        else:
            self.apply({"transparency": value})

    def _release(self):
        if self._preview is not None:
            self.apply(self._preview)

    def _percent_changed(self, value):
        if value >= 0:
            self.apply({"transparency": value})

    def _add_colors(self, menu, keys=None):
        for name, value in _PALETTE:
            action = menu.addAction(_swatch(value), name)
            action.triggered.connect(lambda checked=False, v=value: self.apply({"color": v}, keys))
        menu.addSeparator()
        menu.addAction("Custom...", lambda: self.choose_color(keys))

    def choose_color(self, keys=None):
        targets = self.targets() if keys is None else keys
        if not targets or not all(targets):
            return
        dialog = QColorDialog(QColor(self._style(targets[0])["color"]), self.window)
        dialog.setWindowTitle("Color")
        dialog.currentColorChanged.connect(lambda c: self._preview_value({"color": c.name()}, targets))
        if dialog.exec():
            self.apply({"color": dialog.selectedColor().name()}, keys)
        else:
            self._preview = None
            self.render()
            self.refresh()
        dialog.deleteLater()

    def add_edits(self, menu, keys):
        if not self._can_edit():
            return
        keys = self._tree_targets(keys)
        if not keys:
            return
        styles = [self._style(key) for key in keys]
        colors = menu.addMenu("Color")
        transparency = menu.addMenu("Transparency")
        for submenu, field in ((colors, "color"), (transparency, "transparency")):
            if len({s[field] for s in styles}) > 1:
                submenu.addAction("Mixed").setEnabled(False)
                submenu.addSeparator()
        self._add_colors(colors, keys)

        def custom():
            value, ok = QInputDialog.getInt(self.window, "Transparency", "Transparency (%)",
                                            styles[0]["transparency"], 0, 100)
            if ok:
                self.apply({"transparency": value}, keys)

        for value in (0, 25, 50, 75, 100):
            action = transparency.addAction(f"{value}%")
            action.triggered.connect(lambda checked=False, v=value: self.apply({"transparency": v}, keys))
        transparency.addSeparator()
        transparency.addAction("Custom...", custom)

    def _reset_targets(self, keys):
        draft = self.editor.sketch if self.editor else None
        return reset_targets(self.window.history.document, keys, properties=self._properties(),
                             edited=draft, cleared=draft.get(_CLEARED, ()) if draft else ())

    def apply(self, values, keys=None):
        w, editor = self.window, self.editor
        explicit = keys is not None
        keys = self.targets() if keys is None else keys
        self._preview = None
        if not self._can_edit() or not keys or not all(keys):
            return
        if values is None:
            keys = self._reset_targets(keys)
            if not keys:
                return
        elif explicit:
            # A tree edit targets the captured rows even when the toolbar
            # previously named a specific body. Refresh it on Selection.
            with QSignalBlocker(self.target):
                self.target.setCurrentIndex(0)
        w.preselection.clear(render=False)
        properties = deepcopy(self._properties())
        if editor:
            draft = deepcopy(editor.sketch)
            for key in keys:
                if key[0] == "element":
                    # Only a tree reset can reach other sketches from here.
                    # Keep it in this sketch's undo history until Exit.
                    if key[1] != draft["id"]:
                        draft.setdefault(_CLEARED, set()).add(key[1])
                        continue
                    change(draft.setdefault("appearance", {}), key[2], values)
                    if not draft["appearance"]:
                        del draft["appearance"]
                else:
                    change(properties, key, values)
            if properties != w.history.document.appearance:
                draft[_DRAFT] = properties
            else:
                draft.pop(_DRAFT, None)
            editor.session.commit(draft, replace(editor.session.result, sketch=draft))
            editor.draw()
        else:
            reset_sketches = set()
            for key in keys:
                if key[0] == "element":
                    reset_sketches.add(key[1])
                else:
                    change(properties, key, values)
            if reset_sketches or properties != w.history.document.appearance:
                doc = w.history.document.clone()
                doc.appearance = properties
                clear_sketch_overrides(doc, reset_sketches)
                w.history.commit(doc, w.history.snapshot)
                w.sketch_display.visible = w.sketch_display._visibility()
                w.sketch_display.refresh_markers(reset_sketches)
                w.update_title()
                w._set_busy(False)
        self.render()
        self.refresh()

    def merge(self, document, sketch):
        document.appearance = sketch.pop(_DRAFT, document.appearance)
        clear_sketch_overrides(document, sketch.pop(_CLEARED, ()))

    def changed(self, document):
        return (document.appearance != self.window.history.document.appearance
                or bool(self.editor.sketch.get(_CLEARED)))

    def finish_empty(self, document):
        w = self.window
        existing = w.history.document.clone()
        existing.appearance = document.appearance
        clear_sketch_overrides(existing, self.editor.sketch.get(_CLEARED, ()))
        w._end_panel()
        w.history.commit(existing, w.history.snapshot)
        w._show_document()

    def finish_if_graphics_only(self, document, sketch):
        w = self.window
        original = w.history.document
        sid = sketch["id"]
        try:
            previous = original.sketch(sid)
        except StopIteration:
            return False
        if not self.changed(document) and previous.get("appearance") == sketch.get("appearance"):
            return False
        if {**previous, "appearance": None} != {**sketch, "appearance": None}:
            return False
        w._end_panel()
        w.history.commit(document, w.history.snapshot)
        w._show_document()
        w.sketch_display.after_exit(sid)
        return True

    def add_reset(self, menu, keys):
        if not self._can_edit() or not keys or not all(keys):
            return

        enabled = bool(self._reset_targets(keys))
        if not enabled and any(k[0] in ("part", "feature") for k in keys):
            return
        action = menu.addAction("Reset Property", lambda: self.apply(None, keys))
        action.setEnabled(enabled)

    def context_menu(self, x, y):
        w = self.window
        if not self._can_edit():
            return
        if self.editor:
            if self.editor.tool != "Select":
                return
            ref = self.editor.hit(self.view.plane_coordinates(x, y))
            key = self._sketch_key(ref) if ref else None
        else:
            hit = w.preselection._pick(x, y)
            if not hit or hit[0] == "plane":
                return
            key = hit if hit[0] in ("sketch", "geometry") else topology_key(self.view.snapshot, *hit)
        if key is None:
            return
        menu = QMenu(self.view)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        selection = self._selected()
        self.add_reset(menu, selection if key in selection and all(selection) else (key,))
        menu.popup(self.view.mapToGlobal(QPoint(round(x), round(y))))
