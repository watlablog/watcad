"""Headless mesh controls, using the same definitions and worker as Simulation."""
from copy import deepcopy
from dataclasses import dataclass

from . import specification as spec


@dataclass(frozen=True)
class QualityReport:
    values: dict

    def summary(self):
        return deepcopy(self.values)


class MeshSpecification:
    def __init__(self, study):
        self.study = study
        self._settings = spec.defaults(study.part)
        self._generated = self._key = None

    @property
    def settings(self):
        return deepcopy(self._settings)

    def replace(self, settings):
        spec.resolved(self.study.part, settings)
        self._settings = deepcopy(settings)

    def set_global(self, **options):
        settings = self.settings
        if "local" in options:
            raise ValueError("Use a local specification method for local controls.")
        if options.get("order") == 1:
            options.setdefault("geometry", "straight")
        settings.update(options)
        self.replace(settings)
        return self

    def _supports(self, values, kind):
        if isinstance(values, str) and values in self.study.groups:
            values = self.study.groups[values]
        if not isinstance(values, (list, tuple)):
            values = [values]
        targets = [spec.select(self.study.part, v) for v in values]
        if kind and any(t["kind"] != kind for t in targets):
            raise ValueError(f"Choose a {kind} support.")
        return targets

    def _add(self, kind, supports, name, **kwargs):
        settings = self.settings
        rule = spec.local_rule(settings, kind, supports, name=name, **kwargs)
        settings["local"].append(rule)
        self.replace(settings)
        return rule["name"]

    def local_size(self, *, size_mm, faces=(), edges=(), body=False, name=None):
        supports = self._supports(faces, "face") + self._supports(edges, "edge")
        if body:
            supports.append(spec.target(self.study.part, "body", 0))
        return self._add("size", supports, name, size_mm=size_mm)

    def local_sag(self, *, sag_mm, faces=(), edges=(), name=None):
        supports = self._supports(faces, "face") + self._supports(edges, "edge")
        return self._add("sag", supports, name, sag_mm=sag_mm)

    def edge_distribution(self, edge, divisions=None, *, corner_nodes=None, priority="ask", name=None):
        support = self._supports(edge, "edge")
        if (divisions is None) == (corner_nodes is None):
            raise ValueError("Specify either divisions or corner_nodes.")
        if corner_nodes is not None:
            if len(support) != 1 or type(corner_nodes) is not int:
                raise ValueError("Specify one edge and an integer corner node count.")
            divisions = corner_nodes - int(not spec.closed(self.study.part, support[0]))
        return self._add("edge", support, name, divisions=divisions, priority=priority)

    def hole_distribution(self, hole, divisions, *, axial_size_mm=None, distance_mm=None, growth=None,
                          priority="ask", name=None):
        return self._add("hole", self._supports(hole, None), name, divisions=divisions, priority=priority,
                         axial_size_mm=axial_size_mm, distance_mm=distance_mm, growth=growth)

    def local_refinement(self, targets, *, level=1, distance_mm, name=None):
        return self._add("refinement", self._supports(targets, None), name, level=level, distance_mm=distance_mm)

    def _identity(self):
        from .mesh_history.tetra import mesh_key
        return mesh_key(self.study.part._geometry_key, **self._settings)

    def cached(self):
        return self._generated if self._generated is not None and self._key == self._identity() else None

    def _remember(self, mesh):
        self._key = mesh["quality"].get("identity") or self._identity()
        self._generated = mesh

    def generate(self, *, progress=print):
        from .run import solve
        part = self.study.part
        if part.path is None or part.history.dirty:
            raise ValueError("Save the Part before using the file-based mesh generator.")
        key = self._identity()
        if self._key != key:
            self._generated = solve(self.study, progress=progress, mesh_only=True)
            self._key = key
        return self._generated

    def quality(self):
        mesh = self.cached()
        if mesh is None:
            raise ValueError("Generate a mesh for the current specification first.")
        return QualityReport(deepcopy(mesh["quality"]))
