"""Pinned Simulation view selector and independently scrolling display options."""

from PySide6.QtCore import QSize, Qt, QSignalBlocker
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
    QScrollArea, QSlider, QStyle, QStyleOptionButton, QToolButton, QVBoxLayout, QWidget,
)

from ..chrome import single_activation
from .icons import sim_icon


def _button(layout, title, callback, checkable=False):
    button = QToolButton()
    button.setText(title)
    button.setCheckable(checkable)
    button.clicked.connect(callback)
    layout.addWidget(button, 1)
    return button


class _CheckBox(QCheckBox):
    """Keep the tick legible on the dark overlay with both macOS appearances."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.translate(rect.center())
                painter.setPen(QPen(QColor("#142536"), 2))
                painter.drawLine(-4, 0, -1, 3)
                painter.drawLine(-1, 3, 4, -3)


class ViewControls(QFrame):
    def __init__(self, scene):
        super().__init__(scene.view)
        self.scene = scene
        self.setObjectName("analysis")
        self.setStyleSheet("""
        QFrame#analysis { background: #203246; border: 1px solid #7990a6; }
        QScrollArea, QWidget#options { background: #203246; }
        QLabel, QCheckBox { color: #f2f7fc; font-size: 12px; }
        QCheckBox:disabled { color: #9bafbf; }
        QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #98b3cb;
                               border-radius: 2px; background: #152536; }
        QCheckBox::indicator:checked { border-color: #ffad37; background: #ffad37; }
        QCheckBox::indicator:disabled { border-color: #536778; background: #273647; }
        QCheckBox::indicator:checked:disabled { background: #817155; }
        QToolButton { background: #394f65; color: white; padding: 4px; border-radius: 3px; }
        QToolButton:checked { background: #ffad37; color: #162336; }
        QToolButton:disabled { color: #97a4b0; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 7, 7, 7)
        layout.setSpacing(4)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.modes = {mode: _button(row, mode.title(), lambda _, m=mode: scene.switch(m), True)
                      for mode in ("setup", "mesh", "results")}
        self.fold = _button(row, "−", self.collapse, True)
        self.fold.setToolTip("Collapse view options")
        self.fold.setFixedWidth(22)

        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll)
        self.body = QWidget()
        self.body.setObjectName("options")
        self.scroll.setWidget(self.body)
        options = QVBoxLayout(self.body)
        options.setContentsMargins(0, 2, 0, 2)
        options.setSpacing(5)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        options.addWidget(self.note)
        self.results = QWidget()
        options.addWidget(self.results)
        details = QVBoxLayout(self.results)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(4)
        ab = QHBoxLayout()
        details.addLayout(ab)
        self.ab = [_button(ab, letter, lambda _, i=i: scene.choose(i), True) for i, letter in enumerate("AB")]
        self.field = QComboBox()
        details.addWidget(self.field)
        tools = QHBoxLayout()
        details.addLayout(tools)
        self.inspection = {}
        self._paused = []
        for name in ("probe", "path"):
            button = _button(tools, name.title(), lambda _, n=name: scene.evaluate_requested.emit(n))
            single_activation(button)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIcon(sim_icon(name))
            button.setIconSize(QSize(21, 21))
            button.setToolTip(name.title())
            self.inspection[name] = button
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        details.addWidget(self.summary)
        details.addWidget(QLabel("Deformation scale"))
        row = QHBoxLayout()
        details.addLayout(row)
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0., 1e6)
        self.scale.setKeyboardTracking(False)
        self.scale.setSuffix(" ×")
        row.addWidget(self.scale)
        self.auto = _button(row, "Auto", lambda: self.set_scale(None), True)
        _button(row, "1×", lambda: self.set_scale(1.))
        self.reference = _CheckBox("Show Undeformed Shape")
        self.edges = _CheckBox("Mesh")
        self.reference.setChecked(bool(scene.doc.view.get("reference")))
        self.edges.setChecked(bool(scene.doc.view.get("edges")))
        details.addWidget(self.reference)
        self.opacity_row = QWidget()
        opacity = QHBoxLayout(self.opacity_row)
        opacity.setContentsMargins(0, 0, 0, 0)
        opacity.addWidget(QLabel("Transparency"))
        self.transparency = QSlider(Qt.Orientation.Horizontal)
        self.transparency.setAccessibleName("Undeformed shape transparency")
        self.transparency.setRange(0, 100)
        saved = scene.doc.view.get("transparency")
        self.transparency.setValue(saved if type(saved) is int and 0 <= saved <= 100 else 75)
        opacity.addWidget(self.transparency, 1)
        self.percent = QLabel()
        self.percent.setMinimumWidth(38)
        self.percent.setAlignment(Qt.AlignmentFlag.AlignRight)
        opacity.addWidget(self.percent)
        details.addWidget(self.opacity_row)
        self.fallback = QLabel("Using the saved mesh surface. The original CAD shape is unavailable.")
        self.fallback.setWordWrap(True)
        self.fallback.setStyleSheet("color: #ffca7a")
        self.fallback.hide()
        details.addWidget(self.fallback)
        details.addWidget(self.edges)
        self.reference.toggled.connect(scene.deform)
        self.edges.toggled.connect(scene.deform)
        self.transparency.valueChanged.connect(scene.deform)
        self.field.currentTextChanged.connect(scene.field_changed)
        self.scale.valueChanged.connect(self.set_scale)
        display = QHBoxLayout()
        options.addLayout(display)
        self.show_setup = _CheckBox("Show Setup")
        self.labels = _CheckBox("Labels")
        for box in (self.show_setup, self.labels):
            display.addWidget(box)
            box.toggled.connect(self._display_changed)
        self.results.hide()
        self.hide()

    def set_inspection(self, kind):
        """Keep the inspector's own toggle usable without changing its result or view."""
        active = self.inspection.get(kind)
        for button in self.inspection.values():
            button.setCheckable(button is active)
            button.setChecked(button is active)
        if active is None:
            for widget in self._paused:
                widget.setEnabled(True)
            self._paused.clear()
            return
        # Do not enable previously unavailable modes or labels on dismissal.
        for widget in self.findChildren(QWidget):
            if (isinstance(widget, (QAbstractButton, QComboBox, QDoubleSpinBox, QSlider))
                    and widget not in (active, self.fold) and widget.isEnabled()):
                self._paused.append(widget)
                widget.setEnabled(False)

    def set_mode(self, mode, note):
        self.results.setVisible(mode == "results")
        self.note.setText(note)
        self.note.setVisible(bool(note))
        for name, button in self.modes.items():
            button.setChecked(name == mode)
        # Keep the scene-specific choices independent, including when revisiting a tab.
        prefs = self.scene.doc.view
        with QSignalBlocker(self.show_setup), QSignalBlocker(self.labels):
            self.show_setup.setChecked(bool(prefs.get(mode + "_setup", mode != "results")))
            self.labels.setChecked(bool(prefs.get(mode + "_labels", mode == "setup")))
        self.labels.setEnabled(self.show_setup.isChecked())
        self.show()
        self.place()

    def _display_changed(self):
        mode = self.scene.mode
        self.labels.setEnabled(self.show_setup.isChecked())
        self.scene.doc.view[mode + "_setup"] = self.show_setup.isChecked()
        self.scene.doc.view[mode + "_labels"] = self.labels.isChecked()
        self.scene.condition_display.refresh()
        self.scene.view.redraw()

    def collapse(self, collapsed):
        self.fold.setText("+" if collapsed else "−")
        self.fold.setToolTip("Expand view options" if collapsed else "Collapse view options")
        self.scroll.setVisible(not collapsed)
        self.place()

    def set_scale(self, value):
        self.scene.doc.view["scale"] = value
        self.auto.setChecked(value is None)
        with QSignalBlocker(self.scale):
            self.scale.setValue(self.scene.auto_scale if value is None else value)
        self.scene.deform()

    def place(self):
        view = self.scene.view
        wide = len(self.scene.results) == 2 and not self.fold.isChecked()
        width = min(max(1, view.width() - 24), 328 if wide else 260)
        self.body.layout().activate()
        header = self.modes["setup"].sizeHint().height() + 16
        bottom = int(view.height()*.87) if self.scene.mode == "results" else view.height() - 12
        if self.scene.section.active:
            bottom -= self.scene.section.panel.sizeHint().height() + 8
        height = header
        if not self.fold.isChecked():
            body = max(self.body.heightForWidth(width-30), self.body.minimumSizeHint().height())
            height += min(max(40, bottom - 12 - header), body + 6)
        self.setGeometry(max(0, view.width() - width - 12), 12, width, height)
        self.raise_()
        self.scene.position_axes()
        self.scene.section.place()
