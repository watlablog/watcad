"""Window-level routing for workbench commands and component navigation."""

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton, QWidget, QSizePolicy

from .assemblyicons import icon
from .assemblyui import AssemblyControls
from .product import ProductHistory
from .pyscript.tree import icon as script_icon
from .sim.controls import SimulationTools, sim_icon
from .sim.mechanism.tools import MotionTools


class Workbenches:
    def __init__(self, w, menus):
        self.w = w
        self.callers = {}
        self.current = "Part Design"
        self.insert = menus["Insert"]
        self.part_actions = self.insert.actions()
        self.insert.addActions(w.reports.actions)
        self.insert.addActions(w.scripts.actions)
        self.add_child = w._action("New Product", lambda: w.active_product.new_child())
        self.add_child.setIcon(icon("Internal"))
        self.insert_component = w._action("Existing Component…", lambda: w.active_product.insert())
        self.insert_component.setIcon(icon("Part"))
        w.assembly = AssemblyControls(w)
        w.simulation_tools = SimulationTools(w)
        self.motion = MotionTools(w)
        self.in_motion = False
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
        for kind in ("Part Design", "Assembly Design", "Simulation"):
            action = w._action(kind, lambda k=kind: self.switch(k))
            action.setIcon(sim_icon(kind) if kind == "Simulation" else icon(kind))
            action.setCheckable(True)
            menus["Start"].addAction(action)
            self.menu.addAction(action)
            self.actions[kind] = action
        self.set_active()

    def set_active(self):
        """Reconcile global actions with the editing target, including paired tabs."""
        w = self.w
        document = w.manager.active_document
        motion = bool(w.active_motion)
        product = isinstance(document, ProductHistory) and not motion
        simulation = not motion and document is not None and document is not w.history
        report = w.reports.active_editor is not None
        scripting = report or w.scripts.active_editor is not None
        active = ("Markdown" if report else "Python Script" if scripting else "Simulation" if simulation or motion
                  else "Assembly Design" if product else "Part Design")
        part = active == "Part Design"
        if self.current != active or self.in_motion != motion:
            self.current = active
            self.in_motion = motion
            for action in self.insert.actions():
                self.insert.removeAction(action)
            self.insert.menuAction().setVisible(not scripting)
            if motion and not scripting:
                self.insert.addAction(self.motion.menu.menuAction())
            elif not scripting:
                self.insert.addActions([self.add_child, self.insert_component] if product
                                       else w.simulation_tools.insert if simulation else self.part_actions)
            if not scripting:
                self.insert.addActions(w.reports.actions)
                self.insert.addActions(w.scripts.actions)
            w.simulation_tools.set_visible(bool(simulation))
            self.motion.toolbar.setVisible(motion and not scripting)
            w.part_toolbar.setVisible(part)
            w.appearance.toolbar.setVisible(part)
            w.assembly.set_active(product)
            self.update_action.setVisible(product)
            w.material_action.setVisible(part or scripting)
            for action in w.measure_actions.values():
                action.setVisible(part or scripting)
        if w.state != "Sketcher":
            w.workbench.setText(f"  {active}  ")
        self.button.setIcon(w.reports.actions[1].icon() if report else script_icon("script") if scripting
                            else sim_icon(active) if simulation or motion else icon(active))
        self.button.setToolTip(active)
        self.button.setAccessibleName(active)
        for kind, action in self.actions.items():
            action.setChecked(w.history is not None and kind == active)
            action.setEnabled(w.can_switch())
        self.button.setEnabled(w.can_switch())
        for action in (*w.reports.actions, *w.scripts.actions):
            action.setEnabled(w.scripts.can_edit())
        for action in (self.add_child, self.insert_component):
            action.setEnabled(product and w.can_switch())

    def switch(self, kind):
        w = self.w
        if not w.can_switch():
            return
        if kind == "Simulation":
            w.simulation_tools.enter()
            self.set_active()
            return
        if w.active_motion:
            if w.active_motion.missing:
                w.active_motion.ws.error(w.active_motion.prompt())
                return
            w.active_motion.leave()
            if kind == "Assembly Design":
                return
        if kind == "Part Design" and w.active_simulation:
            w.active_simulation.leave()
            return
        product = kind == "Assembly Design"
        self.set_active()
        if not w.can_switch() or w.history and product == bool(w.active_product):
            return
        if w.active_product and w.active_product.open_selected_part():
            return
        caller = self.callers.get(w.active_key)
        if product and caller in w.documents:
            w.activate_document(caller)
            if w.active_motion:
                w.active_motion.leave()
            return
        for key in reversed(w.manager._recent):
            if isinstance(w.documents[key].history, ProductHistory) == product:
                w.activate_document(key)
                if product and w.active_motion:
                    w.active_motion.leave()
                if not product and w.active_simulation:
                    w.active_simulation.leave()
                return
        (w.new_product if product else w.new_part)()
