from watcad.navigation import PointerState


def test_click_threshold_and_drag_does_not_select():
    pointer = PointerState()
    pointer.press("left", 10, 10)
    assert pointer.move(12, 11) is None
    assert pointer.release("left", 12, 11) == "select"
    pointer.press("left", 10, 10)
    pointer.move(30, 20)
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
