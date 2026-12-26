# SPDX-License-Identifier: GPL-3.0-or-later
"""Control of the running media player (MPRIS)."""
import hashlib
import os
import threading
import time
import urllib.request

from gi.repository import GdkPixbuf, Gio, GLib

from deckpanel import DEBUG, Source, Tile, draw_cover, draw_mono, rounded, text, theme

from .demo import demo_cover


class MediaSource(Source):
    """MPRIS media players."""

    HOLD = 0.6  # like AudioSource.HOLD; players take longer to report a new state

    after_tap = True

    def __init__(self, app=None):
        super().__init__(app)
        self.touched = 0
        self.player = None
        self.title = ""
        self.artist = ""
        self.playing = False
        self.art_url = ""
        self.length = 0
        self.position = 0
        self.pos_time = 0

    def start(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def demo(self):
        self.player, self.title, self.artist, self.playing = "demo", "Neon Harbour", "The Examples", True
        self.art_url, self.length, self.position, self.pos_time = "demo", 214, 92, time.time()

    def refresh(self):
        start = time.monotonic()
        try:
            names = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                       "org.freedesktop.DBus", "ListNames", None,
                                       GLib.VariantType("(as)"), 0, 1000, None).unpack()[0]
            # KDE Connect mirrors the phone's players; those would hide the ones on the Deck
            players = [n for n in names if n.startswith("org.mpris.MediaPlayer2.")
                       and not n.startswith("org.mpris.MediaPlayer2.kdeconnect.")]
            best = None
            for p in players:
                props = self.bus.call_sync(p, "/org/mpris/MediaPlayer2",
                                           "org.freedesktop.DBus.Properties", "GetAll",
                                           GLib.Variant("(s)", ("org.mpris.MediaPlayer2.Player",)),
                                           GLib.VariantType("(a{sv})"), 0, 500, None).unpack()[0]
                status = props.get("PlaybackStatus", "")
                meta = props.get("Metadata", {})
                cand = (p, status, meta, props.get("Position", 0) or 0)
                if status == "Playing":
                    best = cand
                    break
                if best is None or (status == "Paused" and best[1] != "Paused"):
                    best = cand
            if self.touched > start - self.HOLD:
                return
            if best:
                self.player, status, meta, position = best
                self.playing = status == "Playing"
                self.title = meta.get("xesam:title", "") or ""
                self.art_url = meta.get("mpris:artUrl", "") or ""
                self.length = (meta.get("mpris:length", 0) or 0) / 1e6
                self.position = position / 1e6
                self.pos_time = time.time()
                artists = meta.get("xesam:artist", []) or []
                self.artist = ", ".join(artists) if isinstance(artists, list) else str(artists)
            else:
                self.player, self.title, self.artist, self.playing = None, "", "", False
                self.art_url, self.length, self.position = "", 0, 0
        except Exception as e:
            if DEBUG:
                print("mpris:", e)

    def call(self, method):
        if self.player and self.player != "demo":
            if method == "PlayPause":  # show it right away
                now = time.time()
                if self.playing:
                    self.position += now - self.pos_time
                self.playing, self.pos_time = not self.playing, now
                self.touched = time.monotonic()
            self.bus.call(self.player, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player",
                          method, None, None, 0, 1000, None, None, None)


class ArtCache(Source):
    """Album art from file:// or http(s):// URLs, cached on disk."""

    DIR = os.path.expanduser("~/.cache/deckpanel/art")
    KEEP = 20  # covers in memory
    KEEP_DAYS = 30  # and on disk

    interval = None

    def __init__(self, app=None):
        super().__init__(app)
        self.pix = {}
        self._loading = set()

    def start(self):
        try:
            for name in os.listdir(self.DIR):
                path = os.path.join(self.DIR, name)
                if time.time() - os.path.getmtime(path) > self.KEEP_DAYS * 86400:
                    os.remove(path)
        except OSError:  # e.g. no cover was ever stored
            pass

    def demo(self):
        self.pix["demo"] = demo_cover()

    def ready(self, url):
        """True once loading has finished (also when it failed)."""
        return not url or url in self.pix

    def get(self, url):
        if not url:
            return None
        if url not in self.pix and url not in self._loading:
            self._loading.add(url)
            threading.Thread(target=self._load, args=(url,), daemon=True).start()
        return self.pix.get(url)

    def _load(self, url):
        pix = None
        try:
            if url.startswith("file://"):
                path = urllib.request.url2pathname(url[7:])
            elif url.startswith(("http://", "https://")):
                os.makedirs(self.DIR, exist_ok=True)
                path = os.path.join(self.DIR, hashlib.sha1(url.encode()).hexdigest())
                if not os.path.exists(path):
                    req = urllib.request.Request(url, headers={"User-Agent": "deckpanel"})
                    with urllib.request.urlopen(req, timeout=8) as r, open(path + ".tmp", "wb") as f:
                        f.write(r.read(5_000_000))
                    os.replace(path + ".tmp", path)
            else:
                path = None
            if path:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 400, 400, True)
        except Exception as e:
            if DEBUG:
                print("art:", e)
        self.pix[url] = pix
        for old in list(self.pix)[:-self.KEEP]:
            self.pix.pop(old, None)
        self._loading.discard(url)
        self.changed()


class MediaTile(Tile):
    type = "media"
    name = "Media"
    group = "Sound"
    description = "Previous, play/pause, next, with cover and progress"
    source = {"media": MediaSource, "art": ArtCache}
    ICONS = 64
    PRESS_WHOLE = False
    FADE = 0.45  # seconds

    def __init__(self, app, cfg):
        super().__init__(app, cfg)
        self.cover = self.old_cover = None
        self.fade_start = 0
        self._ticking = False

    def _update_cover(self):
        """Keep the old cover until the new one is loaded, then start a crossfade."""
        url = self.media.art_url
        pix = self.art.get(url)
        if self.art.ready(url) and pix is not self.cover:
            self.old_cover, self.cover = self.cover, pix
            self.fade_start = time.monotonic()
            if not self._ticking:
                self._ticking = True
                self.add_tick_callback(self._animate)

    def _animate(self, *_):
        self.queue_draw()
        self._ticking = self._fade() < 1
        return self._ticking

    def _fade(self):
        t = min(1.0, (time.monotonic() - self.fade_start) / self.FADE)
        return 1 - (1 - t) ** 3  # ease-out

    def _layout(self, W, H):
        """Cover size and left edge of the text, which slides along with the fade."""
        art = min(H - 32, W * 0.42)
        p = self._fade()
        shown = (p if self.cover else 0) + (1 - p if self.old_cover else 0)
        return art, 20 + (art + 16) * shown

    def _draw_covers(self, cr, x, y, size):
        p = self._fade()
        if self.old_cover and p < 1:
            # stays opaque below a new cover, so the tile doesn't shine through
            draw_cover(cr, self.old_cover, x, y, size, size, radius=14, alpha=1 if self.cover else 1 - p)
        if self.cover:
            draw_cover(cr, self.cover, x, y, size, size, radius=14, alpha=p)

    def paint(self, cr, W, H):
        m = self.media
        if not m.player:
            draw_mono(cr, "media-playback-start", W / 2 - 32, H / 2 - 50, 64)
            text(cr, "Nothing playing", W / 2, H / 2 + 50, 22, theme.DIM)
            return
        self._update_cover()
        art, x0 = self._layout(W, H)
        self._draw_covers(cr, 16, (H - art) / 2, art)
        rw = W - x0 - 20
        cx = x0 + rw / 2
        text(cr, m.title or m.player.split(".")[-1], cx, H * 0.2 + 6, 24, theme.FG, bold=True, max_w=rw)
        text(cr, m.artist, cx, H * 0.2 + 36, 18, theme.DIM, max_w=rw)
        s = int(min(self.ICONS, rw / 3 - 6))  # a small tile has less room
        y = H * 0.2 + 52 + (self.ICONS - s) / 2
        for i, icon in enumerate(["media-skip-backward",
                                  "media-playback-pause" if m.playing else "media-playback-start",
                                  "media-skip-forward"]):
            ix = x0 + rw * (i * 2 + 1) / 6
            size = s
            if self.pressed and self._button(self.press_xy[0], W, H) == i:
                size = int(s * 0.8)
                half = min(46, rw / 6)
                rounded(cr, ix - half, y - 4, 2 * half, s + 8, 16)
                cr.set_source_rgb(*theme.TILE_PRESSED)
                cr.fill()
            draw_mono(cr, icon, ix - size / 2, y + (s - size) / 2, size)
        if m.length > 0:
            pos = m.position + (time.time() - m.pos_time if m.playing else 0)
            frac = max(0.0, min(1.0, pos / m.length))
            by = H - 30
            rounded(cr, x0, by, rw, 6, 3)
            cr.set_source_rgb(*theme.TRACK)
            cr.fill()
            rounded(cr, x0, by, max(6, rw * frac), 6, 3)
            cr.set_source_rgb(*theme.GREEN)
            cr.fill()
            fmt = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"
            text(cr, fmt(pos), x0, by + 24, 14, theme.DIM, align="left")
            text(cr, fmt(m.length), x0 + rw, by + 24, 14, theme.DIM, align="right")

    def _button(self, x, W, H):
        """0 = back, 1 = play/pause (also the cover), 2 = next."""
        _art, x0 = self._layout(W, H)
        if x < x0:
            return 1
        return min(2, int(3 * (x - x0) / max(W - x0 - 20, 1)))

    def on_tap(self, fx):
        self.media.call(("Previous", "PlayPause", "Next")[self._button(self.tap_xy[0], *self.paint_size())])
