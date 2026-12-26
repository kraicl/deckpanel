# SPDX-License-Identifier: GPL-3.0-or-later
"""Clock that turns into the cover of the running game."""
import time

from deckpanel import Tile, text, theme
from deckpanel.modules.apps import Processes, SteamGames, paint_artwork, pill, play_time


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
            paint_artwork(cr, W, H, info)
            pill(cr, f"Playing {play_time(game[1])}", 16, H - 50, 200)
            pill(cr, time.strftime("%H:%M"), W - 116, H - 50, 100, 20)
            return
        now = time.localtime()
        text(cr, time.strftime("%H:%M", now), W / 2, H / 2 + 20, min(H * 0.42, W * 0.22), theme.FG, bold=True)
        date = f"{self.DAYS[now.tm_wday]}, {now.tm_mday} {self.MONTHS[now.tm_mon - 1]} {now.tm_year}"
        text(cr, date, W / 2, H / 2 + 62, 22, theme.DIM)
