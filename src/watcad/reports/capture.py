"""Immutable views derived from committed geometry and solved data, never from the desktop."""
from __future__ import annotations

import json

from ..pyscript.records import digest, encode
from .library import Capture, _now, unique_id


def _case(doc, uid):
    return next(c for c in doc.cases if c["id"] == uid)


def _styles(doc):
    return sorted((repr(key), value) for key, value in doc.appearance.items())


def _part(doc, step):
    from ..partcodec import encode_document
    from ..session import _design
    ids = doc.step_ids()
    if step is not None:
        if not any(f["id"] == step for f in doc.features):
            raise ValueError("The target feature no longer exists.")
        ids = ids[:ids.index(step) + 1]
    kept = set(ids)
    # Exclude annotations, thumbnails, later features and the active work object.
    model, _ = encode_document(doc, include_sources=False)
    records = [_design(o) for name in ("features", "sketches", "geometry_features")
               for o in model.get(name, ()) if o["id"] in kept]
    return ids, records, _styles(doc)


class Outdated(ValueError):
    pass


def fingerprint(owner, settings, ws=None):
    mode = settings["mode"]
    doc = getattr(owner, "document", owner)
    if mode == "part":
        return digest(_part(doc, settings.get("feature")))
    if mode == "product":
        if ws.resolved.errors:
            raise ValueError("Relink the missing components.")
        if doc.pending or ws.stale or ws.errors:
            raise Outdated("Update the assembly first.")
        visible = [(key, ws.resolved.sources[key].history.session.model_revision, pose.tolist(),
                    _styles(ws.parts[key][0])) for key, pose in ws.scene.poses.items()]
        return digest(visible)
    if mode not in ("mesh", "setup", "results") or not doc.part:
        raise ValueError("The referenced model is not available.")
    if ws is not None and hasattr(ws, "history"):
        # A Part edit can precede the next Simulation entry. Never stamp
        # a picture drawn from the old shape as current in that interval.
        from ..pyscript.simulation import _current
        current = _current(doc, ws.history)
        if not current.part or current._reference["geometry"] != doc._reference["geometry"]:
            raise Outdated("Return to Simulation to refresh the reference model.")
        doc = current
    inputs = [doc._reference["geometry"]]
    if mode == "mesh":
        uid = settings["mesh"]
        doc.spec(uid)
        if doc.mesh_status(uid) != "Up to Date":
            raise Outdated("Generate the mesh before updating this view.")
        inputs.append(doc.saved_mesh_key(doc.mesh_case(uid)))
    if settings.get("case"):
        case = _case(doc, settings["case"])
        if settings.get("annotations"):
            from ..sim.document import _inputs
            inputs.extend((_inputs(case, doc.groups), [(obj["visible"], obj["name"])
                           for obj in case["restraints"] + case["loads"]]))
    if mode == "results":
        for uid in [settings["case"], *settings.get("compare", ())]:
            case = _case(doc, uid)
            if doc.status(case) != "Up to date":
                raise Outdated("Run the study before updating this view.")
            inputs.append(doc.result_key(case))
    return digest(inputs)


def capture_status(owner, capture, ws=None):
    doc = getattr(owner, "document", owner)
    if capture.asset not in doc.reports.assets:
        return "Missing Asset"
    try:
        key = fingerprint(owner, json.loads(capture.settings), ws)
    except Outdated:
        return "Update Required"
    except (ValueError, KeyError, AttributeError, StopIteration, TypeError, IndexError, OverflowError):
        return "Broken Reference"
    return "Up to date" if key == capture.fingerprint else "Update Required"


def store(lib, name, settings, key, image, uid=None, *, protected=()):
    name = name.strip()
    if any(c.name.casefold() == name.casefold() and c.uid != uid for c in lib.captures.values()):
        raise ValueError("Choose a unique capture name.")
    uid = uid or unique_id()
    old = lib.captures.get(uid)
    asset = lib.add_asset(name, *image, source="Capture View")
    view = Capture(uid, name, encode(settings), key, asset, _now())
    lib.captures[uid] = view
    if old and old.asset not in protected and not any(u.asset == old.asset for e in lib.items.values()
                                                        for u in e.usages):
        lib.assets.pop(old.asset, None)
    return view


def sample_capture(doc, case_id, mode, name):
    from .capture_render import render_view
    settings = dict(mode=mode, case=case_id, camera=dict(position=[174, -350, 160],
                    focal_point=[100, 10, -3], up=[0, 0, 1], parallel_scale=46),
                    width=1800, height=650, field="Uz [mm]", scale=None,
                    mesh=_case(doc, case_id)["mesh_id"], annotations=mode == "setup", legend=True)
    key = fingerprint(doc, settings)
    image, _ = render_view(doc, settings)
    return store(doc.reports, name, settings, key, image)
