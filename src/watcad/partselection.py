"""Ordered workbench picks, separate from tree commands and sketch editing."""

from collections import Counter
from dataclasses import dataclass

from .external import topology_key
from .preselection import support_error
from .viewdata import Selection


@dataclass(frozen=True)
class PartPick:
    kind: str
    index: int | str
    key: tuple | None
    side: tuple | None = None
    sketch_ref: tuple | None = None

    @property
    def identity(self):
        return _identity((self.kind, self.index), self.side)


def _identity(key, side):
    return (*key, side) if key and key[0] == "geometry" and side else key


class PartSelection:
    """Only use display indices in the generation that produced them."""

    def __init__(self, window):
        self.window = window
        self.view = window.viewport
        self._picks = {}
        self._generation = self.view.generation

    @property
    def items(self):
        return tuple(self._picks.values()) if self._generation == self.view.generation else ()

    def contains(self, key, part=None):
        identity = _identity(key, part)
        return self._generation == self.view.generation and identity in self._picks

    def forget(self):
        self._picks.clear()

    def _item(self, kind, index, side=None, sketch_ref=None):
        key = ((kind, index) if kind in ("sketch", "plane", "geometry")
               else topology_key(self.view.snapshot, kind, index))
        return PartPick(kind, index, key, side, sketch_ref)

    def pick(self, key, *, toggle=False, side=None, sketch_ref=None):
        if key is None and toggle:
            return
        picks = self._picks.copy() if toggle and self._generation == self.view.generation else {}
        identity = _identity(key, side)
        if identity in picks:
            del picks[identity]
        elif key is not None:
            picks[identity] = self._item(*key, side, sketch_ref)
        self._apply(picks)

    def capture(self):
        return tuple((p.key, p.side, p.sketch_ref) for p in self.items if p.key is not None)

    def restore(self, saved):
        """Rebind after Cancel/Undo, independent of the next-pick filter."""
        sketches = self.window.sketch_display
        indices = {key: i for keys in self.view.snapshot["topology_keys"].values()
                   for i, key in enumerate(keys) if key is not None}
        picks = {}
        # Feature definitions supply only the topology key and side. A
        # captured click also identifies the individual sketch element.
        for key, side, *sketch_ref in saved:
            kind = key[0]
            if kind == "plane" and key[1] in self.view.datums:
                index = key[1]
            # Space toggles visibility while leaving the sketch selected.
            elif kind == "sketch" and key[1] in sketches.visible and key[1] not in sketches.hidden_by_body:
                index = key[1]
            elif kind == "geometry" and key[1] in self.view.geometry_layer.actors:
                index = key[1]
            elif key in indices:
                index = indices[key]
            else:
                continue
            item = PartPick(kind, index, key, side, *sketch_ref)
            picks[item.identity] = item
        if picks:
            self._apply(picks)

    def _apply(self, picks):
        # The viewport only knows solid geometry. Don't let its single
        # selection signal replace the mixed selection during this update.
        w = self.window
        solids = [Selection(self.view.generation, p.kind, p.index) for p in picks.values()
                  if p.kind not in ("sketch", "plane", "geometry")]
        syncing, w._syncing = w._syncing, True
        try:
            accepted = self.view.select_many(solids)
        finally:
            w._syncing = syncing
        if accepted:
            self._sync(picks)

    def from_view(self):
        """Also accept programmatic viewport.select() and support picks."""
        self._sync({(s.kind, s.index): self._item(s.kind, s.index) for s in self.view.selections})

    def profile(self):
        w = self.window
        picks = self.items
        ids = [p.index for p in picks if p.kind == "sketch"]
        if not picks and w.selected_key and w.selected_key[0] == "sketch":
            ids.append(w.selected_key[1])
        ids = [sid for sid in ids if w.history.document.sketch(sid).get("body_id", 0) == w.active_body_id]
        return ids[0] if len(ids) == 1 else None

    def _label(self):
        if not self._picks:
            return "No selection"
        if len(self._picks) == 1:
            pick = next(iter(self._picks.values()))
            kind, index = pick.kind, pick.index
            if kind == "geometry" and pick.side:
                from .geometryview import subpart_label
                value = self.view.geometry_layer.values.get(index)
                return self.window.items[kind, index].text(0) + " · " + subpart_label(pick.side, value)
            if kind in ("plane", "sketch", "geometry"):
                return self.window.items[kind, index].text(0)
            if kind == "point":
                return self.window.point_label(index)
            return f"{kind.title()} {index + 1}"
        counts = Counter(p.kind for p in self._picks.values())
        labels = [f"{len(self._picks)} selected"]
        for kind, count in counts.items():
            suffix = "" if count == 1 else "es" if kind == "sketch" else "s"
            labels.append(f"{count} {kind.title()}{suffix}")
        return " · ".join(labels)

    def _sync(self, picks):
        w = self.window
        self._picks = picks
        self._generation = self.view.generation
        rows = [(p.kind, p.index) for p in picks.values()]
        single = rows[0] if len(rows) == 1 else None
        w.selected_key = single if single and single[0] in ("plane", "sketch", "geometry") else None
        w.sketch_display.select_picks({i for kind, i in rows if kind == "sketch"}, single is not None)
        if getattr(self.view, "geometry_layer", None):
            geometry = [p for p in picks.values() if p.kind == "geometry"]
            self.view.geometry_layer.highlight((p.index for p in geometry if not p.side),
                                               ((p.index, p.side) for p in geometry if p.side))
        supports = []
        reason = ""
        for p in picks.values():
            kind, index = p.kind, p.index
            if kind == "plane":
                supports.append({"plane": index})
                w.highlight_plane(index)
            elif kind == "geometry":
                if p.side and p.side[0] != "face":
                    continue
                from .geohistory import plane_frame
                try:
                    plane_frame(self.view.geometry_layer.values, {"geometry": index})
                except ValueError as exc:
                    reason = str(exc)
                else:
                    supports.append({"geometry": index})
            elif kind == "face":
                face = self.view.snapshot["faces"][index]
                reason = support_error(self.view.snapshot, face)
                if not reason:
                    supports.append({"feature": face["feature"], "role": face["role"]})
        w.selected_support = supports[0] if len(supports) == 1 else None
        w.part_tree.link_rows(w.preselection.owner(key) for key in rows)
        w.selection_label.setText(self._label())
        if w.state == "AwaitSupport":
            if w.selected_support:
                w._open_sketch(w.selected_support)
                return
            if reason:
                w.statusBar().showMessage(reason)
                return
        w._prompt()
