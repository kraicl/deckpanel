# SPDX-License-Identifier: GPL-3.0-or-later
"""Paths, the default layout and what the start menu offers."""
import json
import os
import shlex
import shutil

from gi.repository import Gio

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.expanduser("~/.config/deckpanel/config.json")
MODULE_DIR = os.path.expanduser("~/.config/deckpanel/modules")  # the user's own modules
HELP_PATH = os.path.join(ROOT, "help", "index.html")

with open(os.path.join(ROOT, "example.config.json")) as _f:
    DEFAULT_CONFIG = json.load(_f)  # layout for the first start and choice of tiles in edit mode
MAX_ROWS = 4  # more rows would make the tiles unreadable


def check(cfg):
    """Raise a ValueError that names the place if the panel couldn't be built from this configuration."""
    def number(place, value, least, whole=False):
        if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or value < least:
            raise ValueError(f"{place} must be a {'whole ' if whole else ''}number from {least}")

    def kind(place, value, cls, name):
        if not isinstance(value, cls):
            raise ValueError(f"{place} must be {name}")
    kind("the file", cfg, dict, "an object {…}")
    number("columns", cfg.get("columns", 4), 1, True)
    number("start_page", cfg.get("start_page", 0), 0, True)
    number("refresh_seconds", cfg.get("refresh_seconds", 2), 1, True)
    look = cfg.get("theme") or {}
    kind("theme", look, (str, dict), "a name or an object {…}")
    if isinstance(look, dict):
        for key in ("gap", "radius", "tab_size", "font_scale", "tile_alpha", "glow", "gradient", "background_dim"):
            if key in look:
                number(f"theme, {key}", look[key], 0)
    pages = cfg.get("pages") or [{"tiles": cfg.get("tiles", [])}]
    kind("pages", pages, list, "a list […]")
    for i, page in enumerate(pages, 1):
        kind(f"page {i}", page, dict, "an object {…}")
        kind(f"page {i}, name", page.get("name", ""), str, "a text")
        kind(f"page {i}, tiles", page.get("tiles", []), list, "a list […]")
        for j, tile in enumerate(page.get("tiles", []), 1):
            place = f"page {i}, tile {j}"
            kind(place, tile, dict, "an object {…}")
            for key in ("w", "h"):
                number(f"{place}, {key}", tile.get(key, 1), 1, True)


def load():
    """The user's configuration; OSError or ValueError if it can't be used."""
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    check(cfg)
    return cfg


def save(cfg, backup=False):
    """Write config.json in one step, so that it is never half written; `backup` keeps the previous one."""
    path = os.path.realpath(CONFIG_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if backup:
        shutil.copyfile(path, path + ".bak")
    with open(path + ".new", "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(path + ".new", path)


def arrange(tiles_cfg, cols):
    """Flow the tiles into the grid; returns their (x, y, w, h) and the number of rows (at least 3)."""
    out = []
    x = y = 0
    taken = set()  # cells covered by tiles spanning several rows
    for t in tiles_cfg:
        w, h = min(t.get("w", 1), cols), t.get("h", 1)
        while x + w > cols or any((x + i, y) in taken for i in range(w)):
            x += 1
            if x + w > cols:
                x, y = 0, y + 1
        taken.update((x + i, y + j) for i in range(w) for j in range(h))
        out.append((x, y, w, h))
        x += w
    return out, max([3] + [y + h for _x, y, _w, h in out])


def installed_apps():
    """(apps, games) from the start menu as command tiles."""
    apps, games = [], []
    generic = {"python", "python3", "bash", "sh", "env", "java", "steam", "xdg-open", "flatpak"}
    for a in Gio.AppInfo.get_all():
        name, cmd = a.get_display_name(), a.get_commandline() or ""
        if not a.should_show() or name.startswith(("Proton ", "Steam Linux Runtime")):
            continue
        icon = a.get_icon()
        if isinstance(icon, Gio.ThemedIcon):
            icon = icon.get_names()
            icon = icon[0] if len(icon) == 1 else icon
        else:
            icon = icon.to_string() if icon else "application-x-executable"
        t = {"type": "command", "label": name, "icon": icon, "command": ["gtk-launch", a.get_id()]}
        if "steam://rungameid/" in cmd:
            t["command"] = cmd
            games.append(t)
            continue
        try:
            parts = shlex.split(cmd)
        except ValueError:
            parts = []
        if parts and os.path.basename(parts[0]) == "flatpak":
            t["running"] = a.get_id().removesuffix(".desktop")
        elif parts and os.path.basename(parts[0]) not in generic:
            t["running"] = os.path.basename(parts[0])
        apps.append(t)
    return tuple(sorted(x, key=lambda t: t["label"].lower()) for x in (apps, games))


def app_of(tile, apps):
    """The entry of installed_apps() that a tile starts without any arguments, or None."""
    cmd = tile.get("command")
    if tile.get("type", "command") != "command" or not cmd or not isinstance(cmd, (str, list)):
        return None
    try:
        parts = cmd if isinstance(cmd, list) else shlex.split(cmd)
    except ValueError:
        return None
    name = parts[2] if parts[:2] == ["flatpak", "run"] and len(parts) == 3 else \
        os.path.basename(parts[0]) if len(parts) == 1 else None
    for a in apps:
        start = a["command"]
        if start == cmd or name and (name == a.get("running")
                                     or isinstance(start, list) and start[-1] == name + ".desktop"):
            return a
    return None


def starter_config():
    """The default layout without tiles for programs that aren't installed."""
    ids = {a.get_id() for a in Gio.AppInfo.get_all()}

    def usable(t):
        cmd = "flatpak run com.discordapp.Discord" if t["type"] == "discord" else t.get("command")
        if not cmd:
            return True
        parts = shlex.split(cmd)
        if parts[:2] == ["flatpak", "run"]:
            return parts[2] + ".desktop" in ids
        return shutil.which(parts[0]) is not None
    pages = [{**p, "tiles": [dict(t) for t in p["tiles"] if usable(t)]} for p in DEFAULT_CONFIG["pages"]]
    return {**DEFAULT_CONFIG, "pages": pages}
