# SPDX-License-Identifier: GPL-3.0-or-later
"""KDE's do not disturb and night light."""
import sys
import time

from gi.repository import Gio, GLib

from deckpanel import Source, SwitchTile, get_props, theme
from deckpanel.core.util import DEMO


class DesktopSource(Source):
    """KDE "do not disturb" and night light. Both are inhibitions that belong to
    our bus connection, so they end by themselves when the panel quits."""

    DND = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")
    NIGHT = ("org.kde.KWin.NightLight", "/org/kde/KWin/NightLight", "org.kde.KWin.NightLight")

    after_tap = True

    def __init__(self, app=None):
        super().__init__(app)
        self.dnd = False
        self.night = {}
        self.dnd_cookie = self.night_cookie = None

    def start(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def demo(self):
        self.dnd = True
        self.night = {"available": True, "enabled": True, "running": True, "inhibited": False,
                      "currentTemperature": 4500}

    def refresh(self):
        cookie = self.dnd_cookie  # may be set by a tap while we are asking
        try:
            self.dnd = get_props(self.bus, *self.DND).get("Inhibited", False)
            if not self.dnd and cookie is not None and cookie == self.dnd_cookie:
                self.dnd_cookie = None  # ended elsewhere, e.g. in the Plasma tray
        except GLib.Error:
            self.dnd = False
        try:
            self.night = get_props(self.bus, *self.NIGHT)
        except GLib.Error:
            self.night = {}

    def _call(self, target, method, args=None):
        if DEMO:
            return None
        try:
            res = self.bus.call_sync(*target, method, args, None, 0, 1000, None).unpack()
            return res[0] if res else None
        except GLib.Error as e:
            print(f"{method}:", e, file=sys.stderr)
            return None

    def set_dnd(self, on):
        if on and self.dnd_cookie is None:
            self.dnd_cookie = self._call(self.DND, "Inhibit",
                                         GLib.Variant("(ssa{sv})", ("deckpanel", "Do not disturb", {})))
            self.dnd = self.dnd or self.dnd_cookie is not None
        elif not on and self.dnd_cookie is not None:
            self._call(self.DND, "UnInhibit", GLib.Variant("(u)", (self.dnd_cookie,)))
            self.dnd_cookie, self.dnd = None, False

    def toggle_night(self):
        if self.night_cookie is None:
            self.night_cookie = self._call(self.NIGHT, "inhibit")
        else:
            self._call(self.NIGHT, "uninhibit", GLib.Variant("(u)", (self.night_cookie,)))
            self.night_cookie = None


class DndTile(SwitchTile):
    type = "dnd"
    name = "Do not disturb"
    description = "KDE's do not disturb"
    source = DesktopSource

    def paint(self, cr, W, H):
        d = self.data
        self.switch(cr, W, H, "notifications-disabled" if d.dnd else "notifications", "Do not disturb",
                    "On" if d.dnd else "Off", theme.RED if d.dnd else theme.FG, d.dnd)

    def on_tap(self, fx):
        self.data.set_dnd(self.data.dnd_cookie is None)


class NightLightTile(SwitchTile):
    """Tap pauses/resumes KDE's scheduled night light."""

    type = "nightlight"
    name = "Night light"
    description = "Pause and resume KDE's night light"
    source = DesktopSource

    def paint(self, cr, W, H):
        n = self.data.night
        paused = self.data.night_cookie is not None or n.get("inhibited")
        icon, colour = "redshift-status-off", theme.DIM
        if not n.get("available") or not n.get("enabled"):
            state = "not set up"
        elif paused:
            state = "paused"
        elif n.get("daylight"):
            state, colour = "ready", theme.FG
            if n.get("scheduledTransitionDateTime"):
                state = time.strftime("from %H:%M", time.localtime(n["scheduledTransitionDateTime"]))
        else:
            icon, state, colour = "redshift-status-on", "On", theme.YELLOW
        self.switch(cr, W, H, icon, "Night light", state, colour, icon == "redshift-status-on")

    def on_tap(self, fx):
        if self.data.night.get("enabled"):
            self.data.toggle_night()
