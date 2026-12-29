"""Part Design sketch visibility, picking and specification tree feedback."""

import math

import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QTreeWidgetItemIterator
from vtkmodules.vtkRenderingCore import vtkCellPicker, vtkRenderer

from .cadview import to_world
from .document import outline
from .graphics import rgba, style
from .sketch import materialize, position
from .sketchcanvas import HOVER, NORMAL, SELECTED
from .displaylayers import set_cell_colors


HIDDEN = "#a3b3c6"


def _mesh(sketch, frame, *, include_construction=False, cell_refs=None):
    """Batch all profile curves and isolated points into one pickable actor."""
    entities = materialize(sketch) if sketch.get("version") == 2 else sketch["entities"]
    points, lines, vertices = [], [], []
    curves, markers = [], []
    for entity in entities:
        # Explicit points are always construction geometry in the solver.
        if not include_construction and entity.get("construction") and entity["kind"] != "point":
            continue
        curve = outline(entity, samples=144)
        start = len(points)
        points.extend(curve)
        cells = vertices if len(curve) == 1 else lines
        cells.extend([len(curve), *range(start, len(points))])
        if entity["kind"] == "point":
            markers.append(("p", entity["point"]))
        else:
            curves.append(("e", entity["id"]))
    if cell_refs is not None:
        # Endpoints and centers are normally editing handles. Draw them in
        # 3D only when explicitly styled. VTK stores vertex cells first.
        for ref in sketch.get("appearance", {}):
            if ref[0] in ("p", "start", "end") and ref not in markers:
                vertices.extend((1, len(points)))
                points.append(position(sketch, ref))
                markers.append(ref)
        cell_refs.extend(markers + curves)
    if points:
        return pv.PolyData(to_world(frame, points), lines=np.asarray(lines, dtype=int),
                           verts=np.asarray(vertices, dtype=int))


class SketchDisplay(QObject):
    def __init__(self, window):
        super().__init__(window.viewport)
        self.window = window
        self.view = window.viewport
        self.view.sketch_display = self
        self.tree = window.tree
        self.tree_view = self.tree.viewport()
        self.actors = {}
        self.cell_refs = {}
        self.graphics = {}
        self.items = {}
        self.visible = {}
        self.selected = self.hovered = None
        self.multiple = set()
        self.hidden_by_body = set()
        self._history = None
        self._states = {}
        # Keep the model's color but start a fresh depth buffer for sketches.
        # Sketches still depth-test against each other, and the orientation
        # marker occupies the next layer above them.
        self.renderer = vtkRenderer()
        self.renderer.SetLayer(1)
        self.renderer.PreserveColorBufferOn()
        self.renderer.PreserveDepthBufferOff()
        self.renderer.InteractiveOff()
        self.renderer.DrawOff()
        self.renderer.SetActiveCamera(self.view.camera)
        render_window = self.view.render_window
        render_window.SetNumberOfLayers(max(3, render_window.GetNumberOfLayers()))
        render_window.AddRenderer(self.renderer)
        self._highlight = None
        self.picker = vtkCellPicker()
        self.picker.PickFromListOn()
        self.tree.setMouseTracking(True)
        self.view.interactor.setMouseTracking(True)
        for widget in (self.tree, self.tree_view, self.view.interactor):
            widget.installEventFilter(self)

    def clear_highlight(self):
        if self._highlight is not None:
            self.renderer.RemoveActor(self._highlight)
            self.view.overlays.remove(self._highlight)
            self._highlight = None
            if not self.actors:
                self.renderer.DrawOff()

    def clear(self):
        self.clear_highlight()
        self.picker.InitializePickList()
        self.renderer.RemoveAllViewProps()
        self.renderer.DrawOff()
        self.actors.clear()
        self.cell_refs.clear()

    def dispose(self):
        self.clear()
        self.view.render_window.RemoveRenderer(self.renderer)

    def _add_actor(self, mesh, *, pickable=True):
        actor = pv.Actor(mapper=pv.DataSetMapper(mesh))
        actor.prop.lighting = False
        actor.pickable = pickable
        self.renderer.AddActor(actor)
        self.renderer.DrawOn()
        return actor

    def _visibility(self, history=None):
        # History owns immutable document revisions. Keep visibility beside
        # them so a view change never dirties the part or adds an undo step.
        if history is None:
            history = self.window.history
        if self._history is not history:
            self._history = history
            self._states.clear()
        document = history.document
        if id(document) not in self._states:
            previous = history.undo_stack[-1][0] if history.undo_stack else None
            used = {f["sketch_id"] for f in document.features if "sketch_id" in f}
            old_used = {f["sketch_id"] for f in previous.features if "sketch_id" in f} if previous else set()
            old = self._states.get(id(previous), {})
            changed = used ^ old_used
            visible = {}
            for sketch in document.sketches:
                sid = sketch["id"]
                # Recompute the default only on first use or last release.
                visible[sid] = old[sid] if sid in old and sid not in changed else sid not in used
            self._states[id(document)] = visible
            # A commit after Undo discards the redo branch and its view states.
            live = {id(entry[0]) for entry in history.undo_stack + history.redo_stack}
            live.add(id(document))
            self._states = {key: value for key, value in self._states.items() if key in live}
        return self._states[id(document)]

    def restore_visibility(self, visible_ids):
        """Seed a newly opened history before building its first actors."""
        visible = set(visible_ids)
        state = self._visibility()
        state.update({sid: sid in visible for sid in state})

    def sync_visibility(self):
        self.visible = self._visibility()

    def preserve_visibility(self, history):
        """Carry view-only visibility across a script edit, even on another tab."""
        visible = self.visible
        self.visible = self._visibility(history)
        self.visible.update(visible)

    def refresh(self):
        """Rebuild after a snapshot swap. A preview can move support frames,
        but only a committed feature may consume and hide its sketch.
        """
        self.clear()
        self.renderer.SetActiveCamera(self.view.camera)
        self.view.renderer.axes_widget.GetRenderer().SetLayer(2)
        self.selected = self.hovered = None
        self.multiple.clear()
        self.sync_visibility()
        self.graphics = self.window.history.document.appearance
        self.hidden_by_body = {s["id"] for s in self.window.history.document.sketches
                               if s.get("body_id", 0) in self.window.manager.active.display_hidden}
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

    def _remove_actor(self, sid):
        actor = self.actors.pop(sid)
        self.cell_refs.pop(sid, None)
        self.picker.DeletePickList(actor)
        self.renderer.RemoveActor(actor)
        if not self.actors:
            self.renderer.DrawOff()

    def refresh_markers(self, sketch_ids):
        """Discard extra point cells after clearing endpoint or center styles."""
        for sid in sketch_ids:
            if sid in self.actors:
                self._remove_actor(sid)
                self._display(self.window.history.document.sketch(sid))

    def _display(self, sketch):
        sid = sketch["id"]
        hidden = sid in self.hidden_by_body
        allowed = self.view.sketch_frame is None or ("sketch", sid) in self.view.sketch_revealed
        if allowed and not hidden and self.visible[sid] and sid in self.view.snapshot["frames"]:
            solved = self.view.snapshot.get("resolved_sketches", {}).get(sid, sketch)
            solved = {**solved, "appearance": sketch.get("appearance", {})}
            refs = self.cell_refs[sid] = []
            mesh = _mesh(solved, self.view.snapshot["frames"][sid], cell_refs=refs)
            if mesh is not None:
                actor = self._add_actor(mesh)
                self.actors[sid] = actor
                self.picker.AddPickList(actor)
        elif sid in self.actors:
            self._remove_actor(sid)
        self._style(sid)
        for item in self.items[sid]:
            state = "Visible" if self.visible[sid] else "Hidden"
            if hidden:
                state += " (body hidden)"
            if "isolated" in sketch["support"]:
                state += " · Isolated support"
            item.setToolTip(0, f"{state} — Space to toggle visibility. Double-click to edit.")

    def set_graphics(self, properties, *, preview=False):
        self.graphics = properties
        for sid in self.actors:
            self._style(sid, preview=preview)

    def _style(self, sid, *, preview=False):
        if sid is None:
            return
        color, width = NORMAL, 2
        if not self.visible[sid] or sid in self.hidden_by_body:
            color = HIDDEN
        elif not preview and (sid == self.selected or sid in self.multiple):
            color, width = SELECTED, 4
        elif not preview and sid == self.hovered:
            color, width = HOVER, 3
        tree_color = color
        if sid in self.actors:
            actor = self.actors[sid]
            actor.mapper.ScalarVisibilityOff()
            prop = actor.prop
            if color == NORMAL:
                base = style(self.graphics, ("sketch", sid))
                overrides = self.window.history.document.sketch(sid).get("appearance", {})
                if overrides or base["transparency"]:
                    colors = [rgba({**base, **overrides.get(ref, {})}) for ref in self.cell_refs[sid]]
                    set_cell_colors(actor, np.asarray(colors, dtype=np.uint8))
                color = base["color"]
            # VTK line widths are physical pixels. Keep white contours
            # legible over the light grey body on Retina displays.
            width += max(0, self.view.devicePixelRatioF() - 1)
            prop.color, prop.line_width, prop.point_size = color, width, 5 + width
        for item in self.items[sid]:
            item.setForeground(0, QBrush(QColor(tree_color)))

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
            actor = self._highlight = self._add_actor(mesh, pickable=False)
            actor.prop.color, actor.prop.line_width, actor.prop.point_size = SELECTED, 4, 8
            self.view.overlays.append(actor)
            self.view.redraw()

    def suspend(self):
        """Keep the Part Design actors out of the Sketcher view."""
        self.view.pointer.cancel()
        self.hover(None)
        self.renderer.DrawOff()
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
        self.set_visibility((sid,), not self.visible[sid])
        self.view.redraw()

    def set_visibility(self, ids, visible):
        if ids and self.view.sketch_frame is not None:
            # An explicitly shown reference can still have a suspended actor.
            self.visible.update(dict.fromkeys(ids, visible))
            self.refresh()
            return
        for sid in ids:
            if self.visible[sid] != visible:
                self.visible[sid] = visible
                self._display(self.window.history.document.sketch(sid))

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
        window = self.window
        if not from_tree and window.state == "Idle":
            window.part_selection.pick(("sketch", sid))
            return
        self.select_multiple(set())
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

    def select_picks(self, ids, single):
        """Keep Space and other single-sketch commands scoped to a sole pick."""
        previous = self.multiple | ({self.selected} if self.selected is not None else set())
        self.selected = next(iter(ids)) if single and ids else None
        self.multiple = set() if single else ids
        changed = previous ^ ids
        if self.hovered is not None:
            changed.add(self.hovered)
            self.hovered = None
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
        if sid is not None and sid in self.items:
            self.select(sid)
        elif self.selected is not None:
            self.view.select(None)

    def pick(self, x, y):
        window = self.window
        if not self.actors or window.busy or window.state not in (
                "Idle", "FeatureDefinition", "PatternDefinition", "Measuring", "GeometryDefinition", "Repairing"):
            return None
        view = self.view
        if window.state == "Idle" and view.mode != "all":
            return None
        width, height = view.render_window.GetSize()
        if not width or not height:
            return None
        self.picker.SetTolerance(6 * width / max(1, view.width()) / math.hypot(width, height))
        if not self.picker.Pick(*view._display_xy(x, y), 0, self.renderer):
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
        if (self.view is not window.viewport or getattr(self.view, "sim_scene", None)
                or window.busy or window.state not in ("Idle", "FeatureDefinition")):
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
                    or self.view.navigating or panel.picking_reference):
                self.hover(None)
            elif kind == QEvent.Type.MouseMove and not event.buttons():
                if obj is self.tree_view:
                    sid = self._tree_id(event.position().toPoint())
                    self.hover(sid if sid is not None and panel.sketch.findData(sid) >= 0 else None)
                elif obj is self.view.interactor:
                    self.hover(self.pick(event.position().x(), event.position().y()))
        return False
