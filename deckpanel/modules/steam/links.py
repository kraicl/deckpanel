# SPDX-License-Identifier: GPL-3.0-or-later
"""Things that Steam does itself, reached through its steam:// addresses."""
import time

from gi.repository import GLib

from deckpanel import Tile, draw_mono, spawn, text, theme

LINKS = {  # name: (label, icon, address, what the tile says after a tap)
    "online": ("Online", "user-online", "friends/status/online", "Set"),
    "away": ("Away", "user-away", "friends/status/away", "Set"),
    "invisible": ("Invisible", "user-invisible", "friends/status/invisible", "Set"),
    "friends": ("Friends", "system-users", "open/friends", "Opening …"),
}


class LinkTile(Tile):
    type = "steam"
    name = "Steam"
    group = "Steam"
    description = "Sets your Steam status or opens the friends list: `online`, `away`, `invisible` or `friends`"
    options = {"open": "friends"}
    presets = [{"open": name} for name in LINKS]

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.tapped_until = 0

    def paint(self, cr, W, H):
        label, icon, _address, done = LINKS.get(self.option("open"), LINKS["friends"])
        tapped = time.time() < self.tapped_until
        draw_mono(cr, self.cfg.get("icon", icon), W / 2 - 32, H / 2 - 66, 64, theme.GREEN if tapped else theme.FG)
        text(cr, self.cfg.get("label", label), W / 2, H / 2 + 38, 22, theme.FG, bold=True, max_w=W - 20)
        text(cr, done if tapped else "Steam", W / 2, H / 2 + 66, 17, theme.GREEN if tapped else theme.DIM)

    def on_tap(self, fx):
        self.tapped_until = time.time() + 2
        GLib.timeout_add(2100, self.redraw)
        spawn(["steam", "steam://" + LINKS.get(self.option("open"), LINKS["friends"])[2]])
