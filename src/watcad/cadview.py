"""CAD viewport overlays, datum picking and a planar sketch input mode."""

import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, Qt, Signal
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
        self.sketch_frame = None
        self._left_start = None
        self._left_moved = False
        self.sketch_editor = None
        self.sketch_display = None
        self.feature_view = None
        self.sketch_modifiers = Qt.KeyboardModifier.NoModifier
        self.overlays = []
        self.datums = {}
        super().__init__(parent)
        self.setMouseTracking(True)
        self.set_background("#203650", top="#526f94")
        self.snapshot = None

    def show_snapshot(self, snapshot):
        self.snapshot = snapshot
        self.overlays = []
        self.datums = {}
        if snapshot["mesh"]:
            self.set_data(DisplayData.from_snapshot(snapshot))
        else:
            self.clear()
            self.enable_lightkit()
            self.data = self.surface = self.body_actor = self.edge_actor = self.highlight_actor = None
            self.generation += 1
            self.selection = None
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
        self.redraw()

    def select(self, selection):
        if self.data is None:
            self.selection = None
            self.selection_changed.emit(None)
            return selection is None
        return super().select(selection)

    def pick_surface(self, x, y):
        return super().pick_surface(x, y) if self.data is not None else None

    def fit(self):
        bounds = self.surface.bounds if self.data is not None else (-30, 30, -30, 30, -30, 30)
        if self.sketch_editor is not None:
            self.sketch_editor.fit()
            return
        if self.sketch_display is not None and self.sketch_frame is None:
            bounds = self.sketch_display.bounds(bounds)
        self.reset_camera(bounds=bounds, render=False)
        self.camera.parallel_projection = True
        self.rotation_center = np.array(self.camera.focal_point)
        self.redraw()

    def clear_overlays(self):
        for actor in self.overlays:
            self.remove_actor(actor, reset_camera=False, render=False)
        self.overlays = []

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
        self.clear_overlays()
        self.sketch_frame = frame
        self.pointer.cancel()
        if self.body_actor:
            self.body_actor.prop.opacity = .2
            self.edge_actor.prop.opacity = .3
        for actor in self.datums.values():
            actor.SetVisibility(False)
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
        self.unsetCursor()
        self.sketch_frame = None
        self._left_start = None
        self.clear_overlays()

    def rotate(self, dx, dy):
        if self.sketch_frame is None:
            super().rotate(dx, dy)

    def plane_coordinates(self, x, y):
        frame = self.sketch_frame
        px, py = self._display_xy(x, y)
        depth = self.display_position(frame["o"])[2]
        self.renderer.SetDisplayPoint(px, py, depth)
        self.renderer.DisplayToWorld()
        point = np.array(self.renderer.GetWorldPoint())
        offset = point[:3] / point[3] - frame["o"]
        return float(np.dot(offset, frame["u"])), float(np.dot(offset, frame["v"]))

    def pick_datum(self, x, y):
        picker = vtkCellPicker()
        picker.PickFromListOn()
        for actor in self.datums.values():
            picker.AddPickList(actor)
        if not picker.Pick(*self._display_xy(x, y), 0, self.renderer):
            return None
        surface = self.pick_surface(x, y)
        if surface and np.dot(np.array(picker.GetPickPosition()) - surface[1], self.camera.direction) > 1e-5:
            return None
        return next((name for name, actor in self.datums.items() if actor == picker.GetActor()), None)

    def eventFilter(self, obj, event):
        if not hasattr(self, "pointer") or obj is not self.interactor:
            return False
        kind = event.type()
        press, move, release = QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease
        if self.sketch_frame is not None:
            if kind in (press, move, release, QEvent.Type.MouseButtonDblClick):
                self.sketch_modifiers = event.modifiers()
            if kind in (press, QEvent.Type.MouseButtonDblClick) and event.button() == Qt.MouseButton.LeftButton and not self.pointer.buttons:
                self.setFocus()
                self._left_start = event.position()
                self._left_moved = False
                self.sketch_pointer.emit("press", *self.plane_coordinates(event.position().x(), event.position().y()), False)
                return True
            if kind in (move, release) and self._left_start is not None:
                self._left_moved |= (event.position() - self._left_start).manhattanLength() >= 4
                self.sketch_pointer.emit("move" if kind == move else "release",
                                         *self.plane_coordinates(event.position().x(), event.position().y()), self._left_moved)
                if kind == release:
                    self._left_start = None
                return True
            if kind == move and not self.pointer.buttons:
                self.sketch_pointer.emit("hover", *self.plane_coordinates(event.position().x(), event.position().y()), False)
        if kind == release and event.button() == Qt.MouseButton.LeftButton and self.sketch_frame is None:
            x, y = event.position().x(), event.position().y()
            action = self.pointer.release("left", x, y)
            if action == "select":
                if self.feature_view is not None and self.feature_view.click(x, y):
                    return True
                if self.sketch_display is not None and self.sketch_display.click(x, y):
                    return True
                if self.feature_view is not None:
                    return True
                datum = self.pick_datum(x, y)
                if datum:
                    self.select(None)
                    self.plane_selected.emit(datum)
                else:
                    self.select(self.pick(x, y))
            return True
        return super().eventFilter(obj, event)
