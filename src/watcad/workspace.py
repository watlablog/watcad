"""Document lifetime and the view state that belongs to each open Part."""

from dataclasses import dataclass
from html import escape
from itertools import count
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer, Qt

from .cadview import CADViewport
from .chrome import SpecificationTree
from .partselection import PartSelection
from .parttree import PartTree
from .measureview import MeasureLayer
from .preselection import Preselection
from .saveplan import DocumentGraph
from .sketchdisplay import SketchDisplay


@dataclass
class WorkspaceSettings:
    # The first successful open seeds this once, even across Close All.
    style: str | None = None
    tree_visible: bool = True
    selection_mode: str = "all"


@dataclass(frozen=True)
class DocumentInfo:
    """A title snapshot, independent of the workspace's combined close state."""
    kind: str
    name: str
    path: Path | None
    dirty: bool

    @classmethod
    def design(cls, history, *, pending=False):
        kind = "Product" if hasattr(history.document, "nodes") else "Part"
        path = history.session.path
        name = path.name if path else f"{history.document.name}.wat{kind}"
        return cls(kind, name, path, history.dirty or pending)

    @property
    def label(self):
        return self.name + ("*" if self.dirty else "")

    @property
    def state(self):
        return "Modified" if self.dirty else ("Saved" if self.path else "New")

    def tooltip(self, related):
        lines = [f"{self.name}  ·  {self.kind}", str(self.path or "Not yet saved"), self.state]
        for relation, name, state in related:
            lines.append(f"{relation}  ·  {name}  ·  {state}")
        return "<qt>" + "<br>".join(escape(line) for line in lines) + "</qt>"


class DocumentWorkspace(QObject):
    """One fixed viewport, overlay tree, selection and history per open document."""

    def __init__(self, window, key, history):
        view = CADViewport(window.workspace.area.viewport())
        super().__init__(view)
        self.window = window
        self.key = key
        self.history = history
        self.viewport = view
        # The PyVista drop handler would add arbitrary meshes outside History.
        view.setAcceptDrops(False)
        view.interactor.setAcceptDrops(False)
        self.tree = self.tree_class(view)
        self.tree.setVisible(window.settings.tree_visible)
        self.items = {}
        self.selected_key = self.selected_support = None
        self.source_snapshot = self.visible_snapshot = None
        self.display_hidden = set()
        self.work_parent = None
        self.selection_text = "No selection"
        self.notice = (None, False, False)
        self.dialogs = []
        self.simulation = None

    tree_class = SpecificationTree

    def _active(self, callback):
        def deliver(*args):
            if self.window.active_key == self.key:
                callback(*args)
        return deliver

    @property
    def name(self):
        path = self.history.session.path
        return path.name if path else self.history.document.name

    @property
    def analysis(self):
        return self.simulation or getattr(self, "motion", None)

    @property
    def pending_scripts(self):
        scripts = vars(self.window).get("scripts")
        if not scripts:
            return ()
        owners = (self.history, self.analysis.doc) if self.analysis else (self.history,)
        reports = vars(self.window).get("reports")
        drafts = tuple(e.owner for e in reports.pending(*owners)) if reports else ()
        return drafts + tuple(e.binding.owner for e in scripts.pending(*owners))

    @property
    def dirty(self):
        return (self.history.dirty or bool(self.analysis and self.analysis.doc.dirty)
                or bool(self.pending_scripts))

    @property
    def active_document(self):
        if self.analysis and self.analysis.active:
            return self.analysis.doc
        return self.history

    @property
    def display_tree(self):
        if self.simulation and self.simulation.active:
            return self.simulation.tree
        return self.tree

    @property
    def active_info(self):
        pending = any(owner is self.active_document for owner in self.pending_scripts)
        if self.active_document is self.history:
            return DocumentInfo.design(self.history, pending=pending)
        doc = self.analysis.doc
        return DocumentInfo("Simulation", self.analysis.name, doc.path, doc.dirty or pending)

    @property
    def label(self):
        return self.active_info.label

    @property
    def close_label(self):
        if self.analysis and not self.analysis.missing:
            return f"{DocumentInfo.design(self.history).name} / {self.analysis.name}"
        return self.active_info.name

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self, self.layout_tree)
        return False

    def layout_tree(self):
        width, height = self.viewport.width(), self.viewport.height()
        if self.simulation and self.simulation.active:
            self.simulation.layout()
            return
        self.tree.setGeometry(12, 12, max(1, min(width - 24, 290, max(170, int(width * .3)))),
                              max(1, height - 24))
        self.tree.raise_()
        self.tree.schedule_mask()


class PartWorkspace(DocumentWorkspace):
    def bind(self):
        """Set up controllers once, after this workspace becomes current."""
        w, view = self.window, self.viewport
        view.installEventFilter(w)
        from .geometryview import GeometryLayer
        self.sketch_display = SketchDisplay(w)
        view.geometry_layer = GeometryLayer(view)
        self.part_tree = PartTree(w)
        self.part_selection = PartSelection(w)
        self.preselection = view.preselection = Preselection(w)
        self.measure_layer = view.measure_layer = MeasureLayer(self)
        self.tree.itemClicked.connect(self._active(self._measure_tree_pick))
        self.tree.currentItemChanged.connect(self._active(w._tree_selected))
        self.tree.itemDoubleClicked.connect(self._active(w._edit_item))
        view.selection_changed.connect(self._active(w._selection_changed))
        view.plane_selected.connect(self._active(w._plane_selected))
        view.sketch_pointer.connect(self._active(w._sketch_pointer))
        view.navigation_changed.connect(self._active(w._navigation_changed))
        view.navigation_mode_changed.connect(self._active(w._navigation_hint))
        view.standard_view_changed.connect(self._active(w._sync_standard_view))
        view.render_style_changed.connect(self._active(w.set_render_style))
        view.context_clicked.connect(self._active(lambda *args: None if w.active_simulation else w.appearance.context_menu(*args)))
        view.installEventFilter(self)

    def _measure_tree_pick(self, item, column):
        if self.window.measure_command:
            self.window.measure_command.tree_pick(item)
        elif self.window.pattern_command and not self.window.busy:
            self.window.pattern_command.choose(item.data(0, Qt.ItemDataRole.UserRole))
        elif self.window.geometry_command and not self.window.busy:
            self.window.geometry_command.pick(item.data(0, Qt.ItemDataRole.UserRole))

    @property
    def active_body_id(self):
        return self.history.active_body_id

    @property
    def hidden_bodies(self):
        return self.history.hidden_bodies

    def suspend(self):
        w = self.window
        self.viewport.cancel_navigation()
        self.preselection.clear()
        if self.part_tree.refresh_timer.isActive():
            self.part_tree.refresh_timer.stop()
            self.part_tree.sync_selection()
        self.selection_text = w.selection_label.text()
        bar = w.rebuild_warning
        self.notice = bar.diagnostic, bar.error, not bar.isHidden()

    def dispose(self):
        self.part_tree.refresh_timer.stop()
        if self.simulation:
            self.simulation.dispose()
        for dialog in tuple(self.dialogs):
            dialog.close()
        self.viewport.removeEventFilter(self.window)
        self.viewport.dispose()
        self.viewport.deleteLater()


class DocumentManager:
    """Runtime handles survive Save As and distinguish copies with identical file IDs."""

    def __init__(self, window):
        self.window = window
        self.documents = {}
        self.active = None
        self._ids = count(1)
        self._recent = []

    @property
    def active_document(self):
        return self.active.active_document if self.active else None

    def next_name(self):
        names = {part.history.document.name for part in self.documents.values()}
        return next(f"Part{i}" for i in count(1) if f"Part{i}" not in names)

    def retain_geometry(self):
        """Pin each open Part, its Boolean work view and adjacent history steps."""
        snapshots = []
        for part in self.documents.values():
            history = part.history
            if not isinstance(part, PartWorkspace):
                snapshots.extend(s for _, s, _ in part.parts.values())
                continue
            snapshots.append(history.snapshot)
            if part.work_parent:
                snapshots.append(part.work_parent[2])
            for stack in (history.undo_stack, history.redo_stack):
                if stack:
                    snapshots.append(stack[-1][1])
        self.window.kernel.retain_measures(snapshots)

    def add(self, history, catalog=None):
        w = self.window
        key = next(self._ids)
        if catalog is None:
            part = PartWorkspace(w, key, history)
        else:
            from .productworkspace import ProductWorkspace
            part = ProductWorkspace(w, key, history, catalog)
        if self.active:
            self.active.suspend()
        self.documents[key] = self.active = part
        self._recent.append(key)
        part.bind()
        w.workspace.add_document(key, part.viewport, part.label, str(history.session.path or part.name))
        w.workspace.activate(key)
        return part

    def activate(self, key):
        part = self.documents[key]
        if part is not self.active:
            if self.active:
                self.active.suspend()
            self.active = part
            self._recent.remove(key)
            self._recent.append(key)
        self.window.workspace.activate(key)
        return part

    def remove(self, keys):
        keys = set(keys)
        if self.active and self.active.key in keys:
            self.active.suspend()
            self.active = None
        for key in keys:
            part = self.documents.pop(key)
            self._recent.remove(key)
            self.window.workspace.remove_document(key)
            part.dispose()
        self.retain_geometry()
        return self._recent[-1] if self._recent else None

    def update_titles(self):
        w = self.window
        # Project the same links as Save Management without reading files,
        # capturing cameras or refreshing applied generations.
        graph = DocumentGraph.collect(self.documents.values(), lambda ws: None)
        for key, document in graph.entries.items():
            if document.tab is None:
                continue
            ws = self.documents[document.tab]
            if document.source is not ws.active_document:
                continue
            related = []
            for direction, connections in (("References", graph.children), ("Referenced by", graph.parents)):
                for other_key in connections.get(key, ()):
                    other = graph.entries[other_key]
                    state = ("Missing" if other.source is None else "Modified" if other.dirty
                             else "Saved" if other.path else "New")
                    related.append((direction, other.name, state))
            info = ws.active_info
            w.workspace.set_title(ws.key, info.label, info.tooltip(related),
                                  related_dirty=any(state == "Modified" for _, _, state in related))
        info = self.active.active_info if self.active else None
        w.setWindowTitle(f"WATCAD — {info.name}{' *' if info.dirty else ''}" if info else "WATCAD")
