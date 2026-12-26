# SPDX-License-Identifier: GPL-3.0-or-later
"""The running game, with a button that ends it."""
import os
import signal
import sys
import time

from gi.repository import GLib

from deckpanel import Tile, draw_mono, text, theme
from deckpanel.core.util import DEMO
from deckpanel.modules.apps import REAPER, Processes, SteamGames, paint_artwork, pill, play_time

from .profile import Account


def descendants(pid):
    """All processes started by this one, also indirectly."""
    children = {}
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{p}/stat") as f:
                parent = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(parent, []).append(int(p))
    found, todo = [], [pid]
    while todo:
        new = children.get(todo.pop(), [])
        found += new
        todo += new
    return found


def quit_game(pid, force=False):
    """Ends everything inside Steam's helper process, which then ends by itself as after a normal exit."""
    if DEMO:
        return
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            if not REAPER.match(f.read().replace(b"\0", b" ").decode(errors="ignore")):  # the number belongs to another program by now
                return
    except OSError:
        return
    for p in descendants(pid):
        try:
            os.kill(p, signal.SIGKILL if force else signal.SIGTERM)
        except OSError as e:
            if not isinstance(e, ProcessLookupError):
                print("quit game:", e, file=sys.stderr)


class GameTile(Tile):
    type = "game"
    name = "Running game"
    group = "Steam"
    description = ("The running Steam game with play time and a button to quit it, also if it hangs. "
                   "Quitting takes two taps, what is not saved is lost")
    source = {"processes": Processes, "steam": SteamGames, "account": Account}
    presets = [{"w": 2}]
    PRESS_WHOLE = False
    PATIENCE = 8  # seconds until the button offers to force it

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.armed_until = 0
        self.asked = (None, 0)  # (process that was told to quit, when)

    @staticmethod
    def button(W, H):
        w = min(150, W * 0.45)
        return W - w - 16, H - 50, w

    def on_button(self, xy):
        x, y, w = self.button(*self.paint_size())
        return x - 12 <= xy[0] <= x + w + 12 and y - 14 <= xy[1]

    def paint(self, cr, W, H):
        game = self.processes.game
        info = self.steam.get(game[0]) if game else None
        if not info:
            draw_mono(cr, "applications-games", W / 2 - 32, H / 2 - 56, 64, theme.DIM)
            text(cr, "No game running", W / 2, H / 2 + 44, 20, theme.DIM, max_w=W - 20)
            return
        paint_artwork(cr, W, H, info)
        x, y, w = self.button(W, H)
        pill(cr, play_time(game[1]), 16, y, min(110, W - w - 44))
        total = self.account.playtime.get(game[0], 0) // 60
        if total and W > 500:
            pill(cr, f"{total} h in total", 138, y, 170)
        now = time.time()
        since = now - self.asked[1] if self.asked[0] == self.processes.game_pid else None
        label = "Tap again" if now < self.armed_until else "Quit" if since is None else \
            "Quitting …" if since < self.PATIENCE else "Force quit"
        hit = self.pressed and self.on_button(self.press_xy)
        back = (*theme.RED, 0.95) if now < self.armed_until or hit else (0, 0, 0, 0.7)
        pill(cr, label, x, y, w, back=back)

    def on_tap(self, fx):
        pid = self.processes.game_pid
        if not (self.processes.game and self.on_button(self.tap_xy)):
            return
        now = time.time()
        asked = self.asked[0] == pid
        if asked and now - self.asked[1] < self.PATIENCE:
            return
        if now > self.armed_until:
            self.armed_until = now + 3
            GLib.timeout_add(3100, self.redraw)
            return
        self.armed_until, self.asked = 0, (pid, now)
        quit_game(pid, force=asked)
