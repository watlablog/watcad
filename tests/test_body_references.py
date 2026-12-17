"""Chronological links, isolated geometry and the feature pickers."""

import time

import numpy as np
import pytest

from watcad import sketch as sk
from watcad.document import PartDocument, circle, rectangle
from watcad.references import PLANES, fixed_frame, prepare_reference, reference_name, resolve_geometry


def add_line(document, owner):
    sketch = sk.normalize(document.add_sketch({"plane": "ZX"}, [], body_id=owner))
    document.sketches[-1] = sketch
    _, key = sk.add_line(sketch, [0, 0], [4, 3], construction=True, auto=False)
    return {"kind": "line", "sketch_id": sketch["id"], "entity_id": key}


def test_line_from_previous_body_allowed_but_future_input_rejected():
    doc = PartDocument()
    ref = add_line(doc, 0)
    body = doc.add_body()
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(2, 3, 4, 6)], body_id=body["id"])
    pad = doc.add_feature("Pad", profile["id"], direction_ref=ref)
    features, _ = doc.payload()
    frames = {ref["sketch_id"]: PLANES["ZX"], profile["id"]: PLANES["XY"]}
    _, direction = resolve_geometry({"frames": frames}, pad, features[0]["direction_ref"], profile["entities"])
    assert direction == pytest.approx([.6, 0, .8])
    assert reference_name(doc, ref).startswith("PartBody / Sketch.1 / Line.")
    pad["direction_ref"] = add_line(doc, 0)
    with pytest.raises(ValueError, match="earlier sketch"):
        doc.payload()


def test_edge_cannot_mix_owners_or_reference_later_features():
    doc = PartDocument()
    plate = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 12, 12)])
    base = doc.add_feature("Pad", plate["id"])
    other = doc.add_body()
    boss = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 2, 2)], body_id=other["id"])
    pad = doc.add_feature("Pad", boss["id"])
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(2, 2, 2, 2)])
    shaft = doc.add_feature("Shaft", profile["id"])
    shaft["axis_ref"] = {"kind": "edge", "faces": [[base["id"], 1], [pad["id"], 2]]}
    with pytest.raises(ValueError, match="same body"):
        doc.payload()
    shaft["axis_ref"]["faces"] = [[pad["id"], 1], [pad["id"], 2]]
    ref = prepare_reference(doc, shaft, {base["id"], pad["id"]})
    assert "Body.2" in reference_name(doc, ref)
    pad["direction_ref"] = {"kind": "face", "feature": shaft["id"], "role": 2}
    with pytest.raises(ValueError, match="earlier feature"):
        doc.payload()


def test_isolated_direction_and_axis_preserve_origin_and_reverse():
    doc = PartDocument()
    frame = {**PLANES["XY"], "o": [1., 2., 5.]}
    profile = doc.add_sketch({"isolated": frame}, [rectangle(2, 3, 4, 6)])
    snapshot = {"frames": {profile["id"]: fixed_frame(profile["support"])}}
    ref = {"kind": "isolated", "o": [9., 0., 5.], "d": [3., 0., 0.]}
    shaft = doc.add_feature("Shaft", profile["id"], axis_ref=ref, reverse=True)
    pad = doc.add_feature("Pad", profile["id"], direction_ref={**ref, "d": [0., 0., -1.]})
    features, _ = doc.payload()
    a, d = resolve_geometry(snapshot, shaft, features[0]["axis_ref"], profile["entities"])
    assert a == pytest.approx(ref["o"]) and d == pytest.approx([-1., 0., 0.])
    assert ref["d"] == [3., 0., 0.]
    a, d = resolve_geometry(snapshot, pad, features[1]["direction_ref"], profile["entities"])
    assert a == pytest.approx(frame["o"]) and d == pytest.approx([0., 0., 1.])
    for bad in ([0, 0, 0], [1, 0], [np.nan, 0, 1]):
        shaft["axis_ref"] = {**ref, "d": bad}
        with pytest.raises(ValueError, match="isolated"):
            doc.payload()
    for bad in ({"o": [0, 0]}, {"u": [0, 1, 0]}, {"v": [0, 1, np.inf]}):
        with pytest.raises(ValueError, match="isolated"):
            fixed_frame({"isolated": {**frame, **bad}})


def test_feature_panel_limits_profiles_and_identifies_remote_lines():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from watcad.panels import FeaturePanel

    app = QApplication.instance() or QApplication(["body-references"])
    doc = PartDocument()
    ref = add_line(doc, 0)
    body = doc.add_body()
    local = doc.add_sketch({"isolated": PLANES["XY"]}, [rectangle(2, 3, 4, 6)], body_id=body["id"])
    isolated = {"kind": "isolated", "o": [0, 0, 0], "d": [0, 0, 1]}
    pad = doc.add_feature("Pad", local["id"], direction_ref=isolated)
    future = add_line(doc, body["id"])
    panel = FeaturePanel(doc, pad, None)
    try:
        assert panel.body_label.text() == body["name"]
        assert panel.sketch.findData(ref["sketch_id"]) == panel.sketch.findData(future["sketch_id"]) == -1
        assert "Isolated plane" in panel.sketch.currentText()
        assert panel.axis.currentText() == "Isolated direction"
        panel.axis.menu.aboutToShow.emit()
        lines = next(a.menu() for a in panel.axis.menu.actions() if a.text() == "Sketch Lines")
        assert [a.text() for a in lines.actions()] == ["PartBody / Sketch.1"]
        lines.actions()[0].menu().actions()[0].trigger()
        assert panel.reference() == ref and panel.sketch.currentData() == local["id"]
    finally:
        panel.deleteLater()
        app.processEvents()


def ready(window):
    from PySide6.QtTest import QTest
    deadline = time.monotonic() + 30
    while window.busy and time.monotonic() < deadline:
        QTest.qWait(20)
    assert window.history and not window.busy, window.statusBar().currentMessage()


@pytest.fixture
def window():
    pytest.importorskip("PySide6")
    pytest.importorskip("pyvistaqt")
    from PySide6.QtWidgets import QApplication
    from watcad.ui import ViewerWindow

    app = QApplication.instance() or QApplication(["body-picking"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    ready(win)
    yield win
    win.close()
    app.processEvents()


def stock():
    doc = PartDocument()
    plate = doc.add_sketch({"plane": "XY"}, [rectangle(0, 0, 20, 20)])
    doc.add_feature("Pad", plate["id"], reverse=True, length=60)
    owner = doc.add_body()["id"]
    box = doc.add_sketch({"plane": "XY"}, [rectangle(30, 0, 30, 25)], body_id=owner)
    return doc, doc.add_feature("Pad", box["id"], length=7)


def test_face_pick_uses_visible_indices_after_hiding_first_body(window):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    doc, pad = stock()
    hidden = add_line(doc, 0)
    target = doc.add_body()["id"]
    profile = doc.add_sketch({"plane": "XY"}, [rectangle(80, 0, 10, 10)], body_id=target)
    window._reset(doc)
    ready(window)
    window.define_in_work_object(target)
    window.toggle_body(0)
    window.tree.setCurrentItem(window.items["sketch", profile["id"]])
    window.start_feature("Pad")
    ready(window)
    view = window.viewport
    view.set_view("top")
    panel = window.panel
    panel.normal.setChecked(False)
    panel.set_target("direction")
    ready(window)
    assert all(item[0] != hidden for item in window.feature_view.lines)
    pos = QPoint(*map(round, view.qt_position([51, 14, 7])))
    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=pos)
    ref = {"kind": "face", "feature": pad["id"], "role": 2}
    assert panel.reference() == ref and panel.body_label.text() == "Body.3"
    assert np.allclose(window.feature_view.selected_face[:, :, 2], 7)
    panel.ok.click()
    ready(window)
    assert window.history.document.features[-1]["direction_ref"] == ref
    assert window.history.snapshot["bodies"][target]["metrics"]["volume"] == pytest.approx(1000.)


def test_through_all_guide_uses_target_bounds_before_later_features(window):
    doc, pad = stock()
    owner = pad["body_id"]
    hole = doc.add_sketch({"feature": pad["id"], "role": 2}, [circle(42, 11, 4)], body_id=owner)
    pocket = doc.add_feature("Pocket", hole["id"], through_all=True)
    lug = doc.add_sketch({"plane": "XY"}, [rectangle(31, 1, 5, 5)], body_id=owner)
    doc.add_feature("Pad", lug["id"], reverse=True, length=5)
    window._reset(doc)
    ready(window)
    window.start_feature("Pocket", pocket["id"])
    ready(window)
    assert window.panel.body_label.text() == "Body.2"
    assert window.panel.sketch.findData(lug["id"]) == -1
    start, end = window.feature_view.guides[3]
    # Cut 7 mm of the stock with 1 mm clearance, independent of the later
    # 5 mm lug and the 60 mm solid in the current work object.
    assert end - start == pytest.approx([0, 0, -8])
