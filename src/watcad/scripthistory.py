"""Transactional tree commands using the same dependency and paste services as the GUI."""

import re

from . import bodycopy, external, scriptops
from .dependencies import Deletion, DependencyGraph
from .document import evaluate
from .partcodec import decode_pending
from .references import LINEAR


def commands(cmd):
    return {
        "parents_children": cmd("target", "List direct parents, children and link roles of a tree element."),
        "delete": cmd("targets mode", "Tree IDs. safe blocks broken links, isolate freezes missing inputs, "
                      "cascade deletes broken dependents only. Show impact before applying.", mode="safe"),
        "copy_body": cmd("targets source mode isolate after alias", "Copy bIDs to this Part. source=dN for another tab. "
                         "history or result. Outside references follow same-Part parents, isolated across Parts. "
                         "after is a destination Body. alias names a single copy.",
                         source=None, mode="history", isolate=None, after=None, alias=None),
        "repair_body": cmd("body mode replacements", "Repair a pending Body. auto isolates missing links, "
                           "result converts to solid. Optional [(issue number from 1, replacement)].",
                           mode="auto", replacements=None),
        "replace_reference": cmd("target reference projection", "Replace an isolated plane, axis, direction "
                                 "or numbered projection on a sketch or feature.", projection=None),
    }


def check(name, args):
    if "targets" in args:
        refs = args["targets"]
        if isinstance(refs, str):
            refs = (refs,)
        if not isinstance(refs, tuple) or not all(isinstance(r, str) for r in refs):
            raise ValueError("Use one or more quoted tree references.")
        args["targets"] = refs
    for field in ("after", "alias", "source", "target", "body", "reference"):
        if args.get(field) is not None and not isinstance(args[field], str):
            raise ValueError(f"{field} needs a quoted reference.")
        if field in args and field in ("target", "body", "reference") and args[field] is None:
            raise ValueError(f"Choose a {field}.")
    modes = {"delete": ("safe", "isolate", "cascade"), "copy_body": ("history", "result"),
             "repair_body": ("auto", "result")}
    if name in modes and args["mode"] not in modes[name]:
        raise ValueError("Choose " + " or ".join(modes[name]) + ".")
    source = args.get("source")
    if source and (not re.fullmatch(r"d[1-9][0-9]*", source)
                   or not all(re.fullmatch(r"b(?:0|[1-9][0-9]*)", ref) for ref in args["targets"])):
        raise ValueError("Copy from another Part using its dN alias and its bN body IDs.")
    if args.get("isolate") is not None and type(args["isolate"]) is not bool:
        raise ValueError("isolate needs True or False.")
    rid = args.get("projection")
    if rid is not None and (type(rid) is not int or rid < 1):
        raise ValueError("Specify a positive projection ID.")
    items = args.get("replacements")
    if items is not None:
        if (args["mode"] != "auto" or not isinstance(items, tuple)
                or not all(isinstance(v, tuple) and len(v) == 2 and type(v[0]) is int and v[0] > 0
                           and isinstance(v[1], str) for v in items) or len(dict(items)) != len(items)):
            raise ValueError("Supply unique (issue number, replacement) pairs for Auto Repair.")


def sources(calls):
    return {c.args["source"] for c in calls if c.name == "copy_body" and c.args["source"]}


def _inspect(engine, target):
    graph = DependencyGraph(engine.doc)
    key = engine.object_key(target)
    if key not in graph.nodes:
        raise ValueError("Choose a tree element for Parents/Children.")
    engine.checks.append(f"Parents/Children · {graph.label(key)}")
    for label, links in (("Parents", graph.parents(key)), ("Children", graph.children(key))):
        engine.checks.append(f"{label} ({len(links)})")
        for link in links:
            engine.checks.append(f"{graph.label(link.source)} → {graph.label(link.target)} · {link.role}")


def _delete(engine, targets, mode):
    keys = [engine.object_key(ref) for ref in targets]
    # Deletion can affect consumers outside the active tool's work prefix.
    plan = Deletion(engine.doc, engine.evaluator(engine.doc.clone()), keys)
    while plan.issues:
        issue = plan.issues[0]
        if mode == "cascade":
            plan.delete_dependent(issue.key)
        elif mode == "isolate" and issue.can_isolate:
            plan.isolate(issue.key)
        else:
            raise ValueError(f"{plan.graph.label(issue.key)}: {issue.reason} "
                             "Choose explicit removals, isolate supported references or request a cascade.")
    if any((b["kind"], b["id"]) in plan.removed for b in engine.bindings):
        raise ValueError("Do not create or edit an element and delete it in the same plan.")
    engine.doc = plan.draft()
    for key, action, reason in plan.summary():
        engine.checks.append(f"{action} · {plan.graph.label(key)} · {reason}")
        item = plan.graph.nodes[key]
        if key[0] in ("feature", "sketch"):
            engine.owners.add(item.get("body_id", 0))
    engine.owners.intersection_update(b["id"] for b in engine.doc.bodies)
    engine.activate(engine.body if engine.body in engine.owners else 0)


def _copy(engine, targets, source, mode, isolate, after, alias):
    if source:
        doc = engine.documents.get(source)
        if doc is None:
            raise ValueError("Source Part unavailable. Review the open tabs and try again.")
        ids = [int(ref[1:]) for ref in targets]
    else:
        doc = engine.doc
        ids = [engine.body_id(ref) for ref in targets]
    if not set(ids) <= {b["id"] for b in doc.bodies if "pending" not in b}:
        raise ValueError("Select existing healthy bodies in the source Part.")
    anchor = engine.body_id(after) if after else None
    result = mode == "result"
    # As Result needs a native solid export, not the displayed tessellation.
    snap = evaluate(doc, export_bodies=ids) if result else engine.evaluator(doc.clone())
    clip = bodycopy.capture(doc, snap, ids)
    if alias and len(clip.bodies) != 1:
        raise ValueError("Only a single copied root can receive an alias.")
    if isolate is None:
        isolate = bool(source)
    if clip.issues and not result:
        if source and not isolate:
            raise ValueError("Cross-Part references require isolation or copying their parents together.")
        engine.checks.extend(f"{'Isolate' if isolate else 'Keep link'} · {label}" for label in clip.issues)
    doc, _, created = bodycopy.paste(engine.doc, clip, after=anchor, mode=mode, isolate=isolate,
                                     same_part=not source, evaluator=engine.evaluator)
    for owner, original in zip(created, clip.bodies, strict=True):
        body = doc.body(owner)
        if "pending" in body:
            raise ValueError("Copy requires repair. " + body["pending"]["message"])
        engine.checks.append(f"Copy · {source or 'current'} / b{original['id']} → b{owner} · {mode}")
        engine.bind("body", body, "copy_body")
        engine.activate(owner)
    engine.doc = doc
    if alias:
        scriptops.register(engine, alias, ("body", created[0]))


def _reference(engine, snap, kind, name, *, original=None, frame=None):
    if kind in ("axis", "direction") and name in ("X", "Y", "Z"):
        return {"kind": "global", "axis": name}
    key = engine.object_key(name)
    if kind in ("first", "second"):
        kind = "support"
    if key[0] == "plane" and kind in ("support", "direction"):
        return {"plane": key[1]} if kind == "support" else {"kind": "plane", "plane": key[1]}
    if key[0] == "element" and key[2][0] == "e" and kind in ("axis", "direction"):
        return dict(kind="line", sketch_id=key[1], entity_id=key[2][1])
    if key not in snap["topology_keys"].get(key[0], ()):
        raise ValueError("Select a unique element earlier in the history.")
    index = snap["topology_keys"][key[0]].index(key)
    if kind == "projection" and key[0] in ("point", "edge"):
        ref = external.external_candidate(snap, frame, key[0], index, center=original["center"])
        if ref["geometry"]["kind"] != original["geometry"]["kind"]:
            raise ValueError("Choose a compatible projection.")
        return ref
    if kind in ("support", "direction") and key[0] == "face":
        face = snap["faces"][index]
        if face["planar"]:
            ref = {"feature": face["feature"], "role": face["role"]}
            external.support_frame(snap, ref)
            return ref if kind == "support" else dict(ref, kind="face")
    if kind in ("axis", "direction") and key[0] == "edge" and snap["edge_refs"][index]:
        return {"kind": "edge", "faces": snap["edge_refs"][index]["faces"]}
    raise ValueError(f"Choose a compatible {kind} reference.")


def _repair(engine, body, mode, replacements):
    key = engine.object_key(body)
    if key[0] != "body" or "pending" not in engine.doc.body(key[1]):
        raise ValueError("Choose a Body with unresolved references.")
    owner = key[1]
    pending = engine.doc.body(owner)["pending"]
    refs = {}
    if replacements:
        source = decode_pending(pending["model"], pending["appearance"])
        snap = engine.evaluator(engine.doc.clone())
        issues = pending["issues"]
        if any(i > len(issues) or issues[i-1]["kind"] == "rebuild" for i, _ in replacements):
            raise ValueError("Choose a valid reference issue.")
        # Resolve replacement supports first so projected points use the new frame.
        for i, name in sorted(replacements, key=lambda pair: issues[pair[0]-1]["kind"] == "projection"):
            issue = issues[i-1]
            original = frame = None
            if issue["kind"] == "projection":
                sketch = source.sketch(issue["target"])
                original = issue["fallback"] or sketch["external_refs"][issue["projection"]]
                frame = issue["frame"]
                for other in issues:
                    if other["target"] == issue["target"] and other["kind"] == "support":
                        support = refs.get(other["id"], other["fallback"])
                        if support:
                            frame = external.support_frame(snap, support)
                if frame is None:
                    frame = external.support_frame(snap, sketch["support"])
            refs[issue["id"]] = _reference(engine, snap, issue["kind"], name, original=original, frame=frame)
    engine.doc, _, _ = bodycopy.repair(engine.doc, owner, replacements=refs, auto=True,
                                        as_result=mode == "result", evaluator=engine.evaluator)
    engine.activate(owner)
    engine.bind("body", engine.doc.body(owner), "repair_body")
    engine.checks.append(f"Repair b{owner} · {mode}")
    if mode != "result":
        for i, issue in enumerate(pending["issues"], 1):
            if issue["kind"] != "rebuild":
                engine.checks.append(f"{issue['kind']} {i} · {dict(replacements or ()).get(i, 'Isolate')}")


def _replace(engine, target, reference, projection):
    key = engine.object_key(target)
    if key[0] == "sketch":
        item = engine.doc.sketch(key[1])
        kind = "support" if projection is None else "projection"
        original = item["support"] if projection is None else item.get("external_refs", {}).get(projection)
    elif key[0] == "feature" and projection is None:
        item = next(f for f in engine.doc.features if f["id"] == key[1])
        kind = "direction" if item["kind"] in LINEAR else "axis"
        original = item.get(kind + "_ref")
    else:
        raise ValueError("Choose a feature or sketch with an isolated reference.")
    if not original or not (original.get("isolated") or original.get("kind") == "isolated"):
        raise ValueError("This input is not isolated.")
    snap = engine.evaluator(engine.doc.before_feature(key[1]))
    frame = external.support_frame(snap, item["support"]) if projection else None
    ref = _reference(engine, snap, kind, reference, original=original, frame=frame)
    if projection:
        item["external_refs"][projection] = ref
    else:
        item["support" if kind == "support" else kind + "_ref"] = ref
    engine.owners.add(item.get("body_id", 0))
    engine.bind(key[0], item, "replace_reference")
    engine.checks.append(f"Replace {kind} · {target} → {reference}")
    engine.prefix = None


def command(engine, name, args):
    if engine.current is not None:
        raise ValueError("Finish the sketch before using a tree command.")
    handler = {"parents_children": _inspect, "delete": _delete, "copy_body": _copy,
               "repair_body": _repair, "replace_reference": _replace}
    handler[name](engine, **args)
