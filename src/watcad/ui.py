"""Minimal M2 window; no document editing or native objects are owned here."""

import os
import sys

os.environ["QT_API"] = "pyside6"

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDockWidget, QLabel, QMainWindow,
    QToolBar, QTreeWidget, QTreeWidgetItem, QWidget, QFormLayout,
)

from .viewdata import Selection, prepare_cases
from .viewport import Viewport

HELP = ("選択：左クリック ｜ パン：中ドラッグ／2本指スクロール\n"
        "回転：左ドラッグ／中＋左/右ドラッグ\n"
        "ズーム：Ctrl＋中ドラッグ／ホイール／ピンチ\n"
        "または中を保持→右/左をクリックして離す→上下ドラッグ\n"
        "回転中心を画面中央へ：中クリック\n"
        "右上：グローバルXYZ軸 ｜ 選択解除：Esc ｜ ツリー：F3")


class ViewerWindow(QMainWindow):
    def __init__(self, cases, holes=4):
        super().__init__()
        self.cases = cases
        self.holes = holes
        self._syncing = False
        self._first_show = True
        self.setWindowTitle("WATCAD — 3Dビューア")
        self.resize(1200, 780)
        self.viewport = Viewport(self)
        self.setCentralWidget(self.viewport)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("現在の形状")
        self.tree_dock = QDockWidget("形状", self)
        self.tree_dock.setObjectName("geometry")
        self.tree_dock.setWidget(self.tree)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tree_dock)
        self.tree.setMinimumWidth(155)
        self.tree.currentItemChanged.connect(self._tree_selection)
        self.properties = {}
        panel = QWidget()
        form = QFormLayout(panel)
        for key, title in (("holes", "穴数"), ("volume", "体積 mm³"), ("centroid", "重心 mm"),
                           ("bounds", "外形範囲 mm"), ("valid", "形状検証"), ("selection", "選択")):
            label = QLabel()
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(title, label)
            self.properties[key] = label
        help_label = QLabel(HELP)
        help_label.setWordWrap(True)
        help_label.setMaximumWidth(280)
        form.addRow(QLabel("操作"))
        form.addRow(help_label)
        self.property_dock = QDockWidget("プロパティ", self)
        self.property_dock.setObjectName("properties")
        self.property_dock.setWidget(panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.property_dock)
        self.property_dock.setMaximumWidth(340)
        self.resizeDocks([self.tree_dock, self.property_dock], [180, 290], Qt.Orientation.Horizontal)
        self._make_toolbar()
        cancel = QAction(self)
        cancel.setShortcut(QKeySequence("Esc"))
        cancel.triggered.connect(self._cancel_selection)
        self.addAction(cancel)
        self.viewport.selection_changed.connect(self._selection_changed)
        self.viewport.message.connect(self.statusBar().showMessage)
        self._set_case(holes)
        self.viewport.set_view("iso")

    def _make_toolbar(self):
        toolbar = QToolBar("表示", self)
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        toolbar.addWidget(QLabel(" 形状 "))
        self.case_combo = QComboBox()
        for count in (0, 1, 4):
            self.case_combo.addItem(f"{count}穴プレート", count)
        self.case_combo.setCurrentIndex((0, 1, 4).index(self.holes))
        self.case_combo.currentIndexChanged.connect(lambda i: self._set_case(self.case_combo.itemData(i)))
        toolbar.addWidget(self.case_combo)
        toolbar.addSeparator()
        toolbar.addWidget(QLabel(" 選択 "))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("面", "face")
        self.mode_combo.addItem("稜線", "edge")
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        toolbar.addWidget(self.mode_combo)
        toolbar.addAction("選択解除", lambda: self.viewport.select(None))
        toolbar.addSeparator()
        toolbar.addAction("全体表示", self.viewport.fit)
        for title, name in (("斜視", "iso"), ("上", "top"), ("正面", "front"), ("右", "right")):
            toolbar.addAction(title, lambda checked=False, n=name: self.viewport.set_view(n))
        menu = self.menuBar().addMenu("表示")
        tree_action = self.tree_dock.toggleViewAction()
        tree_action.setShortcut(QKeySequence("F3"))
        menu.addAction(tree_action)
        menu.addAction(self.property_dock.toggleViewAction())
        help_action = QAction("操作方法", self)
        help_action.triggered.connect(lambda: self.statusBar().showMessage(HELP.replace("\n", " ｜ ")))
        menu.addAction(help_action)
        close_action = QAction("終了", self)
        close_action.setShortcut(QKeySequence.StandardKey.Quit)
        close_action.triggered.connect(self.close)
        self.menuBar().addMenu("ファイル").addAction(close_action)

    def _mode_changed(self):
        self.viewport.mode = self.mode_combo.currentData()
        self.viewport.pointer.cancel()
        self.viewport.select(None)
        self.statusBar().showMessage(f"{'面' if self.viewport.mode == 'face' else '稜線'}を選択してください")

    def _cancel_selection(self):
        self.viewport.pointer.cancel()
        self.viewport.select(None)

    def _set_case(self, holes):
        case = self.cases[holes]
        self._syncing = True
        try:
            self.holes = holes
            self.viewport.set_data(case["display"])
            self.tree.clear()
            body = QTreeWidgetItem(self.tree, [f"PartBody — {holes}穴"])
            self.items = {}
            for kind, title, indices in (
                    ("face", "面", sorted(set(case["display"].face_ids))),
                    ("edge", "稜線", range(len(case["display"].edges)))):
                group = QTreeWidgetItem(body, [title])
                for index in indices:
                    selection = Selection(self.viewport.generation, kind, int(index))
                    item = QTreeWidgetItem(group, [f"{title} {index + 1}"])
                    item.setData(0, Qt.ItemDataRole.UserRole, selection)
                    self.items[(kind, int(index))] = item
            body.setExpanded(True)
            metrics = case["snapshot"]["metrics"]
            self.properties["holes"].setText(str(holes))
            self.properties["volume"].setText(f"{metrics['volume']:,.6f}")
            self.properties["centroid"].setText("\n".join(f"{axis}: {value:.6f}" for axis, value in zip("XYZ", metrics["centroid"])))
            self.properties["bounds"].setText("\n".join(
                f"{axis}: {low:g} ～ {high:g}" for axis, low, high in zip("XYZ", *metrics["bounds"])))
            self.properties["valid"].setText(f"合格（{len(case['checks'])}項目）")
            self.properties["selection"].setText("なし")
            self.statusBar().showMessage(f"{holes}穴プレートを表示しました — mm・平行投影")
        finally:
            self._syncing = False

    def _tree_selection(self, item, previous):
        if not self._syncing:
            selection = item.data(0, Qt.ItemDataRole.UserRole) if item else None
            if selection:
                self.mode_combo.setCurrentIndex(0 if selection.kind == "face" else 1)
            self.viewport.select(selection)

    def _selection_changed(self, selection):
        if self._syncing:
            return
        self._syncing = True
        try:
            self.tree.setCurrentItem(self.items[(selection.kind, selection.index)] if selection else None)
            if selection:
                self.tree.scrollToItem(self.tree.currentItem())
            text = f"{'面' if selection.kind == 'face' else '稜線'} {selection.index + 1}" if selection else "なし"
            self.properties["selection"].setText(text)
            self.statusBar().showMessage(f"選択：{text}")
        finally:
            self._syncing = False

    def closeEvent(self, event):
        self.viewport.dispose()
        super().closeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self._first_show:
            self._first_show = False
            QTimer.singleShot(0, self.viewport.fit)


def run(holes=4):
    # Import GUI before preparing shapes so missing optional dependencies fail fast.
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("WATCAD")
    cases = prepare_cases()
    window = ViewerWindow(cases, holes)
    window.show()
    return app.exec()
