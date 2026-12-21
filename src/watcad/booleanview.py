"""Transient rendering and picking of the kernel's split solid regions."""

import numpy as np
import pyvista as pv
from vtkmodules.vtkRenderingCore import vtkCellPicker

from .graphics import style

COLORS = {"remove": "#ff6484", "fill": "#48cfbd", "keep": "#449cf3"}
BASE = "#bacdd4"


def _surface(mesh, field="triangles"):
    cells = np.asarray(mesh[field], dtype=np.int64)
    return pv.PolyData(np.asarray(mesh["points"], float),
                       np.column_stack((np.full(len(cells), 3), cells)).ravel())


class RegionDisplay:
    """Pick the original exposed faces even after a preview has removed them."""

    def __init__(self, view, appearance):
        self.view = view
        self.appearance = appearance
        self.styles = {}
        self.parts = {}
        self.sides = {}
        self.states = {}
        self.owners = {}
        self.hidden = set()
        self.picker = vtkCellPicker()
        self.picker.PickFromListOn()
        self.picker.SetTolerance(1e-6)
        self.pick_actors = {}
        self.cavities = self.invalid = False
        self.hovered = self.result = None

    def _actors(self, surface):
        def add(data, **kwargs):
            return self.view.add_mesh(data, reset_camera=False, render=False, pickable=False, **kwargs)
        face = add(surface, color=BASE, ambient=.35, diffuse=.65)
        lines = surface.clean().extract_feature_edges(feature_angle=28)
        edge = None
        if lines.n_cells:
            edge = add(lines, color="#213848", lighting=False)
            edge.mapper.SetResolveCoincidentTopologyToPolygonOffset()
            edge.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(0, -4)
        return face, edge

    def load(self, records, owner, tools, hidden=()):
        self.clear()
        self.hidden = set(hidden)
        for r in records:
            key, mesh = r["key"], r["mesh"]
            self.sides[key] = r["side"]
            body = tools[0] if r["side"] == "tool" else owner
            self.owners[key] = body
            self.styles[key] = style(self.appearance, ("body", body))
            self.parts[key] = self._actors(_surface(mesh))
            # Artificial partition caps must never intercept a face click.
            if mesh["pick_triangles"]:
                actor = pv.Actor(mapper=pv.DataSetMapper(_surface(mesh, "pick_triangles")))
                self.pick_actors[actor.GetAddressAsString("")] = (actor, key)
        self.show_cavities(False)
        self.view.region_bounds = self.view.renderer.ComputeVisiblePropBounds()

    def restore(self, hidden):
        """Reattach the original split and preview without repeating the Boolean."""
        self.hidden = set(hidden)
        for actors in (*self.parts.values(), self.result or ()):
            for actor in actors:
                if actor is not None:
                    self.view.add_actor(actor, reset_camera=False, render=False, pickable=False)
        self.show_cavities(self.cavities)

    def show_cavities(self, enabled):
        """Pick only inner walls through the temporarily faded outer shell."""
        self.cavities = enabled
        self.hovered = None
        self.picker.InitializePickList()
        for actor, key in self.pick_actors.values():
            if self.owners[key] not in self.hidden and (self.sides[key] == "cavity") == enabled:
                self.picker.AddPickList(actor)
        self._update()

    def _remove(self, actors):
        for actor in actors or ():
            if actor is not None:
                self.view.remove_actor(actor, reset_camera=False, render=False)

    def clear(self):
        self.picker.InitializePickList()
        self.pick_actors.clear()
        self.cavities = self.invalid = False
        self._remove(self.result)
        for actors in self.parts.values():
            self._remove(actors)
        self.parts.clear()
        self.owners.clear()
        self.hidden.clear()
        self.styles.clear()
        self.sides.clear()
        self.states.clear()
        self.hovered = self.result = self.view.region_bounds = None

    def pick(self, x, y):
        if not self.picker.Pick(*self.view._display_xy(x, y), 0., self.view.renderer):
            return None
        surface = self.view.pick_surface(x, y)
        if surface and np.dot(np.array(self.picker.GetPickPosition()) - surface[1],
                              self.view.camera.direction) > 1e-5:
            return None
        _, key = self.pick_actors[self.picker.GetActor().GetAddressAsString("")]
        return key if self.sides[key] != "common" else None

    def hover(self, key):
        if key != self.hovered:
            self.hovered = key
            self._update()

    def paint(self, marks):
        self._remove(self.result)
        self.result = None
        self.invalid = False
        restricted = {self.sides[k] for k, state in marks.items() if state == "keep"}
        self.states = {k: "remove" for k, side in self.sides.items() if side in restricted}
        self.states.update(marks)
        self._update()

    def fail(self):
        self.invalid = True
        self._update()

    def preview(self, snapshot, owner):
        self.invalid = False
        self._remove(self.result)
        self.result = self._actors(_surface(snapshot["bodies"][owner]["mesh"]))
        material = style(self.appearance, ("body", owner))
        self.result[0].prop.color = material["color"]
        self.result[0].prop.opacity = 1 - material["transparency"] / 100
        self._update()

    def _update(self):
        reveal = self.cavities or self.sides.get(self.hovered) == "cavity" or "fill" in self.states.values()
        # The combined preview cannot hide an individual operand. Show the
        # remaining regions with their keep/remove marks until both are back.
        split = not self.hidden.isdisjoint(self.owners.values())
        if self.result:
            for actor in self.result:
                if actor is not None:
                    actor.SetVisibility(not reveal and not split)
        for key, (face, edge) in self.parts.items():
            state = self.states.get(key)
            hover = key == self.hovered
            cavity = self.sides[key] == "cavity"
            visible = hover or bool(state) or (self.cavities if cavity else not self.result or reveal or split)
            visible = visible and self.owners[key] not in self.hidden
            material = self.styles[key]
            color = COLORS.get(state, "#98d8d4" if cavity else material["color"])
            if state and self.invalid:
                color = "#f12c35"
            face.SetVisibility(visible)
            face.prop.color = "#ffb249" if hover and not state else color
            opacity = 1. if state or hover or cavity else 1 - material["transparency"] / 100
            face.prop.opacity = .35 if state == "remove" else .2 if reveal and not cavity else opacity
            # The finished solid has the same kept faces. Offset the highlight
            # to avoid a depth tie without displacing any pick geometry.
            face.mapper.SetResolveCoincidentTopologyToPolygonOffset()
            face.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(0, -2 if state or hover else 0)
            if edge is not None:
                edge.SetVisibility(visible)
                edge.prop.color = "#ff9627" if hover else color if state else "#213848"
                edge.prop.line_width = 3 if hover else 2 if state else 1
        self.view.redraw()
