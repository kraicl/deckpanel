# SPDX-License-Identifier: GPL-3.0-or-later
"""Batteries known to the system (UPower): Deck, mouse, keyboard, controller, headset."""
from gi.repository import Gio, GLib

from deckpanel import DEBUG, Source, Tile, theme
from deckpanel.core.theme import level_colour


class UPowerSource(Source):
    """Polls UPower devices over D-Bus."""

    LEVEL_NAMES = {3: "low", 4: "critical", 6: "normal", 7: "high", 8: "full"}
    KINDS = {"mouse": (5,), "keyboard": (6,), "gamepad": (12,), "headset": (17, 19)}  # UPower device types
    LEVEL_PCT = {3: 20, 4: 5, 6: 55, 7: 80, 8: 100}

    interval = 10

    def __init__(self, app=None):
        super().__init__(app)
        self.devices = []

    def start(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

    def demo(self):
        base = {"State": 2, "IsPresent": True, "TimeToEmpty": 0, "TimeToFull": 0, "BatteryLevel": 1}
        self.devices = [
            {**base, "Model": "Steam Deck", "NativePath": "BAT1", "Percentage": 86, "TimeToEmpty": 9000, "Type": 2},
            {**base, "Model": "MX Master 3S", "NativePath": "mouse", "Percentage": 70, "Type": 5},
            {**base, "Model": "Headset", "NativePath": "headset", "Percentage": 64, "Type": 17}]

    def refresh(self):
        try:
            res = self.bus.call_sync("org.freedesktop.UPower", "/org/freedesktop/UPower",
                                     "org.freedesktop.UPower", "EnumerateDevices", None,
                                     GLib.VariantType("(ao)"), 0, 1000, None)
            out = []
            for path in res.unpack()[0]:
                props = self.bus.call_sync("org.freedesktop.UPower", path,
                                           "org.freedesktop.DBus.Properties", "GetAll",
                                           GLib.Variant("(s)", ("org.freedesktop.UPower.Device",)),
                                           GLib.VariantType("(a{sv})"), 0, 1000, None).unpack()[0]
                out.append(props)
            self.devices = out
        except Exception as e:
            if DEBUG:
                print("upower:", e)

    def find(self, match):
        m = match.lower()
        for d in self.devices:
            if m in d.get("Model", "").lower() or m == d.get("NativePath", "").lower():
                return d
        return next((d for d in self.devices if d.get("Type") in self.KINDS.get(m, ())), None)


class UPowerTile(Tile):
    type = "upower"
    name = "Battery"
    group = "System"
    description = ("Battery of a device. `match` is part of its model name, `BAT1` for the Deck, or simply `mouse`, "
                   "`keyboard`, `gamepad`, `headset`")
    source = UPowerSource
    options = {"match": ""}
    presets = [{"match": "keyboard", "label": "Keyboard", "icon": "input-keyboard"},
               {"match": "gamepad", "label": "Controller", "icon": "input-gaming"}]

    def paint(self, cr, W, H):
        dev = self.data.find(self.option("match"))
        self.header(cr, W, "battery")
        if not dev:
            self.battery_body(cr, W, H, None, "not connected", theme.DIM)
            return
        self.paint_device(cr, W, H, dev)

    def paint_device(self, cr, W, H, dev, name=""):
        """Ring of a UPower device; `name` is shown below if there is nothing more important."""
        level = dev.get("BatteryLevel", 0)
        state = dev.get("State", 0)  # 1 charging, 2 discharging, 4 full
        if level and level > 1:  # device only reports coarse levels
            pct = UPowerSource.LEVEL_PCT.get(level)
            self.battery_body(cr, W, H, pct, name or UPowerSource.LEVEL_NAMES.get(level, ""),
                              level_colour(pct), charging=state == 1, approx=True)
        else:
            pct = int(round(dev.get("Percentage", 0)))
            sub = ("full" if pct >= 99 else "plugged in") if state == 4 else ""
            tte = dev.get("TimeToEmpty", 0)
            if state == 2 and tte:
                sub = f"{tte // 3600}h {tte % 3600 // 60:02d}m left"
            self.battery_body(cr, W, H, pct, sub or name, level_colour(pct), charging=state == 1)
