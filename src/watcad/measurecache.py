"""Process-local exact geometry for interactive measurements.

Only the opaque token travels with a display snapshot. The native context,
reference lookup data and fallback meshes always belong to the same build.
"""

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

    @classmethod
    def capture(cls, document, snapshot):
        from .partcodec import verification
        # A Boolean work view can predate some of the final Part's color
        # overrides. Only replay geometry, never annotations or display edits.
        geometry = replace(document, appearance={}, measures=[])
        return cls(geometry, verification(snapshot), _mesh_order(snapshot))


@dataclass
class _Geometry:
    document: PartDocument
    snapshot: dict
    context: object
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
        snapshot = evaluate(document, recovery_for=recovery_for, measure_context=context)
        ordered = True
        if restore is not None:
            from .partcodec import check_rebuild
            check_rebuild(document, snapshot, restore.validation)
            ordered = restore.order == _mesh_order(snapshot)
        token = token or uuid4().hex
        snapshot["_measure_token"] = token
        self._prune()
        self.entries[token] = _Geometry(document, snapshot, context, ordered)
        return snapshot

    def measure(self, token, query, restore=None):
        if token not in self.entries:
            if restore is None:
                return None  # The GUI sends the draft only on a cache miss.
            self.evaluate(restore.document, token=token, restore=restore)
        shape = self.entries[token]
        if not shape.ordered and any("index" in t for t in query["targets"]):
            raise ValueError("The rebuilt element order changed. Reopen the part and select again.")
        return measure_query(shape.document, query, snapshot=shape.snapshot, context=shape.context)
