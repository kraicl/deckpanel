# SPDX-License-Identifier: GPL-3.0-or-later
"""Phone tiles: battery, notifications, clipboard, screenshot. Incoming calls cover the panel."""
import math
import threading
import time

from gi.repository import GLib, Pango, PangoCairo

from deckpanel import Tile, draw_icon, draw_mono, load_icon, rounded, spawn, text, theme
from deckpanel.core.theme import level_colour
from deckpanel.core.util import DEMO

from .kdeconnect import PhoneSource
from .screenshot import take_screenshot


class PhoneTile(Tile):
    """Phone battery via KDE Connect; tapping makes the phone ring."""

    type = "phone"
    name = "Phone"
    group = "Phone"
    description = "Phone battery and reception; tap to make it ring (`match` = part of its name)"
    source = PhoneSource
    options = {"match": ""}

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.ringing_until = self.failed_until = 0

    def paint(self, cr, W, H):
        now = time.time()
        ph = self.data.find(self.option("match"))
        # leave room for the network indicator on the right
        self.header(cr, W - (80 if ph and (ph["wifi"] or ph["signal"] >= 0) else 0), ["smartphone", "phone"],
                    self.cfg.get("label") or (ph["name"] if ph else "Phone"))
        if not ph:
            draw_mono(cr, ["kdeconnect", "smartphone"], W / 2 - 32, H / 2 - 38, 64)
            text(cr, "Tap to pair", W / 2, H - 22, 18, theme.DIM, max_w=W - 20)
        elif not ph["online"]:
            self.battery_body(cr, W, H, None, "not connected", theme.DIM)
        else:
            ringing, failed = now < self.ringing_until, now < self.failed_until
            sub = "ringing failed" if failed else "ringing …" if ringing else "Tap to ring"
            self.signal(cr, W, ph)
            self.battery_body(cr, W, H, ph["charge"], sub, level_colour(ph["charge"]),
                              charging=ph["charging"] and not ringing and not failed)

    def on_tap(self, fx):
        now = time.time()
        ph = self.data.find(self.option("match"))
        if not ph:
            spawn(["kdeconnect-app"])
        elif ph["online"] and now >= self.ringing_until:  # ignore double taps
            self.ringing_until, self.failed_until = now + 3, 0
            self.data.ring(ph, self._rang)

    def _rang(self, ok):
        if not ok:
            self.ringing_until, self.failed_until = 0, time.time() + 4
            self.queue_draw()

    def signal(self, cr, W, ph):
        if ph["wifi"]:
            draw_mono(cr, ["network-wireless"], W - 44, 22, 24)
            text(cr, "Wi-Fi", W - 50, 42, 14, theme.DIM, align="right")
            return
        if ph["signal"] < 0:
            return
        for i in range(4):
            h = 7 + i * 5
            cr.rectangle(W - 48 + i * 8, 42 - h, 5, h)
            cr.set_source_rgb(*(theme.FG if i < ph["signal"] else theme.TRACK))
            cr.fill()
        text(cr, ph["network"], W - 54, 42, 14, theme.DIM, align="right")


class NotificationsTile(Tile):
    """Phone notifications: app and sender only; the text appears after a tap."""

    type = "phone_notifications"
    name = "Notifications"
    group = "Phone"
    description = "Phone notifications. Shows app and sender, the text only after a tap"
    source = PhoneSource
    options = {"match": ""}

    TOP = 64
    ROW = 76

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.page = 0
        self.open_id = None
        self.open_until = 0

    def _state(self, H):
        ph = self.data.find(self.option("match"))
        notes = ph["notes"] if ph else []
        per = max(1, int((H - self.TOP - 8) // self.ROW))
        pages = max(1, math.ceil(len(notes) / per))
        self.page = min(self.page, pages - 1)
        opened = next((n for n in notes if n["id"] == self.open_id), None) \
            if time.time() < self.open_until else None
        return ph, notes, notes[self.page * per:(self.page + 1) * per], pages, opened

    def paint(self, cr, W, H):
        ph, notes, shown, pages, opened = self._state(H)
        self.header(cr, W, ["notifications"], f"{self.label} ({len(notes)})" if notes else self.label)
        if opened:
            self.paint_open(cr, W, H, opened)
            return
        if not shown:
            msg = "No phone paired" if not ph else \
                "No notifications" if ph["online"] else "Phone not connected"
            text(cr, msg, W / 2, H / 2 + 10, 22, theme.DIM)
            return
        if pages > 1:
            text(cr, f"{self.page + 1}/{pages}  next ›", W - 24, 42, 20, theme.ACCENT, bold=True, align="right")
        for i, n in enumerate(shown):
            y = self.TOP + i * self.ROW
            rounded(cr, 16, y, W - 32, self.ROW - 8, 10)
            cr.set_source_rgba(*theme.TRACK, 0.5)
            cr.fill()
            self.app_icon(cr, n, 28, y + 14, 40)
            text(cr, n["title"] or n["app"], 82, y + 31, 21, theme.FG, bold=True, align="left", max_w=W - 120)
            text(cr, n["app"], 82, y + 55, 16, theme.DIM, align="left", max_w=W - 120)

    @staticmethod
    def app_icon(cr, n, x, y, size):
        if n["icon"] and load_icon(n["icon"], size):
            draw_icon(cr, n["icon"], x, y, size)
        else:
            draw_mono(cr, "notifications", x, y, size)

    def paint_open(self, cr, W, H, n):
        self.app_icon(cr, n, 24, 72, 56)
        text(cr, n["title"] or n["app"], 96, 98, 25, theme.FG, bold=True, align="left", max_w=W - 120)
        text(cr, n["app"], 96, 124, 17, theme.DIM, align="left", max_w=W - 120)
        layout = PangoCairo.create_layout(cr)
        fd = Pango.FontDescription.from_string(theme.FONT)
        fd.set_absolute_size(22 * theme.THEME.get("font_scale", 1.0) * Pango.SCALE)
        layout.set_font_description(fd)
        layout.set_width(int((W - 48) * Pango.SCALE))
        layout.set_height(int((H - 240) * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_markup(n["markup"], -1)
        cr.set_source_rgb(*theme.FG)
        cr.move_to(24, 150)
        PangoCairo.show_layout(cr, layout)
        cr.new_path()
        for x, label, on in ((16, "‹ Back", True), (W / 2 + 6, "Dismiss on phone", n["dismissable"])):
            if on:
                rounded(cr, x, H - 74, W / 2 - 22, 58, 10)
                cr.set_source_rgb(*theme.TRACK)
                cr.fill()
                text(cr, label, x + (W / 2 - 22) / 2, H - 38, 20, theme.FG, bold=True)

    def on_tap(self, fx):
        ph, _notes, shown, pages, opened = self._state(self.paint_size()[1])
        y = self.tap_xy[1]
        if opened:
            if fx > 0.5 and y > self.paint_size()[1] - 80 and opened["dismissable"]:
                self.data.dismiss(ph, opened["id"])
            self.open_id = None
        elif y < self.TOP:
            self.page = (self.page + 1) % pages
        else:
            i = int((y - self.TOP) // self.ROW)
            if i < len(shown):
                self.open_id, self.open_until = shown[i]["id"], time.time() + 30
                GLib.timeout_add(30100, self.redraw)


class PhoneActionTile(Tile):
    """Button that sends something to the phone and reports the result."""

    source = PhoneSource
    options = {"match": ""}
    ICON = ""

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.note, self.note_colour, self.note_until = "", None, 0

    def paint(self, cr, W, H):
        ph = self.data.find(self.option("match"))
        online = ph and ph["online"]
        draw_mono(cr, self.cfg.get("icon", self.ICON), W / 2 - 36, H / 2 - 72, 72)
        if time.time() < self.note_until:
            text(cr, self.note, W / 2, H / 2 + 40, 22, self.note_colour, bold=True, max_w=W - 20)
        else:
            text(cr, self.label, W / 2, H / 2 + 40, 22, theme.FG if online else theme.DIM, bold=True, max_w=W - 20)
        if not online:
            text(cr, "Phone not connected", W / 2, H - 18, 16, theme.DIM)

    def say(self, note, colour, seconds=3):
        self.note, self.note_colour, self.note_until = note, colour, time.time() + seconds
        self.queue_draw()
        GLib.timeout_add(int(seconds * 1000) + 100, self.redraw)
        return False

    def result(self, ok):
        self.say("sent" if ok else "failed", theme.GREEN if ok else theme.RED)

    def on_tap(self, fx):
        ph = self.data.find(self.option("match"))
        if ph and ph["online"]:
            self.send(ph)


class PhoneClipboardTile(PhoneActionTile):
    type = "phone_clipboard"
    name = "Clipboard to phone"
    group = "Phone"
    description = "Send the clipboard to the phone"
    ICON = ["edit-paste", "klipper"]

    def send(self, ph):
        self.data.send_clipboard(ph, self.result)


class PhoneScreenshotTile(PhoneActionTile):
    """Screenshot of the biggest monitor, sent to the phone."""

    type = "phone_screenshot"
    name = "Screenshot to phone"
    group = "Phone"
    description = "Send a screenshot of the biggest monitor to the phone"
    ICON = "camera-photo"
    busy = False

    def send(self, ph):
        if self.busy or DEMO:
            return
        self.busy = True
        self.say("capturing …", theme.BLUE, 15)
        rects = self.app.monitor_rects()
        rect = max(rects, key=lambda r: r.width * r.height)
        size = max(r.x + r.width for r in rects), max(r.y + r.height for r in rects)

        def work():
            path = None
            try:
                path = take_screenshot(rect, size)
            finally:
                GLib.idle_add(done, path)

        def done(path):
            self.busy = False
            if path:
                self.data.send_file(ph, path, self.result)
            else:
                self.result(False)
            return False
        threading.Thread(target=work, daemon=True).start()
