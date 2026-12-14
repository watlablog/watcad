"""Mouse button ordering independent of Qt; distances are logical pixels."""

from math import hypot


class PointerState:
    threshold = 4.0

    def __init__(self):
        self.cancel()

    def cancel(self):
        self.buttons = set()
        self.origin = self.last = (0., 0.)
        self.dragged = self.chord_moved = self.zoom_armed = self.alt = False
        self.had_chord = False

    def press(self, button: str, x: float, y: float, alt=False):
        if not self.buttons:
            self.dragged = False
        self.buttons.add(button)
        self.had_chord |= len(self.buttons) > 1
        self.origin = self.last = (x, y)
        self.alt = alt
        self.chord_moved = False
        self.zoom_armed = False

    def move(self, x: float, y: float):
        if not self.buttons:
            return None
        if not self.dragged and hypot(x - self.origin[0], y - self.origin[1]) < self.threshold:
            return None
        self.dragged = True
        dx, dy = x - self.last[0], y - self.last[1]
        self.last = (x, y)
        if "middle" in self.buttons:
            if self.buttons & {"left", "right"}:
                self.chord_moved = True
                return "rotate", dx, dy
            return ("zoom" if self.zoom_armed else "pan"), dx, dy
        if "left" in self.buttons and self.alt:
            return "rotate", dx, dy
        return None

    def release(self, button: str, x: float, y: float):
        if button not in self.buttons:
            return None
        # Some platforms coalesce move events; still reject a distant release.
        moved = self.dragged or hypot(x - self.origin[0], y - self.origin[1]) >= self.threshold
        self.buttons.remove(button)
        action = None
        if button == "left" and "middle" in self.buttons:
            self.zoom_armed = not self.chord_moved
            self.last = (x, y)
        elif button == "left" and not moved and not self.alt and not self.had_chord:
            action = "select"
        elif button == "middle" and not moved and not self.had_chord:
            action = "pivot"
        if not self.buttons:
            self.cancel()
        return action
