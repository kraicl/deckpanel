# SPDX-License-Identifier: GPL-3.0-or-later
"""Clock that turns into the cover of the running game."""
import time

from deckpanel import Tile, draw_contain, draw_cover, rounded, text, theme
from deckpanel.modules.apps import Processes, SteamGames


class ClockTile(Tile):
    type = "clock"
    name = "Clock"
    description = "Time and date, or the running Steam game with play time (`\"game\": false` turns that off)"
    source = {"processes": Processes, "steam": SteamGames}
    options = {"game": True}
    DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
              "October", "November", "December"]

    def paint(self, cr, W, H):
        game = self.processes.game if self.option("game") else None
        info = self.steam.get(game[0]) if game else None
        if info:
            self.paint_game(cr, W, H, info, game[1])
            return
        now = time.localtime()
        text(cr, time.strftime("%H:%M", now), W / 2, H / 2 + 20, min(H * 0.42, W * 0.22), theme.FG, bold=True)
        date = f"{self.DAYS[now.tm_wday]}, {now.tm_mday} {self.MONTHS[now.tm_mon - 1]} {now.tm_year}"
        text(cr, date, W / 2, H / 2 + 62, 22, theme.DIM)

    def paint_game(self, cr, W, H, info, started):
        bg = info.get("hero") or info.get("header")
        draw_cover(cr, bg, 0, 0, W, H, radius=theme.RADIUS, align_y=0.35)
        # darken for readability
        rounded(cr, 0, 0, W, H, theme.RADIUS)
        cr.set_source_rgba(0, 0, 0, 0.45 if bg else 0)
        cr.fill()
        if info.get("logo"):
            draw_contain(cr, info["logo"], W * 0.08, H * 0.1, W * 0.84, H * 0.55)
        else:
            text(cr, info["name"], W / 2, H * 0.45, 30, theme.WHITE, bold=True, max_w=W - 40)
        mins = int((time.time() - started) // 60)
        dur = f"{mins // 60}:{mins % 60:02d} h" if mins >= 60 else f"{mins} min"
        rounded(cr, 16, H - 50, 200, 36, 18)
        cr.set_source_rgba(0, 0, 0, 0.55)
        cr.fill()
        text(cr, f"Playing {dur}", 116, H - 25, 18, theme.WHITE, bold=True)
        rounded(cr, W - 116, H - 50, 100, 36, 18)
        cr.set_source_rgba(0, 0, 0, 0.55)
        cr.fill()
        text(cr, time.strftime("%H:%M"), W - 66, H - 25, 20, theme.WHITE, bold=True)
