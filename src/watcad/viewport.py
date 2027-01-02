"""Qt/VTK viewport. Only copied display data enter this module."""

import math
import os
import sys

os.environ["QT_API"] = "pyside6"

import numpy as np
import pyvista as pv
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer, Signal
from pyvistaqt import QtInteractor
from vtkmodules.vtkRenderingCore import vtkCellPicker
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleUser

from .navigation import PointerState
from .navigationoverlay import NavigationOverlay
from .viewdata import DisplayData, Selection
from .graphics import DEFAULTS, mesh_colors
from .chrome import VIEW_MODES
from .hiddenlines import HiddenLines
from .displaylayers import FaceLayers, edge_face_colors, overlay_actor, set_cell_colors, styled_edges

BODY_COLOR = np.array(list(bytes.fromhex(DEFAULTS["body"][1:])), dtype=np.uint8)
SELECTED_COLOR = np.array([255, 174, 60], dtype=np.uint8)
AXES_VIEWPORT = (.78, .78, .98, .98)
POINT_RADIUS = 7  # Hit radii in Qt logical pixels.
EDGE_RADIUS = 6


def _edge_mesh(edges):
    """Keep each CAD edge a separate polyline, in picking order."""
    points, lines, offset = [], [], 0
    for edge in edges:
        points.extend(edge)
        lines.extend([len(edge), *range(offset, offset + len(edge))])
        offset += len(edge)
    return pv.PolyData(np.asarray(points, dtype=float).reshape(-1, 3), lines=np.asarray(lines, dtype=int))


class ViewGeometry:
    """Shared read-only drawing operations for interactive and movie viewports."""

    def set_graphics(self, snapshot, properties, *, preview=False):
        if self.data is None:
            return
        faces = mesh_colors(snapshot, "face", properties)
        self.base_colors = faces[self.data.face_ids]
        self._preview = preview
        self.marker_colors = mesh_colors(snapshot, "point", properties)
        keys = snapshot.get("topology_keys", {}).get("point", ())
        self._styled_points = tuple(i for i, key in enumerate(keys) if key in properties)
        self._sync_markers(self._point_filter, recolor=True)
        if self.data.edges:
            self.base_edges = mesh_colors(snapshot, "edge", properties)
            keys = snapshot["topology_keys"]["edge"]
            self.default_edges = np.array([
                "color" not in properties.get(key, {}) and "color" not in properties.get(("body", owner), {})
                for key, owner in zip(keys, snapshot["edge_body_ids"], strict=True)
            ])
            self.edge_faces = edge_face_colors(snapshot, faces, properties)
            self._paint_edges()
        for actor in self.highlight_actors:
            actor.SetVisibility(not preview)
        self._paint_faces()

    def _paint_edges(self):
        self.edge_colors = styled_edges(self.render_style, self.data, self.base_edges, self.edge_faces)
        if self.render_style == "wireframe":
            # The background is dark, unlike the solid faces. Respect even
            # explicit overrides whose RGB happens to equal the default.
            self.edge_colors = self.edge_colors.copy()
            self.edge_colors[self.default_edges, :3] = (213, 233, 244)
        self.edge_actor.visibility = self.render_style != "shading" and bool(self.data.edges)
        self.edge_actor.prop.line_width = 1 if self.render_style == "soft" else 2
        if self.data.edges:
            set_cell_colors(self.edge_actor, self.edge_colors)

    def _paint_faces(self):
        colors = self.base_colors.copy()
        wireframe = self.render_style == "wireframe"
        if not self._preview:
            if self.hover_cells is not None:
                colors[self.hover_cells, :3] = self.hover_color
            colors[self.selected_cells, :3] = SELECTED_COLOR
        self.layers.paint(colors, wireframe)
        if not self._preview:
            if self.hover_cells is not None:
                self.layers.outline(self.hover_cells & ~self.selected_cells, self.hover_color, wireframe)
            self.layers.outline(self.selected_cells, SELECTED_COLOR / 255., wireframe)

    def _point_actor(self, points, color, size):
        # Render the markers in a single depth-tested layer. They never
        # participate in surface, boundary or rotation-center picking.
        scale = self.render_window.GetSize()[0] / max(1, self.interactor.width())
        actor = self.add_mesh(pv.PolyData(points.copy()), style="points", color=color,
                              point_size=size * scale, render_points_as_spheres=True,
                              pickable=False, lighting=False, reset_camera=False, render=False)
        actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor.mapper.SetRelativeCoincidentTopologyPointOffsetParameter(-size)
        return actor

    def _sync_markers(self, enabled, *, recolor=False):
        if self.data is None:
            return False
        self._point_filter = enabled
        # In All, keep deliberately styled vertices visible without exposing
        # every corner just because the body itself has a custom color.
        indices = self._styled_points if self.mode == "all" else ()
        if enabled:
            indices = range(len(self.data.corner_points))
        if self._shown_points == indices and not recolor:
            return False
        if self.point_markers is not None and self._shown_points != indices:
            self.remove_actor(self.point_markers, reset_camera=False, render=False)
            self.point_markers = None
        self._shown_points = indices
        if indices:
            rows = list(indices)
            if self.point_markers is None:
                self.point_markers = self._point_actor(self.data.corner_points[rows], "#ffffff", 5)
            if self.marker_colors is not None:
                set_cell_colors(self.point_markers, self.marker_colors[rows])
        return True

    def display_position(self, point):
        self.renderer.SetWorldPoint(*point, 1.)
        self.renderer.WorldToDisplay()
        return np.array(self.renderer.GetDisplayPoint())

    def qt_position(self, point):
        x, y, _ = self.display_position(point)
        width, height = self.render_window.GetSize()
        return x * self.interactor.width() / width, (height - y) * self.interactor.height() / height

    def qt_positions(self, points):
        # Parallel projection is affine. Four VTK calls suffice for every
        # solid vertex or sketch endpoint in the same view.
        origin = np.asarray(self.qt_position((0, 0, 0)))
        basis = np.array([self.qt_position(axis) for axis in np.eye(3)]) - origin
        return points @ basis + origin

    def reset_clipping_range(self, extra=()):
        # The picker ray also stops at the camera clipping planes. A fully
        # transparent solid must stay in range even when no actor draws it.
        bounds = [self.renderer.ComputeVisiblePropBounds(), *extra]
        if self.data is not None:
            bounds.append(self.surface.bounds)
        valid = np.array([b for b in bounds if b[0] <= b[1]])
        if not len(valid):
            return
        low, high = valid[:, ::2].min(axis=0), valid[:, 1::2].max(axis=0)
        scene = np.column_stack((low, high)).ravel()
        self.renderer.ResetCameraClippingRange(scene)
        camera = self.camera
        if not camera.parallel_projection:
            return

        # Zoom changes scale, not camera distance. A long part can rotate
        # behind VTK's positive near plane even after a clipping range reset.
        direction = np.asarray(camera.direction)
        nearest = np.where(direction >= 0, low, high)
        depth = (nearest - camera.position) @ direction
        near = camera.clipping_range[0]
        if depth <= near:
            # Retreat along the view axis without moving the image or pivot.
            # VTK also widens the depth range with parallel scale at low zoom.
            span = (high - low) @ np.abs(direction)
            margin = .05 * max(span, camera.parallel_scale)
            camera.SetPosition(camera.position - direction * (near - depth + margin))
            self.renderer.ResetCameraClippingRange(scene)

    def _install_mesh(self, data):
        self.data = data
        self.clear()
        # Plotter.clear() also removes all lights, including the initial kit.
        self.enable_lightkit()
        self.highlight_actors.clear()
        self.point_markers = None
        self.layers = FaceLayers(self, data)
        self.surface = self.layers.surface
        self.body_actor = self.layers.opaque
        self.base_colors = np.tile(BODY_COLOR, (len(data.triangles), 1))
        self.selected_cells = np.zeros(len(data.triangles), dtype=bool)
        self.hover_cells = None
        self._preview = False
        self.marker_colors = None
        self._point_filter = False
        self._styled_points = self._shown_points = ()
        self._paint_faces()
        self.boundaries = _edge_mesh(data.edges)
        self.boundaries.cell_data["edge_id"] = np.arange(len(data.edges))
        self.edge_actor = pv.Actor(mapper=pv.DataSetMapper(self.boundaries))
        self.edge_actor.prop.lighting = False
        self.add_actor(self.edge_actor, pickable=False, reset_camera=False, render=False)
        self.base_edges = np.tile(pv.Color(DEFAULTS["edge"]).int_rgb, (len(data.edges), 1)).astype(np.uint8)
        self.default_edges = np.ones(len(data.edges), bool)
        self.edge_faces = np.tile(BODY_COLOR, (len(data.edges), 1))
        self._paint_edges()
        # Offset lines just enough to avoid fighting their own CAD surfaces.
        self.edge_actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        self.edge_actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -2)


class Viewport(QtInteractor, ViewGeometry):
    render_style_changed = Signal(str)
    standard_view_changed = Signal(str)
    selection_changed = Signal(object)
    navigation_changed = Signal(bool)
    navigation_mode_changed = Signal(str)
    context_clicked = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent, auto_update=False, multi_samples=0)
        self.set_background("#243340")
        self.enable_parallel_projection()
        self.render_window.SetAlphaBitPlanes(1)
        self.renderer.SetUseDepthPeeling(True)
        self.renderer.SetMaximumNumberOfPeels(32)
        self.renderer.SetOcclusionRatio(0.)
        self.render_style = "edges"
        self.standard_view = ""
        self._orientations = {}
        self.layers = None
        self.hidden_lines = HiddenLines(self)
        self.navigation = NavigationOverlay(self)
        self.navigation_position = None
        self._tool_cursor = None
        self._pulse = QTimer(self)
        self._pulse.setSingleShot(True)
        self._pulse.timeout.connect(self._sync_navigation)
        self.pointer = PointerState()
        self._toggle_select = False
        self.mode = "all"
        self.generation = 0
        self.selections = ()
        self.data = None
        self.body_actor = self.edge_actor = None
        self.highlight_actors = []
        self.point_markers = None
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

    @property
    def navigating(self):
        return self.navigation.mode in ("pan", "rotate", "zoom")

    def set_tool_cursor(self, cursor):
        """Remember the active tool while the camera temporarily owns the cursor."""
        if cursor == self._tool_cursor:
            return
        self._tool_cursor = cursor
        if not self.navigating:
            self._apply_cursor()

    def _apply_cursor(self):
        cursor = self.navigation.cursor_for(self.navigation.mode) if self.navigating else self._tool_cursor
        if cursor is None:
            self.interactor.unsetCursor()
        else:
            self.interactor.setCursor(cursor)

    def _sync_navigation(self, mode=None, timeout=0):
        if mode is None:
            mode = self.pointer.mode
        if timeout:
            self._pulse.start(timeout)
        else:
            self._pulse.stop()
        if mode == self.navigation.mode:
            return
        was_active = self.navigating
        self.navigation.display(mode)
        if was_active != self.navigating:
            self.navigation_changed.emit(self.navigating)
        self._apply_cursor()
        self.navigation_mode_changed.emit(mode or "")

    def cancel_navigation(self):
        self.pointer.cancel()
        self._toggle_select = False
        self.navigation_position = None
        self._sync_navigation()

    def set_data(self, data: DisplayData):
        self.cancel_navigation()
        self.hidden_lines.clear()
        self.generation += 1
        self.selections = ()
        self._install_mesh(data)
        # These actors live only in the pick lists. Their visibility and cell
        # numbering never change with shading, face opacity, or wireframe.
        self.surface_picker.InitializePickList()
        self.surface_picker.AddPickList(pv.Actor(mapper=pv.DataSetMapper(self.surface)))
        self.boundary_picker.InitializePickList()
        self.boundary_picker.AddPickList(pv.Actor(mapper=pv.DataSetMapper(self.boundaries)))
        self.rotation_center = np.array(self.camera.focal_point)
        # A separate orientation marker follows the view camera, stays above
        # the model, and never contributes to model bounds or picking.
        self.global_axes = self.add_axes(
            interactive=False, viewport=AXES_VIEWPORT, color="white", line_width=3,
            x_color="#ed6a5a", y_color="#70ca8a", z_color="#6ab8ff")
        self.selection_changed.emit(None)
        self.redraw()

    def hover_faces(self, ids=None, color=None):
        self.hover_cells = None if ids is None else np.isin(self.data.face_ids, ids)
        self.hover_color = color
        self._paint_faces()

    def set_render_style(self, name):
        if name not in VIEW_MODES:
            raise ValueError(f"Unknown render style: {name}")
        if name == self.render_style:
            return
        if getattr(self, "preselection", None):
            self.preselection.clear(render=False)
        self.hidden_lines.clear()
        self.render_style = name
        if self.data is not None:
            self._paint_edges()
            self._paint_faces()
            self._highlight_selection()
        self.render_style_changed.emit(name)
        self.redraw()

    def highlight_faces(self, ids):
        self.selected_cells = np.isin(self.data.face_ids, ids)
        self._paint_faces()

    @property
    def selection(self):
        """Single-pick interface for tools that require exactly one solid element."""
        return self.selections[0] if len(self.selections) == 1 else None

    @property
    def highlight_actor(self):
        return self.highlight_actors[0] if self.highlight_actors else None

    def select(self, selection: Selection | None):
        return self.select_many(() if selection is None else (selection,))

    def select_many(self, selections):
        """Replace the ordered solid picks atomically, rejecting stale generations."""
        selections = tuple(dict.fromkeys(selections))
        if any(self.data is None or not self.data.accepts(hit, self.generation) for hit in selections):
            return False
        self._apply_selection(selections)
        self.selection_changed.emit(self.selection)
        self.redraw()
        return True

    def _apply_selection(self, selections):
        self.selections = selections
        if self.data is not None:
            self.highlight_faces([hit.index for hit in selections if hit.kind == "face"])
            self._highlight_selection()

    def _highlight_selection(self):
        for actor in self.highlight_actors:
            self.remove_actor(actor, reset_camera=False, render=False)
        self.highlight_actors.clear()
        edges = [hit.index for hit in self.selections if hit.kind == "edge"]
        points = [hit.index for hit in self.selections if hit.kind == "point"]
        if edges:
            self.highlight_actors.append(self._edge_highlight(edges, SELECTED_COLOR / 255., 5))
        if points:
            self.highlight_actors.append(self._point_highlight(points, SELECTED_COLOR / 255., 11))
        for actor in self.highlight_actors:
            actor.SetVisibility(not self._preview)

    def edge_highlight(self, index, color, width):
        return self._edge_highlight([index], color, width)

    def _edge_highlight(self, indices, color, width):
        line = _edge_mesh(self.data.edges[index] for index in indices)
        if self.render_style == "hidden":
            return overlay_actor(self, line, color, width=width)
        actor = self.add_mesh(line, color=color, line_width=width, lighting=False,
                              pickable=False, reset_camera=False, render=False)
        actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -3)
        return actor

    def point_highlight(self, index, color, size):
        return self._point_highlight([index], color, size)

    def _point_highlight(self, indices, color, size):
        points = self.data.corner_points[indices]
        if self.render_style == "hidden":
            return overlay_actor(self, pv.PolyData(points), color, size=size)
        return self._point_actor(points, color, size)

    def set_point_markers(self, enabled):
        if self._sync_markers(enabled):
            self.render()

    def _display_xy(self, x, y):
        width, height = self.render_window.GetSize()
        return x * width / max(1, self.interactor.width()), height - y * height / max(1, self.interactor.height())

    def pick_surface(self, x, y):
        px, py = self._display_xy(x, y)
        if self.surface_picker.Pick(px, py, 0., self.renderer):
            return self.surface_picker.GetCellId(), np.array(self.surface_picker.GetPickPosition())
        return None

    def pivot_at(self, x, y):
        hit = self.pick_surface(x, y)
        if hit:
            return hit[1]
        # In empty space use the view plane through the current pivot.
        px, py = self._display_xy(x, y)
        depth = self.display_position(self.rotation_center)[2]
        self.renderer.SetDisplayPoint(px, py, depth)
        self.renderer.DisplayToWorld()
        point = np.array(self.renderer.GetWorldPoint())
        return point[:3] / point[3]

    def set_rotation_center(self, x, y):
        self.rotation_center = self.pivot_at(x, y)
        # Translate the view without changing its orientation, distance or
        # scale, bringing the picked world point to the viewport's center.
        offset = self.rotation_center - np.array(self.camera.focal_point)
        self.camera.position = np.array(self.camera.position) + offset
        self.camera.focal_point = self.rotation_center.copy()
        self.redraw()
        self._sync_navigation("pivot", 400)

    def pick(self, x, y, mode=None, *, automatic=False):
        if self.data is None or min(self.render_window.GetSize()) <= 0:
            return None
        mode = mode or self.mode
        automatic = automatic or mode == "all"
        through = self.render_style == "wireframe" or (self.render_style == "hidden" and not automatic)
        surfaces_only = automatic and self.render_style == "shading"
        if mode in ("all", "point") and not surfaces_only:
            point = self._pick_point(x, y, through=through, automatic=automatic)
            if point is not None or mode == "point":
                return point
        if mode in ("all", "edge") and not surfaces_only:
            edge = self._pick_edge(x, y, through=through)
            if (edge is not None and automatic and self.render_style == "sharp"
                    and (self.data.edge_tangent[edge.index] or self.data.edge_seam[edge.index])):
                edge = None
            if edge is not None or mode == "edge":
                return edge
        if mode == "face" or (mode == "all" and self.render_style != "wireframe"):
            hit = self.pick_surface(x, y)
            return Selection(self.generation, "face", int(self.data.face_ids[hit[0]])) if hit else None
        return None

    def _pick_point(self, x, y, *, through=False, automatic=False):
        points = self.data.corner_points
        if not len(points):
            return None
        projected = self.qt_positions(points)
        delta = projected - (x, y)
        distances = np.einsum("ij,ij->i", delta, delta)
        candidates = distances <= POINT_RADIUS ** 2
        if automatic:
            # Keep ordinary rim clicks available for edge and center/axis picks.
            candidates &= ~self.data.circle_points
        nearby = np.flatnonzero(candidates)
        if not len(nearby):
            return None
        # Coincident projections (e.g. the top and bottom of a plate) must
        # resolve to the frontmost corner, even at a silhouette.
        direction = np.asarray(self.camera.direction)
        order = np.lexsort((points[nearby] @ direction, distances[nearby].round(8)))
        for index in nearby[order]:
            hit = None if through else self.pick_surface(*projected[index])
            if hit is None or (points[index] - hit[1]) @ direction <= 1e-5:
                return Selection(self.generation, "point", int(index))
        return None

    def _pick_edge(self, x, y, *, through=False):
        width, height = self.render_window.GetSize()
        # VTK tolerance is a fraction of the render-window diagonal.
        scale = width / max(1, self.interactor.width())
        self.boundary_picker.SetTolerance(EDGE_RADIUS * scale / math.hypot(width, height))
        px, py = self._display_xy(x, y)
        if not self.boundary_picker.Pick(px, py, 0., self.renderer):
            return None
        edge_index = self.boundary_picker.GetCellId()
        point = np.array(self.boundary_picker.GetPickPosition())
        # An edge-only pick list cannot see occlusion. Compare at the candidate
        # edge position against the actual surface, not at the nearby cursor.
        hit = None if through else self.pick_surface(*self.qt_position(point))
        if hit is not None:
            direction = np.asarray(self.camera.direction)
            # CAD boundaries (5 deg) and surface mesh (15 deg) approximate curves
            # differently. 0.05 mm covers this tessellation discrepancy only.
            if np.dot(point - hit[1], direction) > .05:
                return None
        return Selection(self.generation, "edge", int(edge_index))

    def set_view(self, name):
        self.cancel_navigation()
        action = {"iso": self.view_isometric, "top": self.view_xy, "bottom": self.view_xy,
                  "front": self.view_xz, "back": self.view_xz,
                  "right": self.view_yz, "left": self.view_yz}[name]
        action(negative=name in ("bottom", "back", "left"), render=False)
        self._orientations[self._orientation()] = name
        self.fit()

    def _orientation(self):
        return tuple(round(x, 7) for x in (*self.camera.direction, *self.camera.up))

    def fit(self):
        self.cancel_navigation()
        self.reset_camera(bounds=self.surface.bounds if self.data is not None else None, render=False)
        self.camera.parallel_projection = True
        self.rotation_center = np.array(self.camera.focal_point)
        self.redraw()

    def redraw(self):
        if not self._disposed:
            name = self._orientations.get(self._orientation(), "")
            if self.standard_view != name:
                self.standard_view = name
                self.standard_view_changed.emit(name)
            self.reset_clipping_range()
            if self.render_style == "hidden" and self.data is not None:
                self.hidden_lines.update(self.data, self.layers.opaque_mask, self.edge_colors)
            self.render()
            if self.navigation.mode == "rotate":
                # The circular guide is stationary. Only the projected triad moves.
                self.navigation.update(self.width() // 2 - 22, self.height() // 2 - 22, 44, 44)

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

    def _toggle_click(self, event, control):
        return False

    def select_at(self, x, y, *, toggle=False):
        self.select(self.pick(x, y))

    def eventFilter(self, obj, event):
        if not hasattr(self, "pointer") or obj is not self.interactor:
            return False
        kind = event.type()
        if kind == QEvent.Type.Resize and self.navigation.mode:
            self.navigation.setGeometry(self.rect())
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
                if not self.pointer.buttons:
                    # A modifier may be released before the button. Still let
                    # the pointer state reject drags and navigation chords.
                    self._toggle_select = self._toggle_click(event, control)
                self.navigation_position = event.position()
                self.pointer.press(button, event.position().x(), event.position().y(),
                                   alt=bool(event.modifiers() & Qt.KeyboardModifier.AltModifier),
                                   ctrl=bool(event.modifiers() & control))
                self._sync_navigation()
            return True
        if kind == QEvent.Type.MouseMove:
            self.navigation_position = event.position()
            if self.pointer.buttons:
                action = self.pointer.move(event.position().x(), event.position().y(),
                                           ctrl=bool(event.modifiers() & control))
                self._sync_navigation()
                if action:
                    name, dx, dy = action
                    if name == "zoom":
                        self.zoom(-dy * .01)
                    else:
                        getattr(self, name)(dx, dy)
            return True
        if kind == QEvent.Type.MouseButtonRelease:
            self.navigation_position = event.position()
            x, y = event.position().x(), event.position().y()
            context = (event.button() == Qt.MouseButton.RightButton
                       and self.pointer.buttons == {"right"} and not self.pointer.had_chord
                       and not self.pointer.dragged and math.dist((x, y), self.pointer.origin) < self.pointer.threshold)
            action = self.pointer.release(buttons.get(event.button()), x, y)
            if action == "pivot":
                self.set_rotation_center(x, y)
            else:
                self._sync_navigation()
                if action == "select" or (context and self._toggle_select):
                    self.select_at(x, y, toggle=self._toggle_select)
                elif context:
                    self.context_clicked.emit(x, y)
            return True
        if kind == QEvent.Type.Wheel:
            self.navigation_position = event.position()
            delta = event.pixelDelta()
            if not delta.isNull():
                self._sync_navigation("pan", 250)
                self.pan(delta.x(), delta.y())
            elif event.phase() == Qt.ScrollPhase.NoScrollPhase and event.angleDelta().y():
                self._sync_navigation("zoom", 250)
                self.zoom(event.angleDelta().y() / 120 * .15)
            if event.phase() == Qt.ScrollPhase.ScrollEnd:
                self._sync_navigation()
            return True
        if kind == QEvent.Type.NativeGesture:
            self.navigation_position = event.position()
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                self._sync_navigation("zoom", 250)
                self.zoom(math.log(max(.01, 1 + event.value())))
            elif event.gestureType() == Qt.NativeGestureType.EndNativeGesture:
                self._sync_navigation()
            return True
        if kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and "middle" in self.pointer.buttons:
            ctrl_key = Qt.Key.Key_Meta if control == Qt.KeyboardModifier.MetaModifier else Qt.Key.Key_Control
            if event.key() == ctrl_key:
                self.pointer.ctrl = kind == QEvent.Type.KeyPress
                self.pointer.had_ctrl_middle |= self.pointer.ctrl
                self._sync_navigation()
                return True
        if kind == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_navigation()
                self.select(None)
                return True
            # Consume VTK single-key shortcuts (wireframe, projection, quit...)
            # while allowing the window's Qt shortcuts, e.g. F3, to resolve.
            return event.key() != Qt.Key.Key_F3
        if kind in (QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate, QEvent.Type.Hide, QEvent.Type.UngrabMouse):
            self.cancel_navigation()
        if kind == QEvent.Type.ContextMenu:
            return True
        return False

    def dispose(self):
        if not self._disposed:
            self.cancel_navigation()
            self.hidden_lines.clear()
            self._disposed = True
            self.interactor.removeEventFilter(self)
            self.close()
