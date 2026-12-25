# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds the modules and creates their tiles.

A module is a folder with an __init__.py that defines classes derived from Tile. The ones coming with
DeckPanel are in deckpanel/modules, your own go to ~/.config/deckpanel/modules and survive updates.
A module that can't be loaded is skipped; its tiles say so.
"""
import importlib
import importlib.util
import os
import sys
import traceback

from . import config, theme
from .draw import text
from .tile import Tile

BUILTIN_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "modules")
TILE_TYPES = {}  # type -> class
BROKEN = {}  # module name -> exception


def _names(folder):
    try:
        found = sorted(os.listdir(folder))
    except OSError:
        return []
    return [n for n in found if n.isidentifier() and not n.startswith("_")
            and os.path.exists(os.path.join(folder, n, "__init__.py"))]


def _import(folder, name):
    if folder == BUILTIN_DIR:
        return importlib.import_module(f"deckpanel.modules.{name}")
    full = f"deckpanel_user_{name}"
    path = os.path.join(folder, name)
    spec = importlib.util.spec_from_file_location(full, os.path.join(path, "__init__.py"),
                                                  submodule_search_locations=[path])
    module = sys.modules[full] = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[full]
        raise
    return module


def tiles_of(module):
    """The tile classes defined in a module (not those it only imports)."""
    own = module.__name__
    return [c for c in vars(module).values() if isinstance(c, type) and issubclass(c, Tile) and c.type
            and (c.__module__ == own or c.__module__.startswith(own + "."))]


def load_modules():
    """Import all modules; your own ones come last and may replace a built-in tile type."""
    TILE_TYPES.clear()
    BROKEN.clear()
    for folder in (BUILTIN_DIR, config.MODULE_DIR):
        for name in _names(folder):
            try:
                TILE_TYPES.update((c.type, c) for c in tiles_of(_import(folder, name)))
            except (Exception, SystemExit) as e:
                BROKEN[name] = e
                print(f"module {name} can't be loaded:", file=sys.stderr)
                traceback.print_exc()


class ProblemTile(Tile):
    """Stands in for a tile that can't be created."""

    def __init__(self, app, cfg, title, detail):
        super().__init__(app, cfg)
        self.title, self.detail = title, detail

    def paint(self, cr, W, H):
        k = 1.5 if W > 900 else 1
        text(cr, self.title, W / 2, H / 2, 18 * k, theme.RED, bold=True, max_w=W - 20)
        text(cr, self.detail, W / 2, H / 2 + 26 * k, 15 * k, theme.DIM, max_w=W - 20)

    def on_tap(self, fx):
        pass


def make_tile(app, cfg):
    kind = cfg.get("type", "command")
    if kind == "_problem":
        return ProblemTile(app, cfg, cfg["title"], cfg["detail"])
    cls = TILE_TYPES.get(kind)
    if cls is None:
        why = BROKEN.get(kind)
        return ProblemTile(app, cfg, f"No tile type “{kind}”", type(why).__name__ if why else "Is its module missing?")
    try:
        return cls(app, cfg)
    except Exception as e:
        traceback.print_exc()
        return ProblemTile(app, cfg, "Tile error", type(e).__name__)


def offered_tiles():
    """Tiles for the choice in edit mode that the default layout doesn't contain."""
    known = {t["type"] for p in config.DEFAULT_CONFIG["pages"] for t in p["tiles"]}
    out = []
    for kind, cls in TILE_TYPES.items():
        presets = cls.presets if cls.presets is not None else [] if kind in known else [{}]
        out += [{"type": kind, **p} for p in presets]
    return out
