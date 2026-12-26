# SPDX-License-Identifier: GPL-3.0-or-later
"""Your Steam profile: name, avatar and its frame, both also animated."""
import glob
import json
import math
import os
import re
import sys
import time
import urllib.request

from gi.repository import GLib

from deckpanel import Source, Tile, rounded, spawn, text, theme
from deckpanel.modules import apps
from deckpanel.modules.media import demo_cover

from .pictures import Picture

PICTURES = "https://cdn.akamai.steamstatic.com/steamcommunity/public/images/"
FIRST_ID = 76561197960265728  # Steam id = this + number of the account
TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse(vdf):
    """Valve's text format as nested dicts."""
    root = {}
    stack, key = [root], None
    for m in TOKEN.finditer(vdf):
        if m[2] == "{":
            new = {}
            stack[-1][key], key = new, None
            stack.append(new)
        elif m[2] == "}":
            if len(stack) > 1:
                stack.pop()
        elif key is None:
            key = m[1]
        else:
            stack[-1][key], key = re.sub(r"\\(.)", r"\1", m[1]), None
    return root


def dig(tree, *path):
    """Steam is not consistent about upper and lower case."""
    for name in path:
        tree = next((v for k, v in tree.items() if k.lower() == name), None) if isinstance(tree, dict) else None
    return tree if isinstance(tree, dict) else {}


class Account(Source):
    """The user who is logged in to Steam."""

    interval = 10
    DIR = os.path.expanduser("~/.cache/deckpanel/steam")
    SIZE = 224  # of the largest picture in pixels

    def __init__(self, app=None):
        super().__init__(app)
        self.id = self.name = None
        self.avatar = self.frame = None  # Picture
        self.playtime = {}  # Steam app id -> minutes
        self.lately = 0  # minutes in the last two weeks
        self._items = {}
        self._read = {}  # path -> time of its last change
        self._shown = {}  # "avatar", "frame" -> what is loaded
        self._retry = {}  # address -> when to try again

    def _changed(self, path):
        try:
            changed = os.stat(path).st_mtime_ns
        except OSError:
            return False
        if self._read.get(path) == changed:
            return False
        self._read[path] = changed
        return True

    def _login(self):
        path = f"{apps.STEAM_ROOT}/config/loginusers.vdf"
        if not self._changed(path):
            return
        with open(path, errors="replace") as f:
            users = dig(parse(f.read()), "users")
        if not users:
            self.id = self.name = None
            return
        steamid, user = max(users.items(), key=lambda u: (u[1].get("MostRecent") == "1", int(u[1].get("timestamp", 0))))
        if steamid != self.id:
            self._items, self.playtime, self.lately = {}, {}, 0
            self._read = {path: self._read[path]}
        self.id, self.name = steamid, user.get("PersonaName", "Steam")

    def _config(self):
        number = int(self.id) - FIRST_ID
        path = f"{apps.STEAM_ROOT}/userdata/{number}/config/localconfig.vdf"
        if not self._changed(path):
            return
        with open(path, errors="replace") as f:
            raw = f.read()
        tree = next(iter(parse(raw).values()), {})
        games = dig(tree, "software", "valve", "steam", "apps")
        self.playtime = {i: int(g.get("Playtime", 0)) for i, g in games.items() if isinstance(g, dict)}
        self.lately = sum(int(g.get("Playtime2wks", 0)) for g in games.values() if isinstance(g, dict))
        m = re.search(rf'"GetEquippedProfileItemsForUser{self.id}"\s+"((?:[^"\\]|\\.)*)"', raw)
        try:
            self._items = json.loads(re.sub(r"\\(.)", r"\1", m[1])) if m else {}
        except ValueError:  # an internal format of Steam: without it there is still the plain avatar
            self._items = {}

    def _fetch(self, address):
        """Path of a picture from Steam's server, None if there is none (yet)."""
        if not re.fullmatch(r"items/\d+/[0-9a-f]+\.(png|gif|jpg)", address or ""):
            return None
        path = os.path.join(self.DIR, address.replace("/", "_"))
        if os.path.exists(path):
            return path
        if time.monotonic() < self._retry.get(address, 0):
            return None
        self._retry[address] = time.monotonic() + 60
        try:
            os.makedirs(self.DIR, exist_ok=True)
            req = urllib.request.Request(PICTURES + address, headers={"User-Agent": "DeckPanel"})
            with urllib.request.urlopen(req, timeout=8) as r:
                data = r.read(10_000_001)
            if len(data) > 10_000_000:
                return None
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
        except OSError:  # offline
            return None
        return path

    def _load(self, slot, path, animate):
        """Decode a picture unless it is already shown."""
        try:
            key = path and (path, os.stat(path).st_mtime_ns, animate)
            if self._shown.get(slot) != key:
                self._shown[slot] = key
                setattr(self, slot, Picture(path, self.SIZE, animate) if path else None)
        except (OSError, GLib.Error, ValueError, TypeError, KeyError) as e:
            setattr(self, slot, None)
            print(f"steam {slot}:", type(e).__name__, file=sys.stderr)

    def refresh(self):
        self._login()
        if not self.id:
            self.avatar = self.frame = None
            return
        self._config()
        tiles = [t for t in self.tiles if isinstance(t, ProfileTile)]
        if not tiles:  # only the play times are needed
            return
        animate = any(t.option("animate") for t in tiles)
        moving = dig(self._items, "animated_avatar").get("image_small") if animate else None
        frame = dig(self._items, "avatar_frame")
        plain = f"{apps.STEAM_ROOT}/config/avatarcache/{self.id}.png"
        self._load("avatar", self._fetch(moving) or (plain if os.path.exists(plain) else None), animate)
        self._load("frame", self._fetch(frame.get("image_small" if animate else "image_large")), animate)
        used = {k[0] for k in self._shown.values() if k}
        for path in glob.glob(f"{self.DIR}/*"):  # pictures of an earlier profile
            if path not in used and time.time() - os.path.getmtime(path) > 86400:
                os.remove(path)

    def demo(self):
        self.id, self.name, self.lately = "0", "Kim Example", 750
        self.playtime = {"0": 4200}
        self.avatar = Picture.of(demo_cover(), self.SIZE)


class ProfileTile(Tile):
    type = "profile"
    name = "Profile"
    group = "Steam"
    description = ("Your Steam name and avatar with its frame, animated if you use an animated one "
                   "(`\"animate\": false` turns that off); tap to open your profile")
    source = {"data": Account, "processes": apps.Processes, "steam": apps.SteamGames}
    options = {"animate": True}
    presets = [{"w": 2}]
    AVATAR = 184 / 224  # size of the avatar inside its frame

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self._timer = None

    def _next_frame(self):
        self._timer = None
        self.queue_draw_area(*self._area)  # cheaper than the whole tile
        return False

    def picture(self, cr, picture, x, y, size, radius=0):
        """Draws the moment and returns the seconds until the next one."""
        now = time.monotonic() if self.option("animate") else 0
        surface, wait = picture.at(now)
        cr.save()
        if radius:
            rounded(cr, x, y, size, size, radius)
            cr.clip()
        w, h = surface.get_width(), surface.get_height()
        cr.translate(x, y)
        cr.scale(size / w, size / h)
        cr.set_source_surface(surface, 0, 0)
        cr.paint()
        cr.restore()
        return wait

    def paint(self, cr, W, H):
        d = self.data
        if not d.id:
            self.big_value(cr, W, H, "–", "Not logged in to Steam")
            return
        wide = W > H * 1.7
        full = min(H - 32, W * 0.42) if wide else min(H * 0.66, W - 32)
        x, y = (20, (H - full) / 2) if wide else ((W - full) / 2, 12)
        z = self.zoom(self.get_allocated_height())
        self._area = [int(x * z), int(y * z), math.ceil(full * z) + 1, math.ceil(full * z) + 1]
        waits = []
        size = full * self.AVATAR
        if d.avatar:
            gap = (full - size) / 2
            waits.append(self.picture(cr, d.avatar, x + gap, y + gap, size, 0 if d.frame else 10))
        if d.frame:
            waits.append(self.picture(cr, d.frame, x, y, full))
        left, top, right, bottom = cr.clip_extents()
        if right - left > full + 4 or bottom - top > full + 4:  # not only the next picture of the animation
            self.paint_text(cr, W, H, x + full + 20 if wide else None)
        waits = [w for w in waits if w]
        # paint() isn't called on a hidden page, so the animation rests there
        if waits and self.option("animate") and self._timer is None and self.get_mapped():
            wait = max(0.1 if self.processes.game else 0.033, min(waits))  # fewer pictures leave more to the game
            self._timer = GLib.timeout_add(int(wait * 1000), self._next_frame)

    def paint_text(self, cr, W, H, left):
        d = self.data
        game = self.processes.game
        info = self.steam.get(game[0]) if game else None
        sub = info["name"] if info else f"{d.lately // 60} h in the last 2 weeks" if d.lately >= 60 else "Steam"
        colour = theme.GREEN if info else theme.DIM
        if left:
            text(cr, d.name, left, H / 2 + 2, 32, theme.FG, bold=True, align="left", max_w=W - left - 20)
            text(cr, sub, left, H / 2 + 34, 19, colour, align="left", max_w=W - left - 20)
        else:
            text(cr, d.name, W / 2, H - 38, 22, theme.FG, bold=True, max_w=W - 20)
            text(cr, sub, W / 2, H - 13, 16, colour, max_w=W - 20)

    def on_tap(self, fx):
        if self.data.id:
            spawn(["steam", f"steam://openurl/https://steamcommunity.com/profiles/{self.data.id}"])
