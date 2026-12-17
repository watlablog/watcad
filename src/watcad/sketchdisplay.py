"""Part Design sketch visibility, picking and specification tree feedback."""

import math

import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QTreeWidgetItemIterator
from vtkmodules.vtkRenderingCore import vtkCellPicker

from .cadview import to_world
from .document import outline
from .sketch import materialize
from .sketchcanvas import HOVER, NORMAL, SELECTED


HIDDEN = "#a3b3c6"


def _mesh(sketch, frame, *, include_construction=False):
    """Batch all profile curves and isolated points into one pickable actor."""
    entities = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
    points, lines, vertices = [], [], []
    for entity in entities:
        # Explicit points are always construction geometry in the solver.
        if not include_construction and entity.get("construction") and entity["kind"] != "point":
            continue
        curve = outline(entity, samples=144)
        start = len(points)
        points.extend(curve)
        cells = vertices if len(curve) == 1 else lines
        cells.extend([len(curve), *range(start, len(points))])
    if points:
        return pv.PolyData(to_world(frame, points), lines=np.asarray(lines, dtype=int),
                           verts=np.asarray(vertices, dtype=int))


class SketchDisplay(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.view = window.viewport
        self.view.sketch_display = self
        self.tree = window.tree
        self.tree_view = self.tree.viewport()
        self.actors = {}
        self.items = {}
        self.visible = {}
        self.selected = self.hovered = None
        self.multiple = set()
        self.hidden_by_body = set()
        self._history = None
        self._states = {}
        self.picker = vtkCellPicker()
        self.picker.PickFromListOn()
        self.tree.setMouseTracking(True)
        self.view.interactor.setMouseTracking(True)
        for widget in (self.tree, self.tree_view, self.view.interactor):
            widget.installEventFilter(self)

    def _visibility(self):
        # History owns immutable document revisions. Keep visibility beside
        # them so a view change never dirties the part or adds an undo step.
        history = self.window.history
        if self._history is not history:
            self._history = history
            self._states.clear()
        document = history.document
        if id(document) not in self._states:
            previous = history.undo_stack[-1][0] if history.undo_stack else None
            used = {f["sketch_id"] for f in document.features}
            old_used = {f["sketch_id"] for f in previous.features} if previous else set()
            old = self._states.get(id(previous), {})
            changed = used ^ old_used
            visible = {}
            for sketch in document.sketches:
                sid = sketch["id"]
                # Recompute the default only on first use or last release.
                visible[sid] = old[sid] if sid in old and sid not in changed else sid not in used
            self._states[id(document)] = visible
            # A commit after Undo discards the redo branch. IDs allocated on
            # that branch can be reused for entirely different sketches.
            live = {id(entry[0]) for entry in history.undo_stack + history.redo_stack}
            live.add(id(document))
            self._states = {key: value for key, value in self._states.items() if key in live}
        return self._states[id(document)]

    def refresh(self):
        """Rebuild after a snapshot swap. A preview can move support frames,
        but only a committed feature may consume and hide its sketch.
        """
        self.actors.clear()
        self.picker.InitializePickList()
        self.selected = self.hovered = None
        self.multiple.clear()
        self.visible = self._visibility()
        self.hidden_by_body = {s["id"] for s in self.window.history.document.sketches
                               if s.get("body_id", 0) in self.window.hidden_bodies}
        self.items = {}
        iterator = QTreeWidgetItemIterator(self.tree)
        while (item := iterator.value()) is not None:
            key = item.data(0, Qt.ItemDataRole.UserRole)
            if key and key[0] == "sketch":
                self.items.setdefault(key[1], []).append(item)
            iterator += 1
        for sketch in self.window.history.document.sketches:
            self._display(sketch)
        if self.window.state == "FeatureDefinition":
            self.feature_selection_changed()
        self.view.redraw()

    def _display(self, sketch):
        sid = sketch["id"]
        hidden = sid in self.hidden_by_body
        if not hidden and self.visible[sid] and sid in self.view.snapshot["frames"]:
            mesh = _mesh(sketch, self.view.snapshot["frames"][sid])
            if mesh is not None:
                actor = self.view.add_mesh(mesh, color=NORMAL, line_width=2, point_size=7,
                                           lighting=False, reset_camera=False, render=False)
                actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -4)
                self.actors[sid] = actor
                self.picker.AddPickList(actor)
        elif sid in self.actors:
            actor = self.actors.pop(sid)
            self.picker.DeletePickList(actor)
            self.view.remove_actor(actor, reset_camera=False, render=False)
        self._style(sid)
        for item in self.items[sid]:
            state = "Visible" if self.visible[sid] else "Hidden"
            if hidden:
                state += " (body hidden)"
            if "isolated" in sketch["support"]:
                state += " · Isolated support"
            item.setToolTip(0, f"{state} — Space to toggle visibility. Double-click to edit.")

    def _style(self, sid):
        if sid is None:
            return
        color, width = NORMAL, 2
        if not self.visible[sid] or sid in self.hidden_by_body:
            color = HIDDEN
        elif sid == self.selected or sid in self.multiple:
            color, width = SELECTED, 4
        elif sid == self.hovered:
            color, width = HOVER, 3
        if sid in self.actors:
            prop = self.actors[sid].prop
            prop.color, prop.line_width, prop.point_size = color, width, 5 + width
        for item in self.items[sid]:
            item.setForeground(0, QBrush(QColor(color)))

    def highlight_dependency(self, sid):
        """Preview even a consumed profile without changing its visibility or pick list."""
        self.select(sid, from_tree=True)
        history = self.window.history
        sketch = history.document.sketch(sid)
        # A parent can consist solely of the construction line used as an axis.
        if sid in self.actors and not any(e.get("construction") for e in sketch["entities"]):
            return
        mesh = _mesh(sketch, history.snapshot["frames"][sid], include_construction=True)
        if mesh is not None:
            actor = self.view.add_mesh(mesh, color=SELECTED, line_width=4, point_size=8,
                                       lighting=False, pickable=False, reset_camera=False, render=False)
            actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
            actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -5)
            self.view.overlays.append(actor)
            self.view.redraw()

    def suspend(self):
        """Keep the Part Design actors out of the Sketcher view."""
        self.view.pointer.cancel()
        self.hover(None)
        for actor in self.actors.values():
            actor.SetVisibility(False)

    def bounds(self, fallback):
        boxes = [actor.bounds for actor in self.actors.values()]
        if not boxes:
            return fallback
        if self.view.data is not None:
            boxes.append(fallback)
        boxes = np.asarray(boxes)
        low, high = boxes[:, ::2].min(axis=0), boxes[:, 1::2].max(axis=0)
        if max(high - low) < 1e-6:
            low, high = low - 5, high + 5
        return tuple(np.column_stack((low, high)).ravel())

    def after_exit(self, sid):
        if sid not in self.actors:
            return
        self.select(sid)
        # Preserve the user's previous orientation and zoom when possible.
        view = self.view
        for point in self.actors[sid].mapper.dataset.points:
            x, y = view.qt_position(point)
            if not (4 < x < view.width() - 4 and 4 < y < view.height() - 4):
                view.fit()
                break

    def toggle(self, sid):
        if self.window.busy or self.window.state != "Idle" or sid not in self.visible:
            return
        self.window.preselection.clear()
        self.visible[sid] = not self.visible[sid]
        self._display(self.window.history.document.sketch(sid))
        self.view.redraw()

    def _tree_id(self, pos):
        item = self.tree.itemAt(pos)
        key = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        return key[1] if key and key[0] == "sketch" else None

    def hover(self, sid, *, render=True):
        if self.hovered == sid:
            return
        previous, self.hovered = self.hovered, sid
        self._style(previous)
        self._style(sid)
        if render:
            self.view.render()

    def clear_selection(self):
        self.select_multiple(set())
        previous, self.selected = self.selected, None
        self.hover(None)
        if previous is not None:
            self._style(previous)
            self.view.render()

    def select(self, sid, *, from_tree=False):
        self.select_multiple(set())
        window = self.window
        if window.state == "FeatureDefinition":
            combo = window.panel.sketch
            if combo.findData(sid) < 0:
                return
            if combo.currentData() != sid:
                combo.setCurrentIndex(combo.findData(sid))
                return
        window._syncing = True
        try:
            self.view.clear_overlays()
            if not window.preview_active:
                self.view.select(None)
            if not from_tree:
                self.tree.setCurrentItem(self.items[sid][0])
                self.tree.scrollToItem(self.items[sid][0])
        finally:
            window._syncing = False
        window.selected_support = None
        window.selected_key = ("sketch", sid)
        if not from_tree:
            window.part_tree.linked = True
            window.delete_action.setEnabled(False)
        window.selection_label.setText(self.items[sid][0].text(0))
        previous, self.selected = self.selected, sid
        self._style(previous)
        self._style(sid)
        self.view.render()
        window._prompt()

    def select_multiple(self, ids):
        changed = self.multiple ^ ids
        self.multiple = ids
        for sid in changed:
            self._style(sid)
        if changed:
            self.view.render()

    def tree_selected(self, key):
        self.select_multiple(set())
        if key[0] != "sketch":
            previous, self.selected = self.selected, None
            self._style(previous)
            if previous is not None:
                self.view.render()
            return False
        if not self.window.busy and self.window.state in ("Idle", "FeatureDefinition"):
            self.select(key[1], from_tree=True)
        return True

    def feature_selection_changed(self):
        panel = self.window.panel
        if self.window.state != "FeatureDefinition" or panel is None:
            return
        sid = panel.sketch.currentData()
        if sid is not None:
            self.select(sid)
        elif self.selected is not None:
            self.view.select(None)

    def pick(self, x, y):
        window = self.window
        if not self.actors or window.busy or window.state not in ("Idle", "FeatureDefinition"):
            return None
        view = self.view
        if view.mode == "edge" and window.state == "Idle":
            return None
        width, height = view.render_window.GetSize()
        if not width or not height:
            return None
        self.picker.SetTolerance(6 * width / max(1, view.width()) / math.hypot(width, height))
        if not self.picker.Pick(*view._display_xy(x, y), 0, view.renderer):
            return None
        point = np.asarray(self.picker.GetPickPosition())
        surface = view.pick_surface(*view.qt_position(point))
        if surface and np.dot(point - surface[1], view.camera.direction) > .05:
            return None
        picked = self.picker.GetActor()
        sid = next((sid for sid, actor in self.actors.items() if actor == picked), None)
        if window.state == "FeatureDefinition" and sid is not None and window.panel.sketch.findData(sid) < 0:
            return None
        return sid

    def click(self, x, y):
        sid = self.pick(x, y)
        if sid is None:
            return False
        self.select(sid)
        return True

    def eventFilter(self, obj, event):
        window = self.window
        if window.busy or window.state not in ("Idle", "FeatureDefinition"):
            return False
        kind = event.type()
        if (kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Space
                and not event.modifiers() and window.state == "Idle" and self.selected is not None):
            if not event.isAutoRepeat():
                self.toggle(self.selected)
            return True
        # Idle picks (including sketches) share Preselection's hit priority.
        if window.state == "FeatureDefinition":
            panel = window.panel
            if panel is None:
                return False
            if (kind in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel)
                    or self.view.navigating or panel.target in ("direction", "axis")):
                self.hover(None)
            elif kind == QEvent.Type.MouseMove and not event.buttons():
                if obj is self.tree_view:
                    sid = self._tree_id(event.position().toPoint())
                    self.hover(sid if sid is not None and panel.sketch.findData(sid) >= 0 else None)
                elif obj is self.view.interactor:
                    self.hover(self.pick(event.position().x(), event.position().y()))
        elif (kind == QEvent.Type.MouseButtonDblClick and obj is self.view.interactor
              and event.button() == Qt.MouseButton.LeftButton and not self.view.pointer.buttons
              and window.state == "Idle"):
            sid = self.pick(event.position().x(), event.position().y())
            if sid is not None:
                window._open_sketch(None, sid)
                return True
        return False
