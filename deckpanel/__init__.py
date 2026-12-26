# SPDX-License-Identifier: GPL-3.0-or-later
"""DeckPanel – a Stream-Deck-like touch panel for the Steam Deck's built-in screen.

Everything a module needs can be imported from here, see docs/modules.md.
"""
import gi

__version__ = "0.3.0"

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from .core import theme  # noqa: E402
from .core.draw import (  # noqa: E402
    draw_contain, draw_cover, draw_fan, draw_icon, draw_mono, level_bar, load_icon, load_image,
    register_icon, ring, rounded, sparkline, text)
from .core.source import Source  # noqa: E402
from .core.tile import StatTile, SwitchTile, Tile  # noqa: E402
from .core.util import DEBUG, get_props, human_bytes, listen, open_url, run, spawn  # noqa: E402

__all__ = [
    "DEBUG", "Source", "StatTile", "SwitchTile", "Tile", "draw_contain", "draw_cover", "draw_fan", "draw_icon",
    "draw_mono", "get_props", "human_bytes", "level_bar", "listen", "load_icon", "load_image", "open_url",
    "register_icon", "ring", "rounded", "run", "sparkline", "spawn", "text", "theme"]
