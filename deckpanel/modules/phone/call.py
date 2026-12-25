# SPDX-License-Identifier: GPL-3.0-or-later
"""Covers all tiles while the phone rings."""
from deckpanel import Tile, draw_mono, text, theme

SECONDS = 40  # KDE Connect doesn't report hanging up


class CallView(Tile):
    """Covers all tiles while the phone rings; a tap closes it."""

    def paint(self, cr, W, H):
        missed = self.cfg["event"] == "missedCall"
        draw_mono(cr, ["call-start", "smartphone"], W / 2 - 64, H * 0.16, 128, theme.RED if missed else theme.GREEN)
        text(cr, "Missed call" if missed else "Incoming call", W / 2, H * 0.5, 32,
             theme.RED if missed else theme.GREEN, bold=True)
        name, number = self.cfg["name"], self.cfg["number"]
        text(cr, name or number or "Unknown", W / 2, H * 0.63, 60, theme.FG, bold=True, max_w=W - 60)
        if name and number and name != number:
            text(cr, number, W / 2, H * 0.72, 28, theme.DIM)
        text(cr, "Tap to hide", W / 2, H - 30, 20, theme.DIM)

    def on_tap(self, fx):
        self.app.close_notice()


def show_call(app, event, number, name):
    app.close_notice()
    if event in ("ringing", "missedCall"):  # not "talking": answered
        app.show_notice(CallView(app, {"event": event, "number": number, "name": name}), SECONDS)
