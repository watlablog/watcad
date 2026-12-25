"""Optional desktop tools for choosing CAD faces and exploring a saved solution."""

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QLocale, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout, QWidget,
)
import pyvista as pv
from vtkmodules.vtkFiltersGeometry import vtkDataSetSurfaceFilter

from ..branding import application_icon
from ..chrome import tool_icon
from ..viewdata import DisplayData
from ..viewport import AXES_VIEWPORT, Viewport
from .facets import connectivity


def _application():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["watcad"])
        app.setApplicationName("WATCAD")
        app.setWindowIcon(application_icon())
    return app


class _Viewport(Viewport):
    """Retain CAD navigation and pivot picking. Only the inspector selects faces."""

    face_clicked = Signal(int)
    clear_requested = Signal()

    def select_at(self, x, y, *, toggle=False):
        hit = self.pick(x, y, mode="face")
        if hit:
            self.face_clicked.emit(hit.index)

    def select(self, selection):
        # Escape comes through the CAD viewport. Let the list clear both the
        # group and the highlight so that Save agrees with the visible faces.
        if selection is None:
            self.clear_requested.emit()
        else:
            return super().select(selection)


class _Window(QDialog):
    def __init__(self, title):
        super().__init__()
        self.setWindowTitle(f"WATCAD  ·  {title}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setLocale(QLocale.c())
        self.resize(1100, 700)
        layout = QHBoxLayout(self)
        self.view = _Viewport(self)
        layout.addWidget(self.view, 1)
        pane = QWidget()
        pane.setFixedWidth(265)
        layout.addWidget(pane)
        self.panel = QVBoxLayout(pane)
        self.panel.setContentsMargins(4, 4, 4, 4)
        tools = QHBoxLayout()
        for title, callback in (("Fit All", self.view.fit), ("Isometric", lambda: self.view.set_view("iso"))):
            button = QPushButton(tool_icon(title), title)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            tools.addWidget(button)
        self.panel.addLayout(tools)
        self.panel.addSpacing(8)
        self.finished.connect(self.view.dispose)

    def label(self, text):
        widget = QLabel(text)
        widget.setWordWrap(True)
        self.panel.addWidget(widget)
        return widget


class FacePicker(_Window):
    def __init__(self, part):
        super().__init__("PartBody  ·  Face Groups")
        # Use the PartBody mesh even when hidden. Map body-local triangle
        # indices back to the full snapshot used to build the study.
        data = DisplayData.from_snapshot(part.snapshot["bodies"][0])
        indices = np.array([f["index"] for f in part.snapshot["faces"] if f["body_id"] == 0])
        self.view.set_data(replace(data, face_ids=indices[data.face_ids]))
        self.view.set_view("iso")
        self.groups = {"FixedEnd": [], "LoadedEnd": []}
        self.label("<b>Face group</b>")
        self.group = QComboBox()
        self.group.addItems(self.groups)
        self.panel.addWidget(self.group)
        new = QPushButton("New Group…")
        new.setAutoDefault(False)
        new.clicked.connect(self._new_group)
        self.panel.addWidget(new)
        self.label("Click faces in the model or the list to add or remove them from this group.")
        self.faces = QListWidget()
        self.faces.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.panel.addWidget(self.faces)
        self.by_id = {}
        for face in part.faces:
            row = QListWidgetItem(f"{face.label} · {face.kind} · {face.area_mm2:.5g} mm²", self.faces)
            row.setData(Qt.ItemDataRole.UserRole, face.index)
            if face.key is None:
                row.setFlags(Qt.ItemFlag.NoItemFlags)
                row.setToolTip("No unique reference. Choose another face.")
            else:
                center = ", ".join(f"{x:.5g}" for x in face.center_mm)
                row.setToolTip(f"Center ({center}) mm")
            self.by_id[face.index] = row
        self.status = self.label("")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.save = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.panel.addWidget(buttons)
        self.faces.itemSelectionChanged.connect(self._update_selection)
        self.group.currentTextChanged.connect(self._change_group)
        self.view.face_clicked.connect(self._toggle)
        self.view.clear_requested.connect(self.faces.clearSelection)
        self._update_selection()

    def _new_group(self):
        name, ok = QInputDialog.getText(self, "New Group", "Group name")
        name = name.strip()
        if ok and name:
            if name not in self.groups:
                self.groups[name] = []
                self.group.addItem(name)
            self.group.setCurrentText(name)

    def _change_group(self, name):
        with QSignalBlocker(self.faces):
            self.faces.clearSelection()
            for index in self.groups[name]:
                self.by_id[index].setSelected(True)
        self._update_selection()

    def _toggle(self, index):
        row = self.by_id[index]
        if not row.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.status.setText(row.toolTip())
            return
        row.setSelected(not row.isSelected())
        self.faces.scrollToItem(row)

    def _update_selection(self):
        indices = sorted(i.data(Qt.ItemDataRole.UserRole) for i in self.faces.selectedItems())
        self.groups[self.group.currentText()] = indices
        self.view.highlight_faces(indices)
        self.view.redraw()
        total = sum(bool(v) for v in self.groups.values())
        self.status.setText(f"Selected faces  {len(indices)}  ·  Groups to save  {total}")
        self.save.setEnabled(total > 0)


def pick_groups(part):
    """Return full-snapshot face indices. Nothing is written after Cancel."""
    _app = _application()  # Keep the QApplication alive for the nested event loop.
    dialog = FacePicker(part)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return {name: ids for name, ids in dialog.groups.items() if ids}
    return None


def _surface(arrays):
    """Extract exterior facets with their original nodes and parent cells."""
    tets, nodes = connectivity(arrays), arrays["nodes"]
    quadratic = "tetra10" in arrays
    if (tets.ndim != 2 or tets.shape[1] != (10 if quadratic else 4) or not len(tets) or tets.dtype.kind not in "iu"
            or tets.min() < 0 or tets.max() >= len(nodes)):
        raise ValueError("Invalid tetrahedra in result.")
    kind = pv.CellType.QUADRATIC_TETRA if quadratic else pv.CellType.TETRA
    grid = pv.UnstructuredGrid({kind: tets}, nodes)
    # VTK's generated original IDs can refer to an intermediate linearization.
    grid.point_data["node"] = np.arange(len(nodes))
    grid.cell_data["element"] = np.arange(len(tets))
    extract = vtkDataSetSurfaceFilter()
    extract.SetInputData(grid)
    extract.SetNonlinearSubdivisionLevel(1)
    extract.Update()
    surface = pv.wrap(extract.GetOutput())
    # Only draw actual element edges, omitting the artificial diagonals
    # joining midpoints inside each subdivided triangle.
    corners = np.zeros(len(nodes), bool)
    corners[tets[:, :4]] = True
    triangles = surface.faces.reshape(-1, 4)[:, 1:]
    edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    edges = np.unique(np.sort(edges[corners[surface["node"][edges[:, 0]]]], axis=1), axis=0)
    wire = pv.PolyData(surface.points.copy(), lines=np.column_stack((np.full(len(edges), 2), edges)))
    return surface, wire


def result_fields(result):
    a = result.arrays
    u = a["displacement_mm"]
    nodal = {
        "Displacement [mm]": np.linalg.norm(u, axis=1),
        **{f"U{axis} [mm]": component for axis, component in zip("xyz", u.T)},
        "Reaction force [N]": np.linalg.norm(a["reaction_N"], axis=1),
    }
    stress = {
        "Von Mises [MPa]": a["von_mises_MPa"],
        **{f"{name} [MPa]": component for name, component in
           zip(("σxx", "σyy", "σzz", "τxy", "τyz", "τzx"), a["stress_MPa"].T)},
    }
    return {**{name: (values, "node") for name, values in nodal.items()},
            **{name: (values, "element") for name, values in stress.items()}}


class ResultPlot:
    """Finite-element solution display shared by the CLI and Simulation workbench."""

    def __init__(self, view, result, fields=None):
        self.view = view
        self.fields = fields or result_fields(result)
        self.surface, self.wire = _surface(result.arrays)
        self.xyz = self.surface.points.copy()
        self.delta = result.arrays["displacement_mm"][self.surface["node"]]
        maximum = self.fields["Displacement [mm]"][0].max()
        span = np.linalg.norm(np.ptp(self.xyz, axis=0))
        self.auto_scale = max(1, .08 * span / maximum) if maximum else 1
        self.original = self.view.add_mesh(self.wire.copy(), color="white", opacity=.25, lighting=False,
                                           pickable=False, reset_camera=False, render=False)
        self.edges = self.view.add_mesh(self.wire, color="#152838", lighting=False,
                                        pickable=False, reset_camera=False, render=False)
        self.edges.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        self.edges.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -2)

    def clear(self):
        if self.view.scalar_bars:
            self.view.remove_scalar_bar(render=False)
        self.view.remove_actor([self.original, self.edges, "contour"], reset_camera=False, render=False)
        self.view.surface_picker.InitializePickList()

    def plot(self, title, limits=None):
        if self.view.scalar_bars:
            self.view.remove_scalar_bar(render=False)
        self.view.remove_actor("contour", reset_camera=False, render=False)
        self.surface.point_data.pop("field", None)
        self.surface.cell_data.pop("field", None)
        self.surface.set_active_scalars(None)
        if title == "Mesh":
            description = "Exterior element edges"
            style = dict(color="#a8cad9")
        else:
            values, association = self.fields[title]
            low, high = values.min(), values.max()
            stress = association == "element"
            mapping = self.surface[association]
            location = "Element centroids" if stress else "Nodal values"
            description = f"{location}\nMin   {low:.6g}\nMax  {high:.6g}"
            if limits is not None:
                low, high = limits
            limit = max(abs(low), abs(high))
            clim = (-limit, limit) if low < 0 else (0, limit or 1)
            target = self.surface.cell_data if stress else self.surface.point_data
            target["field"] = values[mapping]
            self.surface.set_active_scalars("field")
            # VTK's built-in fonts omit Greek characters on some platforms.
            legend = title.replace("σ", "Normal stress ").replace("τ", "Shear stress ")
            style = dict(scalars="field", preference="cell" if stress else "point",
                         cmap="coolwarm" if low < 0 else "turbo", clim=clim, lighting=False,
                         scalar_bar_args=dict(title=legend, color="white", vertical=False,
                                              fmt="%.3g", width=.72, height=.11,
                                              position_x=.14, position_y=.035))
        self.contour = self.view.add_mesh(self.surface, name="contour", reset_camera=False, render=False, **style)
        self.view.surface_picker.InitializePickList()
        self.view.surface_picker.AddPickList(self.contour)
        return description

    def redraw(self, scale, reference, edges):
        self.surface.points = self.xyz + scale * self.delta
        self.wire.points = self.surface.points
        self.original.visibility = reference
        self.edges.visibility = edges
        self.view.redraw()


class ResultViewer(_Window):
    def __init__(self, result):
        super().__init__("Static Analysis  ·  Results")
        self.plot = ResultPlot(self.view, result)
        self.surface, self.fields = self.plot.surface, self.plot.fields
        self.original, self.edges = self.plot.original, self.plot.edges
        a = result.arrays
        self.view.add_axes(interactive=False, viewport=AXES_VIEWPORT, color="white")
        self.label("<b>Result field</b>")
        self.field = QComboBox()
        self.field.addItems([*self.fields, "Mesh"])
        self.panel.addWidget(self.field)
        self.range_label = self.label("")
        self.panel.addSpacing(12)
        self.label("<b>Deformation scale</b>")
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0, 1e6)
        self.scale.setSuffix(" ×")
        self.scale.setKeyboardTracking(False)
        self.scale.setValue(self.plot.auto_scale)
        self.panel.addWidget(self.scale)
        self.reference = QCheckBox("Show undeformed mesh")
        self.mesh = QCheckBox("Show element edges")
        self.panel.addWidget(self.reference)
        self.panel.addWidget(self.mesh)
        self.panel.addStretch()
        kind = "Quadratic (TET10)" if "tetra10" in a else "Linear (TET4)"
        self.label(f"<b>{kind}</b><br>{len(a['nodes']):,} nodes  ·  {len(connectivity(a)):,} elements")
        self.label("Reaction XYZ [N]\n" + ", ".join(f"{x:.5g}" for x in a["reaction_N"].sum(axis=0)))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.panel.addWidget(buttons)
        self.reference.toggled.connect(self._redraw)
        self.mesh.toggled.connect(self._redraw)
        self.scale.valueChanged.connect(self._redraw)
        self.field.currentTextChanged.connect(self._plot)
        self._plot(self.field.currentText())
        self.view.set_view("iso")

    def _plot(self, title):
        self.mesh.setEnabled(title != "Mesh")
        self.range_label.setText(self.plot.plot(title))
        self._redraw()

    def _redraw(self):
        self.plot.redraw(self.scale.value(), self.reference.isChecked(),
                         self.mesh.isChecked() or self.field.currentText() == "Mesh")


def show_result(result):
    """Open a standalone viewer without reloading the CAD model or solving again."""
    _app = _application()
    ResultViewer(result).exec()
