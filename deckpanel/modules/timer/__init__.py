# SPDX-License-Identifier: GPL-3.0-or-later
"""Countdown with alarm sound."""
import math
import os
import time

from gi.repository import GLib

from deckpanel import Source, Tile, ring, spawn, text, theme


class Countdown:
    """State of one timer."""

    SOUNDS = ["/usr/share/sounds/ocean/stereo/alarm-clock-elapsed.oga",
              "/usr/share/sounds/freedesktop/stereo/alarm-clock-elapsed.oga"]

    def __init__(self, minutes, on_change):
        self.minutes = minutes
        self.total = minutes * 60
        self.end = None  # monotonic end time while running
        self.done = False
        self.on_change = on_change

    @property
    def left(self):
        return self.minutes * 60 if self.end is None else max(0, self.end - time.monotonic())

    def tap(self):
        if self.done:
            self.done = False
        elif self.end is not None:
            self.end = None
        else:
            self.total = self.minutes * 60
            self.end = time.monotonic() + self.total
            GLib.timeout_add(250, self._tick, self.end)

    def adjust(self, sign):
        if self.done or self.end is not None:
            return
        step = 5 if self.minutes + sign > 5 else 1
        self.minutes = max(1, min(180, self.minutes + sign * step))

    def _tick(self, end):
        if self.end != end:  # stopped or restarted
            return False
        self.on_change()
        if self.left > 0:
            return True
        self.end, self.done = None, True
        self._ring(3)
        return False

    def _ring(self, times):
        if self.done and times:
            sound = next((f for f in self.SOUNDS if os.path.exists(f)), None)
            if sound:
                spawn(["pw-play", sound])
            GLib.timeout_add(4000, self._ring, times - 1)
        return False


class Timers(Source):
    """Keeps the countdowns by label, so that they survive a rebuild of the tiles."""

    interval = None

    def __init__(self, app=None):
        super().__init__(app)
        self.by_label = {}


class TimerTile(Tile):
    """Tap = start/stop, bottom corners = shorter/longer."""

    type = "timer"
    name = "Timer"
    description = "Countdown (`minutes`). Several timers need different labels"
    source = Timers
    options = {"minutes": 10}
    PRESS_WHOLE = False

    def _corner(self, xy, W, H):
        """-1 / 1 for the shorter/longer corner, 0 for start/stop."""
        t = self.timer
        if t.end is not None or t.done or xy[1] <= H * 0.55 or 0.25 <= xy[0] / W <= 0.75:
            return 0
        return 1 if xy[0] > W / 2 else -1

    @property
    def timer(self):
        timers = self.data.by_label
        if self.label not in timers:
            timers[self.label] = Countdown(self.option("minutes"), self.app.redraw)
        return timers[self.label]

    def paint(self, cr, W, H):
        t = self.timer
        self.header(cr, W, ["chronometer", "clock"])
        cx, cy, r = W / 2, H / 2 + 18, min(W, H) * 0.29
        left = math.ceil(t.left)
        running = t.end is not None
        pct = 100 if t.done else 100 * t.left / t.total if running else 0
        side = self._corner(self.press_xy, W, H) if self.pressed else None
        if side == 0:
            cr.new_path()
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source_rgb(*theme.TILE_PRESSED)
            cr.fill()
        ring(cr, cx, cy, r, pct, theme.RED if t.done else theme.ACCENT, width=max(8, r * 0.16))
        if t.done:
            text(cr, "Done!", cx, cy + 9, r * 0.44, theme.RED, bold=True)
        else:
            text(cr, f"{left // 60}:{left % 60:02d}", cx, cy + 6, r * 0.5, theme.FG, bold=True)
            text(cr, "Stop" if running else "Start", cx, cy + 28, 15, theme.DIM)
            if not running:
                self.press_button(cr, "−", W * 0.12, H - 22, 40, side == -1)
                self.press_button(cr, "+", W * 0.88, H - 22, 40, side == 1)

    def on_tap(self, fx):
        side = self._corner(self.tap_xy, *self.paint_size())
        if side:
            self.timer.adjust(side)
        else:
            self.timer.tap()
