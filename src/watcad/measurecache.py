"""Process-local exact geometry for measurements and ShapeSet previews.

Only the opaque token travels with a display snapshot. The native context,
reference lookup data and fallback meshes always belong to the same build.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from uuid import uuid4

import numpy as np

from .document import PartDocument, evaluate
from .measurement import measure_query


def _mesh_order(snapshot):
    """Check unkeyed, body-local indices only on recovery after eviction."""
    digest = sha256()
    for owner, body in snapshot["bodies"].items():
        mesh = body["mesh"]
        if not mesh:
            continue
        digest.update(str(owner).encode())
        for values in (mesh["points"], mesh["triangles"], mesh["triangle_face_ids"],
                       mesh["corner_points"], *mesh["edges"]):
            array = np.ascontiguousarray(values)
            digest.update(str(array.shape).encode())
            digest.update(array.tobytes())
    return digest.digest()


@dataclass
class RestoreGeometry:
    document: PartDocument
    validation: dict
    order: bytes
    solid_token: str | None = None

    @classmethod
    def capture(cls, document, snapshot):
        from .partcodec import verification
        # A Boolean work view can predate some of the final Part's color
        # overrides. Only replay geometry, never annotations or display edits.
        geometry = replace(document, appearance={}, measures=[])
        return cls(geometry, verification(snapshot), _mesh_order(snapshot), snapshot.get("_solid_token"))


class _SheetSupports(Mapping):
    """Export each requested BRep once per solid generation, only in the worker.

    Let the same resolver as a full build decide which operations need exact
    topology, including nested surface picks and Boundary on analytic edges.
    """
    def __init__(self, context, snapshot):
        self.context = context
        self.owners = {i for i, body in snapshot["bodies"].items() if body["mesh"]}
        self.payloads = {}

    def __iter__(self):
        return iter(self.owners)

    def __len__(self):
        return len(self.owners)

    def __getitem__(self, owner):
        if owner not in self.owners:
            raise KeyError(owner)
        if owner not in self.payloads:
            self.payloads[owner] = self.context.sheet_support(owner)
        return self.payloads[owner]


@dataclass
class _Geometry:
    document: PartDocument
    snapshot: dict
    context: object
    exact_geometry: dict
    supports: _SheetSupports
    ordered: bool = True


class MeasureCache:
    """Keep the GUI's current generations and at most one pending build."""

    def __init__(self):
        self.retained = set()
        self.entries = {}

    def retain(self, tokens):
        self.retained = set(tokens)
        self._prune()

    def _prune(self):
        for token in self.entries.keys() - self.retained:
            del self.entries[token]

    def evaluate(self, document, *, recovery_for=None, restore=None, token=None):
        from . import _watcad_native
        context = _watcad_native.MeasureContext()
        exact = {}
        snapshot = evaluate(document, recovery_for=recovery_for, measure_context=context, exact_geometry=exact)
        return self._store(document, snapshot, context, exact, token=token, restore=restore)

    def extend_geometry(self, document, token, *, restore=None, result_token=None):
        """Reuse only the generation pinned by this Part's current snapshot."""
        from .geohistory import extend_geometry
        base = self.entries.get(token)
        if base is not None and base.ordered and hasattr(base.context, "sheet_support"):
            result = extend_geometry(document, base.document, base.snapshot, base.exact_geometry,
                                     base.context, base.supports)
            if result is not None:
                from .rebuild import verify_properties
                snapshot, exact = result
                verify_properties(document, snapshot)
                return self._store(document, snapshot, base.context, exact, supports=base.supports,
                                   token=result_token, restore=restore)
        return self.evaluate(document, token=result_token, restore=restore)

    def _store(self, document, snapshot, context, exact, *, token=None, restore=None, supports=None):
        ordered = True
        if restore is not None:
            from .partcodec import check_rebuild
            check_rebuild(document, snapshot, restore.validation)
            ordered = restore.order == _mesh_order(snapshot)
        token = token or uuid4().hex
        snapshot["_measure_token"] = token
        self._prune()
        if supports is None:
            supports = _SheetSupports(context, snapshot)
        self.entries[token] = _Geometry(document.clone(), snapshot, context, exact, supports, ordered)
        return snapshot

    def measure(self, token, query, restore=None):
        if token not in self.entries:
            if restore is None:
                return None  # The GUI sends the draft only on a cache miss.
            # A local Point-Point line has its own display revision, but can
            # still share the original solid after verifying the restored view.
            self.extend_geometry(restore.document, restore.solid_token, restore=restore, result_token=token)
        shape = self.entries[token]
        if not shape.ordered and any("index" in t for t in query["targets"]):
            raise ValueError("The rebuilt element order changed. Reopen the part and select again.")
        return measure_query(shape.document, query, snapshot=shape.snapshot, context=shape.context)
