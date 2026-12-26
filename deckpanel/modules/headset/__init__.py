# SPDX-License-Identifier: GPL-3.0-or-later
"""Battery of whichever headset is connected, over Bluetooth or with its own dongle."""
import time

from deckpanel import theme
from deckpanel.core.theme import level_colour
from deckpanel.modules.audio import AudioSource
from deckpanel.modules.battery import UPowerSource, UPowerTile
from deckpanel.modules.g321 import G321Source


class HeadsetTile(UPowerTile):
    type = "headset"
    name = "Headset"
    group = "Sound"
    description = ("Battery of the connected headset: Bluetooth, or the Logitech G321 with its dongle. "
                   "With several, the one that plays the sound")
    source = {"data": UPowerSource, "g321": G321Source, "audio": AudioSource}
    options = {}
    presets = None

    def paint(self, cr, W, H):
        self.header(cr, W, "audio-headset")
        dev = self.data.find("headset")
        bluetooth = [(name, desc) for name, desc in self.audio.sinks if name.startswith("bluez")]
        playing = self.audio.default_sink.startswith("bluez")
        if self.g321.online and not (playing and (dev or bluetooth)):
            self.battery_body(cr, W, H, self.g321.percent, "G321", level_colour(self.g321.percent))
        elif dev:
            self.paint_device(cr, W, H, dev, dev.get("Model", ""))
        elif bluetooth:  # not every headset reports its battery
            name = next((desc for sink, desc in bluetooth if sink == self.audio.default_sink), bluetooth[0][1])
            self.battery_body(cr, W, H, None, name, theme.DIM)
        elif time.time() - self.g321.started < self.g321.STALE_AFTER:  # the dongle reports only now and then
            self.battery_body(cr, W, H, None, "looking for headset …", theme.DIM)
        else:
            self.battery_body(cr, W, H, None, "not connected", theme.DIM)
