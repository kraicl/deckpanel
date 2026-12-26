# SPDX-License-Identifier: GPL-3.0-or-later
"""Brightness of the Deck's display and of external monitors."""
import re

from deckpanel import Source, Tile, level_bar, run, spawn, text, theme


class Brightness(Source):
    """Brightness of all displays that can be controlled."""

    interval = 10

    def __init__(self, app=None):
        super().__init__(app)
        self.percent = {}  # output -> brightness

    def demo(self):
        self.percent = {"eDP-1": 60, "DP-1": 75}

    def refresh(self):
        out = run(["kscreen-doctor", "-o"], timeout=3)
        cur, found = None, {}
        for line in out.splitlines():
            line = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
            if line.startswith("Output:"):
                parts = line.split()
                cur = parts[2] if len(parts) > 2 else None
            elif line.startswith("Brightness control:") and cur:
                mm = re.search(r"set to (\d+)%", line)
                if mm:
                    found[cur] = int(mm.group(1))
        self.percent = found

    def output_name(self, name):
        """Resolves "external" to the first adjustable monitor besides the built-in one."""
        return next((o for o in self.percent if not o.startswith("eDP")), name) if name == "external" else name

    def set(self, output, value):
        value = max(1, min(100, int(value)))
        self.percent[output] = value
        spawn(["kscreen-doctor", f"output.{output}.brightness.{value}"])


class BrightnessTile(Tile):
    """Tap left half = darker, right half = brighter."""

    type = "brightness"
    name = "Brightness"
    group = "System"
    description = ("Brightness of a display: `\"output\": \"eDP-1\"` is the Deck, `\"external\"` the first external "
                   "monitor that can be controlled")
    source = Brightness
    options = {"output": "eDP-1", "step": 10}
    PRESS_WHOLE = False

    def paint(self, cr, W, H):
        out = self.data.output_name(self.option("output"))
        val = self.data.percent.get(out)
        self.header(cr, W, ["brightness-high", "video-display-brightness", "display-brightness"])
        if W > 2 * H:
            self.wide_level(cr, W, H, f"{val}%" if val is not None else "–", val, theme.FG, theme.YELLOW)
            return
        text(cr, f"{val}%" if val is not None else "–", W / 2, H / 2 + 14, 40, theme.FG, bold=True)
        level_bar(cr, 24, H / 2 + 34, W - 48, 10, val, theme.YELLOW)
        self.side_buttons(cr, W, W * 0.18, H - 18, 40)

    def on_tap(self, fx):
        out = self.data.output_name(self.option("output"))
        cur = self.data.percent.get(out)
        if cur is None:
            return
        step = self.option("step")
        self.data.set(out, cur + (step if fx >= 0.5 else -step))
        self.queue_draw()
