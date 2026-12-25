# SPDX-License-Identifier: GPL-3.0-or-later
"""Unread Discord messages, counted from the desktop notifications."""
import math
import threading

from deckpanel import DEBUG, Source, Tile, draw_icon, listen, rounded, spawn, text, theme
from deckpanel.modules.audio import AudioSource


class DiscordNotes(Source):
    """Counts desktop notifications sent by Discord (via dbus-monitor)."""

    interval = None

    def __init__(self, app=None):
        super().__init__(app)
        self.count = 0
        self.last_summary = ""

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        cmd = ["dbus-monitor", "--session",
               "type='method_call',interface='org.freedesktop.Notifications',member='Notify'"]
        block = []
        for line in listen(cmd):
            if line is None or line.startswith("method call") or len(block) > 400:
                block = []
            if line:
                block.append(line)
                if line.startswith("   int32"):  # expire_timeout = last Notify arg
                    self._parse(block)
                    block = []

    def _parse(self, block):
        if "member=Notify" not in block[0]:
            return
        strings = [line[11:].rstrip()[:-1] for line in block[1:] if line.startswith('   string "')]
        if not strings:
            return
        app = strings[0].lower()
        summary = strings[2] if len(strings) > 2 else ""
        if "discord" in app or "com.discordapp" in "".join(block).lower():
            if DEBUG:
                print("discord notification:", summary)
            self.count += 1
            self.last_summary = summary
            self.changed()

    def demo(self):
        self.count, self.last_summary = 3, "Kim: Game tonight?"

    def reset(self):
        self.count = 0
        self.last_summary = ""


class DiscordTile(Tile):
    type = "discord"
    name = "Discord"
    description = "Unread Discord notifications and “In voice”; tap to open Discord"
    source = {"notes": DiscordNotes, "audio": AudioSource}
    options = {"command": "flatpak run com.discordapp.Discord"}
    ICON = ["com.discordapp.Discord", "discord",
            "/var/lib/flatpak/exports/share/icons/hicolor/scalable/apps/com.discordapp.Discord.svg"]

    def paint(self, cr, W, H):
        n = self.notes.count
        voice = self.audio.discord_voice
        s = int(min(88, H * 0.38))  # same layout as CommandTile
        top = H / 2 - s / 2 - 22
        draw_icon(cr, self.ICON, W / 2 - s / 2, top, s)
        text(cr, self.label, W / 2, H / 2 + s / 2 + 22, 21, theme.FG, bold=True)
        if voice:
            rounded(cr, W / 2 - 64, H - 40, 128, 30, 15)
            cr.set_source_rgb(*theme.GREEN)
            cr.fill()
            text(cr, "In voice", W / 2, H - 19, 17, (0.04, 0.05, 0.06), bold=True)
        elif n:
            text(cr, self.notes.last_summary, W / 2, H - 14, 16, theme.DIM, max_w=W - 20)
        else:
            text(cr, "no new messages", W / 2, H - 14, 16, theme.DIM)
        if n:
            cr.set_source_rgb(*theme.RED)
            cr.new_path()
            cr.arc(W / 2 + s / 2, top + 8, 22, 0, 2 * math.pi)
            cr.fill()
            text(cr, str(n) if n < 100 else "99+", W / 2 + s / 2, top + 16, 22, theme.WHITE, bold=True)

    def on_tap(self, fx):
        self.notes.reset()
        spawn(self.option("command"))
