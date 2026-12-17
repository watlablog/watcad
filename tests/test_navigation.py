import pytest

from watcad.navigation import PointerState


def test_click_threshold_and_drag_does_not_select():
    pointer = PointerState()
    pointer.press("left", 10, 10)
    assert pointer.move(12, 11) is None
    assert pointer.release("left", 12, 11) == "select"
    pointer.press("left", 10, 10)
    assert pointer.move(30, 20) == ("rotate", 20, 10)
    assert pointer.release("left", 30, 20) is None
    pointer.press("left", 10, 10)
    assert pointer.release("left", 40, 20) is None  # coalesced move


def test_pan_rotate_and_zoom_chord():
    pointer = PointerState()
    pointer.press("middle", 10, 10)
    assert pointer.move(30, 20) == ("pan", 20, 10)
    pointer.press("left", 30, 20)
    assert pointer.move(40, 40) == ("rotate", 10, 20)
    assert pointer.release("left", 40, 40) is None
    assert pointer.move(45, 45) == ("pan", 5, 5)  # dragged chord is not zoom
    pointer.release("middle", 45, 45)
    pointer.press("middle", 10, 10)
    pointer.press("left", 10, 10)
    pointer.release("left", 10, 10)
    assert pointer.move(10, 30) == ("zoom", 0, 20)
    assert pointer.release("middle", 10, 30) is None


def test_right_chord_and_option_rotation():
    pointer = PointerState()
    pointer.press("middle", 10, 10)
    pointer.press("right", 10, 10)
    assert pointer.move(20, 20)[0] == "rotate"
    pointer.cancel()
    pointer.press("left", 0, 0, alt=True)
    assert pointer.move(5, 0) == ("rotate", 5, 0)
    assert pointer.release("left", 5, 0) is None


def test_pivot_chord_release_order_and_cancel():
    pointer = PointerState()
    pointer.press("middle", 1, 1)
    assert pointer.release("middle", 1, 1) == "pivot"
    pointer.press("middle", 1, 1)
    pointer.press("left", 1, 1)
    assert pointer.release("middle", 1, 1) is None
    assert pointer.release("left", 1, 1) is None
    pointer.press("middle", 1, 1)
    pointer.cancel()
    assert pointer.move(100, 100) is None
    assert pointer.release("middle", 100, 100) is None


@pytest.mark.parametrize("button", ["left", "right"])
def test_click_chord_after_pan_arms_zoom_but_drag_chord_resumes_pan(button):
    pointer = PointerState()
    pointer.press("middle", 0, 0)
    assert pointer.move(20, 0) == ("pan", 20, 0)
    pointer.press(button, 20, 0)
    assert pointer.move(21, 1) is None  # click jitter, despite earlier pan
    pointer.release(button, 21, 1)
    assert pointer.move(21, 21) == ("zoom", 0, 20)
    pointer.press(button, 21, 21)
    assert pointer.move(41, 21) == ("rotate", 20, 0)
    pointer.release(button, 41, 21)
    assert pointer.move(41, 31) == ("pan", 0, 10)
    assert pointer.release("middle", 41, 31) is None


@pytest.mark.parametrize("button", ["left", "right"])
def test_chord_drag_with_coalesced_move_does_not_arm_zoom(button):
    pointer = PointerState()
    pointer.press("middle", 0, 0)
    pointer.press(button, 0, 0)
    pointer.release(button, 20, 0)  # no intermediate move event
    assert pointer.move(20, 20) == ("pan", 0, 20)


def test_control_middle_zoom_and_modifier_changes():
    pointer = PointerState()
    pointer.press("middle", 0, 0, ctrl=True)
    assert pointer.move(0, -20) == ("zoom", 0, -20)
    assert pointer.move(0, -40, ctrl=False) == ("pan", 0, -20)
    assert pointer.move(0, -60, ctrl=True) == ("zoom", 0, -20)
    pointer.press("right", 0, -60, ctrl=True)
    assert pointer.move(20, -60, ctrl=True) == ("rotate", 20, 0)
    pointer.cancel()
    pointer.press("middle", 0, 0, ctrl=True)
    assert pointer.release("middle", 0, 0) is None


def test_mode_changes_on_press_and_release_before_the_captured_drag():
    pointer = PointerState()
    assert pointer.mode is None
    pointer.press("left", 0, 0)
    pointer.move(3, 0)
    assert pointer.mode is None
    pointer.move(4, 0)
    assert pointer.mode == "rotate"
    pointer.release("left", 4, 0)
    assert pointer.mode is None
    pointer.press("middle", 2, 5)
    assert pointer.mode == "pan"
    pointer.press("right", 2, 5)
    assert pointer.mode == "rotate"
    pointer.release("right", 2, 5)
    assert pointer.mode == "zoom"
    pointer.press("left", 2, 5)
    pointer.move(18, 5)
    pointer.release("left", 18, 5)
    assert pointer.mode == "pan"
    pointer.cancel()
    assert pointer.mode is None
