"""CAD viewport overlays, datum picking and a planar sketch input mode."""

import numpy as np
import pyvista as pv
from PySide6.QtCore import QEvent, Qt, Signal
from vtkmodules.vtkRenderingCore import vtkCellPicker

from .document import outline
from .viewdata import DisplayData
from .viewport import AXES_VIEWPORT, Viewport

PLANES = {
    "XY": {"o": [0, 0, 0], "u": [1, 0, 0], "v": [0, 1, 0]},
    "YZ": {"o": [0, 0, 0], "u": [0, 1, 0], "v": [0, 0, 1]},
    "ZX": {"o": [0, 0, 0], "u": [0, 0, 1], "v": [1, 0, 0]},
}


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
        self.overlays = []
        self.datums = {}
        super().__init__(parent)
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

    def sketch_points(self, points, color="white", size=8):
        if len(points):
            self.overlays.append(self.add_mesh(pv.PolyData(to_world(self.sketch_frame,points)),color=color,
                                 point_size=size,lighting=False,pickable=False,reset_camera=False,render=False))

    def draw_sketch(self, frame, entities, axis=None, selected=-1, pending=(), spacing=1., colors=None):
        self.clear_overlays()
        if self.sketch_frame is not None:
            size = max(40, min(200, self.camera.parallel_scale * 2))
            segments = []
            # Keep the displayed grid anchored at H=V=0. Thin out subpixel
            # grids at wide zooms without changing the actual snap increment.
            interval = spacing or size * 4
            step = interval * max(1, np.ceil(2 * size / interval / 200))
            extent = np.ceil(size / step) * step
            for value in np.arange(-extent, extent + step / 2, step) if spacing else ():
                for pair in ([[value, -size], [value, size]], [[-size, value], [size, value]]):
                    segments.extend(to_world(frame, pair))
            if segments:
                points = np.asarray(segments)
                lines = np.column_stack((np.full(len(points) // 2, 2), np.arange(len(points)).reshape(-1, 2)))
                self.overlays.append(self.add_mesh(pv.PolyData(points, lines=lines.ravel()), color="#91a5bb",
                                               opacity=.13, line_width=1, lighting=False, pickable=False,
                                               reset_camera=False, render=False))
            self.polyline(to_world(frame, [[-size, 0], [size, 0]]), "#e69b7d", 1, .8)
            self.polyline(to_world(frame, [[0, -size], [0, size]]), "#8dd9ae", 1, .8)
            self.overlays.append(self.add_point_labels(to_world(frame, [[25,0],[0,25],[0,0]]),
                                 ["H","V","O"], show_points=False, text_color="white", font_size=12,
                                 shape_opacity=0, always_visible=True, reset_camera=False, render=False))
        for index, entity in enumerate(entities):
            color = colors.get(entity.get("id"), "white") if colors is not None else "#ffffff" if index == selected else "#ffd36b"
            self.polyline(to_world(frame, outline(entity)), color, 3)
            if index == selected and self.sketch_frame is not None:
                handles = [entity["center"], [entity["center"][0]+entity["radius"], entity["center"][1]]] if entity["kind"] == "circle" else entity["points"]
                self.overlays.append(self.add_mesh(pv.PolyData(to_world(frame, handles)), color="white",
                                     point_size=10, lighting=False, pickable=False, reset_camera=False, render=False))
        if axis:
            self.polyline(to_world(frame, axis), "#71d7ed", 2)
        if len(pending) > 1:
            self.polyline(to_world(frame, pending), "#ffffff", 2)
        self.redraw()

    def enter_sketch(self, frame, entities, axis=None):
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
        self.draw_sketch(frame, entities, axis)

    def leave_sketch(self):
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
            if kind == press and event.button() == Qt.MouseButton.LeftButton and not self.pointer.buttons:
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
            if kind == move:
                self.sketch_pointer.emit("hover", *self.plane_coordinates(event.position().x(), event.position().y()), False)
        if kind == release and event.button() == Qt.MouseButton.LeftButton and self.sketch_frame is None:
            x, y = event.position().x(), event.position().y()
            action = self.pointer.release("left", x, y)
            if action == "select":
                datum = self.pick_datum(x, y)
                if datum:
                    self.select(None)
                    self.plane_selected.emit(datum)
                else:
                    self.select(self.pick(x, y))
            return True
        return super().eventFilter(obj, event)
