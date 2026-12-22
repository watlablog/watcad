"""Display-order and input previews. Nothing is committed before OK."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout)

from . import shapesets
from .geometryicons import geometry_icon
from .panels import panel_button


def _dialog(w, title):
    panel = QDialog(w)
    panel.setWindowTitle(title)
    panel.resize(350, 345)
    layout = QVBoxLayout(panel)
    rows = QListWidget()
    layout.addWidget(rows)
    buttons = QHBoxLayout()
    layout.addLayout(buttons)
    buttons.addStretch()
    panel_button(buttons, "Cancel", panel.reject)
    ok = panel_button(buttons, "OK", panel.accept, primary=True)
    return panel, layout, rows, ok


def _row(rows, doc, key):
    kind, i = key
    item = doc.geometry(i) if kind == "geometry" else doc.group(i)
    row = QListWidgetItem(geometry_icon(item.get("kind", "ShapeSet")), item["name"], rows)
    row.setData(Qt.ItemDataRole.UserRole, key)


def reorder(w, doc, group):
    panel, layout, rows, _ = _dialog(w, "Reorder Children")
    layout.insertWidget(0, QLabel("Drag rows to reorder the tree. Modeling history is unchanged."))
    for key in doc.group_children(group):
        _row(rows, doc, key)
    rows.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
    controls = QHBoxLayout()
    layout.insertLayout(2, controls)
    up, down = QPushButton("Move Up"), QPushButton("Move Down")
    for button in (up, down):
        button.setAutoDefault(False)
        controls.addWidget(button)

    def move(offset):
        index = rows.currentRow()
        if index >= 0 and 0 <= index + offset < rows.count():
            row = rows.takeItem(index)
            rows.insertItem(index + offset, row)
            rows.setCurrentItem(row)

    def update():
        at = rows.currentRow()
        up.setEnabled(at > 0)
        down.setEnabled(0 <= at < rows.count() - 1)

    up.clicked.connect(lambda: move(-1))
    down.clicked.connect(lambda: move(1))
    rows.currentRowChanged.connect(update)
    rows.model().rowsMoved.connect(update)
    rows.setCurrentRow(0)
    try:
        if panel.exec():
            return [rows.item(i).data(Qt.ItemDataRole.UserRole)[1] for i in range(rows.count())]
    finally:
        panel.deleteLater()


def move_with_parents(w, doc, keys):
    from .geometryui import movable_roots

    panel, layout, rows, ok = _dialog(w, "Move to ShapeSet")
    target = QComboBox()
    for group in doc.geometry_groups:
        if movable_roots(doc, keys, ("group", group["id"])):
            target.addItem(group["name"], group["id"])
    modes = QComboBox()
    modes.addItems(["Selected elements only", "Move unshared parents", "Move all parents"])
    layout.insertWidget(0, QLabel("Destination"))
    layout.insertWidget(1, target)
    layout.insertWidget(2, modes)
    caption = QLabel()
    layout.insertWidget(3, caption)
    rows.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    selection = []

    def update():
        rows.clear()
        mode = modes.currentIndex()
        selection[:] = keys if not mode else shapesets.with_parents(doc, keys, shared=mode == 2)
        caption.setText(f"Rows to move · {len(selection)}")
        for key in selection:
            _row(rows, doc, key)
        w.tree.set_linked(selection)
        w._highlight_rows(selection)
        w.viewport.redraw()
        ok.setEnabled(target.currentIndex() >= 0)

    modes.currentIndexChanged.connect(update)
    update()
    try:
        if panel.exec():
            return selection, target.currentData()
    finally:
        panel.deleteLater()
        w.tree.set_linked(())
        w._highlight_rows(w.part_tree.keys())
        w.viewport.redraw()
