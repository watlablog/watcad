"""Transient Part Design state for editing the boundaries of an existing solid."""

from collections import Counter

from .dressup import candidate, selected_edges, sized_edges
from .dressuppanel import DressUpOverlay, DressUpPanel
from .external import topology_key


def _initial_targets(snapshot, feature, picks):
    """Keep explicit seeds in click order. Derived edges are resolved together later."""
    skipped = Counter()
    for pick in picks:
        if pick.kind not in ("face", "edge"):
            skipped[pick.kind] += 1
            continue
        if pick.key is not None and pick.key[1] != feature["body_id"]:
            skipped["outside target body"] += 1
            continue
        try:
            feature["targets"].append(candidate(snapshot, feature, pick.kind, pick.index, pick.side))
        except ValueError as exc:
            skipped[str(exc)] += 1
    if not skipped:
        return ""
    details = []
    for reason, count in skipped.items():
        if reason in ("point", "sketch", "plane", "outside target body"):
            suffix = "" if count == 1 or reason == "outside target body" else "es" if reason == "sketch" else "s"
            details.append(f"{count} {reason}{suffix}")
        else:
            details.append(f"{count} × {reason}" if count > 1 else reason)
    total = skipped.total()
    return f"{total} {'object' if total == 1 else 'objects'} skipped · " + ", ".join(details)


class DressUpCommand:
    def __init__(self, window):
        self.window = window
        self.view = window.viewport
        self.ready = False

    def start(self, kind, identifier, *, pasted=None):
        w = self.window
        draft = w.draft_document = w.history.draft() if pasted is None else pasted
        skipped = ""
        if identifier is None:
            self.feature = draft.add_dress_up(kind, body_id=w.active_body_id)
            # Capture the actual topology while this selection's display
            # generation is still active. Opening the tool can rebuild it.
            skipped = _initial_targets(self.view.snapshot, self.feature, w.part_selection.items)
        else:
            self.feature = next(f for f in draft.features if f["id"] == identifier)
            if pasted is not None and not self.feature["targets"]:
                skipped = _initial_targets(self.view.snapshot, self.feature, w.part_selection.items)
        w._reveal_target(self.feature)
        self.view.select(None)
        w._saved_mode = self.view.mode
        if self.view.mode == "point":
            w._selection_mode("all")
        w.mode_combo.model().item(w.mode_combo.findData("point")).setEnabled(False)
        w.state = "DressUpDefinition"
        self.panel = w.panel = DressUpPanel(self.feature, w, skipped=skipped if self.feature["targets"] else "")
        self.overlay = DressUpOverlay(w)
        # Clearing the old selection above can synchronously request a
        # prompt. Publish the command only once its panel and guides exist.
        w.dressup_command = self
        self.panel.evaluate_requested.connect(w.evaluate_feature)
        self.panel.cancel_requested.connect(w.cancel_command)
        self.panel.parameters_changed.connect(self.refresh)
        self.panel.solution_chosen.connect(self.preview_solution)
        w._place_panel(self.panel)
        w._set_busy(False)
        if identifier is not None:
            # The selected edges have already disappeared in the finished
            # model. Pick on the input solid, then validate all later steps.
            w._evaluate(draft.before_feature(identifier), self._prepared, "Preparing selectable geometry…")
        else:
            self._prepared(w._work_snapshot())
            if skipped and not self.feature["targets"]:
                self.show_error(skipped)

    def _prepared(self, snapshot):
        self.window.reference_snapshot = snapshot
        self.ready = True
        self.refresh()

    def close(self):
        w = self.window
        self.ready = False
        w.preselection.clear()
        self.overlay.close()
        w.reference_snapshot = None
        w.mode_combo.model().item(w.mode_combo.findData("point")).setEnabled(True)

    def prompt(self):
        if self.window.preview_active:
            return "Preview ready. Choose OK to commit or Exit Preview to edit the selection."
        if self.panel.error.text():
            return self.panel.error.text()
        if not self.feature["targets"]:
            return "Select edges or faces in the target body. A face includes all hole rims."
        suffix = "Click an arrow to reverse one edge." if self.panel.chamfer else "Set the radius."
        return f"Click an edge or face to add or remove it. {suffix} Choose Preview or OK."

    def pick(self, x, y):
        # All uses the current display style and ignores point and sketch
        # candidates. Explicit Edge and Face still reach hidden boundaries.
        mode = self.view.mode
        hit = None
        if mode != "face":
            hit = self.view.pick(x, y, "edge", automatic=mode == "all")
        if hit is None and (mode == "face" or mode == "all" and self.view.render_style != "wireframe"):
            hit = self.view.pick(x, y, "face")
        if hit:
            return hit.kind, hit.index

    def hover(self, key):
        try:
            target = candidate(self.view.snapshot, self.feature, *key)
        except ValueError as error:
            return str(error), ""
        selected = any(t["key"] == target["key"] for t in self.feature["targets"])
        verb = "remove" if selected else "add"
        noun = "this edge" if key[0] == "edge" else "this face and all its boundaries"
        return "", f"Click to {verb} {noun}."

    def toggle(self, key, side=None):
        targets = self.feature["targets"]
        identity = topology_key(self.view.snapshot, *key)
        for target in targets:
            if target["key"] == identity:
                targets.remove(target)
                break
        else:
            try:
                targets.append(candidate(self.view.snapshot, self.feature, *key, side=side))
            except ValueError as error:
                if targets:
                    self.window.statusBar().showMessage(str(error))
                else:
                    self.show_error(str(error))
                return
        self.refresh()

    def visibility_changed(self):
        """Only rebind the viewport guides, retaining the targets and any preview."""
        w = self.window
        if not self.ready or w.preview_active:
            return
        edges = []
        if self.feature["targets"] and self.feature["body_id"] not in w.manager.active.display_hidden:
            try:
                edges = sized_edges(selected_edges(w.visible_snapshot, self.feature), self.feature)
            except ValueError:
                pass  # Invalid inputs are reported by refresh when the selection changes.
        self.overlay.refresh(edges)

    def refresh(self, *, keep_solutions=False):
        w = self.window
        if w.busy or not self.ready:
            return
        w._feature_preview = None
        if not keep_solutions:
            self.panel.set_solutions()
        w.rebuild_warning.display(None)
        w.preselection.clear()
        self.panel.set_preview(False)
        if (w.preview_active or w.manager.active.source_snapshot is not w.reference_snapshot
                or w.manager.active.display_hidden != w._display_hidden(w.reference_snapshot)):
            w.preview_active = False
            w._show_snapshot(w.reference_snapshot)
            w.sketch_display.refresh()
        hidden = self.feature["body_id"] in w.manager.active.display_hidden
        inputs = w.reference_snapshot if hidden else w.visible_snapshot
        edges, error = [], ""
        try:
            if self.feature["targets"]:
                edges = selected_edges(inputs, self.feature)
                edges = sized_edges(edges, self.feature)
            used = {e["key"] for e in edges}
            self.feature["flipped"] = [k for k in self.feature["flipped"] if k in used]
        except ValueError as exc:
            error = str(exc)
        self.panel.refresh(inputs, edges, error)
        self.overlay.refresh([] if hidden else edges)
        w.selection_label.setText(f"{len(edges)} edge" + ("" if len(edges) == 1 else "s"))
        w._prompt()

    def show_error(self, message):
        self.refresh()
        diagnostic = getattr(message, "diagnostic", None)
        if diagnostic and diagnostic.feature_id == self.feature["id"]:
            self.overlay.failed = self.overlay.edges.keys() & set(diagnostic.edge_keys)
            self.overlay.update()
            if message.options:
                self.panel.set_solutions(message.options)
                self.window._place_panel(self.panel)
                self.window.statusBar().showMessage("Choose a solution to preview, edit the values or cancel.")
                return
        self.panel.error.setText(message)
        self.panel.adjustSize()
        self.window.statusBar().showMessage(message)

    def preview_solution(self):
        self.refresh(keep_solutions=True)
        self.evaluate(False)

    def evaluate(self, commit):
        w = self.window
        if w.busy or not self.ready or not self.panel.ok.isEnabled():
            return
        if w.preview_active and not commit:
            self.refresh(keep_solutions=True)
            return
        document = w.draft_document.clone()

        def show_preview(snapshot):
            self.overlay.clear()
            w.preview_active = True
            self.panel.error.clear()
            self.panel.set_preview(True)
            w._show_snapshot(snapshot)
            w.sketch_display.refresh()
            w._highlight_rows([("feature", self.feature["id"])])
            w._prompt()

        w._evaluate_solid_feature(document, self.feature["name"], commit, show_preview)
