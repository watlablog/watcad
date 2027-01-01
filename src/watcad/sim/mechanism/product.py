"""Read confirmed Product placements and persistent assembly selections for motion.

An assembly's occurrence poses are in mm. A mechanism owns its own SI poses
and local joint frames. Neither updating these frames nor solving a mechanism
is allowed to change the assembly or any of the shared Part documents.
"""
from dataclasses import dataclass, replace
import json
from types import MappingProxyType

import numpy as np
from scipy.spatial.transform import Rotation

from ...assembly import compose, matrix
from ...assemblyrefs import resolve_target
from ...product import _check_target
from ..document import _digest
from . import frames
from .model import Body, MechanismModel, MissingReferenceError, _id, _pose, _updated


def _same_frame_values(a, b):
    # Local frames and their source geometry must agree on reconstruction noise.
    return np.allclose(a, b, atol=1e-13, rtol=0.)


@dataclass(frozen=True)
class Occurrence:
    instance_id: str
    name: str
    position_m: tuple
    quaternion: tuple
    signature: str
    node: str
    path: tuple
    document_id: str
    revision: str

    @property
    def target(self):
        return dict(kind="node", node=self.node, path=list(self.path))


@dataclass(frozen=True)
class Pick:
    """World-space geometry at selection time and a durable Part-local target."""
    instance_id: str
    kind: str
    origin_m: tuple
    axis: tuple | None
    _reference: str

    @property
    def target(self):
        # Never let a mutable UI selection alter an existing binding or Undo entry.
        return json.loads(self._reference)

    def frame(self, axis=(0., 0., 1.)):
        return dict(origin_m=self.origin_m, axis=self.axis or axis)

    def same_selection(self, other):
        # Keep exact equality for saved result keys. Only reuse a previous pick
        # when the same persistent CAD target has just been resolved again.
        return (self.instance_id == other.instance_id and self.kind == other.kind
                and self._reference == other._reference
                and _same_frame_values(self.origin_m, other.origin_m)
                and (self.axis == other.axis or
                     (self.axis is not None and other.axis is not None
                      and _same_frame_values(self.axis, other.axis))))

    def local(self, body, axis=(0., 0., 1.)):
        if self.instance_id != body.instance_id:
            raise ValueError("Select geometry on the marker's rigid body.")
        t = frames.inverse(body.pose) @ frames.joint_frame(**self.frame(axis))
        return dict(position_m=tuple(t[:3, 3]), quaternion=tuple(Rotation.from_matrix(t[:3, :3]).as_quat()))


class ProductSource:
    """One confirmed assembly generation, independent of camera and visibility."""

    @classmethod
    def from_workspace(cls, ws):
        doc = ws.history.document
        if ws.errors or ws.stale:
            raise ValueError("Resolve the marked components and click Update in Assembly Design.")
        preview = getattr(ws, "scene_doc", None)
        if preview is not None and preview is not doc and preview.nodes != doc.nodes:
            raise ValueError("Finish the assembly preview before creating a mechanism.")
        return cls(doc, ws.resolved, ws.history.session.document_id)

    def __init__(self, document, resolved, document_id):
        if not document_id:
            raise ValueError("Choose a Product with a document ID.")
        if document.pending or resolved.stale or resolved.errors:
            raise ValueError("Fix missing references and click Update in Assembly Design before analysis.")
        if not resolved.parts:
            raise ValueError("Insert a Part in this Product before creating a mechanism.")
        document.validate()
        # Callers may hold a previously resolved generation after an Undo or
        # Relink. Never mix a new assembly hierarchy with stale local targets.
        roots = {node["id"]: node for node in document.nodes}
        if roots != {node: item for (node, path), item in resolved.labels.items() if not path}:
            raise ValueError("The Product changed. Click Update in Assembly Design.")
        if (set(resolved.parts) != {k for k, item in resolved.labels.items() if item["kind"] == "Part"}
                or not resolved.parts.keys() <= resolved.sources.keys()):
            raise ValueError("A Part is missing. Relink the component and click Update in Assembly Design.")
        self.document_id = document_id
        self._world = document.world_poses()
        self._parents = {n["id"]: n["parent"] for n in document.nodes}
        self._products = {n["id"] for n in document.nodes if n["kind"] == "Product"}
        self._parts = dict(resolved.parts)
        self._instances = {}
        occurrences = {}
        for key, (_, snapshot, relative) in self._parts.items():
            node, path = key
            if node not in self._world or not snapshot:
                raise ValueError("Update the Product to restore all Part placements and shapes.")
            # External products may occur many times. Include their document
            # and placement IDs. A local, internal grouping is organizational.
            route = [(ancestor, ()) for ancestor in resolved.ancestors[key]]
            route.extend((node, path[:i]) for i in range(1, len(path) + 1))
            labels = [resolved.labels[step] for step in route]
            identity = [(n["id"], n["document_id"]) for n in labels if n["kind"] != "Internal"]
            uid = _digest((document_id, identity))
            if uid in occurrences:
                raise ValueError("Ambiguous Product occurrence. Review the component links.")
            part = resolved.sources[key].history.session
            if part.document_id != labels[-1]["document_id"] or part.model_revision != labels[-1]["revision"]:
                raise ValueError("A Part reference changed. Click Update in Assembly Design.")
            full = compose(self._world[node], relative)
            position_m = tuple(v * .001 for v in full[:3])
            label = " / ".join(" ".join(n["name"].split()) for n in labels)
            label = "".join(c if c.isprintable() else "·" for c in label)
            if label == "Ground":
                label = "Ground · " + uid[:8]
            if len(label) > 256:
                label = "… / " + label[-240:] + " · " + uid[:8]
            # A Part model revision excludes appearance, script and material
            # edits. Product visibility, file paths and cameras never enter it.
            signature = _digest((uid, full, part.model_revision))
            occurrences[uid] = Occurrence(uid, label, position_m, tuple(full[3:]), signature,
                                          node, path, part.document_id, part.model_revision)
            self._instances[key] = uid
        self.occurrences = MappingProxyType(occurrences)
        # Reparenting inside a linked subassembly changes its selection path,
        # even when world poses and the per-case motion inputs are unchanged.
        self.signature = _digest(sorted((o.signature, o.path) for o in occurrences.values()))

    def instance_id(self, target):
        """Map a ProductScene hit or tree target to a leaf Part placement."""
        try:
            return self._instances[target["node"], tuple(target.get("path", ()))]
        except (KeyError, AttributeError, TypeError):
            raise MissingReferenceError("Select one Part occurrence in the reference Product.") from None

    def _bodies(self, instance_ids):
        ids = tuple(instance_ids)
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Select one or more distinct Part occurrences.")
        bodies = []
        for uid in ids:
            o = self.occurrences.get(uid)
            if o is None:
                raise MissingReferenceError("The selected Product occurrence is missing.")
            bodies.append(Body(_id(), o.name, _pose(frames.pose(o.position_m, o.quaternion)), uid))
        return tuple(bodies)

    def model(self, name="Mechanism.1", instance_ids=None):
        """Create a model in one operation, with an independent subset of Parts."""
        model = MechanismModel(name)
        bodies = self._bodies(self.occurrences if instance_ids is None else instance_ids)
        model._apply(dict(bodies=_updated(model.bodies, *bodies)))
        return model

    def add_bodies(self, model, instance_ids):
        """Add a batch atomically. The model rejects already assigned instances."""
        bodies = self._bodies(instance_ids)
        model._change(bodies=_updated(model.bodies, *bodies))
        return bodies

    def reassign(self, model, body_id, instance_id, bindings):
        """Explicitly repair a placement without adopting unrelated topology.

        The local markers, joints and drives keep their IDs. A bound marker
        retains its original occurrence in bindings, so refresh reports it as
        missing until the user selects new geometry or detaches that marker.
        """
        body = model.bodies.get(body_id)
        if body is None or body is model.ground:
            raise ValueError("Choose a rigid body other than Ground.")
        occurrence = self.occurrences.get(instance_id)
        if occurrence is None:
            raise MissingReferenceError("Choose a Part in the current Product.")
        if body.instance_id == instance_id:
            raise ValueError("Choose a different Part occurrence.")
        if any(key not in model.markers for key in bindings):
            raise MissingReferenceError("A marker is missing. Review the mechanism.")
        return model.edit(body_id, name=occurrence.name, instance_id=instance_id,
                          position_m=occurrence.position_m, quaternion=occurrence.quaternion)

    def pick(self, target):
        """Resolve an exact face, edge, point, datum or ShapeSet target in world SI."""
        uid = self.instance_id(target)
        try:
            _check_target(target, self._parents, self._products, lock=False)
            primitive = resolve_target(target, self._parts)
            # resolve_target has already composed the transforms below an
            # external Product. Apply only its top-level transform here.
            transform = matrix(self._world[target["node"]])
            r, t = transform[:3, :3], transform[:3, 3]
            point = primitive["centroid"] if primitive["kind"] == "plane" else primitive["origin"]
            origin_m = frames.vector((r @ point + t) * .001)
            direction = primitive["direction"]
            axis = None if direction is None else tuple(frames.vector(r @ direction))
            return Pick(uid, primitive["kind"], tuple(origin_m), axis, json.dumps(target, allow_nan=False))
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ValueError(f"Select an unambiguous face, axis or point. {exc}") from exc

    def refresh(self, model, bindings):
        """Re-evaluate linked bodies and markers atomically, retaining local frames.

        A moving assembly is not an instruction to remate joint ends. A marker
        on each body retains its local orientation unless its own geometry moves.
        The compiler can then detect a misaligned initial assembly.
        """
        changed = []
        for body in model.bodies.values():
            if body.id == model.ground.id:
                continue
            o = self.occurrences.get(body.instance_id)
            if o is None:
                raise MissingReferenceError(f"{body.name} is missing or relinked. Review the Product selection.")
            pose = frames.pose(o.position_m, o.quaternion)
            if not np.array_equal(pose, body.pose):
                changed.append(replace(body, pose=_pose(pose)))
        bodies = _updated(model.bodies, *changed)
        moved = []
        refreshed = {}
        for marker_id, binding in bindings.items():
            marker = model.markers.get(marker_id)
            if marker is None:
                raise MissingReferenceError("The linked marker is missing. Review the mechanism.")
            body = bodies[marker.body_id]
            if body.instance_id != binding.instance_id:
                raise MissingReferenceError(f"{marker.name} belongs to a different occurrence. Select it again.")
            o = self.occurrences[body.instance_id]
            # A component may have moved between internal groups. Use the
            # current path only after matching its entire persistent identity.
            target = dict(binding.target, node=o.node, path=list(o.path))
            try:
                pick = self.pick(target)
                if pick.kind != binding.kind:
                    raise ValueError("The referenced geometry changed type.")
                updated = _move_marker(marker, body, pick)
            except ValueError as exc:
                raise MissingReferenceError(f"{marker.name} needs a new selection. {exc}") from exc
            if updated is not marker:
                moved.append(updated)
            if updated is not marker or not pick.same_selection(binding):
                refreshed[marker_id] = pick
        if refreshed and not isinstance(bindings, dict):
            raise ValueError("Refresh the marker links in an editable mechanism.")
        if changed or moved:
            model._change(bodies=bodies, markers=_updated(model.markers, *moved))
        if refreshed:
            bindings.update(refreshed)


def _move_marker(marker, body, pick):
    r = body.pose[:3, :3].T
    pose = marker.pose.copy()
    pose[:3, 3] = r @ (np.asarray(pick.origin_m) - body.pose[:3, 3])
    if pick.axis is not None:
        z = r @ pick.axis
        if not _same_frame_values(z, pose[:3, 2]):
            # Keep the previous local spin reference. A flipped normal or
            # degenerate X direction requires review rather than changing sign.
            if z @ pose[:3, 2] <= 0.:
                raise ValueError("The axis changed orientation. Confirm its positive direction.")
            pose = frames.joint_frame(pose[:3, 3], z, pose[:3, 0])
    if _same_frame_values(pose, marker.pose):
        return marker
    return replace(marker, pose=_pose(pose))
