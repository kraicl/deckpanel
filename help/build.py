#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Builds the manual help/index.html, the website in docs/ and the table of tiles in README.md.

template.html is the manual, site.html the start page of the website.

All screenshots show the default layout with invented data; nothing is read from
the phone, the player or the user's own config. The pictures are embedded, because
a browser running as Flatpak may only open the one file it is given.
"""
import base64
import json
import os
import re
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.argv = [sys.argv[0], "--render=unused", "--demo"]  # draw off-screen, with the example data of the modules
sys.dont_write_bytecode = True
from deckpanel.core import app, config, loader  # noqa: E402
from deckpanel.core.theme import PRESETS  # noqa: E402
from deckpanel.modules.media import demo_cover  # noqa: E402
from deckpanel.modules.phone.call import show_call  # noqa: E402
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

tmp = tempfile.TemporaryDirectory()
config.CONFIG_PATH = os.path.join(tmp.name, "config.json")
config.MODULE_DIR = os.path.join(tmp.name, "modules")  # without your own modules
example = config.starter_config()  # only installed apps, the others would have no icon
with open(config.CONFIG_PATH, "w") as f:
    json.dump(example, f)
apps = next(p["tiles"] for p in example["pages"] if p["name"] == "Apps")
config.installed_apps = lambda: (apps, [
    {"type": "command", "label": "Example game", "icon": "applications-games", "command": "true"}])

p = app.DeckPanel()
shots = {}


def tile(kind):
    return next(t for t in p.page_tiles[p.page] if t.cfg.get("type") == kind)


def open_note():
    t = tile("phone_notifications")
    t.open_id, t.open_until = "4", time.time() + 30


def theme(name):
    p.cfg["theme"] = name
    p._build_ui()
    p.show_page(0)


def select():
    p.show_page(0)
    p.editor.selected = p.editor.tiles[-1]
    p.editor.update()
    p.redraw()


STEAM = [{"type": "profile", "w": 2}, {"type": "game", "w": 2}, {"type": "recent", "w": 4},
         {"type": "downloads", "w": 2}, {"type": "steam", "open": "online"}, {"type": "steam", "open": "friends"}]


def extra_page(tiles):
    """Tiles that are not part of the default layout."""
    p.close_picker()
    p.editor = None
    p.cfg["pages"] = example["pages"][:4] + [{"name": "Steam", "tiles": tiles}]
    p._build_ui()
    p.show_page(4)
    if tiles is STEAM:
        game = tile("game")
        game.processes.game = "1", time.time() - 4980
        game.steam.info["1"] = {"name": "Neon Harbour", "hero": demo_cover()}
        game.account.playtime["1"] = 2520


steps = [(None, lambda: p.show_page(0))]
steps += [(f"page{i}", lambda i=i: p.show_page(i)) for i in range(5)]
steps += [("message", lambda: (p.show_page(3), open_note())),
          ("call", lambda: (p.show_page(0), show_call(p, "ringing", "+1 555 0123", "Kim Example"))),
          (None, p.close_notice)]
steps += [(f"theme-{n}", lambda n=n: theme(n)) for n in PRESETS]
steps += [(None, lambda: theme("Midnight")), (None, p.start_editing), ("edit", select),
          ("picker", lambda: p.editor.pick_tile()), (None, p.close_picker),
          ("keyboard", lambda: p.editor.new_page()),
          ("steam", lambda: extra_page(STEAM)), ("weather", lambda: extra_page([{"type": "weather", "w": 2}]))]


def step(i=0):
    if i == len(steps):
        Gtk.main_quit()
        return False
    name, action = steps[i]
    action()
    p.redraw()

    def save():
        if name:
            pix = p.win.get_pixbuf()
            if name == "weather":  # only the tile
                a = p.page_tiles[p.page][0].get_allocation()
                x, y = p.page_tiles[p.page][0].translate_coordinates(p.win, 0, 0)
                pix = pix.new_subpixbuf(x, y, a.width, a.height)
            if name.startswith("theme-"):
                pix = pix.scale_simple(800, 500, GdkPixbuf.InterpType.HYPER)
            shots[name] = bytes(pix.save_to_bufferv("png", [], [])[1])
        return step(i + 1)
    GLib.timeout_add(900, save)
    return False


GLib.timeout_add(1500, step)
Gtk.main()
if "DECKPANEL_SHOTS" in os.environ:  # folder, for a look at the single pictures
    for name, data in shots.items():
        with open(os.path.join(os.environ["DECKPANEL_SHOTS"], name + ".png"), "wb") as f:
            f.write(data)


def fill(name, source, extra):
    """The page help/<name> with source(picture) instead of {{picture}}."""
    with open(os.path.join(HERE, name)) as f:
        html = f.read()
    for key, value in extra.items():
        html = html.replace("{{%s}}" % key, value)
    return re.sub(r"\{\{([\w-]+)\}\}", lambda k: source(k[1]), html)


def embedded(name):
    if name == "steamdeck":  # drawn in PhotoCraft, source: steamdeck.pcraft
        with open(os.path.join(HERE, "steamdeck.webp"), "rb") as f:
            return "data:image/webp;base64," + base64.b64encode(f.read()).decode()
    return "data:image/png;base64," + base64.b64encode(shots[name]).decode()


def linked(name):
    return "img/steamdeck.webp" if name == "steamdeck" else f"img/{name}.png"


def save(path, content):
    with open(os.path.join(os.path.dirname(HERE), path), "w") as f:
        f.write(content)


# the manual that comes with the program: one file
save("help/index.html", fill("template.html", embedded, {"home": ""}))
# the website (GitHub Pages serves docs/): start page and the same manual, with pictures as files
IMG = os.path.join(os.path.dirname(HERE), "docs", "img")
os.makedirs(IMG, exist_ok=True)
for name, data in shots.items():
    with open(os.path.join(IMG, name + ".png"), "wb") as f:
        f.write(data)
shutil.copyfile(os.path.join(HERE, "steamdeck.webp"), os.path.join(IMG, "steamdeck.webp"))
with open(os.path.join(HERE, "template.html")) as f:
    style = re.search(r"<style>\n(.*?)\n</style>", f.read(), re.S)[1]
save("docs/index.html", fill("site.html", linked, {"style": style}))
save("docs/manual.html", fill("template.html", linked, {"home": '<a href="./">DeckPanel</a>'}))


def tile_table():
    out = ["| type | What it does | Settings and their defaults |", "|---|---|---|"]
    for kind, cls in sorted(loader.TILE_TYPES.items()):
        opts = ", ".join(f"`{k}`" + (f" `{json.dumps(v)}`" if v not in ("", [], None) else "")
                         for k, v in cls.options.items())
        out.append(f"| `{kind}` | {cls.description} | {opts} |")
    return "\n".join(out)


readme = os.path.join(os.path.dirname(HERE), "README.md")
with open(readme) as f:
    page = f.read()
page = re.sub(r"(<!-- tiles[^>]*-->\n).*?(<!-- /tiles -->)", lambda k: k[1] + tile_table() + "\n" + k[2], page, flags=re.S)
with open(readme, "w") as f:
    f.write(page)
sys.stdout.flush()
os._exit(0)
