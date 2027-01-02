"""Record the live 3D framebuffer or play a path in an independent VTK scene."""
from copy import copy

import numpy as np
import pyvista as pv
from PySide6.QtCore import QObject, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget
from vtkmodules.vtkRenderingCore import vtkCellPicker

from ..geometryview import GeometryLayer
from ..hiddenlines import HiddenLines
from ..sim.conditions_display import ConditionDisplay, visible_conditions
from ..sim.mesh_display import MeshTargets
from ..sim.scene import SceneGeometry, _guides, draw_symbols
from ..sim.scene_plot import WorkbenchPlot
from ..sim.section_geometry import MeshSection
from ..sim.viewer import result_fields
from ..viewdata import DisplayData, VIEW_MODES
from ..viewport import ViewGeometry
from .model import CameraPose
from .tree import status


def camera_pose(window):
    view = window.viewport
    c = view.camera
    return CameraPose(tuple(map(float, c.position)), tuple(map(float, c.focal_point)),
                      tuple(map(float, c.up)), float(c.parallel_scale), tuple(map(float, view.rotation_center)))


def scene_settings(window):
    """Capture the currently displayed case, including the B side of a comparison."""
    if tab := window.active_simulation:
        doc, scene = tab.doc, tab.scene
        case_id, mesh_id = doc.active_id or "", ""
        controls = scene.controls
        display = dict(show_setup=controls.show_setup.isChecked(), labels=controls.labels.isChecked())
        if scene.plane is not None:
            display["plane"] = np.asarray(scene.plane).tolist()
        if scene.mode == "results":
            shown = scene.results[scene.result_index]
            case = next((c for c in doc.cases if doc.results.get(c["id"]) is shown), None)
            if case is None:
                raise ValueError("Select a current result before recording.")
            case_id, mesh_id = case["id"], case["mesh_id"]
            display.update(field=controls.field.currentText(), scale=controls.scale.value(),
                           edges=controls.edges.isChecked(), reference=controls.reference.isChecked(),
                           transparency=controls.transparency.value())
            if len(scene.results) > 1:
                display["limits"] = list(map(float, scene.plot.contour.mapper.scalar_range))
        elif scene.mode == "mesh":
            preferred = scene.mesh_id or (doc.active or {}).get("mesh_id")
            specs = sorted(doc.specs, key=lambda spec: spec["id"] != preferred)
            mesh_id = next((s["id"] for s in specs if doc.generated_mesh(s["id"]) is scene.current_mesh), "")
            if not mesh_id:
                raise ValueError("Generate the mesh before recording.")
        return dict(mode=scene.mode, case_id=case_id, mesh_id=mesh_id, display=display)
    display = {"style": window.viewport.render_style}
    if tab := window.active_motion:
        return dict(mode="motion", case_id=tab.session.active_id or "", mesh_id="", display=display)
    return dict(mode="product" if window.active_product else "part", case_id="", mesh_id="", display=display)


def _motion_result(window, path):
    from ..sim.mechanism.product import ProductSource

    tab = window.active_motion
    if not tab or status(tab.doc, path) or not tab.source or not tab.session.source or not tab.ws.scene:
        raise ValueError("Update Required. Check the Product and run the linked Kinematics case.")
    result = tab.session.studies[path.case_id].last_result
    if result is None or ProductSource.from_workspace(tab.ws).signature != tab.session.source.signature:
        raise ValueError("Update the Product and run Kinematics before recording.")
    return result


def motion_times(window, path):
    return _motion_result(window, path).time if path.mode == "motion" else None


def can_loop(window, path):
    if path.mode != "motion":
        return False
    result = _motion_result(window, path)
    for body in result.bodies:
        state = result.body(body)
        for values in (state.position, state.velocity, state.angular_velocity):
            if not np.allclose(values[0], values[-1], rtol=1.e-8, atol=1.e-8):
                return False
        # Unit quaternions q and -q describe the same orientation.
        a, b = state.quaternion[[0, -1]]
        if min(np.linalg.norm(a-b), np.linalg.norm(a+b)) > 1.e-8:
            return False
    return True


def _image(pixels):
    rgb = np.ascontiguousarray(pixels[:, :, :3])
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888).convertToFormat(
        QImage.Format.Format_RGB32)


def _badge(painter, text):
    font = painter.font()
    font.setPixelSize(15)
    font.setBold(True)
    painter.setFont(font)
    box = QRectF(18, 18, painter.fontMetrics().horizontalAdvance(text)+26, 34)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#dc122536"))
    painter.drawRoundedRect(box, 5, 5)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QColor("#f7fbff"))
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    return box


def manual_frame(window, *, include_controls=False):
    """Only VTK's own framebuffer and its child widgets. Never read desktop pixels."""
    view = window.viewport
    if not view or min(view.width(), view.height(), *view.render_window.GetSize()) <= 0:
        raise ValueError("Restore the 3D view before recording.")
    image = _image(view.image)
    with QPainter(image) as painter:
        painter.scale(image.width()/view.width(), image.height()/view.height())
        for child in view.children():
            if (not isinstance(child, QWidget) or child.isWindow() or not child.isVisible()
                    or not include_controls and not child.testAttribute(Qt.WA_TransparentForMouseEvents)):
                continue
            child.render(painter, child.pos(), QRegion(), QWidget.RenderFlag.DrawChildren)
        sim = window.active_simulation
        if not include_controls and sim and sim.scene.mode == "results":
            label = f"Deformation ×{sim.scene.controls.scale.value():g}"
            if sim.scene.result_status != "Up to date":
                label += f"  ·  {sim.scene.result_status}  ·  Last successful run"
            _badge(painter, label)
    return image


class _View(QObject, ViewGeometry):
    """Small adapter for WATCAD's drawing layers, with a private render window."""
    render_style_changed = Signal(str)

    def __init__(self, path):
        super().__init__()
        self.plotter = p = pv.Plotter(off_screen=True, window_size=(path.width, path.height))
        p.set_background("#203650", top="#526f94")
        p.enable_parallel_projection()
        self.renderer, self.camera, self.render_window = p.renderer, p.camera, p.render_window
        self.render_window.SetMultiSamples(0)
        self.render_window.SetAlphaBitPlanes(1)
        self.renderer.SetUseDepthPeeling(True)
        self.renderer.SetMaximumNumberOfPeels(32)
        self.renderer.SetOcclusionRatio(0.)
        self.add_mesh, self.add_actor, self.add_points = p.add_mesh, p.add_actor, p.add_points
        self.clear, self.enable_lightkit = p.clear, p.enable_lightkit
        self.remove_actor, self.remove_scalar_bar = p.remove_actor, p.remove_scalar_bar
        self.scalar_bars = p.scalar_bars
        self.surface_picker = vtkCellPicker()
        self.highlight_actors = []
        self.hidden_lines = HiddenLines(self)
        self.data = self.region_bounds = self.geometry_layer = None
        self.mode = "all"
        self.render_style = path.display.get("style", "edges")
        self.interactor = self
        self.ratio = 1.

    def width(self):
        return round(self.render_window.GetSize()[0]/self.ratio)

    def height(self):
        return round(self.render_window.GetSize()[1]/self.ratio)

    def redraw(self):
        # Draw just once, after both view and solved pose have been applied.
        pass

    def cad(self, window):
        product = window.active_product
        if product:
            scene = product.scene
            if scene is None or product.errors or product.stale:
                raise ValueError("Update the Product before recording.")
            snapshot, doc, styles = scene.snapshot, scene.graphic, scene.styles
        else:
            snapshot, doc = window.viewport.snapshot, window.history.document
            styles = doc.appearance
        if snapshot is None or self.render_style not in VIEW_MODES:
            raise ValueError("Choose a CAD model and a supported rendering style.")
        if snapshot["mesh"]:
            self._install_mesh(DisplayData.from_snapshot(snapshot))
            self.set_graphics(snapshot, styles)
        self.render_window.SetNumberOfLayers(2)
        layer = self.geometry_layer = GeometryLayer(self)
        if not product:
            layer.hidden = window.history.hidden_geometry
            layer.hidden_bodies = window.viewport.geometry_layer.hidden_bodies
        layer.show(doc, snapshot)
        if not product:
            for actor in window.viewport.datums.values():
                if actor.visibility:
                    self.add_actor(actor.copy(), reset_camera=False, render=False)
            for actor in getattr(window.viewport.sketch_display, "actors", {}).values():
                if actor.visibility:
                    layer.wire.AddActor(actor.copy())
                    layer.wire.DrawOn()


class _Overlay:
    highlighted = None

    def __init__(self):
        self.hits = []
        self.guides = []

    def set_conditions(self, conditions, data):
        self.guides = [(c, list(_guides(c, faces, data))) for c, faces in conditions if c.get("visible", True)]


class _Static(SceneGeometry):
    """Draw the referenced study without activating it or moving the live section."""
    def __init__(self, view, doc, path):
        if error := status(doc, path):
            raise ValueError(error + ". Check the referenced study and mesh before recording.")
        self.view, self.mode, self.display = view, path.mode, path.display
        self.doc = copy(doc)
        self.doc.active_id = path.case_id or None
        self.conditions = list(visible_conditions(self.doc))
        self.overlay = _Overlay()
        self.condition_display = ConditionDisplay(self)
        self._cad_snapshot = self.hovered = self.region = self.highlighted_cells = None
        self.selected, self.actors = [], []
        self.scale = self.plane = None
        if "plane" in path.display:
            self.plane = tuple(np.asarray(path.display["plane"], dtype=float))
        if self.mode == "setup":
            self.targets = MeshTargets(self)
            self.data = self._shape().data
            self._draw_setup()
        elif self.mode == "mesh":
            self.current_mesh = doc.generated_mesh(path.mesh_id)
            self.mesh_section = MeshSection(self.current_mesh)
            self._draw_mesh()
        else:
            result = doc.results[path.case_id]
            self.results, self.result_index = (result,), 0
            fields = result_fields(result)
            field = path.display.get("field", "Displacement [mm]")
            if field not in fields:
                raise ValueError("The saved field is unavailable. Choose another result.")
            self.plot = WorkbenchPlot(view, result, fields, self._shape())
            self.plot.plot(field, self.display.get("limits"))
            return
        self._symbols()

    def _symbols(self):
        self.condition_display.draw(self.display.get("show_setup", self.mode != "results"),
                                    self.display.get("labels", self.mode == "setup"), self.scale)

    def seek(self, scale):
        if self.mode != "results" or self.scale == scale:
            return
        if scale is None or not 0 <= scale <= 1.e6:
            raise ValueError("Use a deformation scale from 0 to 1,000,000.")
        self.scale = scale
        self.plot.redraw(scale, self.display.get("reference", False), self.display.get("edges", False),
                         plane=self.plane, transparency=self.display.get("transparency", 75))
        self._symbols()


class VideoScene:
    """Prepare once per preview or movie. No modifications to the user's viewport."""

    def __init__(self, window, path):
        self.window, self.path = window, path
        self.view = self.motion = self.static = None

    def start(self):
        w, path = self.window, self.path
        if self.view is not None:
            raise RuntimeError("Camera already started.")
        self.view = view = _View(path)
        try:
            if path.mode in ("part", "product", "motion"):
                result = _motion_result(w, path) if path.mode == "motion" else None
                view.cad(w)
                if result is not None:
                    from ..sim.mechanism.playback import MotionScene
                    self.motion = MotionScene(view)
                    self.motion.attach(w.active_product.scene, w.active_motion.session.source, result)
            else:
                self.static = _Static(view, w.active_simulation.doc, path)
        except Exception:
            self.restore()
            raise

    def seek(self, camera, motion_index, scale):
        view = self.view
        if self.motion:
            self.motion.seek(motion_index)
        if self.static:
            self.static.seek(scale)
        view.plotter.camera_position = (camera.position, camera.focal_point, camera.up)
        view.camera.parallel_scale = camera.parallel_scale
        wire = view.geometry_layer.wire if view.geometry_layer else None
        view.reset_clipping_range([wire.ComputeVisiblePropBounds()] if wire and wire.GetDraw() else [])
        if view.render_style == "hidden" and view.data is not None:
            view.hidden_lines.update(view.data, view.layers.opaque_mask, view.edge_colors)

    def frame(self, width, height):
        view = self.view
        if tuple(view.plotter.window_size) != (width, height):
            view.plotter.window_size = width, height
        view.ratio = min(width/640, height/720)
        view.plotter.render()
        image = _image(view.plotter.screenshot(transparent_background=False))
        with QPainter(image) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(view.ratio, view.ratio)
            if self.motion:
                _badge(painter, f"Kinematics  ·  {self.path.speed:g}×")
            if self.static:
                rect = QRect(0, 0, view.width(), view.height())
                boxes = []
                if self.path.mode == "results":
                    boxes.append(_badge(painter, f"Deformation ×{self.static.scale:.3g}"))
                    boxes.append(QRectF(0, .83*view.height(), view.width(), .17*view.height()))
                draw_symbols(self.static.overlay, view, painter, rect, boxes)
        return image

    def restore(self):
        if self.view is not None:
            self.view.hidden_lines.clear()
            if self.view.geometry_layer:
                self.view.render_style_changed.disconnect()
                self.view.render_window.RemoveRenderer(self.view.geometry_layer.wire)
            self.view.plotter.close()
            self.view = self.motion = self.static = None
