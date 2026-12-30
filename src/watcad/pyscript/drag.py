"""Drop sites for local Python Scripts trees. Qt only paints the preview."""

from ..chrome import TreeInsertion
from .tree import anchor_from_key


def destination(tree, pos):
    """Resolve a folder/owner or an insertion gap in the script section."""
    moving = tree._moving_sets
    report = moving[0][0].startswith("markdown_")
    if report:
        from ..reports.tree import anchor
    else:
        anchor = anchor_from_key
    root = tree.topLevelItem(0)
    if (not root or not tree.viewport().rect().contains(pos)
            or not tree._script_draggable(moving[0])):
        return None, None

    row = tree.itemAt(pos) or root
    key, line = tree._key(row), None
    target = row
    index = row.childCount()
    if tree._script_row(key):
        if key[0].startswith("markdown_") != report:
            return None, None
        rect = tree.visualItemRect(row)
        # A folder's middle accepts children. A script can only mark a gap.
        if key[0] in ("script", "markdown_document") or min(pos.y() - rect.top(), rect.bottom() - pos.y()) < rect.height() / 4:
            below = pos.y() > rect.center().y()
            key, line = tree._gap(row, below)
            target = row.parent()
            index = target.indexOfChild(row) + int(below)
            if key.before in moving:
                return None, None

    parent = anchor(tree._key(target))
    if not parent or parent[0] != "folder" and any(k[0] in ("script", "markdown_document") for k in moving):
        return None, None
    # A parent cannot travel into itself or into any of its descendants.
    ancestor = target
    while ancestor is not None:
        if tree._key(ancestor) in moving:
            return None, None
        ancestor = ancestor.parent()
    if index >= len(moving) and all(tree._key(target.child(i)) == item
                                    for i, item in enumerate(moving, index - len(moving))):
        return None, None
    return key, line


def move(tree, key):
    parent, before = key, None
    if isinstance(key, TreeInsertion):
        parent = key.parent
        if key.before:
            before = key.before[1]
    if tree._moving_sets[0][0].startswith("markdown_"):
        from ..reports.tree import anchor
        tree.script_commands.w.reports.move(tree._moving_sets, anchor(parent), before)
    else:
        tree.script_commands.move(tree._moving_sets, anchor_from_key(parent), before)
