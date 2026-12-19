"""Direct Dimension and Constraints commands, real viewport picks and undo."""

from copy import deepcopy
import os
from pathlib import Path
import sys
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.dimensions import _measure, _text
from watcad.ui import ViewerWindow

LEFT = Qt.MouseButton.LeftButton


def wait(win):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        QApplication.processEvents()
        ed = win.panel
        if (win.history and not win.busy and
                (not ed or (ed.relations.ready and not ed.solving and not ed.constraint_panel.pending))):
            # A solve callback can have just changed the top toolbar layout.
            QApplication.processEvents()
            return
        QTest.qWait(15)
    pytest.fail(win.statusBar().currentMessage())


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication(["constraint-test"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    wait(win)
    yield win
    win.close()
    app.processEvents()


def start(win, empty=True):
    if empty:
        win.new_part()
        wait(win)
    win._open_sketch({"plane": "XY"})
    wait(win)
    return win.panel


def click(ed, xy, modifiers=Qt.KeyboardModifier.NoModifier):
    pos = QPointF(*ed.screen(xy)).toPoint()
    assert ed.view.rect().contains(pos)
    QTest.mouseClick(ed.view, LEFT, modifiers, pos)
    wait(ed.window)


def check(ed, kind):
    widget = ed.constraint_panel.checks[kind]
    assert widget.isEnabled(), (ed.selection, ed.constraint_panel.enabled, ed.prompt())
    QTest.mouseClick(widget, LEFT, pos=QPoint(8, widget.height()//2))
    wait(ed.window)


def capture(win, name):
    if directory := os.environ.get("WATCAD_GUI_ARTIFACTS"):
        QTest.qWait(50)
        assert win.grab().save(str(Path(directory) / f"{name}.png"))


def test_constraints_preview_conflicts_cancel_and_batch_undo(window):
    ed = start(window)
    panel = ed.constraint_panel
    draft = deepcopy(ed.sketch)
    a = sk.add_line(draft, [-38, 10], [-8, 16], auto=False)
    b = sk.add_line(draft, [5, 21], [25, 17], auto=False)
    ed.session.commit(draft)
    ed.draw()
    command = window.sketch_tools.constraints
    QTest.mouseClick(command, LEFT)
    assert panel.isVisible() and not panel.enabled and not panel.ok.isEnabled()
    click(ed, [-23, 13])
    assert panel.enabled == {"fix", "horizontal", "vertical"}
    check(ed, "horizontal")
    assert panel.enabled == {"horizontal"}
    assert ed.sketch == draft and sk.curve(panel.preview.sketch, a) != sk.curve(draft, a)
    QTest.keyClick(ed.view, Qt.Key.Key_Escape)
    assert not panel.isVisible() and ed.sketch == draft and ed.tool == "Select"
    click(ed, [-23, 13])
    click(ed, [15, 19], Qt.KeyboardModifier.ControlModifier)
    QTest.mouseClick(command, LEFT)
    wait(window)
    assert panel.refs == [a, b]
    check(ed, "parallel")
    assert "perpendicular" not in panel.enabled
    check(ed, "equal")
    assert panel.ok.isEnabled() and not ed.sketch["constraints"]
    capture(window, "constraint-preview")
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    assert {c["kind"] for c in ed.sketch["constraints"]} == {"parallel", "equal"}
    assert not panel.isVisible()
    ed.undo()
    assert ed.sketch == draft
    ed.redo()
    ed.selection[:] = [b, a]
    QTest.mouseClick(command, LEFT)
    wait(window)
    assert panel.wanted == {"parallel", "equal"}
    check(ed, "parallel")
    assert panel.checks["perpendicular"].isEnabled()
    QTest.mouseClick(panel.ok, LEFT)
    assert [c["kind"] for c in ed.sketch["constraints"]] == ["equal"]


def test_dimension_circle_switch_duplicate_updates_and_is_read_only(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    circle = sk.add_circle(draft, [-10, 9], 14)
    sk.add_constraint(draft, "diameter", [circle], 28, label=[-35, 29])
    ed.session.commit(draft)
    ed.draw()
    tools = window.sketch_tools
    pref = tools.preferences
    old = pref.value("sketch/radius", False, type=bool)
    existed = pref.contains("sketch/radius")
    try:
        tools.radius.setChecked(False)
        QTest.mouseClick(tools.dimension, LEFT)
        click(ed, [4, 9])
        assert tools.radius.isVisible() and ed.dimensions.preview["kind"] == "diameter"
        tools.radius.click()
        assert pref.value("sketch/radius", type=bool)
        assert ed.dimensions.preview["reference"] and ed.dimensions.preview["kind"] == "radius"
        QTest.keyClick(ed.view, Qt.Key.Key_N)
        assert not ed.input
        capture(window, "dimension-switch")
        click(ed, [17, -16])
        assert ed.tool == "Select" and not tools.radius.isVisible() and not ed.selection
        driving, reference = ed.sketch["constraints"]
        assert _text(reference) == "(R 14)" and ed.session.result.dof == 2
        ed.edit_dimension(reference["id"])
        assert ed.input is None and "Reference" in window.statusBar().currentMessage()
        ed.edit_dimension(driving["id"])
        next(iter(ed.input.fields.values())).setValue(34)
        ed.input.accept()
        wait(window)
        assert _measure(ed.sketch, "radius", [circle]) == pytest.approx(17)
        assert _text(ed.sketch["constraints"][-1]) == "(R 17)"
        assert sk.curve(ed.sketch, circle)["center"] == pytest.approx([-10, 9])
        capture(window, "dimension-reference")
        click(ed, [7, 9])
        QTest.mouseClick(tools.dimension, LEFT)
        assert ed.dimensions.preview["kind"] == "radius"
        ed.escape()
        ed.selection[:] = [("c", driving["id"])]
        ed.delete()
        wait(window)
        assert ed.sketch["constraints"][0]["reference"] and ed.session.result.dof == 3
        ed.undo()
        ed.selection[:] = [("c", reference["id"])]
        ed.delete()
        wait(window)
        assert len(ed.sketch["constraints"]) == 1 and ed.session.result.dof == 2
    finally:
        tools.radius.setChecked(old)
        if not existed:
            pref.remove("sketch/radius")


def test_sketcher_3d_rim_and_point_selection_and_associative_distance(window):
    window._selection_mode("face")
    ed = start(window, empty=False)
    combo = window.mode_combo
    assert [combo.itemText(i) for i in range(4)] == ["All", "Sketch", "Edge", "Point"]
    assert ed.view.mode == "all"
    draft = deepcopy(ed.sketch)
    ring = sk.add_circle(draft, [34, 22], 6)
    line = sk.add_line(draft, [32, 28], [53, 32], auto=False)
    ed.session.commit(draft)
    ed.draw()
    click(ed, [40, 22])
    assert ed.selection == [ring]
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    combo.setCurrentIndex(combo.findData("edge"))
    click(ed, [13, 10], Qt.KeyboardModifier.MetaModifier)
    panel = ed.constraint_panel
    assert ed.selection[-1][0] == "external"
    check(ed, "concentric")
    assert sk.curve(panel.preview.sketch, ring)["center"] == pytest.approx([10, 10])
    capture(window, "external-preview")
    QTest.keyClick(ed.view, Qt.Key.Key_Enter)
    assert len(ed.sketch["external_refs"]) == 1
    combo.setCurrentIndex(combo.findData("point"))
    QTest.mouseClick(window.sketch_tools.dimension, LEFT)
    click(ed, [100, 60])
    assert ed.selection[0][0] == "external" and not ed.dimensions.active
    combo.setCurrentIndex(combo.findData("all"))
    click(ed, [53, 32])
    assert ed.dimensions.active
    click(ed, [58, 50])
    assert ed.sketch["constraints"][-1]["kind"] in ("dx", "dy", "distance")
    assert len(ed.sketch["external_refs"]) == 2
    combo.setCurrentIndex(combo.findData("sketch"))
    assert ed.hit([13, 10]) is None
    combo.setCurrentIndex(combo.findData("all"))
    ed.selection[:] = [line]
    QTest.mouseClick(window.sketch_tools.dimension, LEFT)
    click(ed, [60, 0])
    assert ed.dimensions.preview["kind"] == "angle"
    click(ed, [52, 12])
    assert ed.sketch["constraints"][-1]["kind"] == "angle"
    capture(window, "external-dimension")
    window.finish_sketch()
    wait(window)
    assert window.panel is None and window.viewport.mode == "face"
    assert len(window.history.document.sketches[-1]["external_refs"]) == 3



def test_center_projection_delete_last_constraint_and_reedit_chronology(window):
    ed = start(window, empty=False)
    draft = deepcopy(ed.sketch)
    ring = sk.add_circle(draft, [31, 27], 7)
    ed.session.commit(draft)
    ed.draw()
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    click(ed, [31, 27])
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("point"))
    click(ed, [90, 50], Qt.KeyboardModifier.ControlModifier)
    assert ed.constraint_panel.refs[-1][0] == "external"
    # Pressing Enter immediately after checking must not lose the click
    # while the worker is still evaluating the preview.
    ed.constraint_panel.checks["coincident"].click()
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    wait(window)
    assert ed.tool == "Select"
    assert sk.curve(ed.sketch, ring)["center"] == pytest.approx([90, 50])
    sid = ed.sketch["id"]
    window.finish_sketch()
    wait(window)
    window._open_sketch(None, sid)
    wait(window)
    ed = window.panel
    relation, = ed.sketch["constraints"]
    ed.selection[:] = relation["refs"]
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    wait(window)
    assert ed.constraint_panel.wanted == {"coincident"}
    check(ed, "coincident")
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    assert not ed.sketch.get("external_refs")
    window.finish_sketch()
    wait(window)
    assert not window.history.document.sketch(sid).get("external_refs")
    # Edit the original four circles: the later pocket must not be selectable.
    window._open_sketch(None, window.history.document.sketches[1]["id"])
    wait(window)
    assert not window.panel.relations.centers
    assert len(window.panel.relations.sources) == 20
    assert not any(key[2] == "circle" for key in window.viewport.snapshot["topology_keys"]["edge"] if key)
    window.cancel_command()
    wait(window)
    assert len(window.viewport.snapshot["faces"]) == 10


@pytest.mark.parametrize("modifier", [Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.MetaModifier])
def test_constraints_use_same_selection_before_and_after_opening(window, modifier):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    a = sk.add_line(draft, [-35, 14], [-15, 18], auto=False)
    b = sk.add_line(draft, [20, 16], [40, 12], auto=False)
    ed.session.commit(draft)
    ed.draw()
    panel = ed.constraint_panel
    pa, pb = [-25, 16], [30, 14]
    click(ed, pa)
    click(ed, pb, modifier)
    assert ed.selection == [a, b]
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    wait(window)
    assert panel.refs == [a, b] and panel.checks["parallel"].isEnabled()
    # An unmodified click replaces the selection. Control and Command toggle.
    click(ed, pa)
    assert ed.selection == [a] and panel.refs == [a]
    click(ed, pb)
    assert ed.selection == [b] and panel.refs == [b]
    click(ed, pa, modifier)
    assert ed.selection == [b, a]
    click(ed, pb, modifier)
    assert ed.selection == [a]
    click(ed, [18, -30])
    assert not ed.selection and not panel.enabled
    assert "Ctrl/Command" in ed.prompt() and "check a constraint" in ed.prompt()
    click(ed, pb)
    click(ed, pa, modifier)
    check(ed, "parallel")
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    assert ed.sketch["constraints"][-1]["kind"] == "parallel"


def test_third_line_wins_over_construction_axis_and_reselecting_moves_it_last(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    middle = sk.add_line(draft, [-5, -26], [-5, 35], construction=True, auto=False)
    a = sk.add_line(draft, [-37, -12], [-21, 21], auto=False)
    b = sk.add_line(draft, [15, 18], [27, -10], auto=False)
    ed.session.commit(draft)
    ed.draw()
    panel = ed.constraint_panel
    for xy, modifier in (([-5, 22], Qt.KeyboardModifier.NoModifier),
                         ([-29, 4.5], Qt.KeyboardModifier.ControlModifier),
                         ([21, 4], Qt.KeyboardModifier.MetaModifier)):
        click(ed, xy, modifier)
    assert ed.selection == [middle, a, b]
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    wait(window)
    assert panel.refs == [middle, a, b] and panel.axis_ref == b
    assert panel.checks["symmetry"].isEnabled()
    click(ed, [-5, 22], Qt.KeyboardModifier.ControlModifier)
    assert panel.refs == [a, b] and panel.axis_ref is None
    click(ed, [-5, 22], Qt.KeyboardModifier.MetaModifier)
    assert panel.refs == [a, b, middle] and panel.axis_ref == middle
    assert panel.elements.text().splitlines()[-1] == f"3.  Axis · Line.{middle[1]}"
    assert ed.sketch == draft
    check(ed, "symmetry")
    capture(window, "constraint-symmetry")
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    assert ed.sketch["constraints"][-1]["refs"] == [a, b, middle]
    ed.selection[:] = [b, middle, a]
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    wait(window)
    assert panel.axis_ref == a and not panel.checks["symmetry"].isChecked()
    ed.selection[:] = [b, a, middle]
    panel.refresh()
    wait(window)
    assert panel.checks["symmetry"].isChecked() and panel.refs[-1] == middle
    check(ed, "symmetry")
    panel.ok.click()
    assert not ed.sketch["constraints"]


@pytest.mark.parametrize("open_first", [True, False])
def test_symmetry_rechecks_surviving_order_when_five_picks_drop_to_three(window, open_first):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    a = sk.add_circle(draft, [-20, 18], 8)
    b = sk.add_circle(draft, [22, 22], 6)
    ed.session.commit(draft)
    ed.draw()
    ctrl, cmd = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.MetaModifier
    panel = ed.constraint_panel
    if open_first:
        QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    click(ed, [-28, 18])
    click(ed, [8, 0], ctrl)
    click(ed, [28, 22], cmd)
    if open_first:
        assert panel.refs == [a, sk.H_AXIS, b]
        assert not panel.checks["symmetry"].isEnabled() and panel.axis_ref is None
    click(ed, [0, 0], cmd)
    click(ed, [0, 8], ctrl)
    if not open_first:
        QTest.mouseClick(window.sketch_tools.constraints, LEFT)
        wait(window)
    assert panel.refs == [a, sk.H_AXIS, b, sk.ORIGIN, sk.V_AXIS]
    assert not panel.checks["symmetry"].isEnabled() and panel.axis_ref is None
    click(ed, [0, 0], ctrl)
    assert panel.refs == [a, sk.H_AXIS, b, sk.V_AXIS]
    assert not panel.checks["symmetry"].isEnabled()
    capture(window, "symmetry-four")
    click(ed, [8, 0], cmd)
    assert panel.refs == [a, b, sk.V_AXIS] == ed.selection
    assert panel.axis_ref == sk.V_AXIS and panel.checks["symmetry"].isEnabled()
    capture(window, "symmetry-three")
    check(ed, "symmetry")
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    assert ed.sketch["constraints"][-1]["refs"] == [a, b, sk.V_AXIS]
    ed.undo()
    assert ed.sketch == draft


def test_extra_pick_cancels_preview_and_removal_rechecks_new_third_element(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    a = sk.add_circle(draft, [-20, 18], 8)
    b = sk.add_circle(draft, [22, 22], 6)
    ed.session.commit(draft)
    ed.draw()
    ctrl = Qt.KeyboardModifier.ControlModifier
    panel = ed.constraint_panel
    ed.set_tool("constraints")
    click(ed, [-28, 18])
    click(ed, [28, 22], ctrl)
    click(ed, [0, 8], ctrl)
    check(ed, "symmetry")
    assert panel.ok.isEnabled()
    click(ed, [8, 0], ctrl)
    assert len(ed.selection) == 4 and panel.axis_ref is None
    assert not panel.ok.isEnabled() and panel.preview is None
    assert not panel.checks["symmetry"].isEnabled() and ed.sketch == draft
    click(ed, [0, 8], ctrl)
    assert panel.refs == [a, b, sk.H_AXIS] and panel.axis_ref == sk.H_AXIS
    assert panel.checks["symmetry"].isEnabled() and not panel.checks["symmetry"].isChecked()
    check(ed, "symmetry")
    panel.ok.click()
    assert ed.sketch["constraints"][-1]["refs"] == [a, b, sk.H_AXIS]


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS Control-click mapping")
def test_mac_control_context_gesture_toggles_while_plain_right_click_still_opens_reset(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    a = sk.add_line(draft, [-38, 10], [-8, 16], auto=False)
    b = sk.add_line(draft, [5, 21], [25, 17], auto=False)
    ed.session.commit(draft)
    ed.draw()
    click(ed, [-23, 13])
    pos = QPointF(*ed.screen([15, 19])).toPoint()
    control = (Qt.KeyboardModifier.ControlModifier if QApplication.testAttribute(
        Qt.ApplicationAttribute.AA_MacDontSwapCtrlAndMeta) else Qt.KeyboardModifier.MetaModifier)
    QTest.mouseClick(ed.view, Qt.MouseButton.RightButton, control, pos)
    wait(window)
    assert ed.selection == [a, b] and not QApplication.activePopupWidget()
    QTest.mouseClick(ed.view, Qt.MouseButton.RightButton, pos=pos)
    wait(window)
    menu = QApplication.activePopupWidget()
    assert menu and any(a.text() == "Reset Property" for a in menu.actions())
    menu.hide()


def test_coincident_preview_and_commit_follow_pick_order_after_undo(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    a = sk.point(draft, [-24, 16])
    b = sk.point(draft, [18, -12])
    ed.session.commit(draft)
    ed.draw()
    panel = ed.constraint_panel
    for first, second, modifier in ((a, b, Qt.KeyboardModifier.ControlModifier),
                                    (b, a, Qt.KeyboardModifier.MetaModifier)):
        target = sk.position(draft, first)
        click(ed, target)
        click(ed, sk.position(draft, second), modifier)
        QTest.mouseClick(window.sketch_tools.constraints, LEFT)
        wait(window)
        assert panel.refs == [first, second]
        check(ed, "coincident")
        assert ed.sketch == draft
        for ref in (a, b):
            assert sk.position(panel.preview.sketch, ref) == pytest.approx(target)
        QTest.keyClick(ed.view, Qt.Key.Key_Return)
        wait(window)
        assert ed.sketch["constraints"][-1]["kind"] == "coincident"
        for ref in (a, b):
            assert sk.position(ed.sketch, ref) == pytest.approx(target)
        ed.undo()
        wait(window)
        assert ed.sketch == draft


def test_dimension_entry_and_edit_retain_original_pick_order(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    left = sk.point(draft, [-20, 15])
    right = sk.point(draft, [20, 15])
    ed.session.commit(draft)
    ed.draw()
    click(ed, [20, 15])
    click(ed, [-20, 15], Qt.KeyboardModifier.ControlModifier)
    QTest.mouseClick(window.sketch_tools.dimension, LEFT)
    wait(window)
    assert ed.dimensions.preview["kind"] == "dx"
    QTest.keyClick(ed.view, Qt.Key.Key_N)
    for value in (-60, -25):
        next(iter(ed.input.fields.values())).setValue(value)
        ed.input.accept()
        wait(window)
        dimension, = ed.sketch["constraints"]
        assert dimension["refs"] == [right, left] and dimension["value"] == value
        assert sk.position(ed.sketch, right) == pytest.approx([20, 15])
        assert sk.position(ed.sketch, left) == pytest.approx([20 + value, 15])
        if value == -60:
            ed.edit_dimension(dimension["id"])
    ed.undo()
    assert sk.position(ed.sketch, left) == pytest.approx([-40, 15])


def test_endpoint_symmetry_centers_free_length_line_in_preview_and_commit(window):
    ed = start(window)
    draft = deepcopy(ed.sketch)
    line = sk.add_line(draft, [24, 12], [32, 12], auto=True)
    left, right = sk.endpoints(draft, line)
    ed.session.commit(draft)
    ed.draw()
    click(ed, [24, 12])
    click(ed, [32, 12], Qt.KeyboardModifier.ControlModifier)
    click(ed, [0, 8], Qt.KeyboardModifier.ControlModifier)
    QTest.mouseClick(window.sketch_tools.constraints, LEFT)
    wait(window)
    assert ed.constraint_panel.refs == [left, right, sk.V_AXIS]
    check(ed, "symmetry")
    assert ed.sketch == draft
    preview = ed.constraint_panel.preview
    assert sk.position(preview.sketch, left) == pytest.approx([-4, 12])
    assert sk.position(preview.sketch, right) == pytest.approx([4, 12])
    QTest.keyClick(ed.view, Qt.Key.Key_Return)
    wait(window)
    assert ed.sketch == preview.sketch
    assert [c["kind"] for c in ed.sketch["constraints"]] == ["horizontal", "symmetry"]
    assert ed.session.result.dof == 2
    ed.undo()
    assert ed.sketch == draft
