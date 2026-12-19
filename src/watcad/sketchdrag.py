"""Connected sketch variables and non-committing drag previews."""

from collections import defaultdict
import math

import numpy as np

from . import sketch as sk


def _variables(refs):
    # All local coordinates and entities share an ID counter. Datums and
    # projected 3D references are fixed, so they cannot couple two components.
    return {key for kind, key in refs if kind in ("p", "e", "start", "end")}


def connected(sketch, refs):
    """Return the affected subsketch, preserving IDs, without reference dimensions.

    Geometry is shared with the source until a solve (which copies its input).
    """
    neighbors = defaultdict(set)
    for e in sketch["entities"]:
        for name in ("p1", "p2", "center", "point"):
            if name in e:
                neighbors[e["id"]].add(e[name])
                neighbors[e[name]].add(e["id"])
    constraints = []
    for c in sketch["constraints"]:
        if not c.get("reference"):
            keys = _variables(c["refs"])
            constraints.append((c, keys))
            for key in keys:
                neighbors[key].update(keys)
    included = _variables(refs)
    queue = list(included)
    while queue:
        new = neighbors[queue.pop()] - included
        included.update(new)
        queue.extend(new)
    return dict(sketch,
                entities=[e for e in sketch["entities"] if e["id"] in included],
                points={k: p for k, p in sketch["points"].items() if k in included},
                constraints=[c for c, keys in constraints if keys & included])


class SketchDrag:
    """One gesture, always measured from its original mouse-down positions."""

    def __init__(self, sketch, ref, start):
        self.before = sketch
        self.part = connected(sketch, [ref])
        self.ids = set(self.part["points"]) | {e["id"] for e in self.part["entities"]}
        self.moving, self.stationary = [], []
        for c in sketch["constraints"]:
            # A reference dimension follows either witness but never couples them.
            group = self.moving if _variables(c["refs"]) & self.ids else self.stationary
            group.append(c)
        self.ref, self.start = ref, start
        self.point = sk.is_point(sketch, ref)
        self.resize = ref[0] == "e" and sk.entity(sketch, ref)["kind"] == "circle"
        self.anchors = []
        if not self.point and not self.resize:
            handles = sk.endpoints(sketch, ref)
            e = sk.entity(sketch, ref)
            if e["kind"] == "arc":
                handles.append(("p", e["center"]))
            self.anchors = [(r, sk.position(sketch, r)) for r in handles]
        # An arc endpoint is derived from center, radius and angle. Dragging
        # just that handle still uses the solver, even for an isolated arc.
        self.direct = not self.part["constraints"] and ref[0] not in ("start", "end")
        self.running = False
        self.pending = None

    def targets(self, xy):
        if self.point or self.resize:
            return [(self.ref, xy)]
        offset = np.subtract(xy, self.start)
        return [(ref, (anchor + offset).tolist()) for ref, anchor in self.anchors]

    def merge(self, part):
        entities = {e["id"]: e for e in part["entities"]}
        return dict(self.before, points=self.before["points"] | part["points"],
                    entities=[entities.get(e["id"], e) for e in self.before["entities"]])

    def _moved(self, targets):
        if self.resize:
            # The component shares its entity dictionaries with the undo state.
            circle = sk.entity(self.part, self.ref)
            radius = math.dist(self.part["points"][circle["center"]], targets[0][1])
            entities = [dict(e, radius=radius) if e is circle else e for e in self.part["entities"]]
            part = dict(self.part, entities=entities)
            sk.validate(part)
            return part
        points = self.part["points"].copy()
        for (kind, key), xy in targets:
            if kind == "p":
                points[key] = list(xy)
            elif kind == "e":  # standalone point selected via its entity
                points[sk.entity(self.part, self.ref)["point"]] = list(xy)
            # Moving the arc center already translates both derived endpoints.
        part = dict(self.part, points=points)
        sk.validate(part)
        return part

    def preview(self, worker, targets, callback):
        if self.direct:
            try:
                moved = self._moved(targets)
            except sk.SketchError as error:
                callback(None, str(error))
            else:
                callback(moved, None)
            return

        # Submitting every move would invalidate the running worker callback,
        # starving the display until the mouse stopped. Show each completed
        # preview, then solve only the newest waiting target.
        if self.running:
            self.pending = targets
            return
        self.running = True

        def completed(result, error):
            self.running = False
            if error or not result.success:
                callback(None, error or result.message or "Cannot move here without breaking constraints.")
            else:
                callback(result.sketch, None)
            if self.pending is not None:
                latest, self.pending = self.pending, None
                self.preview(worker, latest, callback)

        worker.submit(self.part, completed, drag=targets)

    def finish(self, worker, targets, callback):
        """Supersede any preview and validate the complete sketch on release."""
        self.pending = None
        if self.direct:
            try:
                candidate = self.merge(self._moved(targets))
            except sk.SketchError as error:
                callback(None, str(error))
                return
            worker.submit(candidate, callback)
            return

        def solved(result, error):
            if error or not result.success:
                callback(result, error)
            else:
                worker.submit(self.merge(result.sketch), callback)

        worker.submit(self.part, solved, drag=targets)
