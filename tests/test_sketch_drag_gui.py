"""Continuous drag feedback in a live Sketcher and a single undoable release."""

from copy import deepcopy
import os
from pathlib import Path
import time

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad import sketch as sk
from watcad.ui import ViewerWindow


def wait_for(predicate):
    deadline = time.monotonic() + 15
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(10)
    assert predicate()
    QApplication.processEvents()


@pytest.fixture(scope="module")
def window():
    app = QApplication.instance() or QApplication(["watcad-drag"])
    win = ViewerWindow()
    win.confirm_discard = lambda: True
    win.show()
    wait_for(lambda: not win.busy and win.history)
    win.new_part()
    wait_for(lambda: not win.busy)
    yield win
    win.close()
    app.processEvents()


@pytest.fixture
def editor(window):
    window._open_sketch({"plane": "XY"})
    yield window.panel
    window.cancel_command()


def test_free_endpoint_tracks_fractional_positions_reuses_pixmaps_and_undo(editor):
    data = deepcopy(editor.sketch)
    sk.add_rectangle(data, [-50, -30], [-20, -10], dimensions=True)
    line = sk.add_line(data, [15, 10], [25, 20])
    end = sk.endpoints(data, line)[1]
    editor.session.commit(data)
    editor.draw()
    before = deepcopy(editor.sketch)
    history = len(editor.session.undo_stack)
    canvas = editor.annotations
    editor.pointer("press", 25, 20, False)
    assert editor.drag_ref == end and editor.grid
    cache = None
    for i in range(8):
        xy = [26.2 + i*.1, 22.4]
        editor.pointer("move", *xy, True)
        canvas.grab()
        assert not editor.worker.running and editor.sketch == before
        assert np.allclose(canvas.handles[end], xy)
        keys = canvas.background.cacheKey(), canvas.labels.cacheKey()
        if cache is None:
            cache = keys
        assert cache == keys
    editor.pointer("release", 27.16, 23.04, True)
    wait_for(lambda: not editor.solving)
    assert sk.position(editor.sketch, end) == pytest.approx([27.16, 23.04])
    assert len(editor.session.undo_stack) == history + 1
    editor.undo()
    assert editor.sketch == before
    editor.redo()
    assert sk.position(editor.sketch, end) == pytest.approx([27.16, 23.04])


def test_constrained_preview_updates_only_connected_geometry_and_cancel(editor):
    data = deepcopy(editor.sketch)
    sk.add_rectangle(data, [-30, -20], [-10, -10], dimensions=True)
    line = sk.add_line(data, [8, 15], [30, 15])
    a, b = sk.endpoints(data, line)
    editor.session.commit(data)
    editor.draw()
    before = deepcopy(editor.sketch)
    history = len(editor.session.undo_stack)
    canvas = editor.annotations
    editor.pointer("press", 30, 15, False)
    for x in range(31, 50):
        editor.pointer("move", x, 20.5, True)
    assert len(editor.drag.part["entities"]) == 1
    wait_for(lambda: editor.worker.running is None)
    assert canvas.handles[a][1] == pytest.approx(20.5)
    assert canvas.handles[b] == pytest.approx([49, 20.5])
    canvas.grab()
    assert {i for _, i in editor.label_hits} == {c["id"] for c in data["constraints"]}
    assert editor.sketch == before
    editor.pointer("move", 50, 18, True)
    QApplication.sendEvent(editor.view, QEvent(QEvent.Type.WindowDeactivate))
    wait_for(lambda: editor.worker.running is None)
    assert editor.drag is None and canvas.current == before
    assert len(editor.session.undo_stack) == history


def test_escape_during_final_validation_discards_preview(editor):
    data = deepcopy(editor.sketch)
    line = sk.add_line(data, [4, 7], [25, 7])
    editor.session.commit(data)
    editor.draw()
    before = deepcopy(editor.sketch)
    editor.pointer("press", 25, 7, False)
    editor.pointer("move", 35, 17, True)
    editor.pointer("release", 37, 17, True)
    assert editor.solving
    editor.escape()
    wait_for(lambda: editor.worker.running is None)
    assert not editor.solving and editor.drag is None
    assert editor.sketch == before
    assert editor.annotations.curves[line[1]]["points"][1] == pytest.approx([25, 7])


def test_symmetric_rectangle_drags_in_its_free_direction_and_undo(editor):
    data = deepcopy(editor.sketch)
    bottom, right, top, left = sk.add_rectangle(data, [-30, -15], [30, 15])
    sk.add_constraint(data, "symmetry", [left, right, sk.V_AXIS])
    sk.add_constraint(data, "symmetry", [bottom, top, sk.H_AXIS])
    editor.session.commit(data)
    editor.draw()
    before = deepcopy(editor.sketch)
    def capture(name):
        if folder := os.environ.get("WATCAD_GUI_ARTIFACTS"):
            path = Path(folder)
            path.mkdir(parents=True, exist_ok=True)
            QTest.qWait(25)
            assert editor.window.grab().save(str(path / f"symmetry-{name}.png"))

    assert editor.session.result.dof == 2
    capture("start")
    editor.pointer("press", 16, 15, False)
    assert editor.drag_ref == top
    editor.pointer("move", 22, 21, True)
    wait_for(lambda: editor.worker.running is None)
    assert not editor.hover_error
    assert np.allclose(editor.annotations.curves[top[1]]["points"], [[30, 21], [-30, 21]])
    assert np.allclose(editor.annotations.curves[bottom[1]]["points"], [[-30, -21], [30, -21]])
    assert editor.sketch == before
    editor.pointer("release", 23, 22.5, True)
    wait_for(lambda: not editor.solving)
    assert np.allclose(sk.curve(editor.sketch, top)["points"], [[30, 22.5], [-30, 22.5]])
    assert np.allclose(sk.curve(editor.sketch, bottom)["points"], [[-30, -22.5], [30, -22.5]])
    assert editor.session.result.dof == 2
    capture("end")
    editor.undo()
    assert editor.sketch == before


def test_circle_center_moves_and_rim_resizes_with_independent_undo(editor):
    data = deepcopy(editor.sketch)
    circle = sk.add_circle(data, [14, 12], 8)
    center, = sk.endpoints(data, circle)
    editor.session.commit(data)
    editor.draw()
    before = deepcopy(editor.sketch)
    history = len(editor.session.undo_stack)

    editor.pointer("press", 14, 12, False)
    assert editor.drag_ref == center
    editor.pointer("move", 16, 15, True)
    wait_for(lambda: editor.worker.running is None)
    preview = editor.annotations.curves[circle[1]]
    assert preview["center"] == pytest.approx([16, 15])
    assert preview["radius"] == pytest.approx(8)
    assert editor.sketch == before
    editor.pointer("release", 17, 16, True)
    wait_for(lambda: not editor.solving)
    moved = deepcopy(editor.sketch)
    assert sk.position(moved, center) == pytest.approx([17, 16])
    assert sk.curve(moved, circle)["radius"] == pytest.approx(8)

    editor.pointer("press", 25, 16, False)
    assert editor.drag_ref == circle
    editor.pointer("move", 29, 21, True)
    wait_for(lambda: editor.worker.running is None)
    preview = editor.annotations.curves[circle[1]]
    assert preview["center"] == pytest.approx([17, 16])
    assert preview["radius"] == pytest.approx(13)
    assert editor.sketch == moved
    editor.pointer("release", 26, 28, True)
    wait_for(lambda: not editor.solving)
    assert sk.position(editor.sketch, center) == pytest.approx([17, 16])
    assert sk.curve(editor.sketch, circle)["radius"] == pytest.approx(15)
    assert editor.session.result.dof == 3 and not editor.sketch["constraints"]
    assert len(editor.session.undo_stack) == history + 2
    editor.undo()
    assert editor.sketch == moved
    editor.undo()
    assert editor.sketch == before
    editor.redo()
    editor.redo()
    assert sk.curve(editor.sketch, circle)["radius"] == pytest.approx(15)


def test_dragging_dimensioned_rim_does_not_move_the_circle(editor):
    data = deepcopy(editor.sketch)
    circle = sk.add_circle(data, [14, 12], 8)
    sk.add_constraint(data, "diameter", [circle], 16, label=[-15, 30])
    editor.session.commit(data)
    editor.draw()
    before = deepcopy(editor.sketch)
    history = len(editor.session.undo_stack)
    editor.pointer("press", 22, 12, False)
    assert editor.drag_ref == circle
    editor.pointer("move", 27, 12, True)
    wait_for(lambda: editor.worker.running is None)
    preview = editor.annotations.curves[circle[1]]
    assert preview["center"] == pytest.approx([14, 12])
    assert preview["radius"] == pytest.approx(8)
    editor.pointer("release", 29, 12, True)
    wait_for(lambda: not editor.solving)
    assert editor.sketch == before
    assert len(editor.session.undo_stack) == history
