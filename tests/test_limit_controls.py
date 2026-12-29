"""Exercise the Pad/Pocket controls in memory. No window, VTK view or mouse."""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from watcad.document import PartDocument, sample_document
from watcad.panels import FeaturePanel


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["limit-controls"])


def editor(doc, feature):
    panel = FeaturePanel(doc, feature, None)
    panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    return panel


def test_second_side_activation_retention_and_commit(app):
    doc = sample_document()
    panel = editor(doc, doc.features[0])
    assert not panel.more.isChecked() and not panel.second_enabled.isChecked()
    panel.more.click()
    assert not panel._second_box.isHidden()
    panel.normal.click()
    panel.set_reference({"kind": "global", "axis": "Z"})
    panel.reverse.click()
    assert "second_limit" not in panel.values()
    panel.second.length.setValue(4.)
    assert panel.second_enabled.isChecked()
    panel.second_enabled.click()
    assert panel.second.length.value() == 4. and "second_limit" not in panel.values()
    panel.second.type.setCurrentText("To Plane")
    assert panel.second_enabled.isChecked() and panel.target == "second"
    assert not panel.ok.isEnabled()
    panel.second_enabled.click()
    panel.select_plane("second", {"plane": "XY"})
    assert panel.second_enabled.isChecked() and panel.ok.isEnabled()
    panel.more.click()
    assert panel.values()["second_limit"]["limit_plane"] == {"plane": "XY"}
    again = editor(doc, panel.values())
    assert again.more.isChecked() and again.second_enabled.isChecked()
    again.second_enabled.click()
    assert "second_limit" not in again.values()
    assert editor(doc, again.values()).second.support is None


def test_direction_precedes_plane_and_only_accepted_pick_reverses(app):
    doc = sample_document()
    panel = editor(doc, doc.features[0])
    panel.first.type.setCurrentText("To Plane")
    assert panel.target == "first"
    panel.normal.click()
    assert panel.target == "direction"
    panel.normal.click()
    assert panel.target == "first"

    def check(side, support):
        if support["plane"] == "YZ":
            raise ValueError("parallel")
        return True

    panel.check_plane = check
    panel.select_plane("first", {"plane": "YZ"})
    assert not panel.reverse.isChecked() and not panel.ok.isEnabled()
    assert panel.first.support is None and "parallel" in panel.error.text()
    panel.select_plane("first", {"plane": "XY"})
    assert panel.reverse.isChecked() and panel.ok.isEnabled()
    panel.first.type.setCurrentText("Length")
    assert "limit_plane" not in panel.values()


def test_through_all_offered_only_for_positive_cutting_pocket(app):
    doc = sample_document()
    for feature in doc.features:
        panel = editor(doc, feature)
        for side in (panel.first, panel.second):
            assert (side.type.findText("Through All") >= 0) == (feature["kind"] == "Pocket")
    panel.second.type.setCurrentText("Through All")
    assert panel.values()["through_all"] and panel.values()["second_limit"]["through_all"]
    assert not panel.first.length.isEnabled() and not panel.second.length.isEnabled()

    doc = PartDocument()
    other = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [], body_id=other)
    negative = editor(doc, doc.add_feature("Pocket", profile["id"]))
    assert all(fields.type.findText("Through All") < 0 for fields in negative.limits.values())
