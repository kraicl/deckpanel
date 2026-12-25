# SPDX-License-Identifier: GPL-3.0-or-later
"""Off-screen panel with invented data and without any real actions. Import this before deckpanel."""
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.argv = [sys.argv[0], "--render=unused", "--demo"]
from deckpanel.core import app, config, loader  # noqa: E402, F401
import cairo  # noqa: E402
from gi.repository import Gtk  # noqa: E402

TMP = tempfile.TemporaryDirectory()
config.CONFIG_PATH = os.path.join(TMP.name, "config.json")
config.MODULE_DIR = os.path.join(TMP.name, "modules")


def write_config(cfg):
    with open(config.CONFIG_PATH, "w") as f:
        f.write(cfg if isinstance(cfg, str) else json.dumps(cfg))


def read_config():
    with open(config.CONFIG_PATH) as f:
        return json.load(f)


def panel_with(*pages):
    """A panel with these lists of tiles as pages."""
    write_config({"pages": [{"name": f"Page {i}", "tiles": list(tiles)} for i, tiles in enumerate(pages)]})
    return app.DeckPanel()


def paint(tile, W=305, H=230):
    tile._draw_tile(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)), W, H)


def wait_for(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        Gtk.main_iteration_do(False)
        time.sleep(0.005)
    return condition()


class Silence:
    """Hides expected error messages."""

    def __enter__(self):
        self.stderr, sys.stderr = sys.stderr, open(os.devnull, "w")

    def __exit__(self, *exc):
        sys.stderr.close()
        sys.stderr = self.stderr
