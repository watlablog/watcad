"""Kinematics setup overlays and read-only numerical diagnostics."""
from threading import Event

import numpy as np
from PySide6.QtCore import QPointF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .diagnostics import MechanismError
from .tools import motion_icon


class SolveTask(QThread):
    """A detached solve has no Qt or Product dependencies in the worker thread."""
    progress = Signal(int, int, str)

    def __init__(self, parent, study):
        super().__init__(parent)
        self.study = study
        self.stop_requested = Event()
        self.error = None
        self.diagnostic = None

    def stop(self):
        self.stop_requested.set()

    def run(self):
        try:
            self.study.solve(cancelled=self.stop_requested.is_set, progress=self._progress)
        except InterruptedError:
            self.stop()
        except MechanismError as exc:
            self.diagnostic = exc.diagnostics
            self.error = str(exc)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__

    def _progress(self, count, total, time_s):
        self.progress.emit(count, total, f"{self.study.name}   ·   {time_s:g} s   ·   {count}/{total} samples")


def diagnostic_text(d):
    lines = [f"{d.status} at {d.time:g} s", d.message]
    if d.targets:
        lines.append("Review " + ", ".join(map(str, d.targets)))
    lines += [f"Mechanism DOF   {d.mechanism_dof}     Remaining DOF   {d.remaining_dof}",
              f"Position residual   {d.position_residual_m * 1000:.4g} mm     "
              f"Angle residual   {d.angle_residual_rad:.4g} rad", *d.warnings]
    return "\n".join(filter(None, lines))


def summary_text(result):
    steps = result.diagnostics
    warnings = dict.fromkeys(w for d in steps for w in d.warnings)
    return "\n".join([
        f"{len(result.time)} samples     {result.time[0]:g} – {result.time[-1]:g} s     "
        f"{result.provenance['calculation_s']:.3g} s compute time",
        f"Mechanism DOF   {steps[0].mechanism_dof}     Remaining DOF   {steps[-1].remaining_dof}",
        f"Peak residuals   {1000*max(d.position_residual_m for d in steps):.4g} mm     "
        f"{max(d.angle_residual_rad for d in steps):.4g} rad", *warnings])


class SummaryDialog(QDialog):
    """Present peak magnitudes from the actual output samples, including stale results."""
    def __init__(self, parent, session):
        super().__init__(parent)
        study = session.active
        result = study.last_result
        self.setWindowTitle(f"Calculation Summary — {study.name}")
        box = QVBoxLayout(self)
        status = session.status(study.id)
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        if status != "Up to date":
            label.setText(f"Previous successful run · {status}\n" + summary_text(result))
            label.setStyleSheet("color:#ae6515")
        else:
            label.setText(summary_text(result))
        box.addWidget(label)
        box.addWidget(QLabel("Peak magnitudes at body origins · world frame · sampled times only"))
        table = QTableWidget(0, 6)
        table.setHorizontalHeaderLabels(["Body", "Δr (mm)", "v (m/s)", "a (m/s²)", "ω (rad/s)", "α (rad/s²)"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().hide()
        for body in result.bodies:
            if body.instance_id is None:
                continue
            motion = result.body(body.id)
            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(body.name))
            for column, values in enumerate((motion.displacement * 1000, motion.velocity, motion.acceleration,
                                             motion.angular_velocity, motion.angular_acceleration), 1):
                magnitudes = np.linalg.norm(values, axis=1)
                i = int(np.argmax(magnitudes))
                cell = QTableWidgetItem(f"{magnitudes[i]:.6g}")
                cell.setToolTip(f"t = {result.time[i]:.8g} s")
                table.setItem(row, column, cell)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        box.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.resize(700, 325)


class FrameOverlay(QWidget):
    """Camera-following symbols for the selected marker or joint endpoints."""
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.frames = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.hide()

    def show_frames(self, model, marker_ids=()):
        markers = (model.markers[uid] for uid in dict.fromkeys(marker_ids))
        self.show_poses(model.bodies[m.body_id].pose @ m.pose for m in markers)

    def show_poses(self, poses):
        """Draw setup or sampled world frames (SI) without editing the mechanism."""
        self.frames = [(t[:3, 3] * 1000, t[:3, :3]) for t in poses]
        self.setVisible(bool(self.frames))
        self.update()

    def paintEvent(self, event):
        view = self.view
        if view._disposed or min(view.render_window.GetSize()) <= 0:
            return
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            start = None
            for origin, rotation in self.frames:
                p = QPointF(*view.qt_position(origin))
                if start is not None:
                    if (p-start).manhattanLength() < 1:
                        continue
                    painter.setPen(QPen(QColor("#ffda76"), 1.5, Qt.PenStyle.DashLine))
                    painter.drawLine(start, p)
                start = p
                size = 86 * view.camera.parallel_scale / max(1, self.height())
                for direction, text, color in zip(rotation.T, "XYZ", ("#ff8974", "#8df49e", "#68e8ff")):
                    end = QPointF(*view.qt_position(origin + size * direction))
                    painter.setPen(QPen(QColor("#153846"), 4.5))
                    painter.drawLine(p, end)
                    painter.setPen(QPen(QColor(color), 2.5))
                    painter.drawLine(p, end)
                    painter.drawText(end+QPointF(3, -3), text)
                motion_icon("marker").paint(painter, int(p.x())-7, int(p.y())-7, 14, 14)
