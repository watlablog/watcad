"""Picking in the solid view and on the associated sketch-plane projection."""

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF

from . import external
from .sketchcanvas import HOVER


class SketchReferences:
    """Keep temporary picks outside the part until the operation is accepted."""

    def __init__(self, editor):
        self.editor = editor
        self.view = editor.view
        self.temporary = {}
        self.by_source = {}
        self.sources = {}
        self.centers = []
        self.reason = ""
        self.ready = False

    def bind(self):
        self.ready = True
        self.centers.clear()
        self.sources.clear()
        snapshot = self.view.snapshot
        earlier = self.editor.window.draft_document.predecessors(self.editor.sketch)
        for i, g in snapshot.get("geometries", {}).items():
            if i in earlier and g["kind"] in ("Line", "Point", "Arc", "Circle"):
                self.sources["geometry", i] = ("geometry", i)
        for kind in ("point", "edge"):
            for index, key in enumerate(snapshot.get("topology_keys", {}).get(kind, ())):
                if not key or any(fid not in earlier for fid, role in key[-1]):
                    continue
                self.sources[key] = (kind, index)
                if kind == "edge" and key[2] in ("circle", "arc"):
                    self.centers.append((index, external.source_geometry(snapshot, kind, index)["center"]))
        self.editor.annotations.update()

    @property
    def working(self):
        sketch = self.editor.sketch
        if not self.temporary:
            return sketch
        return dict(sketch, external_refs=self.temporary | sketch.get("external_refs", {}))

    @staticmethod
    def attach(candidate, refs, table):
        return [external.attach(candidate, table[i]) if kind == "external" and i < 0 else (kind, i)
                for kind, i in refs]

    def materialize(self, candidate, refs):
        return self.attach(candidate, refs, self.temporary)

    def _remember(self, record):
        if record.get("key") is None:
            for identifier, other in self.editor.sketch.get("external_refs", {}).items():
                if record == other:
                    return "external", identifier
            for identifier, other in self.temporary.items():
                if record == other:
                    return "external", identifier
            identifier = -len(self.temporary) - 1
            self.temporary[identifier] = record
            return "external", identifier
        source = record["key"], record["center"]
        for identifier, other in self.editor.sketch.get("external_refs", {}).items():
            if source == (other.get("key"), other["center"]):
                return "external", identifier
        if source not in self.by_source:
            identifier = -len(self.temporary) - 1
            self.temporary[identifier] = record
            self.by_source[source] = identifier
        return "external", self.by_source[source]

    def center(self, ref):
        record = self.working["external_refs"][ref[1]]
        geom = record["geometry"]
        if geom["kind"] not in ("circle", "arc"):
            return ref
        return self._remember(dict(record, center=True,
                                   geometry={"kind": "point", "points": [geom["center"]]}))

    def _source(self, kind, index, center=False):
        try:
            record = external.external_candidate(self.view.snapshot, self.view.sketch_frame,
                                                 kind, index, center=center)
            if record["key"] not in self.sources:
                raise ValueError("Choose a feature earlier than this sketch.")
            return self._remember(record)
        except ValueError as error:
            self.reason = str(error)
            return None

    def pick(self, xy):
        self.reason = ""
        if not self.ready:
            return None
        editor, view = self.editor, self.view
        cursor = editor.screen(xy)
        if view.mode == "all":
            for identifier, record in editor.sketch.get("external_refs", {}).items():
                geom = record["geometry"]
                hit = (editor.projection.distance(xy, geom["points"][0]) < 7
                       if geom["kind"] == "point" else editor.projection.nearest(xy, geom, 7) is not None)
                if hit:
                    return "external", identifier
        if view.mode in ("all", "point", "edge") and getattr(view, "geometry_layer", None):
            hit = view.geometry_layer.pick(*cursor, mode=view.mode)
            if hit and ("geometry", hit[0]) in self.sources:
                return self._source("geometry", hit[0])
            if view.mode == "point":
                for i in view.geometry_layer.actors:
                    g = view.geometry_layer.values[i]
                    if g["kind"] in ("Circle", "Arc") and math.dist(view.qt_position(g["center"]), cursor) < 7:
                        return self._source("geometry", i, True)
        if view.mode in ("all", "point"):
            hit = view.pick(*cursor, "point", automatic=view.mode == "all")
            if hit:
                # Preserve the existing center reference when switching
                # between All and Point or re-editing a linked constraint.
                key = external.topology_key(view.snapshot, "point", hit.index)
                if key and key[2] == "circle-center":
                    source = self.sources.get(("edge", key[1], "circle", key[3]))
                    if source:
                        return self._source(*source, center=True)
                return self._source("point", hit.index)
            centers = [(math.dist(view.qt_position(p), cursor), np.dot(p, view.camera.direction), i)
                       for i, p in self.centers]
            if centers and min(centers)[0] < 7:
                return self._source("edge", min(centers)[2], True)
        if view.mode in ("all", "edge"):
            hit = view.pick(*cursor, "edge", automatic=view.mode == "all")
            if hit:
                return self._source("edge", hit.index)
        return None

    def paint(self, painter):
        e, view = self.editor, self.view
        if e.projection.edge_on:
            return
        canvas = e.annotations
        painter.save()
        if view.mode == "point":
            painter.setPen(QPen(QColor("#ffdc60"), 1.5))
            for _, point in self.centers:
                painter.drawEllipse(QPointF(*view.qt_position(point)), 4, 4)
        chosen = {ref[1]: canvas.selection_color(ref) for ref in e.displayed_selection if ref[0] == "external"}
        if e.preselection and e.preselection[0] == "external":
            chosen.setdefault(e.preselection[1], HOVER)
        records = e.sketch.get("external_refs", {})
        for i in records.keys() | chosen.keys():
            record = records.get(i) or self.temporary.get(i)
            if not record:
                continue
            color = chosen.get(i, "#ffe371")
            geom = record["geometry"]
            canvas.curve(painter, geom, color, 2.5 if i in chosen else 1.5)
            if i not in chosen or record.get("key") not in self.sources:
                continue
            kind, index = self.sources[record["key"]]
            painter.setPen(QPen(QColor(color), 2, Qt.PenStyle.DashLine))
            if kind == "geometry" and not record["center"]:
                g = view.snapshot["geometries"][index]
                if g["kind"] != "Point":
                    painter.drawPolyline(QPolygonF([QPointF(*view.qt_position(p)) for p in g["points"]]))
                    continue
            if kind in ("geometry", "point") or record["center"]:
                p = external.source_geometry(view.snapshot, kind, index)
                q = p["center"] if record["center"] else p["points"][0]
                center = QPointF(*view.qt_position(q))
                painter.drawEllipse(center, 5, 5)
                painter.drawLine(center, canvas.point(geom["points"][0]))
            else:
                painter.drawPolyline(QPolygonF([QPointF(*view.qt_position(p)) for p in view.data.edges[index]]))
        painter.restore()
