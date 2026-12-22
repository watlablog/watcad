"""Select branches and split pieces without ever using VTK cell numbers as history."""
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from .panels import panel_button


class GeometryResults(QWidget):
    """The list and the 3D view use the same ordered set of preview candidates."""

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.regions = panel.kind in ("Split", "Trim")
        self.choices = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        layout.addLayout(header)
        if self.regions:
            self.mode = QComboBox()
            self.mode.addItem("Elements to keep", "keep")
            self.mode.addItem("Elements to remove", "remove")
            self.mode.setCurrentIndex(int(bool(panel.params.get("remove"))))
            self.mode.currentIndexChanged.connect(self._invert)
            header.addWidget(self.mode)
            header.addStretch()
            panel_button(header, "Reset", self.reset)
        else:
            self.label = QLabel()
            header.addWidget(self.label, 1)
            panel_button(header, "Select All", self.reset)
        self.listing = QListWidget()
        self.listing.setAccessibleName("Pieces" if self.regions else "Solutions")
        self.listing.setAlternatingRowColors(True)
        self.listing.itemChanged.connect(self._changed)
        layout.addWidget(self.listing)
        self.hide()

    @property
    def active(self):
        return bool(self.choices) and not self.panel.target and not self.isHidden()

    def included(self):
        exclude = self.regions and self.mode.currentData() == "remove"
        return {i for i in range(self.listing.count())
                if (self.listing.item(i).checkState() == Qt.CheckState.Checked) != exclude}

    def hint(self):
        if self.regions:
            return "Click a piece to toggle it. Red translucent pieces will be removed."
        return "Click a result in 3D or select solutions in the list. Select All keeps every branch."

    def clear(self):
        self.hide()
        self.choices = []
        for field in ("selected", "keep", "remove"):
            self.panel.params.pop(field, None)

    def load(self, value):
        self.choices = value.get("regions" if self.regions else "candidates", [])
        if len(self.choices) <= 1:
            self.hide()
            return
        keys = {c["key"] for c in value.get("components", ()) if "key" in c}
        keys = keys or set(self.panel.params.get("selected", ()))
        with QSignalBlocker(self.listing):
            self.listing.clear()
            for index, entry in enumerate(self.choices):
                if self.regions:
                    checked = bool(entry["selected"]) != bool(self.mode.currentIndex())
                    kind = "Area" if "area" in entry else "Length"
                    unit = "mm²" if kind == "Area" else "mm"
                    source = f"Input {entry['source'] + 1}    ·    " if self.panel.kind == "Trim" else ""
                    name = source + f"Piece {index + 1}    ·    {entry[kind.lower()]:.5g} {unit}"
                else:
                    checked = not keys or entry["key"] in keys
                    type_name = entry["kind"] if entry["kind"] != "Composite" else "Contour"
                    name = f"Solution {index + 1}    ·    {type_name}"
                    if "length" in entry:
                        name += f"    ·    {entry['length']:.5g} mm"
                row = QListWidgetItem(name, self.listing)
                row.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.listing.setFixedHeight(self.listing.sizeHintForRow(0) * min(len(self.choices), 4) + 6)
        if not self.regions:
            self.label.setText(f"Results    ·    {len(self.choices)} solutions")
        self.show()
        self.panel.adjustSize()

    def _invert(self):
        # Changing how the selection is expressed must preserve the model.
        with QSignalBlocker(self.listing):
            for i in range(self.listing.count()):
                self.toggle(i)

    def toggle(self, index):
        item = self.listing.item(index)
        if item and not self.panel._busy:
            self.listing.scrollToItem(item)
            item.setCheckState(Qt.CheckState.Checked if item.checkState() == Qt.CheckState.Unchecked
                               else Qt.CheckState.Unchecked)

    def reset(self):
        self.clear()
        if not self.regions and "nearest" in self.panel.fields:
            with QSignalBlocker(self.panel.fields["nearest"]):
                self.panel.fields["nearest"].setChecked(False)
            self.panel.params["nearest"] = False
        self.panel._changed(results_changed=True)

    def _changed(self, item):
        p = self.panel
        if self.regions:
            i = self.listing.row(item)
            siblings = [j for j, c in enumerate(self.choices) if c["source"] == self.choices[i]["source"]]
            if len(siblings) == 2:
                # Switch sides in one click, including a Trim where retaining
                # three of the four pieces would produce a non-manifold edge.
                opposite = self.listing.item(siblings[1] if siblings[0] == i else siblings[0])
                with QSignalBlocker(self.listing):
                    opposite.setCheckState(Qt.CheckState.Checked if item.checkState() == Qt.CheckState.Unchecked
                                           else Qt.CheckState.Unchecked)
            if not self.included().intersection(siblings):
                with QSignalBlocker(self.listing):
                    self.toggle(i)
                p.set_error("Keep at least one piece of each input.")
                return
        selected = [entry for i, entry in enumerate(self.choices)
                    if self.listing.item(i).checkState() == Qt.CheckState.Checked]
        remove = self.regions and self.mode.currentData() == "remove"
        if len(selected) == (len(self.choices) if remove else 0):
            with QSignalBlocker(self.listing):
                self.toggle(self.listing.row(item))
            p.set_error("Keep at least one result.")
            return
        if self.regions:
            for key in ("keep", "remove"):
                p.params.pop(key, None)
            if "both" in p.fields:
                with QSignalBlocker(p.fields["both"]):
                    p.fields["both"].setChecked(False)
                p.params["both"] = False
            if remove and not selected:
                selected = self.choices
                remove = False
            p.params["remove" if remove else "keep"] = [list(entry["point"]) for entry in selected]
        else:
            if "nearest" in p.fields:
                with QSignalBlocker(p.fields["nearest"]):
                    p.fields["nearest"].setChecked(False)
                p.params["nearest"] = False
            if len(selected) == len(self.choices):
                p.params.pop("selected", None)
            else:
                p.params["selected"] = [entry["key"] for entry in selected]
        p._changed(results_changed=True)
