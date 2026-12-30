"""Capture a viewport or rectangular region without touching the live camera or actors."""
import json

import numpy as np
from PySide6.QtCore import QEventLoop, QRect, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QMessageBox, QRubberBand, QWidget)

from .capture import fingerprint, store
from .capture_render import render_view
from .image_dialogs import pool


class Region(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setGeometry(parent.rect())
        self.band = QRubberBand(QRubberBand.Rectangle, self)
        self.setCursor(Qt.CrossCursor)
        self.loop = QEventLoop()
        self.start = self.crop = None

    def choose(self):
        self.show()
        self.setFocus(Qt.OtherFocusReason)
        self.loop.exec()
        self.hide()
        self.deleteLater()
        return self.crop

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.loop.quit()

    def hideEvent(self, event):
        self.loop.quit()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            self.loop.quit()
            return
        self.start = event.pos()
        self.band.setGeometry(QRect(self.start, self.start))
        self.band.show()

    def mouseMoveEvent(self, event):
        if self.start is not None:
            self.band.setGeometry(QRect(self.start, event.pos()).normalized().intersected(self.rect()))

    def mouseReleaseEvent(self, event):
        rect = self.band.geometry()
        if min(rect.width(), rect.height()) >= 8:
            self.crop = [rect.x()/self.width(), rect.y()/self.height(),
                         (rect.right()+1)/self.width(), (rect.bottom()+1)/self.height()]
        self.loop.quit()


def settings_for(host, owner):
    from ..fileui import _capture_view
    w = host.w
    view = w.viewport
    s = dict(width=view.width(), height=view.height(), style=view.render_style)
    if hasattr(owner, "cases"):
        scene = w.active_simulation.scene
        c = scene.controls
        cam = view.camera
        s.update(mode=scene.mode, case=owner.active_id, mesh=scene.mesh_id,
                 camera=dict(position=list(cam.position), focal_point=list(cam.focal_point),
                             up=list(cam.up), parallel_scale=cam.parallel_scale),
                 annotations=c.show_setup.isChecked(), labels=c.labels.isChecked())
        if scene.plane is not None:
            s["plane"] = np.asarray(scene.plane).tolist()
        if scene.mode == "results":
            cases = [uid for uid, result in owner.results.items() if any(result is r for r in scene.results)]
            active = scene.results[scene.result_index]
            uid = next(uid for uid, r in owner.results.items() if r is active)
            s.update(case=uid, field=c.field.currentText(), scale=owner.view.get("scale"),
                     edges=c.edges.isChecked(), compare=[i for i in cases if i != uid])
        if scene.mode == "mesh":
            s["mesh"] = next(spec["id"] for spec in owner.specs
                             if owner.generated_mesh(spec["id"]) is scene.current_mesh
                             and (not scene.mesh_id or spec["id"] == scene.mesh_id))
        elif s["case"]:
            s["mesh"] = next(item["mesh_id"] for item in owner.cases if item["id"] == s["case"])
    else:
        fields = _capture_view(w)
        if "camera" in fields:
            s.update(mode="product", camera=fields["camera"])
        else:
            s.update(mode="part", hidden_bodies=fields["hidden_bodies"],
                     hidden_geometry=fields.get("hidden_geometry", []),
                     camera={k: fields[k] for k in ("position", "up", "focal_point", "parallel_scale")})
    return s


class Settings(QDialog):
    def __init__(self, host, owner, page, previous):
        super().__init__(host.w)
        self.setWindowTitle("Capture View")
        self.host = host
        self.current = settings_for(host, owner)
        self.original = previous
        self.crop = None
        layout = QFormLayout(self)
        self.name = QLineEdit(previous.name if previous else "View " + str(len(host.document(owner).reports.captures)+1))
        layout.addRow("Name", self.name)
        self.keep = QCheckBox("Use saved viewpoint and settings")
        if previous:
            self.keep.setChecked(True)
            layout.addRow(self.keep)
            saved = json.loads(previous.settings)
            summary = QLabel(f"{saved['mode'].title()} · {saved['width']} × {saved['height']} px")
            summary.setTextFormat(Qt.PlainText)
            layout.addRow("Saved view", summary)
        self.fields = QWidget()
        form = QFormLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.keep.toggled.connect(self.fields.setHidden)
        self.fields.setHidden(self.keep.isChecked())
        layout.addRow(self.fields)
        s = self.current
        form.addRow("View", QLabel(s["mode"].title() + (" · " + s["field"] if "field" in s else "")))
        self.step = QComboBox()
        if s["mode"] == "part":
            self.step.addItem("Latest")
            for f in owner.document.features:
                self.step.addItem("After Feature · " + f["name"], f["id"])
            form.addRow("History", self.step)
        self.resolution = QComboBox()
        for scale in (1, 2, 4):
            self.resolution.addItem(f"{scale}×   {s['width']*scale} × {s['height']*scale} px", scale)
        self.resolution.setCurrentIndex(1)
        form.addRow("Resolution", self.resolution)
        self.background = QComboBox()
        self.background.addItems(["White", "Transparent", "Dark"])
        form.addRow("Background", self.background)
        self.flags = {}
        for key, title, modes in (
                ("axes", "Coordinate System", ()), ("legend", "Color Bar", ("results",)),
                ("edges", "Mesh", ("results",)), ("annotations", "Show Setup", ("setup", "results", "mesh")),
                ("labels", "Labels", ("setup", "mesh", "results"))):
            if not modes or s["mode"] in modes:
                control = self.flags[key] = QCheckBox(title)
                control.setChecked(s.get(key, key == "legend"))
                form.addRow(control)
        self.area = QComboBox()
        self.area.addItems(["Full View", "Select Rectangle…"])
        form.addRow("Area", self.area)
        self.target = QComboBox()
        self.target.addItem("Tree Only")
        for p in host.editors(owner):
            self.target.addItem(p.original.name, p.page_key)
            if p is page:
                self.target.setCurrentIndex(self.target.count()-1)
        layout.addRow("Insert into", self.target)
        actions = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addRow(actions)

    def settings(self):
        if self.keep.isChecked():
            return json.loads(self.original.settings)
        s = self.current.copy()
        scale = self.resolution.currentData()
        s.update(width=s["width"]*scale, height=s["height"]*scale, background=self.background.currentText())
        s.update({name: ctrl.isChecked() for name, ctrl in self.flags.items()})
        if self.step.currentData() is not None:
            s["feature"] = self.step.currentData()
        if self.area.currentIndex():
            w = self.host.w
            w._set_busy(True)
            w.statusBar().showMessage("Drag over the view. Esc cancels.")
            try:
                s["crop"] = Region(w.viewport).choose()
                if not s["crop"]:
                    return
            finally:
                w._set_busy(False)
        return s


def _render(host, owner, uid, name, settings, done):
    w, ws = host.w, host.workspace(owner)
    before = fingerprint(owner, settings, ws)

    def submit(snapshot=None):
        # Only the immutable display inputs are read off-thread. Changes are committed on the GUI thread.
        w._set_busy(True)
        w.statusBar().showMessage("Rendering Capture View…")
        future = pool.submit(render_view, owner, settings, ws, snapshot)
        timer = QTimer(w, interval=40)

        def finish():
            if not future.done():
                return
            timer.stop()
            timer.deleteLater()
            w._set_busy(False)
            try:
                image, clipped = future.result()
                if host.workspace(owner) is not ws or before != fingerprint(owner, settings, ws):
                    raise ValueError("Capture inputs changed. Try again.")
                if host.update.running and host.update.stopped:
                    return done("Stopped.")
                library = host.document(owner).reports.copy()
                protected = {u.asset for p in host.editors(owner) for u in p.draft().usages}
                view = store(library, name, settings, before, image, uid, protected=protected)
                if not host.commit(owner, library, "Capture View", [view.uid]):
                    raise ValueError("Unable to store this view.")
                w.statusBar().showMessage("Capture View · Model extends outside the frame." if clipped
                                          else "Capture View saved.", 8000)
            except Exception as exc:
                return done(str(exc) or "Unable to render the saved view.")
            done(None)

        timer.timeout.connect(finish)
        timer.start()

    if settings.get("feature") is not None:
        draft = owner.document.through_feature(settings["feature"])
        w._evaluate(draft, submit, "Evaluating the selected history step…", on_error=done)
    else:
        submit()


def recapture(host, owner, uid, done):
    try:
        view = host.document(owner).reports.captures[uid]
        _render(host, owner, uid, view.name, json.loads(view.settings), done)
    except (KeyError, IndexError, ValueError, StopIteration, AttributeError, TypeError) as exc:
        done(str(exc) or "Check the capture source.")


def create(host, owner, page, uid):
    from .library import unique_id
    previous = host.document(owner).reports.captures.get(uid)
    uid = uid or unique_id()
    try:
        dialog = Settings(host, owner, page, previous)
        try:
            if not dialog.exec():
                if page:
                    host.activate(page.page_key)
                return
            name = dialog.name.text()
            target = host.pages.get(dialog.target.currentData())
            settings = dialog.settings()
        finally:
            dialog.deleteLater()
        if not settings:
            return

        def complete(error):
            if error:
                QMessageBox.warning(host.w, "Capture View", str(error))
            elif target and target.page_key in host.pages:
                host.activate(target.page_key)
                target.insert_reference(uid, kind="capture")

        _render(host, owner, uid, name, settings, complete)
    except (AttributeError, KeyError, ValueError, IndexError, StopIteration, TypeError) as exc:
        QMessageBox.warning(host.w, "Capture View", str(exc) or "Choose an up-to-date model or simulation view.")
