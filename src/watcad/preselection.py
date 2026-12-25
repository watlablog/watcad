"""One hit test for rollover and click in Part Design and support selection."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor

from .sketchcanvas import HOVER
from .viewdata import Selection


UNAVAILABLE = "#8592a0"


def support_error(snapshot, face):
    if not face["planar"]:
        return "This face is curved. Select a planar face or a reference plane."
    key = face["feature"], face["role"]
    if min(key) <= 0 or sum((f["feature"], f["role"]) == key for f in snapshot["faces"]) != 1:
        return "Sketch support is ambiguous. Select a different face."
    return ""


class Preselection(QObject):
    """Transient display state only. Never change selection on a mouse move."""

    def __init__(self, window):
        super().__init__(window.viewport)
        self.window = window
        self.view = window.viewport
        self.tree = window.tree
        self.sketches = window.sketch_display
        self.hovered = self.cells = self.actor = self.plane = None
        self.hover_part = None
        self.error = ""
        for widget in (self.view.interactor, self.tree.viewport()):
            widget.installEventFilter(self)

    def _active(self):
        w = self.window
        command = w.dressup_command or w.pattern_command
        picking = w.state in ("Idle", "AwaitSupport", "GeometryDefinition") or (
            command and command.ready and not w.preview_active)
        return self.view is w.viewport and picking and w.history and not w.busy and not self.view.navigating

    def _side(self, key, x, y):
        """An adjacent face under the pointer defines Length 1, when available."""
        if key[0] == "geometry":
            return self.view.geometry_layer.last_part
        if key[0] != "edge":
            return None
        boundary = self.view.snapshot["boundary_refs"][key[1]]
        hit = self.view.pick(x, y, "face")
        if hit and boundary:
            face = self.view.snapshot["faces"][hit.index]
            side = face["feature"], face["role"]
            if list(side) in boundary["faces"]:
                return side

    def _pick(self, x, y):
        command = self.window.dressup_command or self.window.pattern_command
        if command:
            return command.pick(x, y)
        support = self.window.state == "AwaitSupport"
        mode = "face" if support else self.view.mode
        if mode == "all":
            sid = self.sketches.pick(x, y)
            if sid is not None:
                return ("sketch", sid)
        layer = getattr(self.view, "geometry_layer", None)
        candidate = layer.pick(x, y, mode) if layer else None
        if candidate and (layer.values[candidate[0]]["kind"] in (
                "Point", "Line", "Circle", "Arc", "Spline", "Composite")
                or layer.last_part and layer.last_part[0] == "edge"):
            return ("geometry", candidate[0])
        hit = self.view.pick(x, y, mode)
        if candidate and (hit is None or hit.kind == "face"):
            return ("geometry", candidate[0])
        # A wireframe datum is picked across its interior. Let narrow targets
        # (corners and edges) win there, then prefer the datum to a solid face.
        if (support or mode == "all") and (hit is None or hit.kind == "face"):
            plane = self.view.pick_datum(x, y)
            if plane:
                return ("plane", plane)
        if hit:
            return hit.kind, hit.index

    def _tree_pick(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            key = item.data(0, Qt.ItemDataRole.UserRole)
            if self.window.pattern_command:
                return key if key[0] in ("geometry", "feature", "body") else None
            if key[0] in ("plane", "geometry") or (self.window.state == "Idle" and key[0] in ("feature", "sketch", "body")):
                return key

    def owner(self, key):
        kind, index = key
        snapshot = self.view.snapshot
        if kind == "face":
            return ("feature", snapshot["faces"][index]["feature"])
        if kind == "point":
            return ("body", snapshot["point_body_ids"][index])
        if kind == "edge":
            edge = snapshot["edge_refs"][index]
            if edge:
                (a, _), (b, _) = edge["faces"]
                if a == b:
                    return ("feature", a)
            return ("body", snapshot["edge_body_ids"][index])
        return key

    def _message(self, key, owner):
        kind, index = key
        row = self.window.items.get(owner)
        if kind == "point":
            label = self.window.point_label(index)
        elif kind in ("plane", "geometry"):
            label = row.text(0) if row else "Geometry"
            if self.hover_part:
                from .geometryview import subpart_label
                label += " · " + subpart_label(self.hover_part, self.view.geometry_layer.values.get(index))
        elif kind == "body":
            if "pending" in self.window.history.document.body(index):
                return row.text(0) + "  —  Double-click to review the errors and repair references."
            return row.text(0) + "  —  Right-click to define as work object or press Space to hide or show."
        elif kind in ("feature", "sketch"):
            parent = row.parent()
            while parent.data(0, Qt.ItemDataRole.UserRole)[0] != "body":
                parent = parent.parent()
            label = f"{row.text(0)} / {parent.text(0)} / {self.window.history.document.name}"
            return label + "  —  Click to select or double-click to edit."
        else:
            label = f"{kind.title()} {index + 1}"
            if row:
                label += " / " + row.text(0)
        if self.window.state == "AwaitSupport":
            return label + "  —  Click to sketch on this plane."
        return label + "  —  Click to select."

    def _highlight(self, key, color):
        kind, index = key
        view = self.view
        if self.window.part_selection.contains(key, self.hover_part):
            return
        if kind == "geometry":
            view.geometry_layer.hover(index, self.hover_part)
        elif kind == "sketch":
            self.sketches.hover(index, render=False)
        elif kind == "plane" and self.window.selected_key != key and view.datums[index].visibility:
            datum = view.datums[index]
            prop = datum.prop
            self.plane = prop.color, prop.opacity, prop.line_width
            prop.color, prop.opacity, prop.line_width = color, 1., 3
            self.actor = view.add_mesh(datum.mapper.dataset, name="preselected_plane", color=color, opacity=.16,
                                       lighting=False, pickable=False, reset_camera=False, render=False)
        elif kind == "edge":
            self.actor = view.edge_highlight(index, color, 4)
        elif kind == "point":
            self.actor = view.point_highlight(index, color, 9)
        elif kind in ("face", "feature", "body") and view.data is not None:
            field = "body_id" if kind == "body" else "feature"
            ids = [index] if kind == "face" else [
                f["index"] for f in view.snapshot["faces"] if f[field] == index
            ]
            self.cells = ids
            view.hover_faces(ids, QColor(color).getRgb()[:3])

    def clear(self, *, render=True):
        measure = self.window.measure_command
        if measure and self.view is measure.view:
            measure.clear_hover()
        command = self.window.dressup_command
        if command:
            command.overlay.clear_hover()
        if self.window.geometry_command and self.view.geometry_layer:
            self.view.geometry_layer.hover_result(None)
        if self.hovered is None:
            return
        kind, index = self.hovered
        view = self.view
        if self.generation == view.generation:
            if kind == "geometry":
                view.geometry_layer.hover(None)
            if self.cells is not None:
                view.hover_faces()
            if self.actor is not None:
                view.remove_actor(self.actor, reset_camera=False, render=False)
            if self.plane is not None:
                prop = view.datums[index].prop
                prop.color, prop.opacity, prop.line_width = self.plane
            if kind == "sketch":
                self.sketches.hover(None, render=False)
        if self.error:
            view.set_tool_cursor(None)
        self.error = ""
        self.hovered = self.cells = self.actor = self.plane = None
        self.hover_part = None
        self.tree.set_preselection(None)
        self.window.hint(self, None)
        if render:
            view.render()

    def _hover(self, key, part=None):
        if self.hovered == key and part == self.hover_part:
            return
        self.clear(render=key is None)
        if key is None:
            return
        self.hovered = key
        self.hover_part = part
        self.generation = self.view.generation
        message = ""
        command = self.window.dressup_command or self.window.pattern_command
        if command:
            self.error, message = command.hover(key)
        if self.window.state == "AwaitSupport" and key[0] == "face":
            self.error = support_error(self.view.snapshot, self.view.snapshot["faces"][key[1]])
        if self.error:
            self.view.set_tool_cursor(Qt.CursorShape.ForbiddenCursor)
        color = UNAVAILABLE if self.error else HOVER
        owner = self.owner(key)
        self.tree.set_preselection(owner, "#bdcad7" if self.error else color)
        self._highlight(key, color)
        self.window.hint(self, self.error or message or self._message(key, owner))
        self.view.render()

    def click(self, x, y, *, toggle=False):
        if self.window.measure_command:
            self.window.measure_command.pick(x, y, toggle)
            return True
        if self.window.boolean_command:
            self.window.boolean_command.pick(x, y)
            return True
        if self.window.state == "Repairing" and not self.window.busy:
            self.window.body_commands.dialog.pick(x, y)
            return True
        if not self._active():
            return True
        command = self.window.dressup_command
        if command and command.overlay.click(x, y):
            return True
        geometry = getattr(self.window, "geometry_command", None)
        if geometry and getattr(geometry, "guides", None) and geometry.guides.click(x, y):
            return True
        if geometry and (index := geometry.result_at(x, y)) is not None:
            self.clear()
            self.window.panel.results.toggle(index)
            return True
        key = self._pick(x, y)
        self.clear()
        if self.window.state == "GeometryDefinition":
            if key:
                self.window.geometry_command.pick(key, x, y)
        elif self.window.pattern_command:
            if key:
                self.window.pattern_command.choose(key)
        elif command:
            if key:
                command.toggle(key, self._side(key, x, y))
        elif self.window.state == "Idle":
            # Part features use the whole profile. Measurements can also
            # inherit the individual element that was actually clicked.
            ref = None
            if key and key[0] == "sketch":
                cell = self.sketches.picker.GetCellId()
                refs = self.sketches.cell_refs.get(key[1], ())
                if 0 <= cell < len(refs):
                    ref = refs[cell]
            self.window.part_selection.pick(key, toggle=toggle, side=self._side(key, x, y) if key else None,
                                            sketch_ref=ref)
        elif not key:
            self.view.select(None)
        elif key[0] == "geometry":
            self.window.part_selection.pick(key)
        elif key[0] == "plane":
            self.view.select(None)
            self.view.plane_selected.emit(key[1])
        elif (self.window.state == "AwaitSupport" and key[0] == "face" and
              support_error(self.view.snapshot, self.view.snapshot["faces"][key[1]])):
            self._hover(key)
        else:
            self.view.select(Selection(self.view.generation, *key))
        return True

    def eventFilter(self, obj, event):
        if self.view is not self.window.viewport or getattr(self.view, "sim_scene", None):
            return False
        kind = event.type()
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.Leave,
                    QEvent.Type.Wheel, QEvent.Type.NativeGesture, QEvent.Type.FocusOut,
                    QEvent.Type.WindowDeactivate, QEvent.Type.Hide):
            self.clear()
            if (kind == QEvent.Type.MouseButtonDblClick and obj is self.view.interactor
                    and event.button() == Qt.MouseButton.LeftButton and not self.view.pointer.buttons
                    and not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
                    and self.window.state == "Idle" and self._active()):
                key = self._pick(event.position().x(), event.position().y())
                if key and key[0] == "geometry":
                    self.window.start_geometry(self.window.history.document.geometry(key[1])["kind"], key[1])
                    return True
                if key and key[0] == "sketch":
                    self.window._open_sketch(None, key[1])
                    return True
        elif kind == QEvent.Type.MouseMove:
            measure = self.window.measure_command
            if measure:
                if event.buttons() or self.view.pointer.buttons or self.view.navigating or obj is self.tree.viewport():
                    measure.clear_hover()
                else:
                    measure.hover(event.position().x(), event.position().y())
                return False
            command = self.window.dressup_command
            if (event.buttons() or self.view.pointer.buttons or not self._active()
                    or command and obj is self.tree.viewport()):
                self.clear()
            elif obj is self.tree.viewport():
                self._hover(self._tree_pick(event.position().toPoint()))
            else:
                x, y = event.position().x(), event.position().y()
                geometry = self.window.geometry_command
                if geometry:
                    index = geometry.result_at(x, y)
                    if index is not None and self.hovered:
                        self.clear()
                    self.view.geometry_layer.hover_result(index)
                    if index is not None:
                        return False
                if command and command.overlay.hit(x, y) is not None:
                    if self.hovered:
                        self.clear()
                    command.overlay.hover(x, y)
                else:
                    if command:
                        command.overlay.clear_hover()
                    key = self._pick(x, y)
                    part = self.view.geometry_layer.last_part if key and key[0] == "geometry" else None
                    self._hover(key, part)
        return False
