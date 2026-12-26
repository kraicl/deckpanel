# SPDX-License-Identifier: GPL-3.0-or-later
"""The games played last."""
import colorsys
import os
import re
import time
import zlib

import cairo
from gi.repository import GdkPixbuf, GLib

from deckpanel import Source, Tile, draw_cover, rounded, spawn, text, theme
from deckpanel.modules import apps

NO_GAMES = ("Proton ", "Steam Linux Runtime", "Steamworks Common", "SteamVR", "SteamOS Devkit")
COVERS = ("library_600x900.jpg", "library_capsule.jpg", "library_header.jpg", "header.jpg")  # the best one first


def find_cover(appid):
    """Path of the picture that Steam shows in its library, None without one."""
    base = f"{apps.STEAM_ROOT}/appcache/librarycache"
    found = {name: f"{base}/{appid}_{name}" for name in COVERS if os.path.exists(f"{base}/{appid}_{name}")}  # older
    for root, _dirs, files in os.walk(f"{base}/{appid}"):
        found.update((name, os.path.join(root, name)) for name in files if name in COVERS)
    return next((found[name] for name in COVERS if name in found), None)


class RecentGames(Source):
    """Installed games, the last played first."""

    interval = 10
    MOST = 24  # more never fit on a tile

    def __init__(self, app=None):
        super().__init__(app)
        self.games = []  # [(Steam app id, name)]
        self.covers = {}  # Steam app id -> pixbuf or None
        self._known = {}  # manifest -> (time of its last change, (last played, Steam app id, name) or None)

    @staticmethod
    def _read(path):
        with open(path, errors="ignore") as f:
            values = dict(re.findall(r'^\s*"(appid|name|StateFlags|LastPlayed)"\s+"([^"]*)"', f.read(), re.M))
        played, name = int(values.get("LastPlayed") or 0), values.get("name", "")
        installed = int(values.get("StateFlags") or 0) & 4
        return (played, values["appid"], name) if played and installed and not name.startswith(NO_GAMES) else None

    def refresh(self):
        known = {}
        for lib in dict.fromkeys(map(os.path.realpath, apps.steam_libraries())):
            try:
                manifests = [e for e in os.scandir(f"{lib}/steamapps")
                             if e.name.startswith("appmanifest_") and e.name.endswith(".acf")]
            except OSError:  # a memory card that is not inserted
                continue
            for e in manifests:
                try:
                    changed = e.stat().st_mtime_ns
                    old = self._known.get(e.path)
                    known[e.path] = old if old and old[0] == changed else (changed, self._read(e.path))
                except (OSError, ValueError, KeyError):  # Steam is just writing it
                    continue
        self._known = known
        games = sorted({g for _changed, g in known.values() if g}, reverse=True)
        games = list({appid: (appid, name) for _played, appid, name in games}.values())[:self.MOST]
        for appid, _name in games:
            if self.covers.get(appid) is None:  # Steam may fetch the picture later
                path = find_cover(appid)
                try:
                    self.covers[appid] = path and GdkPixbuf.Pixbuf.new_from_file_at_scale(path, -1, 450, True)
                except GLib.Error:
                    self.covers[appid] = None
        self.games = games

    def demo(self):
        self.games = [(str(i), name) for i, name in enumerate(
            ("Neon Harbour", "Moss & Stone", "Orbit Runner", "Paper Kingdom", "Deep Signal", "Last Tram", "Tiny Orchard",
             "Glass Canyon"), 1)]


class RecentTile(Tile):
    type = "recent"
    name = "Recently played"
    group = "Steam"
    description = ("The Steam games you played last, a tap starts one. While another game is running, "
                   "it asks for a second tap")
    source = {"data": RecentGames, "processes": apps.Processes}
    presets = [{"w": 2}]
    PRESS_WHOLE = False
    PAD = 12

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.armed = self.started = (None, 0)  # (Steam app id, until when)

    def places(self, W, H):
        """(x, y, w, h) of each picture: upright, as many as fit."""
        pad = self.PAD
        rows = max(1, round(H / 240))
        h = (H - pad) / rows - pad
        cols = max(1, round((W - pad) / (h * 2 / 3 + pad)))
        w = (W - pad) / cols - pad
        return [(pad + c * (w + pad), pad + r * (h + pad), w, h) for r in range(rows) for c in range(cols)]

    def shown(self, W, H):
        return list(zip(self.data.games, self.places(W, H)))

    def at(self, xy):
        """Steam app id of the picture at this spot."""
        return next((game[0] for game, (x, y, w, h) in self.shown(*self.paint_size())
                     if x <= xy[0] <= x + w and y <= xy[1] <= y + h), None)

    def paint(self, cr, W, H):
        if not self.data.games:
            self.big_value(cr, W, H, "–", "No games played yet")
            return
        now = time.time()
        running = self.processes.game and self.processes.game[0]
        pressed = self.at(self.press_xy) if self.pressed else None
        for (appid, name), (x, y, w, h) in self.shown(W, H):
            r = max(4, theme.RADIUS - 8)
            cr.save()
            if appid == pressed:
                cr.translate((x + w / 2) * 0.05, (y + h / 2) * 0.05)
                cr.scale(0.95, 0.95)
            cover = self.data.covers.get(appid)
            if cover:
                draw_cover(cr, cover, x, y, w, h, radius=r)
            else:
                self.no_cover(cr, name, x, y, w, h, r)
            note = "Tap again" if self.armed[0] == appid and now < self.armed[1] else \
                "starting …" if self.started[0] == appid and now < self.started[1] and appid != running else ""
            if note:
                rounded(cr, x, y, w, h, r)
                cr.set_source_rgba(0, 0, 0, 0.7)
                cr.fill()
                text(cr, note, x + w / 2, y + h / 2 + 7, 20, (1, 1, 1), bold=True, max_w=w - 8)
            if appid == running:
                rounded(cr, x + 2.5, y + 2.5, w - 5, h - 5, max(2, r - 2))
                cr.set_source_rgb(*theme.GREEN)
                cr.set_line_width(5)
                cr.stroke()
            cr.restore()

    @staticmethod
    def no_cover(cr, name, x, y, w, h, r):
        """The name on a colour of its own."""
        hue = zlib.crc32(name.encode()) % 360 / 360
        colours = cairo.LinearGradient(x, y, x + w, y + h)
        colours.add_color_stop_rgb(0, *colorsys.hsv_to_rgb(hue, 0.6, 0.65))
        colours.add_color_stop_rgb(1, *colorsys.hsv_to_rgb((hue + 0.12) % 1, 0.75, 0.25))
        rounded(cr, x, y, w, h, r)
        cr.set_source(colours)
        cr.fill()
        lines = [""]
        for word in name.split():
            if lines[-1] and len(lines[-1]) + len(word) > 9 and len(lines) < 4:
                lines.append("")
            lines[-1] = f"{lines[-1]} {word}".strip()
        for i, line in enumerate(lines):
            text(cr, line, x + w / 2, y + h / 2 + 7 + (i - (len(lines) - 1) / 2) * 26, 20, (1, 1, 1), bold=True,
                 max_w=w - 12)

    def on_tap(self, fx):
        appid = self.at(self.tap_xy)
        now = time.time()
        running = self.processes.game and self.processes.game[0]
        if appid is None or appid == running or (self.started[0] == appid and now < self.started[1]):
            return
        if running and not (self.armed[0] == appid and now < self.armed[1]):
            self.armed = appid, now + 3
            GLib.timeout_add(3100, self.redraw)
            return
        self.armed, self.started = (None, 0), (appid, now + 8)
        GLib.timeout_add(8100, self.redraw)
        spawn(["steam", f"steam://rungameid/{appid}"])
