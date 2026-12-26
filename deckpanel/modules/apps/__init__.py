# SPDX-License-Identifier: GPL-3.0-or-later
"""Starting programs and commands; knows what is running, including Steam games."""
import math
import os
import re
import threading
import time

from gi.repository import GdkPixbuf, GLib

from deckpanel import Source, Tile, draw_contain, draw_cover, draw_icon, draw_mono, rounded, spawn, text, theme
from deckpanel.modules.desktop import DesktopSource

STEAM_ROOT = os.path.expanduser("~/.local/share/Steam")
# Only the process itself: Steam's launchers around it carry the same words as arguments, but not the game as a child
REAPER = re.compile(r"\S*/reaper SteamLaunch AppId=(\d+)")


def process_start(pid):
    """Wall-clock start time of a process."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            ticks = int(f.read().rsplit(")", 1)[1].split()[19])
        with open("/proc/uptime") as f:
            uptime = float(f.read().split()[0])
        return time.time() - uptime + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError):
        return time.time()


class Processes(Source):
    """Command lines of all running processes and the running Steam game."""

    def __init__(self, app=None):
        super().__init__(app)
        self.cmdlines = []
        self.game = None  # (Steam app id, start time)
        self.game_pid = None  # Steam's helper process around the game
        self._known = {}  # pid -> (command line, round in which it appeared)
        self._round = 0

    def refresh(self):
        """Reading all command lines is slow, and they hardly ever change: mostly only new processes are read."""
        self._round += 1
        known = {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            cmd, since = self._known.get(pid, (None, self._round))
            # a new process soon turns into the program it starts; one in 15 rounds checks all of them
            if cmd is None or self._round - since < 3 or self._round % 15 == 0:
                try:
                    with open(f"/proc/{pid}/cmdline", "rb") as f:
                        cmd = f.read().replace(b"\0", b" ").decode(errors="ignore")
                except OSError:
                    continue
            known[pid] = cmd, since
        self._known = known
        self.cmdlines = [cmd for cmd, _since in known.values()]
        pid, appid = next(((int(pid), m[1]) for pid, (cmd, _since) in known.items()
                           if (m := REAPER.match(cmd))), (None, None))
        self.game, self.game_pid = pid and (appid, process_start(pid)), pid

    def demo(self):
        self.cmdlines = ["ubuntu12_32/steam", "dolphin"]

    def is_running(self, needle):
        return bool(needle) and any(needle in c for c in self.cmdlines)


def steam_libraries():
    """Folders with Steam games, also on the memory card."""
    libs = [STEAM_ROOT]
    try:
        with open(f"{STEAM_ROOT}/steamapps/libraryfolders.vdf") as f:
            libs += re.findall(r'"path"\s+"([^"]+)"', f.read())
    except OSError:
        pass
    return list(dict.fromkeys(libs))


class SteamGames(Source):
    """Name + artwork of Steam games, loaded lazily in a worker thread."""

    interval = None

    def __init__(self, app=None):
        super().__init__(app)
        self.info = {}
        self._loading = set()

    def get(self, appid):
        if appid not in self.info and appid not in self._loading:
            self._loading.add(appid)
            threading.Thread(target=self._load, args=(appid,), daemon=True).start()
        return self.info.get(appid)

    def _load(self, appid):
        name = None
        for lib in steam_libraries():
            try:
                with open(f"{lib}/steamapps/appmanifest_{appid}.acf", errors="ignore") as f:
                    mm = re.search(r'"name"\s+"([^"]+)"', f.read())
                    if mm:
                        name = mm.group(1)
                        break
            except OSError:
                continue
        art = {}
        base = f"{STEAM_ROOT}/appcache/librarycache"
        wanted = {"library_hero.jpg": "hero", "logo.png": "logo", "library_header.jpg": "header"}
        for root, _dirs, files in os.walk(f"{base}/{appid}"):
            for fn in files:
                if fn in wanted and wanted[fn] not in art:
                    art[wanted[fn]] = os.path.join(root, fn)
        for fn, key in wanted.items():  # older flat cache layout
            flat = f"{base}/{appid}_{fn}"
            if key not in art and os.path.exists(flat):
                art[key] = flat
        pix = {}
        for key, path in art.items():
            try:
                pix[key] = GdkPixbuf.Pixbuf.new_from_file(path)
            except Exception:
                pass
        self.info[appid] = {"name": name or f"App {appid}", **pix}
        self._loading.discard(appid)


def play_time(started):
    mins = max(0, int((time.time() - started) // 60))
    return f"{mins // 60}:{mins % 60:02d} h" if mins >= 60 else f"{mins} min"


def paint_artwork(cr, W, H, info):
    """The game's picture with its logo as background of a whole tile."""
    bg = info.get("hero") or info.get("header")
    draw_cover(cr, bg, 0, 0, W, H, radius=theme.RADIUS, align_y=0.35)
    # darken for readability
    rounded(cr, 0, 0, W, H, theme.RADIUS)
    cr.set_source_rgba(0, 0, 0, 0.45 if bg else 0)
    cr.fill()
    if theme.BORDER[3] > 0:  # the picture has covered the one of the tile
        rounded(cr, 0.75, 0.75, W - 1.5, H - 1.5, theme.RADIUS)
        cr.set_source_rgba(*theme.BORDER)
        cr.set_line_width(1.5)
        cr.stroke()
    if info.get("logo"):
        draw_contain(cr, info["logo"], W * 0.08, H * 0.1, W * 0.84, H * 0.55)
    else:
        text(cr, info["name"], W / 2, H * 0.45, 30, theme.WHITE if bg else theme.FG, bold=True, max_w=W - 40)


def pill(cr, label, x, y, w, size=18, colour=None, back=(0, 0, 0, 0.55)):
    """A short text on a rounded background, 36 high."""
    rounded(cr, x, y, w, 36, 18)
    cr.set_source_rgba(*back)
    cr.fill()
    text(cr, label, x + w / 2, y + 25, size, colour or theme.WHITE, bold=True, max_w=w - 12)


class CommandTile(Tile):
    type = "command"
    name = "Command"
    group = "Shortcuts"
    description = ('Any command: `{"type": "command", "label": "Steam", "icon": "steam", "command": "steam"}`. '
                   "`running` is a part of the process's command line for the green dot, `\"confirm\": true` asks "
                   "for a second tap")
    source = {"processes": Processes}
    options = {"command": "", "running": "", "confirm": False, "mono": False}

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.armed_until = 0
        self.flash_until = 0

    def _needle(self):
        if "running" in self.cfg:
            return self.cfg["running"]
        cmd = self.cfg.get("command", "")
        parts = cmd.split() if isinstance(cmd, str) else list(cmd)
        if len(parts) >= 3 and parts[:2] == ["flatpak", "run"]:
            return parts[2]
        return None

    def paint(self, cr, W, H):
        now = time.time()
        s = int(min(88, H * 0.38))
        if self.cfg.get("mono"):
            m = int(s * 0.82)  # symbols look bigger than app logos
            draw_mono(cr, self.cfg.get("icon", "system-run"), W / 2 - m / 2, H / 2 - m / 2 - 22, m)
        else:
            icon = self.cfg.get("icon", "system-run")  # one name or several to choose from
            draw_icon(cr, [*(icon if isinstance(icon, list) else [icon]), "application-x-executable"],
                      W / 2 - s / 2, H / 2 - s / 2 - 22, s)
        if now < self.armed_until:
            rounded(cr, 4, 4, W - 8, H - 8, max(0, theme.RADIUS - 4))
            cr.set_source_rgb(*theme.YELLOW)
            cr.set_line_width(4)
            cr.stroke()
            text(cr, "Tap again", W / 2, H / 2 + s / 2 + 22, 20, theme.YELLOW, bold=True)
        elif now < self.flash_until:
            text(cr, "starting …", W / 2, H / 2 + s / 2 + 22, 20, theme.BLUE, bold=True)
        else:
            text(cr, self.cfg.get("label", ""), W / 2, H / 2 + s / 2 + 22, 21, theme.FG, bold=True, max_w=W - 20)
        if self.processes.is_running(self._needle()):
            cr.set_source_rgb(*theme.GREEN)
            cr.new_path()
            cr.arc(W - 22, 22, 8, 0, 2 * math.pi)
            cr.fill()

    def on_tap(self, fx):
        now = time.time()
        if self.cfg.get("confirm") and now > self.armed_until:
            self.armed_until = now + 3
            GLib.timeout_add(3100, self.redraw)
            return
        self.armed_until = 0
        self.flash_until = now + 2
        GLib.timeout_add(2100, self.redraw)
        super().on_tap(fx)


class MultiTile(CommandTile):
    """Runs several actions: {"command": …}, {"dnd": bool}, {"volume": percent}."""

    type = "multi"
    name = "Several actions"
    group = "Shortcuts"
    description = "Several actions: `\"actions\": [{\"command\": \"…\"}, {\"dnd\": true}, {\"volume\": 60}]`"
    source = {"processes": Processes, "desktop": DesktopSource}
    options = {"actions": [], "confirm": False, "mono": False}

    def on_tap(self, fx):
        was_armed = time.time() < self.armed_until
        super().on_tap(fx)
        if self.cfg.get("confirm") and not was_armed:
            return
        for a in self.cfg.get("actions", []):
            if "command" in a:
                spawn(a["command"])
            if "dnd" in a:
                self.desktop.set_dnd(a["dnd"])
            if "volume" in a:
                spawn(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(a['volume'])}%"])
