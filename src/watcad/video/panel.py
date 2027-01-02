"""Small modeless editor. A path is committed only on OK or a confirmed export."""
from dataclasses import replace
from pathlib import Path
from time import monotonic
from uuid import uuid4

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QSlider, QSpinBox,
    QTabBar, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .model import CameraPath, CODECS, FPS, Keyframe, TRANSITIONS
from .recording import Recording, make_timeline
from .tree import status

SIZES = ((1280, 720), (1920, 1080), (3840, 2160))
AXES = {"X": (1., 0., 0.), "Y": (0., 1., 0.), "Z": (0., 0., 1.)}


def _combo(items):
    combo = QComboBox()
    combo.addItems(items)
    return combo


def _real(lo, hi, default, suffix="", decimals=3):
    box = QDoubleSpinBox()
    box.setDecimals(decimals)
    box.setRange(lo, hi)
    box.setValue(default)
    box.setSuffix(suffix)
    box.setKeyboardTracking(False)
    return box


def _row(*widgets):
    row = QHBoxLayout()
    row.setSpacing(4)
    for item in widgets:
        if item is None:
            row.addStretch()
        else:
            row.addWidget(QLabel(item) if isinstance(item, str) else item)
    return row


def _button(label, slot):
    button = QPushButton(label)
    button.setAutoDefault(False)
    button.clicked.connect(lambda: slot())
    return button


class RecordPanel(QDialog):
    def __init__(self, host, original):
        super().__init__(host.w, Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.host, self.w = host, host.w
        self.owner, self.original = host.owner, original
        self.uid = original.id if original else str(uuid4())
        self.keys = list(original.keys) if original else []
        self.pictures = {}
        self.settings = None
        self.job = self.preview_scene = self.screen = self.resume_playback = None
        self.play_timer = QTimer(self, interval=10)
        self.play_timer.timeout.connect(self._advance)
        self.scrub_timer = QTimer(self, singleShot=True, interval=55)
        self.scrub_timer.timeout.connect(self._scrub)
        self.crop = self.region = None
        self.setWindowTitle("Record Video")
        self.setMinimumWidth(402)
        outer = QVBoxLayout(self)
        outer.setSpacing(6)
        self.settings_box = QWidget()
        outer.addWidget(self.settings_box)
        ui = QVBoxLayout(self.settings_box)
        ui.setContentsMargins(0, 0, 0, 0)
        ui.setSpacing(6)
        self.tabs = QTabBar()
        self.tabs.addTab("Manual")
        self.tabs.addTab("Camera Path")
        ui.addWidget(self.tabs)
        self.manual = QWidget()
        ui.addWidget(self.manual)
        form = QFormLayout(self.manual)
        form.setContentsMargins(0, 0, 0, 0)
        self.source = _combo(["3D View", "Selected Region", "WATCAD Window"])
        self.select = _button("Select…", self._region)
        self.select.hide()
        self.source.currentIndexChanged.connect(lambda i: self.select.setVisible(i == 1))
        form.addRow("Source", _row(self.source, self.select))
        self.editor = QWidget()
        ui.addWidget(self.editor)
        self._key_editor()
        self.editor.hide()
        self._output(ui, original)
        self.message = QLabel("Silent MP4  ·  Stop keeps the recorded frames.")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        self.message.setMaximumWidth(448)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        outer.addWidget(self.message)
        self.bar = QProgressBar()
        self.bar.hide()
        outer.addWidget(self.bar)
        self.preview = _button("Preview", self.play)
        self.live = _button("Live View", self.clear_preview)
        self.start = _button("Run", self.run)
        self.ok = _button("OK", self.save)
        self.stop_button = _button("Stop", self.stop)
        self.cancel = _button("Cancel", self.reject)
        outer.addLayout(_row(self.preview, self.live, None, self.start, self.ok, self.stop_button, self.cancel))
        self.stop_button.hide()
        self.tabs.currentChanged.connect(self._mode)
        if original:
            self.settings = dict(mode=original.mode, case_id=original.case_id,
                                 mesh_id=original.mesh_id, display=original.display)
            self.name.setText(original.name)
            self.speed.setValue(original.speed)
            self.loop.setChecked(original.loop)
            self.tabs.setCurrentIndex(1)
        else:
            self._mode(0)

    def _output(self, ui, original):
        self.size_box = _combo(["1280 × 720", "1920 × 1080", "3840 × 2160", "Custom"])
        self.width_box, self.height_box = QSpinBox(), QSpinBox()
        for box in (self.width_box, self.height_box):
            box.setRange(64, 8192)
            box.setSingleStep(2)
        size = (original.width, original.height) if original else SIZES[1]
        self.width_box.setValue(size[0])
        self.height_box.setValue(size[1])
        self.custom = QWidget()
        custom = _row(self.width_box, "×", self.height_box)
        custom.setContentsMargins(0, 0, 0, 0)
        self.custom.setLayout(custom)
        self.custom.hide()
        self.size_box.currentIndexChanged.connect(self._resize_output)
        self.size_box.setCurrentIndex(SIZES.index(size) if size in SIZES else 3)
        self.codec = _combo(list(CODECS))
        self.fps = _combo([f"{v} fps" for v in FPS])
        self.fps.setCurrentIndex(FPS.index(original.fps if original else 30))
        self.duration = _real(.02, 3600, original.duration if original else 5, " s")
        if original:
            self.codec.setCurrentText(original.codec)
        ui.addLayout(_row("MP4", self.size_box, self.codec, self.fps, self.duration))
        ui.addWidget(self.custom)
        self.duration.valueChanged.connect(self._slider_range)
        self.fps.currentIndexChanged.connect(self._slider_range)
        self._slider_range()

    def _resize_output(self, index):
        self.custom.setVisible(index == 3)
        if index < 3:
            self.width_box.setValue(SIZES[index][0])
            self.height_box.setValue(SIZES[index][1])

    def _slider_range(self):
        with QSignalBlocker(self.slider):
            self.slider.setMaximum(max(1, round(self.duration.value()*FPS[self.fps.currentIndex()])-1))

    def _key_editor(self):
        ui = QVBoxLayout(self.editor)
        ui.setContentsMargins(0, 0, 0, 0)
        ui.setSpacing(5)
        self.name = QLineEdit()
        self.name.setMaxLength(256)
        names = {p.name for p in self.host.doc.camera_paths}
        i = 1
        while f"Camera Path.{i}" in names:
            i += 1
        self.name.setText(f"Camera Path.{i}")
        self.rebind = _button("Use Current View", self.bind)
        self.rebind.setToolTip("Use the current case, display mode and style. Keep the camera keys.")
        ui.addLayout(_row("Name", self.name, self.rebind))
        self.scene_title = QLabel()
        self.scene_title.setTextFormat(Qt.PlainText)
        self.scene_title.setWordWrap(True)
        self.scene_title.setStyleSheet("color:#087e83; font-weight:600")
        ui.addWidget(self.scene_title)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Time (s)", "View", "Transition", "Scale"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setFixedHeight(148)
        self.table.currentCellChanged.connect(self._load_key)
        self.table.cellDoubleClicked.connect(self._show_key)
        ui.addWidget(self.table)
        self.time = _real(0., 3600, 0., " s")
        self.transition = _combo(list(TRANSITIONS))
        self.axis = _combo(list(AXES))
        self.angle = _real(-36000, 36000, 360, "°", 1)
        self.scale = _real(0, 1.e6, 1, "×")
        self.scale.setToolTip("Deformation scale · visual magnification only")
        self.transition.currentTextChanged.connect(self._transition)
        ui.addLayout(_row(self.time, self.transition, self.axis, self.angle, self.scale))
        self.add = _button("Add", self.add_key)
        self.update_key = _button("Update", self.update_selected)
        self.remove = _button("Delete", self.delete_key)
        self.time_only = QCheckBox("Keep pose")
        self.time_only.setToolTip("Change timing, transition or deformation without replacing the stored camera.")
        ui.addLayout(_row(self.add, self.update_key, self.remove, self.time_only, None))
        self.motion = QWidget()
        self.speed = _real(.001, 100, .6, "×")
        self.speed.setSingleStep(.1)
        self.loop = QCheckBox("Loop")
        line = _row("Playback", self.speed, self.loop, None, "Saved poses only")
        line.setContentsMargins(0, 0, 0, 0)
        self.motion.setLayout(line)
        ui.addWidget(self.motion)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setMinimum(0)
        self.slider.valueChanged.connect(self._schedule_scrub)
        ui.addLayout(_row("Scrub", self.slider))

    @property
    def running(self):
        return self.job is not None or self.play_timer.isActive() or self.region is not None

    @property
    def auto(self):
        return self.tabs.currentIndex() == 1

    def _mode(self, index):
        self.clear_preview()
        self.editor.setVisible(self.auto)
        self.manual.setVisible(not self.auto)
        self.ok.setVisible(self.auto)
        self.preview.setVisible(self.auto)
        self.live.setVisible(self.auto)
        if self.auto:
            if self.settings is None:
                self.bind()
            else:
                self._display_settings()
                self._fill()
        else:
            self.note("Silent MP4  ·  Stop keeps the recorded frames.")
        self.sync()
        QTimer.singleShot(0, self, self.adjustSize)

    def _transition(self, mode):
        self.angle.setVisible(mode == "Orbit")
        self.axis.setVisible(mode == "Orbit")

    def _display_settings(self):
        mode = self.settings["mode"]
        self.scale.setVisible(mode == "results")
        self.table.setColumnHidden(3, mode != "results")
        self.motion.setVisible(mode == "motion")
        uid = self.settings.get("case_id")
        case = next((c["name"] for c in getattr(self.host.doc, "cases", ()) if c["id"] == uid), "")
        self.scene_title.setText("   ·   ".join(s for s in (mode.title(), case,
                                  self.settings["display"].get("field", "") if mode == "results" else "") if s))
        self.note("Add stores the current camera. Double-click a row to preview it.")

    def bind(self):
        from .scene import camera_pose, scene_settings, can_loop
        self.clear_preview()
        try:
            self._check_source()
            self.settings = scene_settings(self.w)
            self._display_settings()
            scale = self.settings["display"].get("scale", 1.) if self.settings["mode"] == "results" else None
            self.keys = [replace(k, scale=(k.scale if scale is not None and k.scale is not None else scale))
                         for k in self.keys]
            if not self.keys:
                self.keys.append(Keyframe(0., camera_pose(self.w), scale=scale))
                self._thumbnail(self.keys[0])
            self._fill()
            if self.settings["mode"] == "motion" and not self.original:
                self.loop.setChecked(can_loop(self.w, self.path()))
        except (ValueError, KeyError, RuntimeError, TypeError) as exc:
            self.note(str(exc), True)

    def _check_source(self):
        if self.owner is not self.host.owner or not self.w.can_switch():
            raise ValueError("Return to the source document and finish the current command.")

    def _thumbnail(self, key):
        from .scene import manual_frame
        try:
            image = manual_frame(self.w)
            self.pictures[key] = QIcon(QPixmap.fromImage(image.scaled(100, 52, Qt.KeepAspectRatio,
                                                                        Qt.SmoothTransformation)))
        except (AttributeError, RuntimeError, ValueError):
            # A new or hidden viewport may have no framebuffer yet.
            pass

    def _fill(self, at=0):
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.keys))
            for i, key in enumerate(self.keys):
                text = key.transition
                if text == "Orbit":
                    text += f" {key.angle:g}°"
                for j, value in enumerate((f"{key.time:g}", f"View {i+1}", text,
                                           "" if key.scale is None else f"{key.scale:g}×")):
                    item = QTableWidgetItem(value)
                    if j == 1 and key in self.pictures:
                        item.setIcon(self.pictures[key])
                    self.table.setItem(i, j, item)
            if self.keys:
                self.table.selectRow(at)
        self._load_key(at)

    def _load_key(self, i, *_):
        if i < 0 or i >= len(self.keys):
            return
        key = self.keys[i]
        self.time.setValue(key.time)
        self.transition.setCurrentText(key.transition)
        self._transition(key.transition)
        if key.axis in AXES.values():
            self.axis.setCurrentIndex(list(AXES.values()).index(key.axis))
        self.angle.setValue(key.angle)
        self.scale.setValue(key.scale if key.scale is not None else 1.)
        self.time_only.setChecked(False)
        with QSignalBlocker(self.slider):
            self.slider.setValue(round(key.time*FPS[self.fps.currentIndex()]))

    def _show_key(self, row, _):
        self._load_key(row)
        self._scrub()

    def add_key(self):
        self._put_key(-1)

    def update_selected(self):
        if self.table.currentRow() >= 0:
            self._put_key(self.table.currentRow())

    def _put_key(self, index):
        from .scene import camera_pose
        try:
            self._check_source()
            if not self.settings:
                raise ValueError("Use Current View first.")
            t = self.time.value()
            if t > self.duration.value() or any(i != index and k.time == t for i, k in enumerate(self.keys)):
                raise ValueError("Choose a unique time within the clip.")
            previous = self.keys[index] if index >= 0 else None
            keep = previous and self.time_only.isChecked()
            if not keep and self.screen:
                raise ValueError("Choose Live View to position the camera first.")
            key = Keyframe(t, previous.camera if keep else camera_pose(self.w),
                           self.transition.currentText(), AXES[self.axis.currentText()], self.angle.value(),
                           self.scale.value() if self.settings["mode"] == "results" else None)
            if keep and previous in self.pictures:
                self.pictures[key] = self.pictures[previous]
            elif not keep:
                self._thumbnail(key)
            if previous:
                self.keys.remove(previous)
                if previous != key:
                    self.pictures.pop(previous, None)
            self.keys.append(key)
            self.keys.sort(key=lambda k: k.time)
            self._fill(self.keys.index(key))
            self.clear_preview()
            self.note("Orbit defines the next pose from the current pivot." if key.transition == "Orbit"
                      else f"View stored at {key.time:g} s.")
        except (ValueError, RuntimeError) as exc:
            self.note(str(exc), True)

    def delete_key(self):
        i = self.table.currentRow()
        if len(self.keys) <= 1:
            return self.note("Keep at least one view.", True)
        if i >= 0:
            self.clear_preview()
            self.pictures.pop(self.keys.pop(i), None)
            self._fill(min(i, len(self.keys)-1))

    def _region(self):
        from ..reports.capture_panel import Region
        # The rubber band runs a nested event loop on the source viewport.
        # Keep that tab alive and route Esc / the toolbar toggle to the band.
        self.region = Region(self.w.viewport)
        self.host.locked = True
        self.w._set_busy(self.w.busy)
        self.hide()
        try:
            self.crop = self.region.choose() or self.crop
            self.select.setText("Reselect…" if self.crop else "Select…")
        finally:
            self.region = None
            self.host.locked = False
            self.w._set_busy(self.w.busy)
            self.show()

    def note(self, message, error=False):
        self.message.setStyleSheet("color: #c8412b;" if error else "")
        self.message.setText(message)

    def sync(self):
        if self.running:
            return
        same = self.host.owner is self.owner
        ready = same and self.w.can_switch()
        if not ready:
            self.clear_preview()
        self.settings_box.setEnabled(ready)
        self.ok.setEnabled(ready and self.w.scripts.can_edit())
        self.start.setEnabled(ready)
        self.preview.setEnabled(ready)
        self.live.setEnabled(self.screen is not None)
        if not same:
            self.note("Return to the original document to continue.")
            if not self.w.scripts.workspace(self.owner):
                self.reject()

    def path(self):
        self._check_source()
        if self.auto and self.settings is None:
            raise ValueError("Use Current View to set a valid source.")
        settings = dict(self.settings if self.auto else {"mode": "part"})
        motion = settings["mode"] == "motion"
        return CameraPath(self.uid, self.name.text().strip() if self.auto else "Recording",
                          **settings, width=self.width_box.value(), height=self.height_box.value(),
                          duration=self.duration.value(), fps=FPS[self.fps.currentIndex()],
                          codec=self.codec.currentText(), speed=self.speed.value() if motion else 1.,
                          loop=motion and self.loop.isChecked(),
                          **({"keys": tuple(self.keys)} if self.auto else {}))

    def _timeline(self, path):
        state = status(self.host.doc, path)
        if state:
            raise ValueError(f"{state} · Use Current View to rebind or run the analysis again.")
        return make_timeline(self.w, path)

    def _commit(self, path):
        self.host.commit(self.original, path)
        self.original = path

    def save(self):
        try:
            path = self.path()
            self._timeline(path)
            self._commit(path)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            return self.note(str(exc), True)
        self.accept()

    def _schedule_scrub(self):
        if not self.running:
            i = self.slider.value()
            self.time.setValue(self.duration.value() if i == self.slider.maximum()
                               else i / FPS[self.fps.currentIndex()])
            self.scrub_timer.start()

    def _prepare_preview(self):
        from .scene import VideoScene
        path = self.path()
        # Editing a model or rerunning a study must invalidate the retained
        # offscreen scene even if none of the camera keys were edited.
        doc = self.host.doc
        revision = (id(doc), getattr(self.w.viewport, "generation", None),
                    id(getattr(doc, "_current", None)), getattr(doc, "_generation", None),
                    id(getattr(getattr(doc, "session", None), "_state", None)))
        if (self.preview_scene is not None and path == self.preview_path and
                revision == self.preview_revision and not status(doc, path)):
            return
        self.clear_preview()
        self.preview_path = path
        self.preview_revision = revision
        self.timeline = self._timeline(path)
        self.preview_scene = VideoScene(self.w, path)
        self.preview_scene.start()
        self.screen = QLabel(self.w.viewport)
        self.screen.setStyleSheet("background:#152331;")
        self.screen.setAlignment(Qt.AlignCenter)
        self.live.setEnabled(True)

    def _draw(self, index):
        path = self.preview_path
        self.preview_scene.seek(*self.timeline.frame(index))
        rect = self.w.viewport.rect()
        ratio = min(1., 960/path.width, 720/path.height)
        image = self.preview_scene.frame(round(path.width*ratio), round(path.height*ratio))
        self.screen.setGeometry(rect)
        self.screen.setPixmap(QPixmap.fromImage(image.scaled(rect.size(), Qt.KeepAspectRatio,
                                                               Qt.SmoothTransformation)))
        self.screen.show()
        self.screen.raise_()
        with QSignalBlocker(self.slider):
            self.slider.setValue(index)
        self.note(f"Preview   ·   {index+1} / {path.frames}   ·   {self.timeline.camera_time(index):.3f} s")

    def _scrub(self):
        try:
            self._prepare_preview()
            self._draw(min(self.slider.value(), self.preview_path.frames-1))
        except Exception as exc:
            self.clear_preview()
            self.note(str(exc), True)

    def clear_preview(self):
        self.scrub_timer.stop()
        if self.screen is not None:
            self.screen.hide()
            self.screen.deleteLater()
            self.screen = None
        if self.preview_scene is not None:
            self.preview_scene.restore()
            self.preview_scene = None
        self.live.setEnabled(False)

    def play(self):
        try:
            self._prepare_preview()
            self._draw(0)
            self.play_start = monotonic()
            self.play_timer.start()
            self._lock()
        except Exception as exc:
            self.clear_preview()
            self.note(str(exc), True)

    def _advance(self):
        try:
            path = self.preview_path
            index = min(path.frames - 1, int((monotonic()-self.play_start)*path.fps))
            if index != self.slider.value():
                self._draw(index)
            if index >= path.frames-1:
                self.play_timer.stop()
                self._unlock()
        except Exception as exc:
            self.stop()
            self.note(str(exc), True)

    def _lock(self):
        self.settings_box.setEnabled(False)
        for button in (self.preview, self.start, self.ok, self.live):
            button.setEnabled(False)
        self.stop_button.show()
        self.host.locked = self.auto or self.source.currentIndex() != 2
        if self.auto:
            tab = self.w.active_motion
            if tab and tab.playback.timer.isActive():
                self.resume_playback = tab.playback
                self.resume_playback.pause()
            self.w._set_busy(True)
            self.w.workspace.setEnabled(False)
        elif self.host.locked:
            self.w._set_busy(self.w.busy)

    def _unlock(self):
        self.stop_button.hide()
        self.bar.hide()
        self.host.locked = False
        if self.auto:
            self.w.workspace.setEnabled(True)
            if self.resume_playback is not None:
                self.resume_playback.toggle()
                self.resume_playback = None
            self.w._set_busy(False)
        else:
            self.w._set_busy(self.w.busy)
        self.sync()

    def run(self):
        if self.running:
            return
        self.clear_preview()
        try:
            path = self.path()
            if self.auto:
                self._timeline(path)
            elif self.source.currentIndex() == 1 and not self.crop:
                return self.note("Select a region first.", True)
            elif self.source.currentIndex() == 2 and self.w.workspace.windowed:
                return self.note("Choose Window → Tabbed Mode before recording the window.", True)
            name = "Recording.mp4"
            filename, _ = QFileDialog.getSaveFileName(self, "Record Video", name, "MP4 video (*.mp4)")
            if not filename:
                return
            target = Path(filename)
            if not target.suffix:
                target = target.with_suffix(".mp4")
                if target.exists():
                    return self.note("Choose the existing .mp4 file to confirm replacement.", True)
            if target.suffix.lower() != ".mp4":
                return self.note("Choose a filename ending in .mp4.", True)
            self._check_source()
            if self.auto:
                self._commit(path)
            self.job = Recording(self.w, self, path, source=None if self.auto else self.source.currentText(),
                                 crop=self.crop if self.source.currentIndex() == 1 else None)
            self.job.progress.connect(self._progress)
            self.job.done.connect(self._done)
            self.bar.setRange(0, path.frames)
            self.bar.setValue(0)
            self.bar.show()
            self.note(f"Checking {path.codec} encoder…")
            self._lock()
            self.job.start(target)
        except Exception as exc:
            if self.job is not None:
                self.job.cancel()
                if self.job is not None:
                    self._done(str(exc), True)
            self.note(str(exc), True)

    def _progress(self, index, text):
        self.bar.setValue(index)
        self.note(text)

    def _done(self, message, error):
        self.job = None
        self._unlock()
        self.note(message, error)

    def stop(self):
        if self.region is not None:
            self.region.hide()
        elif self.play_timer.isActive():
            self.play_timer.stop()
            self.clear_preview()
            self._unlock()
        elif self.job:
            if self.auto:
                self.job.cancel()
            else:
                self.job.finish()

    def reject(self):
        if self.region is not None:
            self.stop()
            return
        if self.job:
            self.job.cancel()
            return
        self.stop()
        super().reject()

    def done(self, result):
        self.clear_preview()
        super().done(result)
