# SPDX-License-Identifier: GPL-3.0-or-later
"""Usage limits of a Claude subscription, see README.md in this folder."""
import json
import math
import os
import time

from deckpanel import Source, Tile, level_bar, register_icon, text, theme

register_icon("claude", os.path.join(os.path.dirname(os.path.abspath(__file__)), "claude.svg"))


class ClaudeUsage(Source):
    """Usage limits of the Claude subscription, stored by statusline.py."""

    CACHE = os.path.expanduser("~/.cache/deckpanel/claude.json")

    def __init__(self, app=None):
        super().__init__(app)
        self.limits = {}

    def refresh(self):
        try:
            with open(self.CACHE) as f:
                self.limits = json.load(f)
        except (OSError, ValueError):
            self.limits = {}

    def demo(self):
        now = time.time()
        self.limits = {"updated": now, "five_hour": {"used_percentage": 42, "resets_at": now + 8000},
                       "seven_day": {"used_percentage": 71, "resets_at": now + 250000}}


class ClaudeTile(Tile):
    type = "claude"
    name = "Claude"
    description = "Usage limits of a Claude subscription, needs [a small setup](deckpanel/modules/claude/README.md)"
    source = ClaudeUsage
    presets = [{"w": 2}]
    WINDOWS = (("five_hour", "5 hours"), ("seven_day", "Week"))

    @staticmethod
    def _until(t):
        left = t - time.time()
        if left < 3600:
            return f"resets in {math.ceil(left / 60)} min"
        if left < 86400:
            return f"resets in {int(left // 3600)} h {int(left % 3600 // 60)} min"
        day = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[time.localtime(t).tm_wday]
        return f"resets {day} {time.strftime('%H:%M', time.localtime(t))}"

    def paint(self, cr, W, H):
        self.header(cr, W * 0.6, "claude")
        data = self.data.limits
        if not data:
            text(cr, "No data from Claude Code yet", W / 2, H / 2 + 20, 20, theme.DIM, max_w=W - 20)
            return
        age = int((time.time() - data["updated"]) // 60)
        if age >= 5:
            text(cr, f"{age} min ago" if age < 60 else f"{age // 60} h ago" if age < 1440 else f"{age // 1440} d ago",
                 W - 24, 42, 16, theme.DIM, align="right")
        for i, (key, label) in enumerate(self.WINDOWS):
            y = H * (0.45 + 0.32 * i)
            w = data.get(key)
            # after the reset nothing is known until Claude Code reports again
            pct = round(w["used_percentage"]) if w and w["resets_at"] > time.time() else None
            text(cr, label, 24, y, 20, theme.FG, bold=True, align="left")
            text(cr, self._until(w["resets_at"]) if pct is not None else "reset" if w else "",
                 W / 2, y, 17, theme.DIM)
            text(cr, "–" if pct is None else f"{pct}%", W - 24, y, 24, theme.FG, bold=True, align="right")
            level_bar(cr, 24, y + 12, W - 48, 12, pct,
                      theme.ACCENT if pct is None or pct < 70 else theme.YELLOW if pct < 90 else theme.RED)
