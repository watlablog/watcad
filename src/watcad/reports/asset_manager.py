"""Modeless, per-owner image library. Only images requested by a view are decoded."""

from collections import OrderedDict
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel, QItemSelectionModel, QModelIndex, QSize, Qt, QTimer,
)
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QInputDialog,
    QLineEdit, QListView, QListWidget, QMessageBox, QPushButton, QSplitter, QStackedWidget,
    QStyledItemDelegate, QTableView, QVBoxLayout, QWidget,
)

from . import compression, images
from .image_dialogs import (
    IMAGE_FILTER, OptimizeDialog, combo, copy_image, image_properties, label,
    local_time, pixmap, pool, readable, save_image,
)


@dataclass(frozen=True)
class _Row:
    key: str
    name: str
    mime: str
    source: str
    load: object
    width: int = 0
    height: int = 0
    size: int = 0
    created: str = ""
    modified: str = ""
    uses: tuple = ()
    readonly: bool = False

    @property
    def status(self):
        if self.readonly:
            return "Read-only"
        return "Used" if self.uses else "Unused"

    @property
    def dimensions(self):
        return f"{self.width} × {self.height}" if self.width else "—"


def _rows(library, figures):
    uses = compression.usages(library)
    views = {c.asset: c for c in library.captures.values()}
    for a in library.assets.values():
        view = views.get(a.uid)
        refs = tuple(uses[a.uid])
        if view:
            refs += tuple((e.uid, "") for e in library.items.values()
                          if any(b.kind == "capture" and b.target == view.uid for b in e.bindings))
        yield _Row(a.uid, view.name if view else a.name, a.mime, "Capture View" if view else a.source,
                   partial(bytes, a.blob), a.width, a.height, a.blob.size, a.created_at,
                   a.modified_at or a.created_at, refs, bool(view))
    for i, (name, load, *script) in enumerate(figures):
        refs = tuple((e.uid, "") for e in library.items.values()
                     if any(b.kind == "script" and b.target in script for b in e.bindings))
        yield _Row(f"python:{i}", name, "image/png", "Python Output", load,
                   uses=refs, readonly=True)


def _summary(library):
    count = len(library.assets)
    unused = compression.embedded(library) - compression.usages(library).keys()
    physical = compression.bytes_freed(library, library.assets)
    duplicates = sum(a.blob.size for a in library.assets.values()) - physical
    return (f"Stored images  {count}    •    Used  {count - len(unused)}    •    Unused  {len(unused)}"
            f"    •    Image data  {readable(physical)}    •    Reclaimable  "
            f"{readable(compression.bytes_freed(library, unused))}    •    Deduplication saved  {readable(duplicates)}")


def _raster(row, size):
    # Do not let a malformed blob in an opened file bypass image validation.
    from io import BytesIO
    from PIL import Image
    raw = images.decode(row.load())
    with Image.open(BytesIO(raw.data)) as image:
        image.thumbnail((size, size))
        if image.mode == "CMYK":
            image = image.convert("RGB")
        stream = BytesIO()
        image.save(stream, format="PNG")
    return stream.getvalue(), (raw.width, raw.height, raw.size)


class _Thumbnail(QStyledItemDelegate):
    """Sizing an icon grid visits every item. Only paint requests need pixels."""

    def paint(self, painter, option, index):
        if index.column() == 0:
            index.model().request_icon(index.row())
        super().paint(painter, option, index)


class _Model(QAbstractTableModel):
    HEADINGS = ("Name", "Type", "Dimensions", "Size", "Usage", "Status", "Source", "Created", "Modified")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.icons = OrderedDict()
        self.tasks = {}
        self.timer = QTimer(self, interval=80)
        self.timer.timeout.connect(self._poll)

    def reset(self, rows, *, invalidate=False):
        self.beginResetModel()
        for task in self.tasks.values():
            task.cancel()
        self.tasks.clear()
        self.rows = rows
        if invalidate:
            self.icons.clear()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.HEADINGS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADINGS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row, col = self.rows[index.row()], index.column()
        if role == Qt.DecorationRole and col == 0:
            if row.key in self.icons:
                self.icons.move_to_end(row.key)
                return self.icons[row.key]
        if role == Qt.DisplayRole:
            return (row.name, row.mime.split("/")[-1].upper(), row.dimensions,
                    readable(row.size) if row.size else "—", len(row.uses),
                    row.status, row.source, local_time(row.created), local_time(row.modified))[col]
        return None

    def request_icon(self, index):
        row = self.rows[index]
        if row.key not in self.icons and index not in self.tasks and len(self.tasks) < 32:
            self.tasks[index] = pool.submit(_raster, row, 128)
            self.timer.start()

    def _poll(self):
        full = len(self.tasks) == 32
        for i, task in tuple(self.tasks.items()):
            if not task.done():
                continue
            row = self.rows[i]
            try:
                self.icons[row.key] = QIcon(pixmap(task.result()[0], 128, 128))
            except Exception:
                self.icons[row.key] = QIcon()
            if len(self.icons) > 256:
                self.icons.popitem(last=False)
            del self.tasks[i]
            self.dataChanged.emit(self.index(i, 0), self.index(i, 0), [Qt.DecorationRole])
        if full and len(self.tasks) < 32:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0), [Qt.DecorationRole])
        if not self.tasks:
            self.timer.stop()


class AssetManager(QDialog):
    """The library callback includes unapplied edits. All mutations commit once."""

    def __init__(self, parent, library, commit, insert, jump, figures=lambda: (), owner_name=""):
        super().__init__(parent)
        self.library, self.commit, self.insert, self.jump, self.figures = library, commit, insert, jump, figures
        self.setWindowTitle("Asset Manager" + (f" — {owner_name}" if owner_name else ""))
        self.resize(1110, 640)
        self._operation_snapshot = None
        self.preview_task = None
        self.poll = QTimer(self, interval=60)
        self.poll.timeout.connect(self._preview_ready)
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find an image")
        self.filter = combo(["All images", "Used", "Unused", "Read-only"])
        self.kind = combo(["All formats", "PNG", "JPEG"])
        self.sort = combo(["Name", "Largest size", "Highest resolution", "Newest", "Recently modified"])
        self.mode = combo(["Thumbnails", "Details"])
        for widget in (self.search, self.filter, self.kind, self.sort, self.mode):
            controls.addWidget(widget)
        split = QSplitter(Qt.Horizontal)
        layout.addWidget(split, 1)
        self.pages = QStackedWidget()
        split.addWidget(self.pages)
        self.model = _Model(self)
        self.grid = QListView()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setMovement(QListView.Static)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(124, 100))
        self.grid.setGridSize(QSize(164, 140))
        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setIconSize(QSize(38, 38))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setAlternatingRowColors(True)
        for view in (self.grid, self.table):
            view.setModel(self.model)
            view.setItemDelegate(_Thumbnail(view))
            view.setSelectionMode(QAbstractItemView.ExtendedSelection)
            view.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.pages.addWidget(view)
        for i, width in enumerate((208, 60, 118, 92, 60, 94, 118, 155, 155)):
            self.table.setColumnWidth(i, width)
        self.table.setSelectionModel(self.grid.selectionModel())
        self.selection = self.grid.selectionModel()
        aside = QWidget()
        split.addWidget(aside)
        details = QVBoxLayout(aside)
        self.preview = label("Select an image")
        self.preview.setFixedSize(320, 240)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background: palette(base);")
        self.preview.setWordWrap(True)
        details.addWidget(self.preview)
        self.details = label()
        self.details.setWordWrap(True)
        self.details.setFixedWidth(320)
        details.addWidget(self.details)
        self.usage_label = label("Used in · Double-click to open")
        details.addWidget(self.usage_label)
        self.usages = QListWidget()
        self.usages.setMaximumWidth(320)
        self.usages.itemDoubleClicked.connect(self._jump)
        details.addWidget(self.usages, 1)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        bar = QHBoxLayout()
        layout.addLayout(bar)

        def button(text, operation):
            item = QPushButton(text)
            item.setAutoDefault(False)
            item.clicked.connect(lambda: self._execute(operation))
            bar.addWidget(item)
            return item

        button("Import…", self._import)
        self.use = button("Insert", self._insert)
        self.duplicate = button("Copy as Embedded", self._duplicate)
        self.copy = button("Copy Image", self._copy)
        self.export = button("Export…", self._export)
        bar.addStretch()
        self.rename = button("Rename", self._rename)
        self.swap = button("Replace…", self._replace)
        self.optimize = button("Optimize…", self._optimize)
        self.delete = button("Delete", self._delete)
        self.clean = button("Clean Unused…", lambda: self._delete(all_unused=True))
        self.summary = label()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.mode.currentIndexChanged.connect(self.pages.setCurrentIndex)
        self.selection.selectionChanged.connect(self._selected)
        self.search.textChanged.connect(self._filter)
        for widget in (self.filter, self.kind, self.sort):
            widget.currentIndexChanged.connect(self._filter)
        self.refresh()

    def _execute(self, operation):
        # Nested dialogs run the event loop. A pending draft may refresh the
        # manager while the user is reviewing an earlier batch.
        self._operation_snapshot = self.snapshot
        try:
            operation()
        except (OSError, ValueError, KeyError, RuntimeError, IndexError) as exc:
            message = QMessageBox(self)
            message.setWindowTitle("Asset Manager")
            message.setTextFormat(Qt.PlainText)
            message.setText(str(exc))
            message.exec()
            self.refresh()
        finally:
            self._operation_snapshot = None

    def refresh(self, select=None):
        library = self.library()
        self.snapshot = library.copy()
        self.rows = list(_rows(library, self.figures()))
        self._filter(select=select, invalidate=True)
        self.summary.setText(_summary(library))
        self.clean.setEnabled(any(not row.uses and not row.readonly for row in self.rows))

    def _filter(self, *args, select=None, invalidate=False):
        if select is None:
            select = {r.key for r in self.selected()}
        term = self.search.text().casefold()
        choices = [r for r in self.rows if term in r.name.casefold()
                   and (self.filter.currentIndex() == 0 or r.status == self.filter.currentText())
                   and (self.kind.currentIndex() == 0 or r.mime.endswith(self.kind.currentText().lower()))]
        key = (lambda r: r.name.casefold(), lambda r: r.size, lambda r: r.width * r.height,
               lambda r: r.created, lambda r: r.modified)[self.sort.currentIndex()]
        self.model.reset(sorted(choices, key=key, reverse=bool(self.sort.currentIndex())), invalidate=invalidate)
        for i, row in enumerate(self.model.rows):
            if row.key in select:
                self.selection.select(self.model.index(i, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self._selected()

    def selected(self):
        return [self.model.rows[i] for i in sorted({index.row() for index in self.selection.selectedIndexes()})]

    def _selected(self):
        rows = self.selected()
        self.usages.clear()
        one = len(rows) == 1
        editable = bool(rows) and not any(r.readonly for r in rows)
        for button in (self.use, self.rename, self.swap):
            button.setEnabled(one and editable)
        self.export.setEnabled(bool(rows))
        self.copy.setEnabled(one)
        self.duplicate.setEnabled(one and not editable)
        self.optimize.setEnabled(editable)
        self.delete.setEnabled(editable and all(not r.uses for r in rows))
        self.poll.stop()
        if self.preview_task:
            self.preview_task.cancel()
        if not one:
            self.preview.setText("Select an image" if not rows else f"{len(rows)} images selected")
            self.details.clear()
            return
        row = rows[0]
        self.preview.setText("Loading…")
        self.details.setText(row.name)
        self.preview_task = pool.submit(_raster, row, 640)
        self.poll.start()
        self.usage_label.setText("Related reports" if row.readonly else "Used in · Double-click to open")
        for doc, uid in row.uses:
            item = self.snapshot.items[doc]
            stamp = next((local_time(u.inserted_at) for u in item.usages if u.uid == uid), "")
            self.usages.addItem(item.name + ("  ·  " + stamp if stamp else ""))

    def _preview_ready(self):
        if not self.preview_task.done():
            return
        self.poll.stop()
        row = self.selected()[0]
        try:
            data, (width, height, size) = self.preview_task.result()
            self.preview.setPixmap(pixmap(data, 320, 240))
            self.details.setText(f"{row.name}\n{width} × {height} px  ·  {readable(size)}  ·  "
                                 f"{row.mime.split('/')[-1].upper()}\n{row.source}  ·  {row.status}")
        except Exception as exc:
            self.preview.setText(f"Cannot preview image. {exc}")

    def _jump(self):
        doc, usage = self.selected()[0].uses[self.usages.currentRow()]
        self._execute(lambda: self.jump(doc, usage))

    def _commit(self, updated, message, ids=()):
        current = self.library()
        previous = self.snapshot if self._operation_snapshot is None else self._operation_snapshot
        # Draft snapshots assign the current time on every read. Compare the
        # revision and actual contents, not those transient timestamps.
        if (current.assets != previous.assets or current.captures != previous.captures
                or current.items.keys() != previous.items.keys()
                or any(e != replace(previous.items[k], updated_at=e.updated_at)
                       for k, e in current.items.items())):
            raise ValueError("The document changed. Review the refreshed selection and try again.")
        self.commit(updated, message)
        self.refresh(ids)

    def _import(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import Images", "", IMAGE_FILTER)
        if paths:
            result = self.snapshot.copy()
            ids = [result.add_asset(Path(path).name, *images.read_image(path), source="File")
                   for path in paths]
            self._commit(result, "Import images", ids)

    def _insert(self):
        row = self.selected()[0]
        if not row.readonly:
            self.insert(row.key)

    def _copy(self):
        copy_image(self.selected()[0].load())

    def _duplicate(self):
        row = self.selected()[0]
        result = self.snapshot.copy()
        uid = result.add_asset(row.name, *images.decode(row.load()), source="Embedded")
        self._commit(result, "Copy as embedded image", [uid])

    def _export(self):
        rows = self.selected()
        if len(rows) == 1:
            save_image(self, rows[0].name, rows[0].load())
        else:
            directory = QFileDialog.getExistingDirectory(self, "Export Selected Images")
            if directory:
                for row in rows:
                    compression.export_new(directory, row.name, row.load())

    def _rename(self):
        row = self.selected()[0]
        name, ok = QInputDialog.getText(self, "Rename Image", "Name", text=row.name)
        if ok:
            result = self.snapshot.copy()
            compression.rename(result, row.key, name)
            self._commit(result, "Rename image", [row.key])

    def _replace(self):
        row = self.selected()[0]
        use = None
        if row.uses:
            choices = ["Replace All References"] + [
                f"#{i}  ·  {self.snapshot.items[doc].name}" for i, (doc, _) in enumerate(row.uses, 1)]
            index = self.usages.currentRow() + 1
            choice, ok = QInputDialog.getItem(self, "Replace Image", "References to replace",
                                              choices, index, False)
            if not ok:
                return
            if choices.index(choice):
                use = row.uses[choices.index(choice) - 1]
            elif not self._confirm("Replace All References", "The new image will appear in all reports.",
                                   choices[1:]):
                return
        path, _ = QFileDialog.getOpenFileName(self, "Replace Image", "", IMAGE_FILTER)
        if path:
            result, uid = compression.replace_image(self.snapshot, row.key, images.read_image(path), use)
            self._commit(result, "Replace image", [uid])

    def _confirm(self, title, explanation, details):
        prompt = QMessageBox(self)
        prompt.setWindowTitle(title)
        prompt.setTextFormat(Qt.PlainText)
        prompt.setText(explanation)
        prompt.setDetailedText("\n".join(details))
        prompt.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        prompt.setDefaultButton(QMessageBox.Cancel)
        return prompt.exec() == QMessageBox.Ok

    def _delete(self, all_unused=False):
        selected = self.rows if all_unused else self.selected()
        ids = {r.key for r in selected if not r.readonly and not r.uses}
        if not ids:
            return
        savings = compression.bytes_freed(self.snapshot, ids)
        if self._confirm("Delete Images", f"Delete {len(ids)} unused image(s)? "
                         f"{readable(savings)} of image data can be reclaimed on save.",
                         [r.name for r in selected if r.key in ids]):
            result = self.snapshot.copy()
            for uid in ids:
                result.remove_asset(uid)
            self._commit(result, "Delete unused images")

    def _optimize(self):
        dialog = OptimizeDialog(self, self.snapshot, [r.key for r in self.selected()])
        if dialog.exec() == QDialog.Accepted and dialog.changes:
            self._commit(dialog.changes.library, "Optimize images", dialog.changes.ids)
