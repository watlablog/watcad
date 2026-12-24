"""Part Design measurement session. All previews are independent of modeling history."""

from copy import deepcopy
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from .materials import density_for
from .measurement import direct, display_index, geometry, inertia, resolve, solid_target
from .measurepanel import MeasurePanel
from .measureview import rows
from .references import PLANES
from .cadview import to_world
from .sketch import position

COLORS = ("#ffae3c", "#58eadd")


def _selection(snapshot, kind, index, part=None):
    if kind == "plane":
        return dict(kind="plane", name=index)
    if kind == "geometry":
        target = dict(kind="geometry", id=index)
        if part and part[0] in ("component", "edge", "face"):
            target[part[0]] = part[1]
            if len(part) == 3:
                target["role"] = part[2]
        return target
    if kind in ("face", "edge", "point"):
        return solid_target(snapshot, kind, index)


def _sketch_points(view, sketch, sid):
    sketch = view.snapshot.get("resolved_sketches", {}).get(sid, sketch)
    if sketch.get("version") != 2:
        return None
    refs = []
    for entity in sketch["entities"]:
        if entity.get("construction") and entity["kind"] != "point":
            continue
        refs.extend(("p", entity[field]) for field in ("point", "center", "p1", "p2") if field in entity)
        if entity["kind"] == "arc":
            refs.extend((end, entity["id"]) for end in ("start", "end"))
    if not refs:
        return None
    return refs, to_world(view.snapshot["frames"][sid], [position(sketch, ref) for ref in refs])


def _sketch_pick(w, x, y, mode, points):
    display = w.sketch_display
    if mode in ("axis", "surface"):
        return None
    if mode in ("any", "point", "infinite"):
        view = w.viewport
        for sid in display.actors:
            # Only the projection changes as the camera moves. Keep the
            # solved world positions for the lifetime of this geometry.
            key = view.generation, sid
            if key not in points:
                points[key] = _sketch_points(view, w.history.document.sketch(sid), sid)
            if points[key] is not None:
                refs, world = points[key]
                distances = np.linalg.norm(view.qt_positions(world) - [x, y], axis=1)
                index = int(distances.argmin())
                if distances[index] <= 6:
                    return dict(kind="sketch", id=sid, ref=list(refs[index]), hit=world[index].tolist())
    sid = display.pick(x, y)
    if sid is not None:
        cell, refs = display.picker.GetCellId(), display.cell_refs[sid]
        if not 0 <= cell < len(refs):
            return None
        ref = refs[cell]
        if (mode == "point" and ref[0] == "e") or (mode in ("edge", "center") and ref[0] != "e"):
            return None
        return dict(kind="sketch", id=sid, ref=list(ref), hit=list(display.picker.GetPickPosition()))


@dataclass
class _Highlight:
    key: tuple
    actors: list
    guides: list
    label: str = ""


def _face_highlight(view, mesh, color):
    actor = view.add_mesh(mesh, color=color, opacity=.42, lighting=False, render=False,
                          reset_camera=False, pickable=False)
    actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
    actor.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2, -3)
    return actor


def _selected_geometry(w, t, color, measured=None):
    """Add a non-pickable, temporary highlight without altering the normal picks."""
    v = w.viewport
    kind = t["kind"]
    actors, guides = [], []
    if kind in ("face", "edge", "point"):
        index = display_index(v.snapshot, t)
        if kind == "face":
            cells = np.nonzero(v.data.face_ids == index)[0]
            actor = _face_highlight(v, v.surface.extract_cells(cells), color)
        elif kind == "edge":
            actor = v.edge_highlight(index, color, 4)
        else:
            actor = v.point_highlight(index, color, 10)
        actors.append(actor)
    elif kind in ("plane", "geometry"):
        corners = [[-12, -12], [12, -12], [12, 12], [-12, 12], [-12, -12]]
        if kind == "plane":
            if t["name"] in w.history.hidden_planes:
                return actors, guides
            guides.append((color, to_world(PLANES[t["name"]], corners)))
        else:
            if t["id"] not in v.geometry_layer.actors:
                return actors, guides
            g = v.snapshot["geometries"][t["id"]]
            if "component" in t:
                g = next((c for c in g.get("components", ()) if c["key"] == t["component"]), None)
                if g is None:
                    return actors, guides
            if g["kind"] == "Plane":
                guides.append((color, to_world(g["frame"], corners)))
            elif g["kind"] == "Point":
                guides.append((color, [g["point"]]))
            elif "edge" in t and t["edge"] < len(g.get("edges", ())):
                path = g["edges"][t["edge"]]
                if "role" in t:
                    path = [path[0 if t["role"] == "start" else -1]]
                guides.append((color, path))
            elif "face" in t and t["face"] < len(g.get("faces", ())):
                from .geometryview import _surface_mesh
                actors.append(_face_highlight(v, _surface_mesh(g["mesh"], t["face"]), color))
            elif "mesh" in g:
                guides.extend((color, path) for path in g["edges"] if len(path))
            elif g["kind"] == "Composite":
                from .geometryview import _pieces
                guides.extend((color, [part["point"]] if part["kind"] == "Point" else part["points"])
                              for part in _pieces(g))
            else:
                guides.append((color, g["points"]))
    elif kind == "sketch":
        if t["id"] not in w.sketch_display.actors:
            return actors, guides
        g = geometry(w.history.document, v.snapshot, t)
        guides.append((color, [g["point"]] if g["kind"] == "point" else g["polyline"]))
    if measured is not None:
        if measured["kind"] == "point":
            guides.append((color, [measured["point"]]))
        if measured["kind"] == "axis":
            off = np.asarray(measured["direction"])*v.camera.parallel_scale*.55
            guides.append((color, [measured["origin"]-off, measured["origin"]+off]))
    return actors, guides


class MeasureCommand:
    def __init__(self, w, kind, identifier=None, *, pasted=None):
        self.window = w
        self.view = w.viewport
        self.part = w.manager.active
        self.layer = self.part.measure_layer
        self.kind = kind
        self.editing = identifier
        self.pasted = pasted
        self.panel = MeasurePanel(w, kind)
        self._highlights = {}
        self._points = {}
        self.body_actors, self.guides = [], []
        self.hovered = None
        self.hover_actors = []
        self.waiting = False
        self.active = 0
        self.last_saved = None
        self.original_tree = w.part_tree.keys()
        self.original_picks = w.part_selection.items
        self.original_refs = w.part_selection.capture()
        self.original_generation = self.view.generation
        self.offset = [0, 0]
        self.result = None
        self._alternate_angle = None
        self.fixed_view = False

    @property
    def doc(self):
        return self.window.history.document

    def start(self):
        w, panel = self.window, self.panel
        w.preselection.clear()
        w.viewport.cancel_navigation()
        w.part_tree.refresh_timer.stop()
        w.state, w.measure_command, w.panel = "Measuring", self, panel
        self.view._apply_selection(())
        w.sketch_display.clear_selection()
        self.layer.editing = self.editing
        if self.editing or self.pasted:
            record = self.pasted or self.doc.measure(self.editing)
            panel.restore(record)
            self.targets = deepcopy(record["targets"])
            self.offset = record["offset"]
            self.fixed_view = record["fixed"]
            if self.pasted:
                panel.apply.hide()
        else:
            self.targets = self._initial_targets()
        if self.kind == "inertia":
            panel.use_density(density_for(self.doc))
        self.active = self.targets.index(None) if None in self.targets else -1
        panel.fieldPicked.connect(self.arm)
        panel.settingsChanged.connect(self.changed)
        panel.densityChanged.connect(self._density_changed)
        panel.resetRequested.connect(self.reset)
        panel.applyRequested.connect(self.apply)
        panel.rejected.connect(self.close)
        w._set_busy(False)
        w.workbench.setText("  Measure  ")
        self.changed()
        w._place_panel(panel)

    def _initial_targets(self):
        picks = [dict(kind="sketch", id=p.index, ref=list(p.sketch_ref))
                 if p.sketch_ref and p.index in self.window.sketch_display.actors
                 else _selection(self.view.snapshot, p.kind, p.index, p.side)
                 for p in self.original_picks]
        if self.kind == "inertia":
            owners = [t["body"] for t in picks if t and "body" in t]
            owners.extend(i for k, i in self.original_tree if k == "body")
            return [dict(kind="body", id=i) for i in dict.fromkeys(owners)] or [{"kind": "part"}]
        if not picks:
            picks = [_selection(self.view.snapshot, k, i) for k, i in self.original_tree]
        count = len(self.panel.modes)
        if len(picks) > count:
            return [None]*count
        return picks+[None]*(count-len(picks))

    @property
    def mode(self):
        if self.kind == "inertia":
            return "body"
        return self.panel.modes[self.active if self.active >= 0 else int(self.panel.pin)]

    def prompt(self):
        if self.waiting:
            return "Computing the shortest distance…"
        if self.kind == "inertia":
            return "Select the part or a body. Ctrl or ⌘ + click adds or removes bodies."
        if self.active < 0 and self.result:
            return "Click a selection field to replace it, or pick the next item. Check Keep Measure to save."
        if self.active < 0:
            return "Select an input to replace it, or change the calculation mode."
        if self.kind == "item":
            return "Select a point, curve, edge, plane, surface or visible sketch element."
        entity = {"axis": "a cylindrical face", "center": "a circle or arc", "point": "a point",
                  "edge": "an edge", "surface": "a face or plane", "pick": "a position in the 3D view"}
        return f"Selection {self.active+1} · Select {entity.get(self.mode, 'a point, edge or surface')}."

    def arm(self, slot):
        self.active = slot
        self.clear_hover()
        self._labels()
        self.window._prompt()

    def reset(self):
        self.fixed_view = False
        if self.kind == "inertia":
            self.panel.use_density(density_for(self.doc))
        self.offset = [0, 0]
        self.active = 0
        self.targets = ([{"kind": "part"}] if self.kind == "inertia" else [None]*len(self.panel.modes))
        self.changed()

    def _pick(self, x, y):
        mode, view = self.mode, self.view
        if mode != "body":
            t = _sketch_pick(self.window, x, y, mode, self._points)
            if t:
                return t
        pick_mode = {"axis": "face", "surface": "face", "edge": "edge", "center": "edge",
                     "point": "point"}.get(mode, "all")
        if mode != "body" and view.snapshot.get("geometries"):
            picked = view.geometry_layer.pick(x, y, pick_mode)
            if picked:
                identifier, point = picked
                target = _selection(view.snapshot, "geometry", identifier, view.geometry_layer.last_part)
                target["hit"] = list(map(float, point))
                try:
                    resolve(self.doc, view.snapshot, target, mode, self.kind == "between")
                except ValueError:
                    pass  # Allow e.g. Cylinder axis to pick through a construction plane.
                else:
                    return target
        hit = view.pick(x, y, pick_mode)
        if mode in ("any", "infinite", "surface") and (hit is None or hit.kind == "face"):
            if plane := view.pick_datum(x, y):
                return dict(kind="plane", name=plane)
        if not hit:
            return None
        t = solid_target(view.snapshot, hit.kind, hit.index)
        if self.kind == "inertia":
            return dict(kind="body", id=t["body"])
        if hit.kind == "point":
            p = view.data.corner_points[hit.index]
        elif hit.kind == "edge":
            p = view.boundary_picker.GetPickPosition()
        else:
            p = view.surface_picker.GetPickPosition()
        t["hit"] = list(map(float, p))
        return t

    def pick(self, x, y, toggle=False):
        if t := self._pick(x, y):
            self.choose(t, toggle)

    def tree_pick(self, item):
        key, i = item.data(0, Qt.ItemDataRole.UserRole)
        if self.kind == "inertia" and key in ("body", "part"):
            self.fixed_view = False
            ids = self.window.part_tree.ordered_bodies()
            self.targets = ([dict(kind="body", id=j) for j in ids] if key == "body" else [{"kind": "part"}])
            self.changed()
        elif self.kind != "inertia" and key in ("plane", "geometry"):
            self.choose(_selection(self.view.snapshot, key, i))

    def choose(self, target, toggle=False):
        if self.kind == "inertia":
            if toggle:
                self.targets = [t for t in self.targets if t["kind"] != "part"]
                if target in self.targets:
                    self.targets.remove(target)
                else:
                    self.targets.append(target)
            else:
                self.targets = [target]
        else:
            try:
                resolve(self.doc, self.view.snapshot, target, self.mode, self.kind == "between")
            except ValueError as exc:
                self.window.statusBar().showMessage(str(exc))
                return
            if self.active < 0:
                self.active = int(self.panel.pin)
                if not self.panel.pin:
                    self.targets = [None]*len(self.panel.modes)
                if not self.editing:
                    self.offset = [0, 0]
            self.targets[self.active] = target
            self.active = self.targets.index(None) if None in self.targets else -1
        self.fixed_view = False
        self.changed()

    def _remove(self, actors):
        for actor in actors:
            self.view.remove_actor(actor, reset_camera=False, render=False)
        actors.clear()

    def clear_hover(self, *, render=True):
        if self.hovered is None:
            return
        self.hovered = None
        self._remove(self.hover_actors)
        self.layer.guides = self.guides
        if render:
            self.layer.refresh()
            self.view.render()

    def hover(self, x, y):
        t = self._pick(x, y)
        key = {k: v for k, v in t.items() if k != "hit"} if t else None
        if key == self.hovered:
            return
        previous = self.hovered
        self.clear_hover(render=False)
        if t and self.kind == "inertia":
            if self.view.data is not None:
                self.hover_actors = self._body_highlight([t["id"]], "#53dfff")
        elif t:
            try:
                resolve(self.doc, self.view.snapshot, t, self.mode, self.kind == "between")
                self.hover_actors, guides = _selected_geometry(self.window, t, "#53dfff")
                self.layer.guides = self.guides+guides
            except ValueError:
                key = None
        self.hovered = key
        if previous or key:
            self.layer.refresh()
            self.view.render()

    def _body_highlight(self, ids, color):
        v = self.view
        faces = [f["index"] for f in v.snapshot["faces"] if f["body_id"] in ids]
        if not faces:
            return []
        cells = np.nonzero(np.isin(v.data.face_ids, faces))[0]
        actor = v.add_mesh(v.surface.extract_cells(cells), color=color, opacity=.22, lighting=False,
                           render=False, reset_camera=False, pickable=False)
        actor.mapper.SetResolveCoincidentTopologyToPolygonOffset()
        actor.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-2, -3)
        return [actor]

    def _update_highlights(self):
        """Keep each selection's mesh while picking or replacing the other one."""
        error = ""
        for i, mode in enumerate(self.panel.modes):
            target = self.targets[i]
            key = self.view.generation, self.view.render_style, mode, target
            old = self._highlights.get(i)
            if old and old.key == key:
                continue
            if old:
                self._remove(self._highlights.pop(i).actors)
            if target is None:
                continue
            try:
                measured = resolve(self.doc, self.part.source_snapshot, target, mode, self.kind == "between")[0]
            except ValueError as exc:
                error = str(exc)
                self.targets[i] = None
                self.active = i
                continue
            try:
                actors, guides = _selected_geometry(self.window, target, COLORS[i],
                                                    measured if self.kind == "between" else None)
            except ValueError:
                continue  # A hidden body remains a valid reference.
            self._highlights[i] = _Highlight(key, actors, guides)
        self.layer.guides = self.guides = [g for h in self._highlights.values() for g in h.guides]
        return error

    def _labels(self):
        labels = []
        for i, t in enumerate(self.targets):
            if t is None:
                labels.append("")
                continue
            highlight = self._highlights.get(i)
            if highlight and highlight.label:
                labels.append(highlight.label)
                continue
            k = t["kind"]
            try:
                if k == "part":
                    text = self.doc.name
                elif k == "body":
                    text = self.doc.body(t["id"])["name"]
                elif k == "plane":
                    text = t["name"]+" plane"
                else:
                    if k == "geometry":
                        text = self.doc.geometry(t["id"])["name"]
                        if "component" in t:
                            from .geometryview import subpart_label
                            value = self.view.geometry_layer.values.get(t["id"])
                            text += " · " + subpart_label(("component", t["component"]), value)
                        elif "face" in t:
                            text += f" · Face {t['face'] + 1}"
                        elif "edge" in t:
                            text += f" · Edge {t['edge'] + 1}"
                            if "role" in t:
                                text += " · " + t["role"].title()
                    elif k == "sketch":
                        text = self.doc.sketch(t["id"])["name"]+f' · {t["ref"][1]}'
                    else:
                        try:
                            text = f"{k.title()} {display_index(self.view.snapshot, t)+1}"
                        except ValueError:
                            display_index(self.part.source_snapshot, t)
                            text = f"{self.doc.body(t['body'])['name']} · Hidden {k}"
                    g = geometry(self.doc, self.part.source_snapshot, t)
                    name = g["kind"].title()
                    if self.kind == "between":
                        mode = self.panel.modes[i]
                        if mode == "pick":
                            name = "Picking point"
                        elif mode in ("center", "any") and g["kind"] in ("circle", "arc"):
                            name = "Arc center"
                        elif mode in ("axis", "any") and g["kind"] == "cylinder":
                            name = "Cylinder axis"
                        elif mode == "infinite" and name in ("Line", "Plane"):
                            name = "Infinite "+name.lower()
                    text += " · "+name
            except (StopIteration, ValueError):
                text = "Fixed" if self.fixed_view else "Missing · select again"
            if highlight:
                highlight.label = text
            labels.append(text)
        self.panel.set_selection(labels, self.active)
        self.view.set_point_markers(self.mode == "point")

    def _record(self):
        targets = self.targets
        if self.panel.only_shown:
            ids = ([b["id"] for b in self.doc.bodies if not self.doc.consumer(b["id"])]
                   if targets == [{"kind": "part"}] else [t["id"] for t in targets])
            targets = [dict(kind="body", id=i) for i in ids if i not in self.part.display_hidden]
        fixed = ("pick" in self.panel.modes or any("index" in t for t in targets)
                 or self.kind != "inertia" and self.part.source_snapshot is not self.window.history.snapshot)
        return dict(id=-1, kind=self.kind, targets=deepcopy(targets), modes=self.panel.modes,
                    exact=self.panel.exact, supplement=self.panel.supplement,
                    fixed=fixed, offset=self.offset)

    def visibility_changed(self, *, source_changed=False, labels_changed=False):
        """Keep measurement slots and results independent of display mesh indices."""
        self.clear_hover(render=False)
        self._points.clear()
        for highlight in self._highlights.values():
            self._remove(highlight.actors)
        self._highlights.clear()
        self.layer.guides = self.guides = []
        if self.kind == "inertia" or source_changed or (self.waiting and labels_changed):
            # A new work prefix or saved label can invalidate a pending job.
            # Only Shown changes the set of bodies included in the result.
            self.changed()
        elif not self.fixed_view:
            self._update_highlights()
            self._labels()
        self.layer.refresh()

    def changed(self, *_):
        w = self.window
        if w.measure_command is not self:
            return
        if (self.kind == "between" and not self.fixed_view and self.result and "angle" in self.result
                and self.panel.supplement != self.record["supplement"]):
            # Only the second ray changes direction. Keep both angle values so
            # switching back restores the exact original result and label.
            if self._alternate_angle is None:
                self._alternate_angle = dict(self.result, angle=180. - self.result["angle"],
                                             second=[-x for x in self.result["second"]])
            other, self._alternate_angle = self._alternate_angle, self.result
            self.record["supplement"] = self.panel.supplement
            self.layer.editing = self.editing
            self._display(other)
            return
        self._alternate_angle = None
        if self.waiting:
            w.kernel.cancel()
            self.waiting = False
        if self.layer.live and self.layer.live["targets"] == self.targets:
            self.offset = self.layer.live["offset"]
        self.result = self.layer.live = None
        self.layer.editing = self.editing
        if self.kind == "inertia":
            self._remove(self.body_actors)
            if not self.fixed_view and not self.panel.density_box.isEnabled():
                self.panel.use_density(density_for(self.doc))
            self.panel.density_box.setEnabled(not self.fixed_view)
            self.panel.shown_box.setEnabled(not self.fixed_view)
        self.clear_hover(render=False)
        if self.fixed_view:
            self.record = deepcopy(self.pasted or self.doc.measure(self.editing))
            self.record["id"] = -1
            if self.kind == "inertia":
                self.panel.use_density(self.record["result"]["density"])
            self._labels()
            # A snapshot has no live inputs. Changing a selection will
            # start a new calculation and re-enable these controls.
            for box in self.panel.mode_boxes:
                box.setEnabled(False)
            if self.kind != "inertia":
                self.panel.calculation.setEnabled(False)
            self._display(self.record["result"])
            if self.kind == "between":
                self.panel.supplement_box.setEnabled(False)
            return
        for box in self.panel.mode_boxes:
            box.setEnabled(True)
        if self.kind != "inertia":
            self.panel.calculation.setEnabled(True)
        error = self._update_highlights()
        self._labels()
        self.layer.refresh()
        w._prompt()
        if None in self.targets or not self.targets:
            self.view.render()
            self.panel.set_result([], error, valid=False)
            return
        record = self.record = self._record()
        try:
            if self.kind == "inertia":
                r = inertia(self.doc, w.history.snapshot, record["targets"], self.panel.density)
                self.body_actors = self._body_highlight(r["bodies"], COLORS[0])
            else:
                r = direct(self.doc, self.part.source_snapshot, record)
        except ValueError as exc:
            self.panel.set_result([], str(exc), valid=False)
            return
        finally:
            self.view.render()
        if r is not None:
            self._display(r)
            return
        self.waiting = True
        self.panel.set_result([], "Measuring…")
        w._prompt()
        revision = w.history.revision
        source = self.part.source_snapshot
        doc, owner = self.doc, w.active_body_id
        prefix = source is not w.history.snapshot

        def completed(value, err):
            # Queries use source geometry and body-local references. Refiltering
            # the display mesh alone does not invalidate an in-flight distance.
            if (w.measure_command is not self or self.record is not record or w.manager.active is not self.part
                    or w.history.revision != revision or self.part.source_snapshot is not source):
                return
            self.waiting = False
            if err or isinstance(value, str):
                self.panel.set_result([], str(err or value), valid=False)
                w._prompt()
            else:
                self._display(value)
        w.kernel.measure(source, record, completed, document=lambda: doc.work_prefix(owner) if prefix else doc)

    def _display(self, result):
        self.result = self.record["result"] = result
        notes = list(result.get("notes", []))
        if self.kind == "inertia" and not self.record["fixed"] and self.doc.material:
            notes.insert(0, f"Part material · {self.doc.material.name} ({self.doc.material.density:g} kg/m³)")
        if self.record["fixed"]:
            notes.append("Fixed · This measurement will not follow changes to the part.")
            if self.fixed_view:
                notes.append("Reset to select new inputs.")
        if self.panel.only_shown:
            notes.append("Keep stores the current list of shown bodies.")
        if result.get("approx"):
            notes.append("≈ Approximate measurement.")
        self.panel.set_result(rows(result), " ".join(notes))
        self.layer.live = self.record
        self.layer.refresh()
        self.window._prompt()

    def _density_changed(self, _value):
        # Keep existing highlights and avoid extracting the selected meshes
        # on each keystroke. The worker already provided the unit integrals.
        if self.fixed_view:
            return
        if not self.result:
            self.changed()
            return
        try:
            self._display(inertia(self.doc, self.window.history.snapshot, self.record["targets"], self.panel.density))
        except ValueError as exc:
            self.result = self.layer.live = None
            self.layer.refresh()
            self.panel.set_result([], str(exc), valid=False)

    def _confirm_density(self, result):
        body = "\n".join(f"{label}    {value}" for label, value in rows(result))
        return QMessageBox.question(self.panel, "Keep Measure",
                                    "Trial density is temporary. Keep these values at the Part density "
                                    f"of {result['density']:g} kg/m³?\n\n"+body,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                    QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Yes

    def apply(self, close):
        if not self.result:
            return
        if self.panel.keep:
            entry = deepcopy(self.record)
            if self.kind == "inertia" and not entry["fixed"] and self.panel.density != density_for(self.doc):
                standard = inertia(self.doc, self.window.history.snapshot, entry["targets"])
                if not self._confirm_density(standard):
                    return
                entry["result"] = standard
                self.panel.use_density(standard["density"])
                self._display(standard)
            for t in entry["targets"]:
                t.pop("index", None)
            if self.pasted:
                self.close(paste_entry=entry)
                return
            if self.record != self.last_saved:
                w = self.window
                doc = w.history.draft()
                entry.pop("id")
                if self.editing:
                    current = doc.measure(self.editing)
                    entry.pop("hidden", None)  # A saved label can be toggled during this edit.
                    current.update(entry, error="")
                else:
                    current = doc.add_measure(**entry)
                if current != (self.doc.measure(self.editing) if self.editing else None):
                    commit_measures(w, doc)
                self.last_saved = deepcopy(self.record)
                self.layer.editing = current["id"]
                self.layer.refresh()
        if close:
            self.close()

    def close(self, *, paste_entry=None):
        w = self.window
        if w.measure_command is not self:
            return
        w.kernel.cancel()
        self.clear_hover(render=False)
        self._remove(self.body_actors)
        for highlight in self._highlights.values():
            self._remove(highlight.actors)
        self._highlights.clear()
        self._points.clear()
        self.layer.live = self.layer.editing = None
        self.layer.guides = []
        self.panel.hide()
        self.panel.deleteLater()
        w.state, w.measure_command, w.panel = "Idle", None, None
        w.workbench.setText("  Part Design  ")
        if self.pasted:
            if paste_entry:
                w.body_commands.workflow.measure_edited(paste_entry)
            else:
                w.body_commands.workflow.edit_cancelled()
            return
        if self.part.source_snapshot is not w._work_snapshot():
            # A hidden pre-Boolean parent was retained for the active measurement.
            w._show_document()
        else:
            w._set_busy(False)
        if self.original_picks:
            if self.view.generation == self.original_generation:
                w.part_selection._apply({p.identity: p for p in self.original_picks})
            else:
                w.part_selection.pick(None)
                w.part_selection.restore(self.original_refs)
        elif self.original_tree:
            w.selected_key = None
            w.part_tree.select_keys(self.original_tree)
        else:
            w.part_selection.pick(None)
        self.layer.refresh()
        w._prompt()


def set_measure_visibility(w, ids, visible):
    draft = w.history.draft()
    layer = w.manager.active.measure_layer
    if None in ids:
        ids = {m["id"] for m in draft.measures}
    if layer.revealed is not None:
        if visible:
            layer.revealed.update(ids)
        else:
            layer.revealed.difference_update(ids)
    for m in draft.measures:
        if m["id"] in ids:
            m["hidden"] = not visible
    if draft.measures != w.history.document.measures:
        commit_measures(w, draft, visibility_only=True)
    else:
        layer.refresh()


def commit_measures(w, doc, *, visibility_only=False):
    """Avoid a geometry replay and discard any results from an older definition."""
    h = w.history
    snapshot = {k: v for k, v in h.snapshot.items() if k != "measure_results"}
    if w.manager.active.source_snapshot is h.snapshot:
        w.manager.active.source_snapshot = snapshot
    if w.manager.active.work_parent:
        _, owner, before = w.manager.active.work_parent
        w.manager.active.work_parent = snapshot, owner, before
    h.commit(doc, snapshot)
    if visibility_only:
        # Preserve tree rows, selection and draft geometry while a command owns them.
        w.part_tree.refresh_measure_visibility()
        w.sketch_display.sync_visibility()
        if w.state in ("Sketcher", "FeatureDefinition", "DressUpDefinition"):
            w.draft_document.measures = deepcopy(doc.measures)
        elif w.state == "Repairing" and w.body_commands.dialog.preview:
            w.body_commands.dialog.preview[0].measures = deepcopy(doc.measures)
    else:
        w.part_tree.rebuild()
        w.sketch_display.refresh()
    w.update_title()
    w._set_busy(False)
    w.manager.active.measure_layer.refresh()
