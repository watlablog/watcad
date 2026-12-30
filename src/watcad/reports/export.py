"""Self-contained UTF-8 reports. Stage in the target folder and publish atomically."""
from __future__ import annotations

from base64 import b64encode
from datetime import date
from html import escape
import os
from pathlib import Path
import tempfile
from threading import Event

from .render import FOOTER, Resolver, header, image_tag, render, segments


def _write(out, source, resolver, *, title, author="", date="", version="", dark=False,
           preset="High Quality", max_width=None, cancelled=lambda: False,
           progress=lambda done, total: None):
    from .images import PRESETS, compress

    if preset not in PRESETS or preset == "Custom" and not max_width:
        raise ValueError("Choose an image preset and a maximum width for Custom.")
    report = render(source, resolver, cancelled=cancelled)
    problems = dict.fromkeys(report.errors)
    out.write(header(title, author=author, date=date, version=version, dark=dark).encode())
    count = 0
    progress(0, len(report.images))
    for item in segments(report):
        if cancelled():
            raise InterruptedError("Export cancelled.")
        if isinstance(item, str):
            out.write(item.encode())
            continue
        count += 1
        try:
            image = compress(item.load(), preset, max_width=max_width)
        except (OSError, ValueError, OverflowError, TypeError):
            # A report may be distributed. Never include internal filenames from exceptions.
            reason = f"Image {count} · Missing, invalid or unavailable."
            problems[reason] = None
            out.write(f'<span class="error"><strong>Error</strong> · {escape(reason)}</span>'.encode())
        else:
            # Keep at most one image in memory; use multiples of three to avoid padding.
            tag = image_tag(item, f"data:{image.mime};base64,")
            out.write(tag[:-2].encode())
            block = 3 * 65536
            for offset in range(0, image.size, block):
                out.write(b64encode(memoryview(image.data)[offset:offset + block]))
            out.write(b'">')
            del image
        progress(count, len(report.images))
    out.write(FOOTER.encode())
    return tuple(problems)


def _stage(target, source, resolver, **options):
    path = Path(target)
    if path.suffix.lower() not in {".html", ".htm"}:
        raise ValueError("Choose a .html destination.")
    out = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", prefix=".report-", delete=False)
    temp = Path(out.name)
    try:
        with out:
            warnings = _write(out, source, resolver, **options)
            out.flush()
            os.fsync(out.fileno())
        return temp, warnings
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def export_html(path, source: str, resolver: Resolver | None = None, *, title="Report",
                author="", date="", version="", dark=False, preset="High Quality",
                max_width=None, allow_errors=True) -> tuple[str, ...]:
    """Export one report and return all warnings. Stale values carry a visible Error."""
    temp, warnings = _stage(path, source, resolver, title=title, author=author, date=date,
                            version=version, dark=dark, preset=preset, max_width=max_width)
    try:
        if warnings and not allow_errors:
            raise ValueError("\n".join(warnings))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return warnings


def export_dialog(parent, source, resolver, title="Report"):
    """Let the author review stale dependencies and actual file size before replacing."""
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import (
        QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLineEdit,
        QMessageBox, QProgressDialog, QSpinBox,
    )
    from .. import __version__
    from .compression import filename
    from .image_dialogs import combo, pool, readable
    from .images import PRESETS

    dialog = QDialog(parent)
    dialog.setWindowTitle("Export HTML")
    dialog.setMinimumWidth(380)
    form = QFormLayout(dialog)
    heading = QLineEdit(title)
    author = QLineEdit()
    author.setPlaceholderText("Optional")
    theme = combo(["Light", "Dark"])
    preset = combo(PRESETS)
    preset.setCurrentText("High Quality")
    width = QSpinBox()
    width.setRange(1, 16384)
    width.setValue(2560)
    width.setSuffix(" px")
    width.setEnabled(False)
    preset.currentTextChanged.connect(lambda name: width.setEnabled(name == "Custom"))
    today = QCheckBox("Include Export Date")
    version = QCheckBox("Include WATCAD Version")
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("Continue…")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow("Report title", heading)
    form.addRow("Author", author)
    form.addRow("Theme", theme)
    form.addRow("Image quality", preset)
    form.addRow("Maximum width", width)
    form.addRow("", today)
    form.addRow("", version)
    form.addRow(buttons)
    if not dialog.exec():
        return False
    name = Path(filename(heading.text(), "image/png")).with_suffix(".html").name
    path, _ = QFileDialog.getSaveFileName(parent, "Export HTML", name, "HTML (*.html *.htm)",
                                          options=QFileDialog.DontConfirmOverwrite)
    if not path:
        return False
    if Path(path).suffix.lower() not in {".html", ".htm"}:
        path += ".html"
    stop = Event()
    counts = [0, 0]
    progress = QProgressDialog("Preparing a standalone HTML file…", "Cancel", 0, 0, parent)
    progress.setWindowTitle("Export HTML")
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    job = pool.submit(
        _stage, path, source, resolver, title=heading.text().strip(), author=author.text().strip(),
        date=date.today().isoformat() if today.isChecked() else "",
        version=f"WATCAD {__version__}" if version.isChecked() else "",
        dark=theme.currentText() == "Dark", preset=preset.currentText(),
        max_width=width.value() if width.isEnabled() else None,
        progress=lambda n, total: counts.__setitem__(slice(None), [n, total]), cancelled=stop.is_set,
    )

    def poll():
        if job.done():
            timer.stop()
            progress.accept()
        elif counts[1]:
            progress.setRange(0, counts[1])
            progress.setLabelText(f"Embedding images…  {counts[0]} / {counts[1]}")
            progress.setValue(counts[0])

    timer = QTimer(progress)
    timer.timeout.connect(poll)
    timer.start(60)
    progress.canceled.connect(progress.reject)
    accepted = progress.exec()
    timer.stop()
    if not accepted:
        stop.set()

        def cleanup(future):
            if not future.cancelled() and not future.exception():
                future.result()[0].unlink(missing_ok=True)

        job.add_done_callback(cleanup)
        return False
    temp = None
    try:
        temp, warnings = job.result()
        review = QMessageBox(parent)
        review.setTextFormat(Qt.PlainText)
        review.setWindowTitle("Export HTML")
        review.setText(f"{Path(path).name}   ·   {readable(temp.stat().st_size)}")
        lines = []
        if Path(path).exists():
            lines.append("This will replace the existing file.")
        if warnings:
            review.setIcon(QMessageBox.Warning)
            lines.append("The following errors will be visible in the report:")
            lines.extend(warnings[:5])
            if len(warnings) > 5:
                lines.append(f"… and {len(warnings) - 5} more. See details.")
                review.setDetailedText("\n".join(warnings))
        else:
            lines.append("Ready for offline viewing.")
        review.setInformativeText("\n".join(lines))
        confirm = review.addButton("Export with Errors" if warnings else "Export", QMessageBox.AcceptRole)
        review.addButton(QMessageBox.Cancel)
        review.setDefaultButton(QMessageBox.Cancel)
        review.exec()
        if review.clickedButton() != confirm:
            return False
        os.replace(temp, path)
        return True
    except (OSError, ValueError) as exc:
        QMessageBox.warning(parent, "Export HTML", f"Unable to export the report. {escape(str(exc))}")
        return False
    finally:
        if temp:
            temp.unlink(missing_ok=True)
