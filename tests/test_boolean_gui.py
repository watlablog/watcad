"""Boolean tools through the desktop UI and the real modeling worker."""

import math
import sys
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui_helpers import activate_window, assert_button_label_visible, assert_ok_visible, sample_window
from test_file_gui import ready
from test_part_tree import capture, choose, click, context, select_top
from watcad import sketch as sk
from watcad.document import PartDocument, circle, rectangle
from watcad.references import PLANES


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-booleans"])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda typ, exc, tb: errors.append(exc))
    w = sample_window()
    w.resize(1330, 850)
    w.show()
    ready(w)
    yield w
    w.close()
    app.processEvents()
    assert not errors, errors


def settle(w):
    limit = time.monotonic() + 40
    while w.busy or (w.boolean_command and (w.panel.waiting or w.panel.auto_preview.isActive())):
        assert time.monotonic() < limit, w.statusBar().currentMessage()
        QTest.qWait(20)
    QApplication.processEvents()


def install(w, doc):
    w._reset(doc)
    ready(w)
    assert len(w.history.document.bodies) == len(doc.bodies), w.statusBar().currentMessage()
    w.viewport.fit()


def pad(doc, owner, entity, height, z=0):
    support = {"isolated": dict(PLANES["XY"], o=[0, 0, z])} if z else {"plane": "XY"}
    sid = doc.add_sketch(support, [entity], body_id=owner)["id"]
    return doc.add_feature("Pad", sid, length=height)


def displayed(w):
    return {f["body_id"] for f in w.visible_snapshot["faces"]}


def test_multi_tool_order_one_undo_work_object_and_delete(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(-25, -20, 50, 40), 10)
    a, b = (doc.add_body()["id"] for _ in range(2))
    for i, owner in enumerate((a, b)):
        pad(doc, owner, circle(24 - 48*i, 0, 14), 19)
    install(w, doc)
    click(w, ("body", b))
    click(w, ("body", a), Qt.KeyboardModifier.ControlModifier)
    assert [a.data() for a in w.boolean_actions] == ["Add", "Remove", "Assemble", "Intersect",
                                                     "UnionTrim", "RemoveLump"]
    w.boolean_actions[0].trigger()
    panel = w.panel
    assert panel.tools == [b, a] and panel.owner == 0
    choose(context(w, ("body", 0)), "Hide")
    assert displayed(w) == {a, b} and panel.tools == [b, a]
    choose(context(w, ("body", 0)), "Show")
    assert displayed(w) == {0, a, b} and panel.tools == [b, a]
    panel.move_tool(-1)
    assert panel.tools == [a, b]
    panel.preview.click()
    settle(w)
    assert w.preview_active and displayed(w) == {0}, panel.error.text()
    activate_window(w, w.tree)
    assert_ok_visible(panel)
    capture(w, "boolean-add", panel)
    QTest.keyClick(w.tree, Qt.Key.Key_Return)
    settle(w)
    assert w.panel is None and w.active_body_id == 0
    first, second = w.history.document.features[-2:]
    assert [first["tool_body_id"], second["tool_body_id"]] == [a, b]
    assert w.items["body", b].parent() is w.items["feature", second["id"]]
    assert len(w.history.undo_stack) == 1
    capture(w, "boolean-tree")
    w.undo()
    assert displayed(w) == {a, b, 0}
    w.redo()
    assert displayed(w) == {0}
    w.define_in_work_object(a)
    assert displayed(w) == {a}
    w.toggle_body(0)
    ready(w)
    assert displayed(w) == {0, a}
    assert w.visible_snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(20000)
    w.define_in_work_object(0)
    assert displayed(w) == {0}
    click(w, ("feature", second["id"]))
    w.delete_selected()
    ready(w)
    assert w.delete_dialog is None and displayed(w) == {0, b}
    assert w.items["body", b].parent() is w.items["part", None]


def point(w, xyz):
    return QPoint(*(round(a) for a in w.viewport.qt_position(xyz)))


def test_union_trim_split_cylinder_click_and_reedit(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(-35, -22, 70, 44), 10)
    tool = doc.add_body()["id"]
    cylinder = pad(doc, tool, circle(0, 0, 20), 28)
    doc.add_feature("Pad", cylinder["sketch_id"], reverse=True, length=12)
    install(w, doc)
    w.viewport.camera_position = [(0, -200, 35), (0, 0, 5), (0, 0, 1)]
    w.viewport.camera.parallel_scale = 43
    w.viewport.redraw()
    w.start_feature("UnionTrim")
    panel = w.panel
    activate_window(panel, panel.target)
    assert not panel.ok.isEnabled()
    activate_window(w, w.viewport)
    QTest.mouseClick(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=point(w, (0, -10, 21)))
    settle(w)
    assert panel.tools == [tool] and panel.records, panel.error.text()
    top = point(w, (0, -10, 21))
    bottom = point(w, (0, -10, -8))
    first = panel.overlay.pick(top.x(), top.y())
    second = panel.overlay.pick(bottom.x(), bottom.y())
    assert first and second and first != second
    assert panel.records[first]["side"] == panel.records[second]["side"] == "tool"
    QTest.mouseClick(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=bottom)
    assert panel.marks == {second: "remove"}
    assert panel.overlay.parts[second][0].prop.opacity == pytest.approx(.35)
    settle(w)
    assert panel.result is not None and w.preview_active, panel.error.text()
    assert panel.overlay.parts[second][0].prop.opacity == pytest.approx(.35)
    for action, shown in (("Hide", False), ("Show", True)):
        choose(context(w, ("body", tool)), action)
        assert panel.tools == [tool] and panel.marks == {second: "remove"} and w.preview_active
        assert bool(panel.overlay.parts[second][0].visibility) == shown
        assert (panel.overlay.pick(bottom.x(), bottom.y()) == second) == shown
        assert not displayed(w)  # No duplicate solid on top of the split actors.
    capture(w, "union-trim", panel)
    assert_ok_visible(panel)
    assert_button_label_visible(panel.pick_buttons["remove"])
    activate_window(panel, panel.target)
    assert_ok_visible(panel)
    activate_window(w, w.viewport)
    assert_ok_visible(panel)
    QTest.mouseClick(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=bottom)
    assert not panel.marks and not panel.ok.isEnabled()
    panel.pick_buttons["keep"].click()
    QTest.mouseClick(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=top)
    assert panel.overlay.states[second] == "remove"
    settle(w)
    assert_button_label_visible(panel.pick_buttons["keep"])
    panel.ok.click()
    settle(w)
    assert w.panel is None
    assert w.history.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(30800+1800*math.pi)
    assert displayed(w) == {0}
    fid = w.history.document.features[-1]["id"]
    w._edit_item(w.items["feature", fid])
    settle(w)
    assert w.panel.marks == {first: "keep"} and w.panel.result
    for action, shown in (("Hide", False), ("Show", True)):
        choose(context(w, ("body", tool)), action)
        assert bool(w.panel.overlay.parts[first][0].visibility) == shown
        assert w.panel.tools == [tool] and w.panel.marks == {first: "keep"}
    w.escape()
    assert displayed(w) == {0} and w.viewport.region_bounds is None


def test_lump_fill_list_and_cancel(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(-20, -15, 40, 30), 20)
    tool = doc.add_body()["id"]
    pad(doc, tool, rectangle(-10, -10, 20, 20), 10, z=5)
    doc.add_boolean("Remove", tool)
    install(w, doc)
    w.start_feature("RemoveLump")
    settle(w)
    panel = w.panel
    assert panel.records and panel.cavities.isEnabled(), panel.error.text()
    cavity = next(k for k, r in panel.records.items() if r["side"] == "cavity")
    row = next(panel.region_list.item(i) for i in range(panel.region_list.count())
               if "Cavity" in panel.region_list.item(i).text())
    pos = panel.region_list.visualItemRect(row).center()
    QTest.mouseClick(panel.region_list.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    settle(w)
    assert panel.marks == {cavity: "fill"} and panel.result, panel.error.text()
    activate_window(w, w.viewport)
    assert_ok_visible(panel)
    assert_button_label_visible(panel.pick_buttons["remove"])
    capture(w, "boolean-cavity", panel)
    panel.cancel.click()
    assert w.history.snapshot["bodies"][0]["metrics"]["void_count"] == 1
    w.start_feature("RemoveLump")
    settle(w)
    w.panel.cavities.click()
    QTest.mouseClick(w.viewport.interactor, Qt.MouseButton.LeftButton, pos=point(w, (0, 0, 10)))
    assert w.panel.marks == {cavity: "fill"}
    w.panel.ok.click()
    settle(w)
    assert not w.panel and w.history.snapshot["bodies"][0]["metrics"]["void_count"] == 0


def test_error_then_warning_and_empty_operand(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 10, 10), 10)
    tool = doc.add_body()["id"]
    pad(doc, tool, rectangle(20, 20, 10, 10), 10)
    empty = doc.add_body()["id"]
    install(w, doc)
    click(w, ("body", tool))
    w.start_feature("Intersect")
    activate_window(w, w.tree)
    assert_ok_visible(w.panel)
    w.panel.ok.click()
    settle(w)
    assert w.rebuild_warning.error and w.panel.error.text() and not w.history.undo_stack
    w.escape()
    w.start_feature("Remove")
    click(w, ("body", tool))
    click(w, ("body", empty))
    assert_ok_visible(w.panel)
    w.panel.ok.click()
    settle(w)
    assert w.panel is None and not w.rebuild_warning.error and w.rebuild_warning.isVisible()
    assert len(w.history.snapshot["boolean_warnings"]) == 2
    assert w.items["body", empty].parent().text(0).startswith("Remove.")
    assert len(w.history.undo_stack) == 1


def test_empty_tool_receives_sketch_on_pre_operation_target_and_negative_pocket(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 40, 30), 10)
    owner = doc.add_body()["id"]
    install(w, doc)
    pos = click(w, ("body", owner))
    w.part_tree.menu(pos)
    menu = QApplication.activePopupWidget()
    submenu = next(a.menu() for a in menu.actions() if a.text() == "Boolean Operations")
    action = next(a for a in submenu.actions() if a.text() == "Assemble")
    menu.close()
    action.trigger()
    activate_window(w, w.tree)
    assert_ok_visible(w.panel)
    w.panel.ok.click()
    settle(w)
    op = w.history.document.consumer(owner)
    assert op and w.rebuild_warning.isVisible() and displayed(w) == {0}
    w.define_in_work_object(owner)
    assert not displayed(w)
    w.toggle_body(0)
    ready(w)
    top = select_top(w)
    w.start_sketch()
    assert w.panel.sketch["support"]["feature"] == top["feature"]
    sk.add_rectangle(w.panel.sketch, [5, 6], [15, 16])
    w.finish_sketch()
    ready(w)
    sid = w.history.document.sketches[-1]["id"]
    assert w.selected_key == ("sketch", sid)
    w.start_feature("Pocket")
    assert all(f.type.findText("Through All") == -1 for f in w.panel.limits.values())
    w.panel.length.setValue(6)
    w.evaluate_feature(True)
    ready(w)
    assert not w.panel, w.statusBar().currentMessage()
    assert w.history.document.negative(owner)
    assert w.history.document.step_ids()[-1] == op["id"]
    assert w.active_body_id == owner and displayed(w) == {owner, 0}
    w.toggle_body(0)
    assert displayed(w) == {owner}
    w.define_in_work_object(0)
    assert w.history.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(11400)
    assert not w.history.snapshot["boolean_warnings"]
    w._edit_item(w.items["feature", op["id"]])
    settle(w)
    assert "Remove" in w.panel.tools_list.item(0).text()
    w.escape()


def test_target_change_and_failed_lump_preview_do_not_commit(window):
    w = window
    doc = PartDocument()
    target, tool = (doc.add_body()["id"] for _ in range(2))
    pad(doc, target, rectangle(0, 0, 30, 30), 10)
    pad(doc, tool, rectangle(10, -5, 10, 40), 15)
    install(w, doc)
    click(w, ("body", tool))
    w.start_feature("Remove")
    w.panel.target.setCurrentIndex(w.panel.target.findData(target))
    w.panel.ok.click()
    settle(w)
    assert w.active_body_id == target and displayed(w) == {target}
    w.start_feature("RemoveLump")
    settle(w)
    panel = w.panel
    a, b = panel.records
    panel.mark(a)
    panel.mark(b)
    settle(w)
    assert panel.error.text() and panel.overlay.invalid and not panel.result
    assert len(w.history.undo_stack) == 1
    panel.mark(a)
    settle(w)
    assert panel.result and not w.rebuild_warning.error
    panel.ok.click()
    settle(w)
    assert not w.panel and w.history.snapshot["bodies"][target]["metrics"]["volume"] == pytest.approx(3000)



def test_reedit_unrelated_later_body_and_reject_future_tools(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 30, 30), 10)
    tool = doc.add_body()["id"]
    pad(doc, tool, rectangle(5, 5, 5, 5), 5)
    other = doc.add_body()["id"]
    op = doc.add_boolean("Remove", tool)
    later = pad(doc, other, rectangle(50, 5, 5, 5), 12)
    install(w, doc)
    w.define_in_work_object(tool)
    w.toggle_body(0)
    ready(w)
    assert displayed(w) == {0, tool}
    w._edit_item(w.items["feature", later["id"]])
    assert w.panel.sketch.currentData() == later["sketch_id"]
    w.panel.length.setValue(15)
    w.evaluate_feature(True)
    ready(w)
    assert not w.panel and displayed(w) == {0, tool}
    assert w.history.snapshot["bodies"][other]["metrics"]["volume"] == pytest.approx(375)
    w._edit_item(w.items["feature", op["id"]])
    settle(w)
    click(w, ("body", other))
    assert w.panel.tools == [tool] and "later" in w.panel.error.text()
    w.escape()
    assert w.active_body_id == tool and displayed(w) == {0, tool}


def test_preselected_face_and_edge_share_one_intersection_tool(window):
    w = window
    doc = PartDocument()
    pad(doc, 0, rectangle(0, 0, 20, 20), 10)
    tool = doc.add_body()["id"]
    pad(doc, tool, rectangle(10, 5, 20, 10), 14)
    install(w, doc)
    index = next(f["index"] for f in w.visible_snapshot["faces"] if f["body_id"] == tool)
    edge = w.visible_snapshot["edge_body_ids"].index(tool)
    w.part_selection.pick(("face", index))
    w.part_selection.pick(("edge", edge), toggle=True)
    original = w.part_selection.capture()
    w.start_feature("Intersect")
    assert w.panel.tools == [tool]
    w.panel.preview.click()
    settle(w)
    assert w.preview_active
    w.escape()
    assert w.part_selection.capture() == original
    w.start_feature("Intersect")
    QTest.keyClick(w.panel, Qt.Key.Key_Return)
    settle(w)
    assert w.panel is None and displayed(w) == {0}
    assert w.history.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(1000)


def test_pasted_nested_tool_shows_missing_support_then_auto_repairs(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    w = window
    doc = PartDocument()
    support = pad(doc, 0, rectangle(0, 0, 40, 30), 10)
    target = doc.add_body()["id"]
    pad(doc, target, rectangle(0, 0, 20, 20), 15)
    tool = doc.add_body()["id"]
    profile = doc.add_sketch({"feature": support["id"], "role": 2}, [rectangle(2, 2, 4, 4)], body_id=tool)
    doc.add_feature("Pad", profile["id"], length=8)
    doc.add_boolean("Remove", tool, body_id=target)
    install(w, doc)
    click(w, ("body", target))
    w.body_commands.copy_action.trigger()
    ready(w)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No)
    w.new_part()
    ready(w)
    w.body_commands.paste_action.trigger()
    ready(w)
    broken = w.history.document.bodies[-1]
    assert "pending" in broken
    root = w.items["body", broken["id"]]
    removal = next(root.child(i) for i in range(root.childCount()) if root.child(i).text(0).startswith("Remove."))
    operand = removal.child(0)
    assert operand.child(0).child(0).child(0).text(0) == "Missing Support"
    w._edit_item(operand)
    dialog = w.body_commands.dialog
    dialog.retry.click()
    ready(w)
    assert dialog.preview, dialog.message.text()
    dialog.ok.click()
    ready(w)
    assert "pending" not in w.history.document.body(broken["id"])
    assert w.history.snapshot["bodies"][broken["id"]]["metrics"]["volume"] == pytest.approx(5920)



def test_manual_example_opens_and_changes_retained_side(window, monkeypatch):
    from pathlib import Path
    from test_file_gui import choose
    w = window
    path = Path(__file__).resolve().parents[1] / "docs" / "m27" / "Union Trim.watPart"
    choose(monkeypatch, path)
    w.open_action.trigger()
    ready(w)
    assert w.history.session.path == path
    op = w.history.document.features[-1]
    assert op["name"] == "UnionTrim.1" and op["remove"]
    assert "refine" not in op
    split_count = w.history.snapshot["bodies"][0]["metrics"]["face_count"]
    w._edit_item(w.items["feature", op["id"]])
    settle(w)
    panel = w.panel
    assert panel.result and not w.history.dirty
    assert panel.result[0].features[-1]["refine"]
    assert panel.result[1]["bodies"][0]["metrics"]["face_count"] == split_count - 1
    assert panel.overlay.parts[op["remove"][0]][0].prop.opacity == pytest.approx(.35)
    panel.clear_marks()
    panel.pick_buttons["keep"].click()
    panel.mark(op["remove"][0])
    settle(w)
    assert panel.result
    panel.ok.click()
    settle(w)
    assert w.history.snapshot["bodies"][0]["metrics"]["volume"] == pytest.approx(30800 + 1200*math.pi)
    w.undo()
    assert not w.history.dirty
    assert "refine" not in w.history.document.features[-1]
    assert w.history.snapshot["bodies"][0]["metrics"]["face_count"] == split_count


@pytest.mark.parametrize("protect", ["support", "color", "none"])
def test_explicit_legacy_trim_edit_respects_dependencies_and_styles(window, protect):
    from test_boolean_refine import legacy_plate
    doc, _, original, index = legacy_plate()
    trim = doc.features[-1]
    rim = original["topology_keys"]["edge"][index]
    if protect == "support":
        fid, role = rim[3][0]
        doc.add_sketch({"feature": fid, "role": role}, [circle(10, -10, 3)])
    elif protect == "color":
        doc.appearance[rim] = {"color": "#2255dd"}
    w = window
    install(w, doc)
    w._edit_item(w.items["feature", trim["id"]])
    settle(w)
    assert w.panel.result and "refine" not in w.history.document.features[-1]
    expected = protect != "none"
    assert (rim in w.panel.result[1]["topology_keys"]["edge"]) == expected
    w.panel.ok.click()
    settle(w)
    assert w.panel is None
    assert (rim in w.history.snapshot["topology_keys"]["edge"]) == expected
    assert ("refine" in w.history.document.features[-1]) != expected
    assert w.history.document.appearance == doc.appearance
    if not expected:
        w.undo()
        assert rim in w.history.snapshot["topology_keys"]["edge"]
        w.redo()
        assert rim not in w.history.snapshot["topology_keys"]["edge"]
