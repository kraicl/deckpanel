# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot of one monitor."""
import os
import sys
import time

from gi.repository import GdkPixbuf, GLib

from deckpanel import run

SHOT_DIR = os.path.expanduser("~/.cache/deckpanel/screenshots")


def take_screenshot(rect, desktop_size):
    """Capture the given monitor rect; returns the PNG path or None (blocking)."""
    os.makedirs(SHOT_DIR, exist_ok=True)
    for f in os.listdir(SHOT_DIR):  # keep yesterday's at most, they were already sent
        old = os.path.join(SHOT_DIR, f)
        if f.startswith("SteamDeck_") and time.time() - os.path.getmtime(old) > 86400:
            os.remove(old)
    path = os.path.join(SHOT_DIR, time.strftime("SteamDeck_%Y-%m-%d_%H-%M-%S.png"))
    run(["spectacle", "-b", "-n", "-f", "-o", path], timeout=15)
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(path)
    except GLib.Error as e:
        print("screenshot:", e, file=sys.stderr)
        return None
    sx, sy = pix.get_width() / desktop_size[0], pix.get_height() / desktop_size[1]
    x, y = int(rect.x * sx), int(rect.y * sy)
    w = min(int(rect.width * sx), pix.get_width() - x)
    h = min(int(rect.height * sy), pix.get_height() - y)
    pix.new_subpixbuf(x, y, w, h).savev(path, "png", [], [])
    return path
