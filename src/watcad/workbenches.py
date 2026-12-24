"""Window-level routing for workbench commands and component navigation."""

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton, QWidget, QSizePolicy

from .assemblyicons import icon
from .assemblyui import AssemblyControls
from .product import ProductHistory


class Workbenches:
    def __init__(self, w, menus):
        self.w = w
        self.callers = {}
        self.product_mode = False
        self.insert = menus["Insert"]
        self.part_actions = self.insert.actions()
        self.add_child = w._action("New Product", lambda: w.active_product.new_child())
        self.add_child.setIcon(icon("Internal"))
        self.insert_component = w._action("Existing Component…", lambda: w.active_product.insert())
        self.insert_component.setIcon(icon("Part"))
        w.assembly = AssemblyControls(w)
        self.update_action = w.view_toolbar.addWidget(w.assembly.update_button)
        self.update_action.setVisible(False)
        w.assembly.set_active(False)
        bar = QToolBar("Workbenches", w)
        bar.setMovable(False)
        w.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        self.button = QToolButton()
        self.button.setIconSize(QSize(28, 28))
        self.button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bar.addWidget(self.button)
        self.menu = QMenu(self.button)
        self.button.setMenu(self.menu)
        self.actions = {}
        for kind in ("Part Design", "Assembly Design"):
            action = w._action(kind, lambda k=kind: self.switch(k))
            action.setIcon(icon(kind))
            action.setCheckable(True)
            menus["Start"].addAction(action)
            self.menu.addAction(action)
            self.actions[kind] = action
        self.set_active(False)

    def set_active(self, product):
        w = self.w
        active = "Assembly Design" if product else "Part Design"
        if self.product_mode != product:
            self.product_mode = product
            for action in self.insert.actions():
                self.insert.removeAction(action)
            self.insert.addActions([self.add_child, self.insert_component] if product else self.part_actions)
            w.part_toolbar.setVisible(not product)
            w.appearance.toolbar.setVisible(not product)
            w.assembly.set_active(product)
            self.update_action.setVisible(product)
            w.material_action.setVisible(not product)
            for action in w.measure_actions.values():
                action.setVisible(not product)
        if w.state != "Sketcher":
            w.workbench.setText(f"  {active}  ")
        self.button.setIcon(icon(active))
        self.button.setToolTip(active)
        self.button.setAccessibleName(active)
        for kind, action in self.actions.items():
            action.setChecked(w.history is not None and kind == active)
            action.setEnabled(w.can_switch())
        self.button.setEnabled(w.can_switch())
        for action in (self.add_child, self.insert_component):
            action.setEnabled(product and w.can_switch())

    def switch(self, kind):
        w = self.w
        product = kind == "Assembly Design"
        self.set_active(bool(w.active_product))
        if not w.can_switch() or w.history and product == bool(w.active_product):
            return
        if w.active_product and w.active_product.open_selected_part():
            return
        caller = self.callers.get(w.active_key)
        if product and caller in w.documents:
            w.activate_document(caller)
            return
        for key in reversed(w.manager._recent):
            if isinstance(w.documents[key].history, ProductHistory) == product:
                w.activate_document(key)
                return
        (w.new_product if product else w.new_part)()
