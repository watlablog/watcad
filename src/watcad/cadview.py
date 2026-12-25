"""CAD viewport overlays, datum picking and a planar sketch input mode."""

import sys

import numpy as np
import pyvista as pv
from PySide6.QtCore import QCoreApplication, QEvent, Qt, Signal
from vtkmodules.vtkRenderingCore import vtkCellPicker

from .references import PLANES
from .viewdata import DisplayData
from .viewport import AXES_VIEWPORT, Viewport


def to_world(frame, points):
    points = np.asarray(points, dtype=float)
    return np.asarray(frame["o"]) + points[:, :1] * frame["u"] + points[:, 1:] * frame["v"]


class CADViewport(Viewport):
    plane_selected = Signal(str)
    sketch_pointer = Signal(str, float, float, bool)

    def __init__(self, parent=None):
        self.sim_scene = None
        self.sketch_frame = None
        self.geometry_layer = None
        self.sketch_revealed = set()
        self._left_start = None
        self._sketch_button = Qt.MouseButton.LeftButton
        self._left_moved = False
        self.sketch_editor = None
        self.sketch_display = None
        self.feature_view = None
        self.preselection = None
        self.sketch_modifiers = Qt.KeyboardModifier.NoModifier
        self.overlays = []
        self.datums = {}
        self.hidden_planes = set()
        super().__init__(parent)
        self.setMouseTracking(True)
        self.set_background("#203650", top="#526f94")
        self.snapshot = None
        self.region_bounds = None

    def show_snapshot(self, snapshot):
        self.cancel_navigation()
        if self.sketch_display:
            self.sketch_display.clear()
        if self.preselection:
            self.preselection.clear()
        if self.geometry_layer:
            self.geometry_layer.clear()
        self.snapshot = snapshot
        self.overlays = []
        self.datums = {}
        if snapshot["mesh"]:
            self.set_data(DisplayData.from_snapshot(snapshot))
        else:
            self.hidden_lines.clear()
            self.layers = None
            self.clear()
            self.enable_lightkit()
            self.data = self.surface = self.body_actor = self.edge_actor = None
            self.highlight_actors.clear()
            self.point_markers = None
            self.generation += 1
            self.selections = ()
            self.surface_picker.InitializePickList()
            self.boundary_picker.InitializePickList()
            self.global_axes = self.add_axes(interactive=False, viewport=AXES_VIEWPORT, color="white",
                                             x_color="#ed6a5a", y_color="#70ca8a", z_color="#6ab8ff")
            self.selection_changed.emit(None)
        for name, frame in PLANES.items():
            corners = to_world(frame, [[-12, -12], [12, -12], [12, 12], [-12, 12]])
            plane = pv.PolyData(corners, np.array([4, 0, 1, 2, 3]))
            self.datums[name] = self.add_mesh(plane, style="wireframe", color="#b7ccd9", opacity=.55,
                                               line_width=1, lighting=False, reset_camera=False, render=False)
        self.update_plane_visibility()
        self.redraw()

    def update_plane_visibility(self):
        # Sketcher starts uncluttered. Explicitly shown references survive a mesh refresh.
        for name, actor in self.datums.items():
            allowed = self.sketch_frame is None or ("plane", name) in self.sketch_revealed
            actor.visibility = allowed and name not in self.hidden_planes

    def _apply_selection(self, selections):
        if self.preselection:
            self.preselection.clear(render=False)
        self.clear_overlays()
        super()._apply_selection(selections)

    def pick_surface(self, x, y):
        if self.sim_scene is not None or self.data is not None:
            return super().pick_surface(x, y)
        return None

    def fit(self):
        if self.sim_scene is not None:
            return super().fit()
        self.cancel_navigation()
        if self.preselection:
            self.preselection.clear()
        bounds = self.surface.bounds if self.data is not None else (-30, 30, -30, 30, -30, 30)
        if self.region_bounds is not None:
            bounds = self.region_bounds
        # In an empty Sketcher, frame the visible solid instead of an
        # arbitrary square around the sketch origin.
        if self.sketch_editor is not None and (self.sketch_editor.annotations.curves or self.data is None):
            self.sketch_editor.fit()
            return
        if self.sketch_display is not None and self.sketch_frame is None:
            bounds = self.sketch_display.bounds(bounds)
        if self.geometry_layer and self.sketch_frame is None:
            bounds = self.geometry_layer.bounds(bounds, self.data is not None or
                                                bool(self.sketch_display and self.sketch_display.actors))
        self.reset_camera(bounds=bounds, render=False)
        self.camera.parallel_projection = True
        self.rotation_center = np.array(self.camera.focal_point)
        self.redraw()

    def clear_overlays(self):
        if self.sketch_display:
            self.sketch_display.clear_highlight()
        for actor in self.overlays:
            self.remove_actor(actor, reset_camera=False, render=False)
        self.overlays = []

    def reset_clipping_range(self):
        # Sketches on other planes share the same camera.
        layer = self.sketch_display.renderer if self.sketch_display else None
        wire = self.geometry_layer.wire if getattr(self, "geometry_layer", None) else None
        super().reset_clipping_range([r.ComputeVisiblePropBounds() for r in (layer, wire) if r and r.GetDraw()])

    def dispose(self):
        if self.sim_scene is not None:
            self.sim_scene.clear()
        if self.geometry_layer and not self._disposed:
            self.geometry_layer.clear()
            self.render_window.RemoveRenderer(self.geometry_layer.wire)
        if self.sketch_display and not self._disposed:
            self.sketch_display.dispose()
        super().dispose()

    def polyline(self, points, color="#ffd36b", width=2, opacity=1):
        points = np.asarray(points)
        if len(points) < 2:
            return
        actor = self.add_mesh(pv.PolyData(points, lines=np.r_[len(points), np.arange(len(points))]),
                              color=color, line_width=width, opacity=opacity, lighting=False,
                              pickable=False, reset_camera=False, render=False)
        actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -4)
        self.overlays.append(actor)

    def enter_sketch(self, frame):
        self._apply_selection(())
        self.sketch_frame = frame
        self.cancel_navigation()
        self.update_plane_visibility()
        n = np.cross(frame["u"], frame["v"])
        center = np.array(frame["o"], dtype=float)
        if self.data is not None:
            center = self.data.points.mean(axis=0)
            center -= n * np.dot(center - frame["o"], n)
        self.camera.position = center + n * 300
        self.camera.focal_point = center
        self.camera.up = frame["v"]
        self.camera.parallel_projection = True
        self.camera.parallel_scale = 65
        self.rotation_center = center
        self.redraw()

    def leave_sketch(self):
        self.sketch_editor = None
        self.set_tool_cursor(None)
        self.sketch_frame = None
        self.sketch_revealed.clear()
        self.update_plane_visibility()
        self._left_start = None
        self.clear_overlays()

    def redraw(self):
        super().redraw()
        if self.sim_scene is not None:
            self.sim_scene.overlay.update()
            return
        if hasattr(self, "measure_layer") and self.measure_layer.isVisible():
            self.measure_layer.update()
        editor = self.sketch_editor
        if editor is not None and editor.update_transform():
            editor.annotations.update()

    def normal_view(self):
        if self.sketch_editor is None:
            return
        self.cancel_navigation()
        frame = self.sketch_frame
        n = np.cross(frame["u"], frame["v"])
        xy = self.plane_coordinates(self.width() / 2, self.height() / 2)
        if xy is not None:
            center = to_world(frame, [xy])[0]
        else:
            # Edge-on, the centre ray has no unique intersection.
            center = np.asarray(self.camera.focal_point)
            center = center - n * np.dot(center-frame["o"], n)
        self.camera.position = center + n * 300
        self.camera.focal_point = center
        self.camera.up = frame["v"]
        self.rotation_center = center.copy()
        self.redraw()
        self.sketch_editor.feedback()

    def pivot_at(self, x, y):
        if self.sim_scene is not None:
            return super().pivot_at(x, y)
        if self.sketch_editor is None:
            if self.geometry_layer and (hit := self.geometry_layer.pick(x, y)):
                return np.asarray(hit[1], float)
            return super().pivot_at(x, y)
        xy = self.plane_coordinates(x, y)
        if xy is None:
            return self.rotation_center
        return to_world(self.sketch_frame, [xy])[0]

    def plane_coordinates(self, x, y):
        editor = self.sketch_editor
        if editor is None:
            return None
        editor.update_transform()
        return editor.unproject((x, y))

    def pick_datum(self, x, y):
        picker = vtkCellPicker()
        picker.PickFromListOn()
        for actor in self.datums.values():
            if actor.visibility:
                picker.AddPickList(actor)
        if not picker.Pick(*self._display_xy(x, y), 0, self.renderer):
            return None
        surface = None if self.render_style == "wireframe" else self.pick_surface(x, y)
        if surface and np.dot(np.array(picker.GetPickPosition()) - surface[1], self.camera.direction) > 1e-5:
            return None
        return next((name for name, actor in self.datums.items() if actor == picker.GetActor()), None)

    def _toggle_click(self, event, control):
        if self.sim_scene is not None:
            return False
        if self.preselection is None or self.preselection.window.state not in ("Idle", "Measuring"):
            return False
        if event.button() == Qt.MouseButton.LeftButton:
            return bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier))
        # Cocoa can convert physical Control-click into a context click.
        return (sys.platform == "darwin" and event.button() == Qt.MouseButton.RightButton
                and bool(event.modifiers() & control) and not event.modifiers() & Qt.KeyboardModifier.AltModifier)

    def select_at(self, x, y, *, toggle=False):
        if self.sim_scene is not None:
            self.sim_scene.click(x, y)
            return
        if self.sketch_editor is not None:
            # An empty Select press can become either a click or an orbit.
            # Only release without dragging clears the sketch selection.
            editor = self.sketch_editor
            if (editor.tool == "Select" and not editor.projection.edge_on and not editor.input
                    and not self.sketch_modifiers & (Qt.KeyboardModifier.ControlModifier |
                                                     Qt.KeyboardModifier.MetaModifier |
                                                     Qt.KeyboardModifier.ShiftModifier)):
                editor.selection.clear()
                editor.draw()
            return
        if self.feature_view is not None:
            if self.geometry_layer and self.feature_view.owner.panel.target in ("direction", "axis"):
                if hit := self.geometry_layer.pick(x, y):
                    self.feature_view.owner.choose_reference({"kind": "geometry", "geometry": hit[0]})
                    return
            if not self.feature_view.click(x, y):
                self.sketch_display.click(x, y)
        elif self.preselection is not None:
            self.preselection.click(x, y, toggle=toggle)
        else:
            super().select_at(x, y)

    def eventFilter(self, obj, event):
        if not hasattr(self, "pointer") or obj is not self.interactor:
            return False
        kind = event.type()
        press, move, release = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease
        if self.sketch_editor is not None:
            if kind in (QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate, QEvent.Type.UngrabMouse):
                self._left_start = None
            if kind in (press, move, release, QEvent.Type.MouseButtonDblClick):
                self.sketch_modifiers = event.modifiers()
            # The button that began sketching owns its release. A second
            # button cannot finish a line or start a competing camera gesture.
            if self._left_start is not None:
                if kind in (press, QEvent.Type.MouseButtonDblClick, QEvent.Type.Wheel, QEvent.Type.NativeGesture):
                    return True
                if kind == release and event.button() != self._sketch_button:
                    return True
                if kind in (move, release):
                    self._left_moved |= (event.position() - self._left_start).manhattanLength() >= 4
                    if kind == release:
                        self._left_start = None
                    xy = self.plane_coordinates(event.position().x(), event.position().y())
                    if xy is not None:
                        self.sketch_pointer.emit("move" if kind == move else "release", *xy, self._left_moved)
                    return True
            if kind in (press, QEvent.Type.MouseButtonDblClick) and not self.pointer.buttons:
                editor = self.sketch_editor
                # macOS may deliver a physical Control-click as a right click.
                if event.button() != Qt.MouseButton.LeftButton:
                    control = (Qt.KeyboardModifier.ControlModifier if QCoreApplication.testAttribute(
                        Qt.ApplicationAttribute.AA_MacDontSwapCtrlAndMeta) else Qt.KeyboardModifier.MetaModifier)
                    if (sys.platform != "darwin" or event.button() != Qt.MouseButton.RightButton
                            or not event.modifiers() & control or editor.tool not in ("Select", "constraints")):
                        return super().eventFilter(obj, event)
                self.setFocus()
                self.cancel_navigation()
                xy = self.plane_coordinates(event.position().x(), event.position().y())
                if (xy is None or event.modifiers() & Qt.KeyboardModifier.AltModifier
                        or (editor.tool == "Select" and editor.hit(xy) is None)):
                    return super().eventFilter(obj, event)
                self._left_start = event.position()
                self._sketch_button = event.button()
                self._left_moved = False
                self.sketch_pointer.emit("press", *xy, False)
                return True
            if kind == move and not self.pointer.buttons and not self.navigating:
                xy = self.plane_coordinates(event.position().x(), event.position().y())
                if xy is not None:
                    self.sketch_pointer.emit("hover", *xy, False)
        return super().eventFilter(obj, event)
