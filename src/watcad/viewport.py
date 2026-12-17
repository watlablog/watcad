"""Qt/VTK viewport. Only copied display data enter this module."""

import math
import os
import sys

os.environ["QT_API"] = "pyside6"

import numpy as np
import pyvista as pv
from PySide6.QtCore import QCoreApplication, QEvent, Qt, Signal
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkCellPicker
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleUser

from .navigation import PointerState
from .viewdata import DisplayData, Selection

BODY_COLOR = np.array([174, 194, 208], dtype=np.uint8)
SELECTED_COLOR = np.array([255, 174, 60], dtype=np.uint8)
AXES_VIEWPORT = (.78, .78, .98, .98)


class Viewport(QtInteractor):
    selection_changed = Signal(object)
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, auto_update=False, multi_samples=0)
        self.set_background("#243340")
        self.enable_parallel_projection()
        self.pointer = PointerState()
        self.mode = "face"
        self.generation = 0
        self.selection = None
        self.data = None
        self.body_actor = self.edge_actor = self.highlight_actor = None
        self.rotation_center = np.zeros(3)
        self._disposed = False
        # Own input routing; never let VTK's default trackball process it twice.
        self.iren.interactor.SetInteractorStyle(vtkInteractorStyleUser())
        self.interactor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.interactor.installEventFilter(self)
        self.surface_picker = vtkCellPicker()
        self.surface_picker.PickFromListOn()
        self.surface_picker.SetTolerance(1e-6)
        self.boundary_picker = vtkCellPicker()
        self.boundary_picker.PickFromListOn()

    def set_data(self, data: DisplayData):
        self.pointer.cancel()
        self.generation += 1
        self.selection = None
        self.data = data
        self.clear()
        # Plotter.clear() also removes all lights, including the initial kit.
        self.enable_lightkit()
        self.highlight_actor = None
        faces = np.column_stack((np.full(len(data.triangles), 3), data.triangles)).ravel()
        self.surface = pv.PolyData(data.points.copy(), faces)
        self.surface.cell_data["face_id"] = data.face_ids.copy()
        self.surface.cell_data["Normals"] = data.normals.copy()
        self.surface.GetCellData().SetActiveNormals("Normals")
        self.surface.cell_data["colors"] = np.tile(BODY_COLOR, (len(data.triangles), 1))
        self.body_actor = self.add_mesh(
            self.surface, scalars="colors", rgb=True, preference="cell", show_scalar_bar=False,
            show_edges=False, smooth_shading=False, ambient=.35, diffuse=.65,
            specular=.15, reset_camera=False, render=False)
        points, lines, offset = [], [], 0
        for edge in data.edges:
            points.extend(edge)
            lines.extend([len(edge), *range(offset, offset + len(edge))])
            offset += len(edge)
        self.boundaries = pv.PolyData(np.asarray(points), lines=np.asarray(lines))
        self.boundaries.cell_data["edge_id"] = np.arange(len(data.edges))
        self.edge_actor = self.add_mesh(self.boundaries, color="#14212a", line_width=2,
                                        lighting=False, reset_camera=False, render=False)
        # Offset lines just enough to avoid fighting their own CAD surfaces.
        self.edge_actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        self.edge_actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -2)
        self.surface_picker.InitializePickList()
        self.surface_picker.AddPickList(self.body_actor)
        self.boundary_picker.InitializePickList()
        self.boundary_picker.AddPickList(self.edge_actor)
        self.rotation_center = np.array(self.camera.focal_point)
        # A separate orientation marker follows the view camera, stays above
        # the model, and never contributes to model bounds or picking.
        self.global_axes = self.add_axes(
            interactive=False, viewport=AXES_VIEWPORT, color="white", line_width=3,
            x_color="#ed6a5a", y_color="#70ca8a", z_color="#6ab8ff")
        self.selection_changed.emit(None)
        self.redraw()

    def select(self, selection: Selection | None):
        if selection is not None and not self.data.accepts(selection, self.generation):
            return False
        self.selection = selection
        colors = np.tile(BODY_COLOR, (len(self.data.triangles), 1))
        if self.highlight_actor is not None:
            self.remove_actor(self.highlight_actor, reset_camera=False, render=False)
            self.highlight_actor = None
        if selection is not None:
            if selection.kind == "face":
                colors[self.data.face_ids == selection.index] = SELECTED_COLOR
            else:
                edge = self.data.edges[selection.index]
                line = pv.PolyData(edge.copy(), lines=np.r_[len(edge), np.arange(len(edge))])
                self.highlight_actor = self.add_mesh(
                    line, color=SELECTED_COLOR / 255., line_width=5, lighting=False,
                    pickable=False, reset_camera=False, render=False)
                self.highlight_actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
                self.highlight_actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -3)
        self.surface.cell_data["colors"] = colors
        self.selection_changed.emit(selection)
        self.redraw()
        return True

    def display_position(self, point):
        self.renderer.SetWorldPoint(*point, 1.)
        self.renderer.WorldToDisplay()
        return np.array(self.renderer.GetDisplayPoint())

    def qt_position(self, point):
        x, y, _ = self.display_position(point)
        width, height = self.render_window.GetSize()
        return x * self.interactor.width() / width, (height - y) * self.interactor.height() / height

    def _display_xy(self, x, y):
        width, height = self.render_window.GetSize()
        return x * width / max(1, self.interactor.width()), height - y * height / max(1, self.interactor.height())

    def pick_surface(self, x, y):
        px, py = self._display_xy(x, y)
        if self.surface_picker.Pick(px, py, 0., self.renderer):
            return self.surface_picker.GetCellId(), np.array(self.surface_picker.GetPickPosition())
        return None

    def set_rotation_center(self, x, y):
        hit = self.pick_surface(x, y)
        if hit:
            self.rotation_center = hit[1]
        else:
            # In empty space, use the cursor point on the view plane through
            # the current pivot.
            px, py = self._display_xy(x, y)
            depth = self.display_position(self.rotation_center)[2]
            self.renderer.SetDisplayPoint(px, py, depth)
            self.renderer.DisplayToWorld()
            point = np.array(self.renderer.GetWorldPoint())
            self.rotation_center = point[:3] / point[3]
        # Translate the view without changing its orientation, distance or
        # scale, bringing the picked world point to the viewport's center.
        offset = self.rotation_center - np.array(self.camera.focal_point)
        self.camera.position = np.array(self.camera.position) + offset
        self.camera.focal_point = self.rotation_center.copy()
        self.redraw()
        self.message.emit("Rotation center moved to the center of the view.")

    def pick(self, x, y, mode=None):
        if self.data is None:
            return None
        if (mode or self.mode) == "face":
            hit = self.pick_surface(x, y)
            return Selection(self.generation, "face", int(self.data.face_ids[hit[0]])) if hit else None
        width, height = self.render_window.GetSize()
        # VTK tolerance is a fraction of the render-window diagonal.
        scale = width / max(1, self.interactor.width())
        self.boundary_picker.SetTolerance(6 * scale / math.hypot(width, height))
        px, py = self._display_xy(x, y)
        if not self.boundary_picker.Pick(px, py, 0., self.renderer):
            return None
        edge_index = self.boundary_picker.GetCellId()
        point = np.array(self.boundary_picker.GetPickPosition())
        # An edge-only pick list cannot see occlusion. Compare at the candidate
        # edge position against the actual surface, not at the nearby cursor.
        hit = self.pick_surface(*self.qt_position(point))
        if hit is not None:
            direction = np.asarray(self.camera.direction)
            # CAD boundaries (5 deg) and surface mesh (15 deg) approximate curves
            # differently. 0.05 mm covers this tessellation discrepancy only.
            if np.dot(point - hit[1], direction) > .05:
                return None
        return Selection(self.generation, "edge", int(edge_index))

    def set_view(self, name):
        self.pointer.cancel()
        {"iso": self.view_isometric, "top": self.view_xy,
         "front": self.view_xz, "right": self.view_yz}[name]()
        self.fit()

    def fit(self):
        self.reset_camera(render=False)
        self.camera.parallel_projection = True
        self.rotation_center = np.array(self.camera.focal_point)
        self.redraw()

    def redraw(self):
        if not self._disposed:
            self.renderer.ResetCameraClippingRange()
            self.render()

    def pan(self, dx, dy):
        camera = self.camera
        direction = np.array(camera.direction)
        up = np.array(camera.up)
        right = np.cross(direction, up)
        right /= np.linalg.norm(right)
        up = np.cross(right, direction)
        step = 2 * camera.parallel_scale / max(1, self.interactor.height())
        shift = (-dx * right + dy * up) * step
        camera.position = np.array(camera.position) + shift
        camera.focal_point = np.array(camera.focal_point) + shift
        self.rotation_center += shift
        self.redraw()

    def zoom(self, amount):
        factor = math.exp(float(np.clip(amount, -4, 4)))
        self.camera.parallel_scale = float(np.clip(self.camera.parallel_scale / factor, .1, 10000))
        self.redraw()

    def rotate(self, dx, dy):
        camera = self.camera
        up = np.array(camera.up)
        right = np.cross(camera.direction, up)
        right /= np.linalg.norm(right)

        def rotation(axis, degrees):
            axis = axis / np.linalg.norm(axis)
            x, y, z = axis
            skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
            angle = math.radians(degrees)
            return np.eye(3) + math.sin(angle) * skew + (1 - math.cos(angle)) * (skew @ skew)

        matrix = rotation(right, -dy * .5) @ rotation(up, -dx * .5)
        pivot = self.rotation_center
        camera.position = pivot + matrix @ (np.array(camera.position) - pivot)
        camera.focal_point = pivot + matrix @ (np.array(camera.focal_point) - pivot)
        camera.up = matrix @ up
        camera.OrthogonalizeViewUp()
        self.redraw()

    def eventFilter(self, obj, event):
        if not hasattr(self, "pointer") or obj is not self.interactor:
            return False
        kind = event.type()
        buttons = {Qt.MouseButton.LeftButton: "left", Qt.MouseButton.MiddleButton: "middle",
                   Qt.MouseButton.RightButton: "right"}
        # Qt maps physical Control to Meta on macOS by default, and Command
        # to Control. Respect the application attribute if that swap is off.
        control = Qt.KeyboardModifier.ControlModifier
        if sys.platform == "darwin" and not QCoreApplication.testAttribute(Qt.ApplicationAttribute.AA_MacDontSwapCtrlAndMeta):
            control = Qt.KeyboardModifier.MetaModifier
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            self.interactor.setFocus()
            button = buttons.get(event.button())
            if button:
                self.pointer.press(button, event.position().x(), event.position().y(),
                                   alt=bool(event.modifiers() & Qt.KeyboardModifier.AltModifier),
                                   ctrl=bool(event.modifiers() & control))
            return True
        if kind == QEvent.Type.MouseMove:
            action = self.pointer.move(event.position().x(), event.position().y(),
                                       ctrl=bool(event.modifiers() & control))
            if action:
                name, dx, dy = action
                if name == "zoom":
                    self.zoom(-dy * .01)
                else:
                    getattr(self, name)(dx, dy)
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            x, y = event.position().x(), event.position().y()
            action = self.pointer.release(buttons.get(event.button()), x, y)
            if action == "select":
                self.select(self.pick(x, y))
            elif action == "pivot":
                self.set_rotation_center(x, y)
            return True
        if kind == QEvent.Type.Wheel:
            delta = event.pixelDelta()
            if not delta.isNull() or event.phase() != Qt.ScrollPhase.NoScrollPhase:
                self.pan(delta.x(), delta.y())
            else:
                self.zoom(event.angleDelta().y() / 120 * .15)
            return True
        if kind == QEvent.Type.NativeGesture:
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self.zoom(math.log(max(.01, 1 + event.value())))
            # Consume interleaved rotation events: orbit uses Option+drag.
            return True
        if kind == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.pointer.cancel()
                self.select(None)
                return True
            # Consume VTK single-key shortcuts (wireframe, projection, quit...)
            # while allowing the window's Qt shortcuts, e.g. F3, to resolve.
            return event.key() != Qt.Key.Key_F3
        if kind in (QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate):
            self.pointer.cancel()
        if kind == QEvent.Type.ContextMenu:
            return True
        return False

    def dispose(self):
        if not self._disposed:
            self.pointer.cancel()
            self._disposed = True
            self.interactor.removeEventFilter(self)
            self.close()
