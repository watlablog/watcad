"""Mouse button ordering independent of Qt; distances are logical pixels."""

from math import hypot


class PointerState:
    threshold = 4.0

    def __init__(self):
        self.cancel()

    def cancel(self):
        self.buttons = set()
        self.origin = self.last = (0., 0.)
        self.dragged = self.zoom_armed = self.alt = False
        self.had_chord = False
        self.segment_dragged = self.ctrl = self.had_ctrl_middle = False

    def press(self, button: str, x: float, y: float, alt=False, ctrl=False):
        if not self.buttons:
            self.dragged = False
        self.buttons.add(button)
        self.had_chord |= len(self.buttons) > 1
        self.origin = self.last = (x, y)
        self.alt = alt
        self.ctrl = ctrl
        self.had_ctrl_middle |= ctrl and "middle" in self.buttons
        self.segment_dragged = False
        self.zoom_armed = False

    @property
    def mode(self):
        """The gesture a drag will perform. A left click is still a pick."""
        if "middle" in self.buttons:
            if self.buttons & {"left", "right"}:
                return "rotate"
            return "zoom" if self.zoom_armed or self.ctrl else "pan"
        if "left" in self.buttons and self.segment_dragged:
            return "rotate"
        return None

    def move(self, x: float, y: float, ctrl=None):
        if not self.buttons:
            return None
        if ctrl is not None:
            self.ctrl = ctrl
        self.had_ctrl_middle |= self.ctrl and "middle" in self.buttons
        if not self.segment_dragged and hypot(x - self.origin[0], y - self.origin[1]) < self.threshold:
            return None
        self.dragged = self.segment_dragged = True
        dx, dy = x - self.last[0], y - self.last[1]
        self.last = (x, y)
        mode = self.mode
        return (mode, dx, dy) if mode else None

    def release(self, button: str, x: float, y: float):
        if button not in self.buttons:
            return None
        # Some platforms coalesce move events; still reject a distant release.
        segment_moved = self.segment_dragged or hypot(x - self.origin[0], y - self.origin[1]) >= self.threshold
        moved = self.dragged or segment_moved
        self.buttons.remove(button)
        action = None
        if button in ("left", "right") and "middle" in self.buttons:
            self.zoom_armed = not segment_moved
            self.origin = self.last = (x, y)
            self.segment_dragged = False
        elif button == "left" and not moved and not self.alt and not self.had_chord:
            action = "select"
        elif button == "middle" and not moved and not self.had_chord and not self.had_ctrl_middle:
            action = "pivot"
        if not self.buttons:
            self.cancel()
        return action
