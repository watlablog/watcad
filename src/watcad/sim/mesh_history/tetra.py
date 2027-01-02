"""Project existing TET specifications onto the mesh history graph.

.watSim stores the ordered specification once. Reconstructing the graph needs
neither a loaded Part nor generated arrays. Resolve CAD keys against a bound Part.
"""
from dataclasses import dataclass
import json

from .. import specification as spec
from .definition import MeshDefinition, Operation
from .diagnostics import digest

_UNBOUND = "unbound"


def mesh_key(shape, size_mm, order=2, **options):
    """Physical identity shared by old files, independent histories and workers."""
    settings = dict(size_mm=float(size_mm), order=order, **options)
    physical = spec.physical(settings) if options else None
    if physical is None or physical == spec.legacy(size_mm):
        return digest((shape, float(size_mm), order))
    return digest(("tetra-v2", shape, physical))


def _revision(value):
    # Old files have no edit counter. Derive repeatable content revisions;
    # equality and reuse checks always use the full definition or physical key.
    return int(digest(value)[:16], 16)


def _operation(uid, kind, inputs, output, parameters=None):
    # A single JSON object preserves all legacy rule fields, including extensions.
    encoded = () if parameters is None else (
        ("settings", json.dumps(parameters, sort_keys=True, separators=(",", ":"), allow_nan=False)),)
    return Operation(uid, kind, inputs, (output,), revision=_revision((inputs, encoded)), parameters=encoded)


def _parameters(operation):
    return json.loads(dict(operation.parameters)["settings"])


@dataclass(frozen=True)
class TetHistory:
    definition: MeshDefinition

    @classmethod
    def from_settings(cls, uid, shape, settings):
        spec.validate(settings)
        global_settings = {k: v for k, v in settings.items() if k != "local"}
        defaults = f"{uid}:defaults"
        references = ["PartBody"]
        operations = [_operation(f"{uid}:global", "Global Specification", ("PartBody",),
                                 defaults, global_settings)]
        inputs = [defaults]
        for rule in settings["local"]:
            # Scope local IDs to the mesh because copying a specification
            # preserves its rule IDs. Never persist transient scene indices.
            refs = tuple("support:" + digest(t) for t in rule["targets"])
            references.extend(refs)
            output = f"{uid}:control:{rule['id']}"
            operations.append(_operation(f"{uid}:local:{rule['id']}", spec.TYPES[rule["type"]],
                                         (defaults, *refs), output, rule))
            if rule["enabled"]:
                inputs.append(output)
        operations.append(_operation(f"{uid}:generate", "Generate Mesh", tuple(inputs), f"{uid}:mesh"))
        return cls(MeshDefinition(uid, _revision(settings), shape or _UNBOUND,
                                  "TET4" if settings["order"] == 1 else "TET10", settings["size_mm"],
                                  tuple(operations), references=tuple(dict.fromkeys(references))))

    @property
    def settings(self):
        """Replay in saved order, retaining even inactive controls for editing."""
        first, *controls, _ = self.definition.operations
        return dict(_parameters(first), local=[_parameters(op) for op in controls])

    @property
    def mesh_key(self):
        shape = self.definition.shape_key
        return None if shape == _UNBOUND else mesh_key(shape, **self.settings)

    def resolved(self, part):
        """Resolve active operations only, with the existing sizing priorities."""
        if part is None or self.definition.shape_key == _UNBOUND:
            raise ValueError("Relink the Part before resolving mesh references.")
        if self.definition.shape_key != part._geometry_key:
            raise ValueError("PartBody changed. Refresh the mesh history before generation.")
        issues = self.definition.issues()
        if issues:
            raise ValueError(f"Invalid TET history ({issues[0].code}): {issues[0].targets}")
        first, *controls, generate = self.definition.operations
        settings = self.settings
        active = tuple(op.outputs[0] for op, rule in zip(controls, settings["local"], strict=True)
                       if rule["enabled"])
        if generate.inputs != (*first.outputs, *active):
            raise ValueError("Generate Mesh must use all active TET controls in their saved order.")
        return spec.resolved(part, settings)
