# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line: the panel itself and helpers for writing modules.

  deckpanel.py                             start the panel
  deckpanel.py new-module NAME [--repo]    create a module to fill in; --repo: in this clone instead of ~/.config
  deckpanel.py preview NAME [PICTURE.png]  draw all tiles of a module with its example data; --live: real data
  deckpanel.py benchmark [NAME]            measure how much time a module costs, or all of them, with real data
  deckpanel.py update                      install the latest release; --check: only look for it
  deckpanel.py --version

Options of the panel:
  --force         show it even without an external monitor
  --window        show it in a normal window
  --page=N        start on this page
  --render=DIR    save all pages as pictures and quit
  --demo          invented data; nothing is started or changed
  --debug         more messages
"""
import os
import re
import shutil
import sys
import tempfile

from .. import __version__
from . import config, loader

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "module_template.txt")


def new_module(args):
    names = [a for a in args if not a.startswith("--")]
    if len(names) != 1 or not re.fullmatch(r"[a-z][a-z0-9_]*", names[0]):
        sys.exit("Usage: deckpanel.py new-module NAME [--repo]\nNAME consists of small letters, digits and _")
    name = names[0]
    loader.load_modules()
    folder = os.path.join(loader.BUILTIN_DIR if "--repo" in args else config.MODULE_DIR, name)
    if name in loader.TILE_TYPES or os.path.exists(folder):
        sys.exit(f"There already is a module or tile type called {name}.")
    os.makedirs(folder)
    path = os.path.join(folder, "__init__.py")
    title = name.replace("_", " ")
    with open(TEMPLATE) as f:
        code = f.read().replace("{name}", name).replace("{Title}", title.capitalize())
    code = code.replace("{Class}", title.title().replace(" ", ""))
    with open(path, "w") as f:
        f.write(code)
    print(f"Created {path}\n\nLook at it:  {sys.argv[0]} preview {name}\n"
          f'Use it:      restart the panel, then edit mode, + Tile (or {{"type": "{name}"}} in config.json)')


def _panel_for(name):
    """An invisible panel with all tiles of a module on one page; every module if `name` is None."""
    loader.load_modules()
    if name in loader.BROKEN:
        sys.exit(1)  # the reason has been printed
    tiles = [{"type": kind, **p} for kind, cls in loader.TILE_TYPES.items()
             if name in (None, kind) or cls.__module__.split(".")[-1] in (name, f"deckpanel_user_{name}")
             or f".{name}." in cls.__module__
             for p in cls.presets or [{}]]
    if not tiles:
        sys.exit(f"There is no module or tile type called {name}.")
    from . import app
    tmp = tempfile.TemporaryDirectory()
    config.CONFIG_PATH = os.path.join(tmp.name, "config.json")
    config.save({"pages": [{"name": name or "all", "tiles": tiles}]})
    panel = app.DeckPanel()
    panel.tmp = tmp  # deleted together with the panel
    return app, panel


def _names(args, most, usage):
    names = [a for a in args if not a.startswith("--")]
    if len(names) > most:
        sys.exit(f"Usage: deckpanel.py {usage}")
    return names + [None] * (most - len(names))


def preview(args):
    name, target = _names(args, 2, "preview NAME [PICTURE.png] [--live]")
    if not name:
        sys.exit("Usage: deckpanel.py preview NAME [PICTURE.png] [--live]")
    target = os.path.abspath(target or f"{name}.png")
    app, panel = _panel_for(name)
    app.render(panel, panel.tmp.name)
    app.Gtk.main()
    shutil.copyfile(os.path.join(panel.tmp.name, "page0.png"), target)
    problems = [t for t in panel.page_tiles[0] if t._problems or isinstance(t, loader.ProblemTile)
                or any(s._error for s in t.sources)]
    print(target)
    _exit(panel, 1 if problems else 0)


def benchmark(args):
    from .benchmark import report
    name, = _names(args, 1, "benchmark [NAME]")
    _app, panel = _panel_for(name)
    _exit(panel, 1 if report(panel, panel.page_tiles[0]) else 0)


def _exit(panel, code):
    """Without waiting for the threads of the sources."""
    panel.tmp.cleanup()
    sys.stdout.flush()
    os._exit(code)


def main():
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        print(__doc__)
    elif args[:1] == ["--version"]:
        print("DeckPanel", __version__)
    elif args[:1] == ["new-module"]:
        new_module(args[1:])
    elif args[:1] == ["preview"]:
        preview(args[1:])
    elif args[:1] == ["benchmark"]:
        benchmark(args[1:])
    elif args[:1] == ["update"]:
        from .update import command
        command(args[1:])
    else:
        from .app import main as run_panel
        run_panel()
