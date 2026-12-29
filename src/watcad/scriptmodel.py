"""Compact read-only CAD context and checks independent of the AI service."""

import math
import re
import unicodedata

import numpy as np

from .dependencies import DependencyGraph
from .measurement import geometry
from .scriptgeometry import DRIVING_FIELDS, subpart


def _rounded(value):
    if isinstance(value, (list, tuple, np.ndarray)):
        return [_rounded(x) for x in value]
    return round(float(value), 6)


def _pick(doc, snap, item, number):
    key, side, ref = item
    kind, ident = key[:2]
    record = dict(id=f"s{number}", kind=kind)
    if kind in ("feature", "sketch", "body"):
        record["ref"] = {"feature": "f", "sketch": "k", "body": "b"}[kind] + str(ident)
        if ref:
            record["entity"] = list(ref)
    elif kind in ("geometry", "group"):
        record["ref"] = ("g" if kind == "geometry" else "t") + str(ident)
        if kind == "geometry":
            shape = snap["geometries"][ident]
            if side:
                loc = subpart(side)
                record["subpart"] = loc
                if "face" in loc:
                    shape = shape["faces"][loc["face"]]
                else:
                    shape = geometry(doc, snap, dict(kind="geometry", id=ident, **loc))
            record["shape"] = shape["kind"]
            for field in ("point", "center", "radius", "length", "area", "normal"):
                if field in shape:
                    record[field] = _rounded(shape[field])
            if "frame" in shape:
                record["frame"] = {k: _rounded(v) for k, v in shape["frame"].items()}
            if shape["kind"] in ("Line", "line"):
                record["points"] = _rounded(shape["points"])
    elif kind == "measure":
        record["ref"] = f"m{ident}"
    elif kind == "plane":
        record["plane"] = ident
    elif kind in ("face", "edge", "point"):
        index = snap["topology_keys"][kind].index(key)
        data = geometry(doc, snap, dict(kind=kind, body=ident, key=key[2:]))
        record.update(body=f"b{ident}", shape=data["kind"])
        for field in ("normal", "axis", "radius", "point", "center", "centroid", "length", "points"):
            if field in data:
                record[field] = _rounded(data[field])
        if data["kind"] in ("circle", "cylinder") or key[2] == "circle-center":
            from .scriptbolt import hole_info
            try:
                record["hole"] = hole_info(snap, key)
            except ValueError:
                pass
        if kind == "face":
            f = snap["faces"][index]
            fid = f["feature"]
            record["owner"] = f"f{fid}"
            if f["planar"]:
                record["frame"] = {k: _rounded(v) for k, v in f["frame"].items()}
                if (f["role"] == 2 and any(x["id"] == fid and x["kind"] == "Pad" and "limit_plane" not in x
                                           for x in doc.features)
                        and abs(np.dot(data["normal"], snap["resolved_refs"][fid]["d"])) > .999999):
                    record["pad_end"] = f"f{fid}"
    return record


def shapeset_summary(doc):
    """Expose the ShapeSet tree as IDs, keeping all user labels local."""
    groups = doc.geometry_groups[-32:]
    parents = {}
    for g in groups:
        if g["parent_id"] is not None:
            parents[f"t{g['id']}"] = f"t{g['parent_id']}"
        elif g.get("body_id") is not None:
            parents[f"t{g['id']}"] = f"b{g['body_id']}"
    return dict(work_group=f"t{doc.active_geometry_group_id}",
                groups=[f"t{g['id']}" for g in groups], group_parents=parents)


def summary(doc, snap, owner, selection):
    """Never serialize a document, free-form label, operation log, mesh or stored program."""
    if len(selection) > 32:
        raise ValueError("Select at most 32 references for one instruction.")
    picks = [_pick(doc, snap, pick, i) for i, pick in enumerate(selection, 1)]
    result = dict(target="current", body=f"b{owner}", units="mm, deg", selection=picks)
    metrics = snap["bodies"][owner]["metrics"]
    if metrics:
        result["bounds"] = _rounded(metrics["bounds"])
    wanted = {p.get("owner") or p.get("ref") for p in picks}
    ranked = doc.ranks()
    if doc.geometry_groups:
        result.update(shapeset_summary(doc))
        items = sorted(doc.geometry_features, key=lambda g: (f"g{g['id']}" in wanted, ranked[g["id"]]))
        result["geometry"] = [
            dict(id=f"g{g['id']}", kind=g["kind"], group=f"t{g['group_id']}",
                 parameters={k: _rounded(v) for k, v in g["params"].items()
                             if k in DRIVING_FIELDS and type(v) in (float, int)})
            for g in items[-32:]]
        if len(items) > 32:
            result["omitted_geometry"] = len(items) - 32
    features = [f for f in doc.features if f["body_id"] == owner or f"f{f['id']}" in wanted]
    features.sort(key=lambda f: (f"f{f['id']}" in wanted, ranked[f["id"]]))
    if len(features) > 32:
        result["omitted_features"] = len(features)-32
    features = sorted(features[-32:], key=lambda f: ranked[f["id"]])
    result["features"] = []
    for f in features:
        short = dict(id=f"f{f['id']}", kind=f["kind"], body=f"b{f['body_id']}")
        if "sketch_id" in f:
            short["sketch"] = f"k{f['sketch_id']}"
            if short["id"] in wanted:
                wanted.add(short["sketch"])
        if "second_limit" in f:
            second = f["second_limit"]
            short["second_limit"] = ("To Plane" if "limit_plane" in second else
                                     "Through All" if second["through_all"] else second["length"])
        if "limit_plane" in f:
            short["limit"] = "To Plane"
        elif f.get("through_all"):
            short["through_all"] = True
        elif f["kind"] in ("Pad", "Pocket"):
            short["length"] = f["length"]
        elif f["kind"] in ("Shaft", "Groove"):
            short["angle"] = f["angle"]
        elif f["kind"] == "EdgeFillet":
            short["radius"] = f["radius"]
        elif f["kind"] == "Chamfer":
            short.update(mode=f["mode"], length1=f["length1"], angle=f["angle"], length2=f["length2"])
        # Only the standard numeric suffix of a tree label is useful for disambiguation.
        if re.fullmatch(r"[A-Za-z]+\.\d{1,9}", f["name"]) and f["name"].split(".")[0] == f["kind"]:
            short["label"] = f["name"]
        result["features"].append(short)
    result["sketches"] = []
    # Semantic roles make equal-valued dimensions distinguishable without
    # sending the program text, comments, labels, or previous revisions.
    roles = {}
    for source in doc.source_versions:
        for binding in source["bindings"]:
            match = re.fullmatch(r"(width|height|thickness|diameter|(?:length|radius|x|y)\d+):(\d+)",
                                 binding["role"])
            if match and binding["kind"] == "sketch":
                roles[binding["id"], int(match[2])] = match[1]
    sketches = [s for s in doc.sketches if s["body_id"] == owner or f"k{s['id']}" in wanted]
    sketches.sort(key=lambda s: (f"k{s['id']}" in wanted, ranked[s["id"]]), reverse=True)
    budget = 60
    for sketch in sketches[:24]:
        ident = f"k{sketch['id']}"
        item = dict(id=ident)
        if re.fullmatch(r"Sketch\.\d{1,9}", sketch["name"]):
            item["label"] = sketch["name"]
        support = sketch["support"]
        if "plane" in support:
            item["plane"] = support["plane"]
        if "geometry" in support:
            item["support"] = f"g{support['geometry']}"
        if "feature" in support:
            item["support"] = f"f{support['feature']}"
        dims = [[c["id"], c["kind"], _rounded(c["value"])] for c in sketch.get("constraints", ())
                if "value" in c and not c.get("reference")]
        item["dimensions"] = dims[:budget]
        aliases = {roles[sketch["id"], i]: i for i, _, _ in item["dimensions"] if (sketch["id"], i) in roles}
        if aliases:
            item["parameters"] = aliases
        if len(dims) > budget:
            item["omitted_dimensions"] = len(dims)-budget
        budget -= len(item["dimensions"])
        result["sketches"].append(item)
    if len(sketches) > 24:
        result["omitted_sketches"] = len(sketches)-24
    return result


def _matches(a, b):
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-5)


def _check(actual, expected, label, report):
    if not _matches(actual, expected):
        raise ValueError(f"{label} — expected {expected:g}, measured {actual:g}.")
    report["checks"].append(f"{label}  {actual:g}")


_NUMBER = r"(\d+(?:\.\d+)?)"
_VALUE = r"\s*(?:を|が|は|of|to|=|:)?\s*" + _NUMBER


def _check_move(before, draft, prompt, intent, report):
    """Never silently substitute a parameter edit for a direct face move."""
    if not re.search(r"面(?:を|自体を|だけを|の位置を|は|\s)[^穴孔面]{0,28}"
                     r"(?:移動|外に|内に|動か|ずら|伸ば|(?<!押し)(?<!押)出して|オフセット)|"
                     r"(?:move|offset|extend|shift).{0,20}face|face.{0,28}(?:outward|inward)", prompt, re.I):
        return
    picks = intent["selection"]
    if len(picks) != 1 or not picks[0].get("pad_end"):
        raise ValueError("Select one unambiguous, normal Pad end face or specify the feature dimension to edit.")
    fid = int(picks[0]["pad_end"][1:])
    old = {f["id"]: f for f in before.features}
    new = {f["id"]: f for f in draft.features}
    if (old.keys() != new.keys() or before.sketches != draft.sketches or
            any(new[i] != (dict(f, length=new[i]["length"]) if i == fid else f) for i, f in old.items())):
        raise ValueError("Moving this end face requires a single change to the originating Pad length.")
    start, end = old[fid]["length"], new[fid]["length"]
    distance = re.search(_NUMBER+r"\s*mm", prompt)
    if distance:
        _check(abs(end-start), float(distance[1]), "Face displacement (mm)", report)
    if ((re.search("外|outward", prompt, re.I) and end <= start) or
            (re.search("内側|内に|inward", prompt, re.I) and end >= start)):
        raise ValueError("The proposed Pad change would move the face in the wrong direction.")
    report["unverified"].append(f"Move face by editing {old[fid]['name']} length {start:g} → {end:g} mm. "
                                "Confirm the effect on subsequent operations.")


def _has_evidence(text, checked, report):
    """An arbitrary model assertion must never, by itself, count as a checked condition."""
    if re.fullmatch(r"(?:(?:貫通|through)(?:穴|孔| all| holes?)?)", text.strip(), re.I):
        return any("mm through" in s for s in report["checks"])
    if re.fullmatch(r"(?:plate|プレート|板)", text.strip(), re.I):
        return any(s.startswith("Plate ·") for s in report["checks"])
    if not re.search(r"\d", text):
        return False
    # An unrecognized qualifier (tolerance, material, etc.) needs a human even
    # if the same numerical value appears elsewhere on the part.
    residue = re.sub(r"\d+(?:\.\d+)?|(?:plate|width|height|thickness|through|all|holes?|"
                     r"offset|diameter|fillet|size|corner|mm|four|edges?|overall|"
                     r"板厚|板幅|プレート|厚さ|貫通|直径|穴径|穴|四隅|端|から|各辺|個|つ|の|を|に|"
                     r"フィレット|外周|半径|同径|板|幅)|[φøΦ⌀Rx×*.,、。=: ]", "", text, flags=re.I)
    if residue.strip():
        return False
    return all(any(_matches(float(value), expected) for _, expected in checked)
               for value in re.findall(_NUMBER, text))


def _check_scope(prompt, draft, bindings, selection, report, checked):
    """Account for each direct edit separately from downstream recomputation."""
    calls = report["calls"]
    review = report["unverified"]
    fields = {name for name, _ in checked}
    if len(calls) > 1 and any(c.startswith("set_") for c in calls):
        review.append("Check all parameter changes and additional operations.")
    if len(calls) != len(set(calls)):
        review.append("Check the number and order of the repeated operations.")
    if "plate" in calls:
        if not re.search("プレート|板|plate", prompt, re.I) or not all(
                f"Overall {axis} (mm)" in fields for axis in "XY") or not (
                "Overall Z (mm)" in fields or "Pad thickness (mm)" in fields):
            review.append("Confirm the plate dimensions and placement.")
    if set(calls) & {"hole_pattern", "corner_holes"}:
        if not re.search("穴|孔|hole|drill", prompt, re.I):
            review.append("The proposal adds holes. Confirm that they are intended.")
        if not {"Cylindrical holes", "Hole diameter (mm)", "Four edge offsets (mm)"} <= fields:
            review.append("Confirm hole count, diameter and locations.")
        if not re.search("貫通|through|止まり|blind|深さ|depth", prompt, re.I):
            review.append("Check hole depth or through condition.")
    if "set_dimension" in calls and not fields.intersection(
            {"Overall X (mm)", "Overall Y (mm)", "Hole diameter (mm)"}):
        review.append("Check the driving sketch dimension.")
    if "set_parameter" in calls and not fields.intersection(
            {"Pad thickness (mm)", "Fillet radius (mm)", "Face displacement (mm)", "Pad length (mm)"}):
        review.append("Check the feature parameter.")
    direct = {(b["kind"], b["id"]) for b in bindings}
    dress = [f for f in draft.features if ("feature", f["id"]) in direct and
             f["kind"] in ("EdgeFillet", "Chamfer")]
    if selection:
        picks = {k for k, _, _ in selection}
        if dress and re.search(r"選択|この(?:辺|面|エッジ)|select(?:ed|ion)", prompt, re.I):
            actual = {t["key"] for f in dress for t in f["targets"]}
            if picks != actual:
                raise ValueError("The proposed dress-up targets differ from the selection.")
        elif picks != direct:
            review.append("Confirm how the selected geometry is used.")
    if "fillet" in calls and ("Fillet radius (mm)" not in fields or not selection):
        review.append("Check the edges and fillet radius.")
    if set(calls) - {"plate", "corner_holes", "hole_pattern", "fillet", "set_parameter", "set_dimension"}:
        review.append("Check the profile, placement and operation sequence against the request.")
    # Even a concise tool call may have omitted a user-supplied dimension.
    for value in re.findall(_NUMBER, re.sub(r"[A-Za-z]+\.\d+", "", prompt)):
        if not any(_matches(float(value), expected) for _, expected in checked):
            review.append("Check the remaining numeric conditions in your request.")
            break


def _verify_intent(before, draft, snap, owner, intent, report, bindings, selection):
    prompt = unicodedata.normalize("NFKC", intent["prompt"])
    _check_move(before, draft, prompt, intent, report)
    requirements = [unicodedata.normalize("NFKC", r) for r in intent["requirements"]]
    body = snap["bodies"][owner]
    metrics = body["metrics"]
    if not metrics:
        if (any(f["kind"] == "geometry" for f in bindings)
                and re.search("面|サーフェス|sheet|surface|fill", prompt, re.I)
                and not re.search("ソリッド|solid|pad|pocket|shaft", prompt, re.I)):
            report["unverified"].append("Check the construction geometry and open surface.")
            return
        if re.search("プレート|貫通|穴|板厚|押し出|ソリッド|plate|pocket|pad|shaft|hole", prompt, re.I):
            raise ValueError("The requested solid was not created.")
        report["unverified"].append("Check the sketch in the preview.")
        return
    lo, hi = metrics["bounds"]
    extents = np.subtract(hi, lo)
    cylinders = [(face, g) for face, g in zip(body["faces"], body["measure_items"]["face"])
                 if g and g["kind"] == "cylinder"]
    pockets = [f for f in draft.features if f["body_id"] == owner and f["kind"] == "Pocket"]
    pocket_ids = {f["id"] for f in pockets}
    created_ids = pocket_ids - {f["id"] for f in before.features}
    holes = [g for f, g in cylinders if f["feature"] in (created_ids or pocket_ids)]
    direct = {b["id"] for b in bindings if b["kind"] == "feature"}
    affected = [f for f in draft.features if f["id"] in direct and f["body_id"] == owner]
    changed = {f["id"] for f in affected}
    for feature in before.features:
        if re.search(r"(?<![a-zA-Z])" + re.escape(feature["name"]) + r"(?!\d)", prompt, re.I):
            if feature["id"] not in changed:
                report["unverified"].append(f"Check the requested changes to {feature['name']}.")
    if re.search("外周|outer (?:edges|perimeter)", prompt, re.I):
        for f in affected:
            if f["kind"] in ("EdgeFillet", "Chamfer"):
                if any(t["key"][0] == "face" for t in f["targets"]) and holes:
                    raise ValueError("A whole face also selects hole rims. Select only its outer edges.")
                if any(t["key"][2] == "circle" for t in f["targets"]):
                    report["unverified"].append("Check that only the outside edges were selected.")
                if len(f["targets"]) != 4 or any(t["key"][2] != "line" for t in f["targets"]):
                    report["unverified"].append("Check that the entire outer perimeter is included.")
    # Compare both the original text and the extracted requirements with the measured model.
    checked = set()
    for index, text in enumerate([prompt, *requirements]):
        # A value verified for a different requirement (e.g. thickness)
        # cannot serve as evidence for this one (e.g. hole diameter).
        evidence = set()

        def check(value, expected, label):
            signature = label, float(expected)
            evidence.add(signature)
            if signature not in checked:
                _check(value, signature[1], label, report)
                checked.add(signature)

        size = re.search((r"\s*[x×*]\s*").join([_NUMBER]*3), text, re.I)
        if size and re.search(r"板|プレート|plate|外形|size|bounds", text+" "+prompt, re.I):
            for axis, actual, expected in zip("XYZ", extents, size.groups()):
                check(actual, expected, f"Overall {axis} (mm)")
        pad_length = re.search(r"Pad(?:\.\d+)?(?:の)?\s*(?:長さ|length)" + _VALUE, text, re.I)
        if pad_length and len(affected) == 1 and affected[0]["kind"] == "Pad":
            if "limit_plane" in affected[0]:
                report["unverified"].append("Check the distance to the selected limit plane.")
            else:
                check(affected[0]["length"], pad_length[1], "Pad length (mm)")
        for pattern, axis in ((r"(?:板幅|横幅|(?<!縦)幅|width)", 0), (r"(?:縦幅|奥行き|height)", 1)):
            value = re.search(pattern + _VALUE, text, re.I)
            if value and not re.search("ブラケット|bracket|shaft|溝|groove|段付", prompt, re.I):
                check(extents[axis], value[1], f"Overall {'XY'[axis]} (mm)")
        if re.search(r"穴|孔|hole|drill|貫通|through", text+" "+prompt, re.I):
            num = re.search(r"(?<![\d.φøΦ⌀])(\d+)\s*(?:個|箇所|ヶ所|本|つ|[×x]\s*[φøΦ⌀]|(?:個の)?(?:貫通)?穴|(?:through )?holes?)", text, re.I)
            count = int(num[1]) if num else (4 if re.search(r"四隅|4隅|four corners", text, re.I) else None)
            if count and holes and (created_ids or not before.features or count == len(holes)):
                check(len(holes), count, "Cylindrical holes")
            elif count and not pockets and (created_ids or not before.features):
                raise ValueError("The requested holes were not created.")
            elif count:
                report["unverified"].append(f"Confirm the {count} openings and their locations.")
            diameter = re.search(r"(?:[φøΦ⌀]|穴径|直径|diameter)\s*(?:を|of|=|:)?\s*"+_NUMBER, text, re.I)
            if diameter and not holes:
                if not pockets and re.search("穴径|穴|hole", text+" "+prompt, re.I):
                    raise ValueError("The requested cylindrical holes were not created.")
                report["unverified"].append("Check the requested hole diameter.")
            elif diameter:
                if len({round(h["radius"], 5) for h in holes}) == 1:
                    check(holes[0]["radius"]*2, diameter[1], "Hole diameter (mm)")
                else:
                    report["unverified"].append("Check the different hole diameters.")
            offset = re.search(r"(?:四隅|4隅|端|縁|各辺|offset|edge)\s*(?:から|of|=|:)?\s*"+_NUMBER, text, re.I)
            if offset and len(holes) == 4 and all(abs(c["axis"][2]) > .999999 for c in holes):
                lo, hi = np.array(metrics["bounds"])[:, :2]
                d = float(offset[1])
                for x in (lo[0]+d, hi[0]-d):
                    for y in (lo[1]+d, hi[1]-d):
                        if not any(math.dist(c["center"][:2], [x, y]) <= 1e-5 for c in holes):
                            raise ValueError(f"Missing corner hole at ({x:g}, {y:g}) mm.")
                evidence.add(("Four edge offsets (mm)", d))
                if ("Four edge offsets (mm)", d) not in checked:
                    report["checks"].append(f"Four edge offsets  {d:g} mm")
                    checked.add(("Four edge offsets (mm)", d))
                if created_ids:
                    for f in pockets:
                        if f["id"] in created_ids:
                            sketch = draft.sketch(f["sketch_id"])
                            if not sketch.get("external_refs"):
                                report["unverified"].append("Check that edge offsets will follow a resized plate.")
            if re.search(r"貫通|through", text, re.I):
                if created_ids and not all(f["through_all"] for f in pockets if f["id"] in created_ids):
                    raise ValueError("The proposed Pocket is not Through All.")
                if not pockets:
                    report["unverified"].append("Check that each opening passes through the solid.")
            depth = re.search(r"(?:深さ|depth)" + _VALUE, text, re.I)
            if depth or re.search("止まり穴|blind", text, re.I):
                for f in pockets:
                    if f["id"] in created_ids:
                        if f["through_all"]:
                            raise ValueError("A blind hole was requested but the proposed Pocket is Through All.")
                        if depth:
                            check(f["length"], depth[1], "Hole depth (mm)")
        if re.search(r"fillet|フィレット|丸み|外周|(?:^|[^a-zA-Z])R\s*\d", prompt, re.I):
            radius = re.search(r"(?:R|半径)\s*"+_NUMBER, text, re.I)
            if radius:
                rounds = [f for f in affected if f["kind"] == "EdgeFillet"]
                if not rounds:
                    raise ValueError("No edge fillet was created.")
                check(rounds[-1]["radius"], radius[1], "Fillet radius (mm)")
        thickness = re.search(r"(?:板厚|厚さ|厚み|thickness)" + _VALUE, text, re.I)
        if thickness and not re.search("ブラケット|bracket", prompt, re.I) and len(
                [f for f in draft.features if f["body_id"] == owner and f["kind"] == "Pad"]) == 1:
            pad = next(f for f in draft.features if f["body_id"] == owner and f["kind"] == "Pad")
            second = pad.get("second_limit", {})
            if "limit_plane" in pad or "limit_plane" in second:
                report["unverified"].append("Check the thickness at the selected limit plane.")
            else:
                check(pad["length"] + second.get("length", 0), thickness[1], "Pad thickness (mm)")
        if index and not _has_evidence(text, evidence, report):
            report["unverified"].append(text)
    if not requirements:
        report["unverified"].append("No explicit design conditions were supplied. Check the proposed result.")
    _check_scope(prompt, draft, bindings, selection, report, checked)


def _bolt_intent(before, draft, intent, report):
    """Check named sizes against the verified shank and head, independently of defaults."""
    prompt = unicodedata.normalize("NFKC", intent["prompt"])
    if re.search(r"別(?:の)?\s*(?:ボディ|body)|separate body", prompt, re.I):
        features = {f["id"]: f for f in draft.features}
        if any(features.get(f["id"]) != f for f in before.features):
            raise ValueError("The request requires preserving the original features.")
    if len(report.get("bolts", [])) == 1:
        sizes = report["bolts"][0]
        labels = {"diameter": r"軸(?:部)?(?:の)?(?:直)?径|shank diameter",
                  "length": r"軸(?:部)?(?:の)?長(?:さ)?|shank length",
                  "head_diameter": r"頭(?:部)?(?:の)?(?:直)?径|head diameter",
                  "head_height": r"頭(?:部)?(?:の)?高(?:さ)?|head height"}
        for field, label in labels.items():
            pattern = rf"(?:{label})" + _VALUE
            for text in (prompt, *intent.get("requirements", ())):
                text = unicodedata.normalize("NFKC", text)
                match = re.search(pattern, text, re.I)
                if match and not re.match(r"\s*(?:mm)?\s*(から|→|to\b)", text[match.end():], re.I):
                    _check(sizes[field], float(match[1]), "Bolt " + field.replace("_", " "), report)
                    break
    report["unverified"].append("Confirm the fastener dimensions and entry side.")


def verify(before, draft, snapshot, bindings, report, options, intent):
    """Validate the actual worker result, never execute text from the service."""
    owner = report.get("owner", options["body_id"])
    report.setdefault("unverified", [])
    report.setdefault("checks", [])
    report.setdefault("dof", 0)
    touched = {(b["kind"], b["id"]) for b in bindings}
    if report.get("query"):
        if touched or draft != before:
            raise ValueError("An inspection request cannot edit the Part.")
        report["affected"] = []
        return
    if not touched and draft == before:
        raise ValueError("No editable CAD operation was produced.")
    graph = DependencyGraph(draft)
    owners = set(report.get("owners", [owner]))
    for key in touched:
        if key not in graph.nodes:
            raise ValueError("The edited object no longer exists.")
        if key[0] in ("feature", "sketch") and graph.nodes[key]["body_id"] not in owners:
            raise ValueError("An edit was made outside the requested work bodies.")
    dependents = graph.downstream(touched, include_measures=True)
    ranks = draft.ranks()
    affected = [k for k in graph.nodes if k in dependents]
    affected.sort(key=lambda k: ranks.get(k[1], len(ranks)) if k[0] in ("sketch", "feature", "geometry") else len(ranks))
    report["affected"] = [graph.nodes[k]["name"] for k in affected]
    metrics = snapshot["bodies"][owner]["metrics"]
    if metrics:
        if not metrics["valid"] or not metrics["manifold"] or metrics["solid_count"] < 1:
            raise ValueError("The generated solid failed the geometry check.")
    if intent and any(k[0] == "geometry" for k in touched):
        report["unverified"].append("Confirm the 3D references, dimensions and orientation in the preview.")
    if intent and "simple_bolt" in report["calls"]:
        # The selected hole is an input to the two Pads, not a requested Pocket.
        _bolt_intent(before, draft, intent, report)
    elif intent and any(k[0] in ("sketch", "feature") for k in touched):
        _verify_intent(before, draft, snapshot, owner, intent, report, bindings, options["selection"])
    report["unverified"] = list(dict.fromkeys(report["unverified"]))
