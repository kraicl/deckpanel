# SPDX-License-Identifier: GPL-3.0-or-later
"""Base class for the data behind the tiles."""
from gi.repository import GLib


class Source:
    """Fetches data for tiles. All tiles naming the same source share one object of it.

    A source is only created when a tile needs it, and only queried while such a tile exists.
    """

    interval = 0  # seconds between two calls of refresh(); 0: every round (2 s), None: never, it reports by itself
    after_tap = False  # True: also ask again right after a tap, because a tap changes the values

    def __init__(self, app=None):
        self.app = app
        self.tiles = []  # the tiles using this source at the moment
        self._error = None  # exception of the last refresh()
        self._answered = False  # refresh() has worked at least once
        self._started = self._busy = self._again = False
        self._next = 0

    def start(self):
        """Called once before the first refresh(), e.g. for connections or threads; again later if it fails."""

    def refresh(self):
        """Fetch new values. Runs in a background thread: never touch GTK here."""

    def tapped(self):
        """A tile was tapped; called before the refresh() that `after_tap` asks for."""

    def demo(self):
        """Fill in invented values. Used instead of start() and refresh() for pictures and tests."""

    def changed(self):
        """Have the tiles drawn anew. May be called from any thread."""
        GLib.idle_add(self.app.redraw)

    def wanted(self, option):
        """All different values the tiles have for one of their options, e.g. every city of the weather tiles."""
        return list(dict.fromkeys(t.option(option) for t in self.tiles if option in t.options))
