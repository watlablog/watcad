"""ShapeSet organization operates on display keys and preserves modeling steps."""
from .dependencies import DependencyGraph
from .geohistory import ancestors, check_destination, descendants, group_roots, references


def roots(doc, keys):
    """A selected container takes its subtree with it, including selected children."""
    keys = list(dict.fromkeys(keys))
    groups = set(group_roots(doc, [i for k, i in keys if k == "group"]))
    ids = {item["id"] for item in doc.geometry_features}
    result = []
    for kind, i in keys:
        if kind == "group":
            if i in groups:
                result.append((kind, i))
        elif kind == "geometry" and type(i) is int and i in ids:
            if not groups.intersection(ancestors(doc, kind, i)):
                result.append((kind, i))
        else:
            raise ValueError("Choose existing ShapeSets or construction elements.")
    return result


def move(doc, keys, destination, before=None):
    """Move whole subtrees and individual features to a common ShapeSet gap."""
    block = roots(doc, keys)
    check_destination(doc, destination, None)
    groups = [i for kind, i in block if kind == "group"]
    if not block or destination is None:
        raise ValueError("Choose elements and a destination ShapeSet.")
    if set(groups).intersection(ancestors(doc, "group", destination)):
        raise ValueError("A ShapeSet cannot move inside itself or its descendants.")
    selected = set(block)
    order = [key for key in doc.group_children(destination) if key not in selected]
    if before is not None and before not in order:
        raise ValueError("Choose an unselected row at the destination.")
    at = len(order) if before is None else order.index(before)
    order[at:at] = block
    if groups:
        doc.move_groups(groups, parent_id=destination)
    for kind, i in block:
        if kind == "geometry":
            doc.geometry(i)["group_id"] = destination
    doc._retain_child_orders()
    doc.set_group_order(destination, [i for _, i in order])


def wrap(doc, keys):
    """Insert a new container at the first selected independent row."""
    block = roots(doc, keys)
    if not block:
        raise ValueError("Select elements to group.")
    kind, i = block[0]
    if kind == "group":
        first = doc.group(i)
        parent, body = first["parent_id"], first.get("body_id")
    else:
        parent, body = doc.geometry(i)["group_id"], None
    group = doc.add_group(parent_id=parent, body_id=body)
    key = ("group", group["id"])
    if parent is not None:
        move(doc, [key], parent, before=block[0])
    elif body is not None:
        doc.reorder_nested_groups([group["id"]], body_id=body, before_group=i)
    else:
        doc.move_to_root([key], before=block[0])
    move(doc, block, group["id"])
    return group


def unwrap(doc, group_id):
    """Promote children at the old row, inheriting its appearance overrides."""
    group = doc.group(group_id)
    parent = group["parent_id"]
    if parent is None:
        raise ValueError("Only a ShapeSet inside another ShapeSet can be removed this way.")
    children = doc.group_children(group_id)
    if children:
        move(doc, children, parent, before=("group", group_id))
    properties = doc.appearance.pop(("group", group_id), {})
    if properties:
        for key in children:
            doc.appearance[key] = {**properties, **doc.appearance.get(key, {})}
    if doc.active_geometry_group_id == group_id:
        doc.active_geometry_group_id = parent
    doc.geometry_groups.remove(group)
    doc._retain_child_orders()
    return children


def automatic_order(doc, group_id):
    """Stable topological order, counting a nested set as one indivisible row."""
    rows = doc.group_children(group_id)
    owners = {}
    for kind, i in rows:
        members = descendants(doc, i) if kind == "group" else [(kind, i)]
        owners.update((j, i) for k, j in members if k == "geometry")
    required = {i: set() for _, i in rows}
    for item in doc.geometry_features:
        child = owners.get(item["id"])
        if child is not None:
            required[child].update(owners[j] for kind, j in references(item["params"])
                                   if kind == "geometry" and j in owners and owners[j] != child)
    order = []
    while required:
        row = next((i for i, inputs in required.items() if not inputs), None)
        if row is None:
            raise ValueError("Interdependent ShapeSets cannot be sorted. Reorder their children separately.")
        order.append(row)
        del required[row]
        for inputs in required.values():
            inputs.discard(row)
    return order


def with_parents(doc, keys, *, shared):
    """Include upstream construction inputs, stopping at sketch and solid boundaries."""
    block = roots(doc, keys)
    graph = DependencyGraph(doc)
    selected = set(block)
    for key in block:
        if key[0] == "group":
            selected.update(graph.members[key])
    # A traversal from latest to earliest lets each parent see all of its
    # users before deciding whether it can travel with the selection.
    added, candidates = [], set()
    for key in reversed(graph.elements):
        if key[0] != "geometry":
            continue
        if key not in selected:
            if key not in candidates or (not shared and any(
                    link.target not in selected for link in graph.children(key))):
                continue
            selected.add(key)
            added.append(key)
        candidates.update(link.source for link in graph.parents(key))
    return [*reversed(added), *block]
