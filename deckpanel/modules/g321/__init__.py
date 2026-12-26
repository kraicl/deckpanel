# SPDX-License-Identifier: GPL-3.0-or-later
"""Battery of the Logitech G321 headset, which the system itself does not know."""
import os
import threading
import time

from deckpanel import DEBUG, Source, Tile, theme
from deckpanel.core.theme import level_colour


class G321Source(Source):
    """Reads the battery level the Logitech G321 LIGHTSPEED dongle broadcasts.

    The receiver sends an unsolicited input report roughly every 9 s:
        27 2b 00 0b .. .. .. .. .. .. .. .. ST 00 PCT
    Byte 14 is the battery percentage. We only listen – nothing is written.
    """

    VID_PID = "0000046D:00000B39"
    STALE_AFTER = 45

    interval = None

    def __init__(self, app=None):
        super().__init__(app)
        self.percent = None
        self.status = None
        self.last_seen = 0
        self.last_raw = ""
        self.started = time.time()

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def demo(self):
        self.percent, self.last_seen = 58, time.time()

    def _find(self):
        base = "/sys/class/hidraw"
        try:
            for name in sorted(os.listdir(base)):
                with open(f"{base}/{name}/device/uevent") as f:
                    if self.VID_PID in f.read().upper():
                        return f"/dev/{name}"
        except OSError:
            pass
        return None

    def _loop(self):
        while True:
            dev = self._find()
            if not dev:
                time.sleep(5)
                continue
            try:
                fd = os.open(dev, os.O_RDONLY)
                try:
                    while True:
                        data = os.read(fd, 128)
                        self.last_raw = data[:20].hex()
                        if DEBUG:
                            print("g321:", self.last_raw)
                        if len(data) > 14 and data[0] == 0x27 and data[1] == 0x2B and data[3] == 0x0B:
                            if 0 <= data[14] <= 100:
                                self.percent = data[14]
                                self.status = data[12]
                                self.last_seen = time.time()
                finally:
                    os.close(fd)
            except OSError as e:
                if DEBUG:
                    print("g321:", e)
                time.sleep(3)

    @property
    def online(self):
        return self.percent is not None and time.time() - self.last_seen < self.STALE_AFTER


class G321Tile(Tile):
    type = "g321"
    name = "Headset"
    group = "Sound"
    description = "Battery of the Logitech G321 LIGHTSPEED headset, read from its dongle. `headset` includes it"
    source = G321Source
    presets = []  # not offered in edit mode, the headset tile covers it

    def paint(self, cr, W, H):
        src = self.data
        self.header(cr, W, "audio-headset")
        if src.online:
            self.battery_body(cr, W, H, src.percent, "G321", level_colour(src.percent))
        elif time.time() - src.started < src.STALE_AFTER:
            self.battery_body(cr, W, H, None, "waiting for headset …", theme.DIM)
        else:
            self.battery_body(cr, W, H, None, "off / not connected", theme.DIM)
