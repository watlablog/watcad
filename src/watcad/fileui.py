"""File commands for the single-document workbench."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QMessageBox

from .partfile import save_candidate
from .session import mark_saved
from .storage import inspect_path


PART_FILTER = "WATCAD Part (*.watPart *.watpart *.WATPART)"
BUTTON = QMessageBox.StandardButton


def _capture_view(w):
    viewport = w.viewport
    camera = viewport.camera
    return {
        "active_body": w.active_body_id,
        "hidden_bodies": sorted(w.hidden_bodies),
        "visible_sketches": sorted(i for i, visible in w.sketch_display.visible.items() if visible),
        "position": list(camera.position),
        "focal_point": list(camera.focal_point),
        "up": list(camera.up),
        "parallel_scale": camera.parallel_scale,
        "rotation_center": viewport.rotation_center.tolist(),
        "style": viewport.render_style,
    }


def _restore_view(w, view):
    viewport = w.viewport
    viewport.set_render_style(view["style"])
    viewport.camera_position = (view["position"], view["focal_point"], view["up"])
    viewport.camera.parallel_projection = True
    viewport.camera.parallel_scale = view["parallel_scale"]
    viewport.rotation_center = np.array(view["rotation_center"], float)
    viewport.redraw()


def _save_path(path, current):
    if path.suffix.lower() != ".watpart":
        path = path.with_name(path.name + ".watPart")
    if current is not None:
        if path == current:
            return current
        # A case-insensitive spelling of the current directory entry is Save.
        # Distinct hard links are separate destinations for atomic replacement.
        if (not path.is_symlink() and path.exists() and current.exists()
                and path.samefile(current) and path.stat().st_nlink == 1):
            return current
    # On a case-sensitive volume keep an existing mixed-case destination
    # intact. Normalize the suffix for new files.
    return path if path.exists() else path.with_suffix(".watPart")


class PartFiles:
    """Keep file I/O and native modeling off the Qt thread.

    Opening a file builds a complete candidate history in the modeling process.
    Saving holds the current history still until the I/O thread finishes.
    """

    def __init__(self, window):
        self.window = window
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="PartFile")
        self.pending = None
        self.action = None

    @property
    def active(self):
        return self.action is not None

    def before_leaving(self, resume):
        """Allow the caller to continue now, or resume only after a successful save."""
        if self.active:
            return False
        choice = self.window.confirm_discard()
        if choice == BUTTON.Save:
            self.save(after=resume)
            return False
        return bool(choice)

    def confirm_discard(self):
        w = self.window
        if w.state == "AwaitSupport":
            w.cancel_command()
        if w.panel is not None:
            answer = QMessageBox.question(w, "Unfinished edit",
                                          "Discard the current edit? Only completed edits can be saved.",
                                          BUTTON.Discard | BUTTON.Cancel, BUTTON.Cancel)
            if answer != BUTTON.Discard:
                return False
            w.cancel_command()
        if not w.history or not w.history.dirty:
            return True
        answer = QMessageBox.question(w, "Unsaved changes", "Save changes to the current part?",
                                      BUTTON.Save | BUTTON.Discard | BUTTON.Cancel, BUTTON.Save)
        return answer if answer == BUTTON.Save else answer == BUTTON.Discard

    def _begin(self, action, text):
        w = self.window
        w.viewport.cancel_navigation()
        self.action = action
        w._set_busy(True)
        w.statusBar().showMessage(text)

    def _finish(self, text=""):
        self.action = None
        w = self.window
        w._set_busy(False)
        w._prompt()
        if text:
            w.statusBar().showMessage(text, 5000)

    def _error(self, error):
        w = self.window
        text = f"{self.action or 'File operation'} failed. {error}"
        self._finish(text)
        w.rebuild_warning.display(text, error=True, reopen=True)

    def _run(self, callback, operation, *args):
        self.pending = self.pool.submit(operation, *args), callback

    def poll(self):
        if self.pending is None:
            return
        future, callback = self.pending
        if future.done():
            self.pending = None
            try:
                result = future.result()
            except Exception as error:
                self._error(error)
                return
            callback(result)

    def _ready(self):
        w = self.window
        return w.history is not None and w.state == "Idle" and not w.busy and w.panel is None

    def open(self):
        if not self._ready():
            return
        current = self.window.history.session.path
        name, _ = QFileDialog.getOpenFileName(self.window, "Open Part", str(current.parent) if current else "",
                                              PART_FILTER + ";;All files (*)")
        if not name:
            return
        path = Path(name)
        if self.before_leaving(lambda: self._load(path)):
            self._load(path)

    def _load(self, path):
        w = self.window
        self._begin("Open", f"Opening {path.name} and rebuilding features…")

        def completed(result, error):
            if error or result is None:
                self._error(error or "The part could not be rebuilt.")
                return
            history, view = result
            w.items = {}
            w.history = history
            w.part_selection.forget()
            w._selection_mode("all")
            w.sketch_display.restore_visibility(view["visible_sketches"])
            w.rebuild_warning.display(None)
            w._show_document()
            _restore_view(w, view)
            self._finish(f"Opened {path.name}")

        w.kernel.open_part(path, completed)

    def save(self, *, save_as=False, after=None):
        if not self._ready():
            return
        w = self.window
        history = w.history
        current = history.session.path
        path = current
        if save_as or not current:
            suggested = current or Path(history.document.name + ".watPart")
            name, _ = QFileDialog.getSaveFileName(
                w, "Save Part As", str(suggested), PART_FILTER,
                options=QFileDialog.Option.DontConfirmOverwrite)
            if not name:
                return
            try:
                path = _save_path(Path(name), current)
            except (OSError, ValueError) as error:
                self._error(error)
                return
        self._begin("Save", f"Saving {path.name}…")
        view = _capture_view(w)

        def saved(result):
            record, stamp = result
            mark_saved(history, path, record, stamp)
            w.items["part", None].setText(0, history.document.name)
            w.tree.schedule_mask()
            w.update_title()
            if w.rebuild_warning.error:
                diagnostics = history.snapshot.get("rebuild_diagnostics", {})
                w.rebuild_warning.display(diagnostics[max(diagnostics)] if diagnostics else None)
            self._finish(f"Saved {path.name}")
            if after:
                after()

        def write(expected):
            if path != current and expected is not None and not self.confirm_replace(path):
                self._finish()
                return
            self._run(saved, save_candidate, history, path, view, expected)

        if path == current:
            write(history.session.stamp)
        else:
            self._run(write, inspect_path, path)

    def confirm_replace(self, path):
        box = QMessageBox(self.window)
        box.setWindowTitle("Replace Part")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Replace “{path.name}” with an independent part?")
        box.setInformativeText("The existing part will be lost. Products and analyses that reference "
                               "its document ID will no longer find it here.")
        replace = box.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(BUTTON.Cancel))
        box.exec()
        return box.clickedButton() is replace
