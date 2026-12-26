# SPDX-License-Identifier: GPL-3.0-or-later
"""Volume, microphone and audio outputs through PipeWire/PulseAudio."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from deckpanel import DEBUG, Source, Tile, draw_mono, level_bar, listen, rounded, run, spawn, text, theme
from deckpanel.core.theme import volume_colour
from deckpanel.modules.apps import Processes, SteamGames


class AudioSource(Source):
    """PipeWire/PulseAudio state via pactl."""

    HOLD = 0.15  # seconds a tap needs to take effect; older answers would undo what we already show
    QUERIES = (["pactl", "get-default-sink"],
               ["pactl", "-f", "json", "list", "sinks"],
               ["pactl", "get-sink-volume", "@DEFAULT_SINK@"],
               ["pactl", "get-sink-mute", "@DEFAULT_SINK@"],
               ["pactl", "get-source-mute", "@DEFAULT_SOURCE@"],
               ["pactl", "-f", "json", "list", "sink-inputs"],
               ["pactl", "-f", "json", "list", "source-outputs"])

    after_tap = True

    def __init__(self, app=None):
        super().__init__(app)
        self.touched = 0  # time.monotonic() of the last tap that changed something
        self._pool = ThreadPoolExecutor(len(self.QUERIES))
        self.sinks = []
        self.apps = {}  # name -> {"ids", "volume", "muted", "wine"}
        self.default_sink = ""
        self.volume = None
        self.muted = False
        self.mic_muted = False
        self.discord_voice = False
        self.dirty = True
        self.last_refresh = 0

    def start(self):
        threading.Thread(target=self._subscribe, daemon=True).start()

    def _subscribe(self):
        """`pactl subscribe` tells us when anything changes, so we don't poll pactl."""
        for line in listen(["pactl", "subscribe"]):
            if line is None or any(k in line for k in ("sink", "source", "server")):
                self.dirty = True

    def tapped(self):
        self.dirty = True

    def demo(self):
        self.sinks, self.default_sink, self.volume = [("hs", "USB Headset")], "hs", 45
        self.apps = {n: {"ids": [], "volume": v, "muted": m, "wine": False}
                     for n, v, m in (("Discord", 80, False), ("Firefox", 55, True), ("Spotify", 40, False))}

    def refresh(self):
        if not self.dirty and time.time() - self.last_refresh <= 30:
            return
        self.dirty = False
        self.last_refresh = time.time()
        try:
            start = time.monotonic()
            sink, sinks, vol, muted, mic, apps, outs = self._pool.map(run, self.QUERIES)
            if self.touched > start - self.HOLD:  # asked before the tap took effect: ask again later
                self.dirty = True
                return
            if not sinks.strip():  # even without any output it would be "[]"
                self.dirty = True
                raise ConnectionError("the audio service doesn't answer")
            self.default_sink = sink.strip()
            self.sinks = [(s["name"], s.get("description", s["name"]))
                          for s in json.loads(sinks or "[]") if self._usable(s)]
            self.volume = next((int(tok[:-1]) for tok in vol.split() if tok.endswith("%")), None)
            self.muted = "yes" in muted
            self.mic_muted = "yes" in mic
            self.apps = self._group(json.loads(apps or "[]"))
            outs = json.loads(outs or "[]")
            self.discord_voice = any(
                "discord" in " ".join(str(v) for k, v in o.get("properties", {}).items()
                                      if k in ("application.name", "application.process.binary",
                                               "pipewire.access.portal.app_id")).lower()
                for o in outs)
        except (ValueError, KeyError) as e:
            if DEBUG:
                print("audio:", e)

    @staticmethod
    def _group(streams):
        """Playback streams grouped by application."""
        apps = {}
        for st in streams:
            pr = st.get("properties", {})
            binary = pr.get("application.process.binary", "")
            name = pr.get("application.name") or binary or pr.get("media.name") or "?"
            if name.startswith("speech-dispatcher"):
                continue
            ident = " ".join((name, binary, pr.get("pipewire.access.portal.app_id", ""))).lower()
            if "discord" in ident:
                name = "Discord"
            wine = "wine" in binary.lower() or name.lower().endswith(".exe")
            if name.lower().endswith(".exe"):
                name = name[:-4]
            vols = [int(v["value_percent"].rstrip("%")) for v in st.get("volume", {}).values()]
            a = apps.setdefault(name, {"ids": [], "volume": 0, "muted": True, "wine": wine})
            a["ids"].append(st["index"])
            a["volume"] = max([a["volume"]] + vols)
            a["muted"] = a["muted"] and st.get("mute", False)
        return apps

    def change_volume(self, delta):
        self.touched = time.monotonic()
        if self.volume is not None:
            self.volume = max(0, self.volume + delta)
        spawn(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{delta:+d}%"])

    def toggle_mic(self):
        self.touched = time.monotonic()
        self.mic_muted = not self.mic_muted
        spawn(["pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle"])

    def change_app(self, name, delta):
        a = self.apps.get(name)
        if a:
            self.touched = time.monotonic()
            a["volume"] = max(0, min(max(100, a["volume"]), a["volume"] + delta))
            for i in a["ids"]:
                spawn(["pactl", "set-sink-input-volume", str(i), f"{a['volume']}%"])

    def toggle_app(self, name):
        a = self.apps.get(name)
        if a:
            self.touched = time.monotonic()
            a["muted"] = not a["muted"]
            for i in a["ids"]:
                spawn(["pactl", "set-sink-input-mute", str(i), "1" if a["muted"] else "0"])

    def sink_description(self):
        for name, desc in self.sinks:
            if name == self.default_sink:
                for junk in (" Analog Stereo", " Analogue Stereo", " Digital Stereo"):
                    desc = desc.replace(junk, "")
                return {"Audio Coprocessor Speaker": "Deck speakers",
                        "Audio Coprocessor Headphones": "Headphone jack"}.get(desc, desc)
        return self.default_sink or "–"

    @staticmethod
    def _usable(sink):
        """False if nothing is plugged in; the system would switch back at once."""
        port = next((p for p in sink.get("ports", []) if p["name"] == sink.get("active_port")), {})
        return port.get("availability") != "not available"

    def cycle_sink(self):
        names = [n for n, _ in self.sinks]
        if not names:
            return
        i = names.index(self.default_sink) if self.default_sink in names else -1
        self.touched = time.monotonic()
        self.default_sink = names[(i + 1) % len(names)]
        spawn(["pactl", "set-default-sink", self.default_sink])


class MicTile(Tile):
    type = "mic"
    name = "Microphone"
    group = "Sound"
    description = "Mute and unmute the microphone"
    source = AudioSource

    def paint(self, cr, W, H):
        muted = self.data.mic_muted
        icon = "microphone-sensitivity-muted" if muted else "microphone-sensitivity-high"
        draw_mono(cr, icon, W / 2 - 36, H / 2 - 70, 72, theme.RED if muted else theme.FG)
        text(cr, "MUTED" if muted else "Mic on", W / 2, H / 2 + 55, 24, theme.RED if muted else theme.GREEN, bold=True)
        text(cr, "Tap to toggle", W / 2, H - 14, 15, theme.DIM)

    def on_tap(self, fx):
        self.data.toggle_mic()


class OutputTile(Tile):
    type = "output"
    name = "Output"
    group = "Sound"
    description = "Switch to the next audio output"
    source = AudioSource

    def paint(self, cr, W, H):
        desc = self.data.sink_description()
        icon = "audio-headset" if any(k in desc.lower() for k in ("headset", "g321", "headphone", "kopfhörer")) \
            else "audio-speakers"
        draw_mono(cr, [icon, "audio-card"], W / 2 - 32, H / 2 - 74, 64)
        text(cr, self.label, W / 2, H / 2 + 18, 18, theme.DIM)
        text(cr, desc, W / 2, H / 2 + 48, 19, theme.FG, bold=True, max_w=W - 24)
        text(cr, "Tap to switch", W / 2, H - 14, 15, theme.DIM)

    def on_tap(self, fx):
        self.data.cycle_sink()


class VolumeTile(Tile):
    """Tap left half = quieter, right half = louder."""

    type = "volume"
    name = "Volume"
    group = "Sound"
    description = "Left half quieter, right half louder (`step`)"
    source = AudioSource
    options = {"step": 5}
    PRESS_WHOLE = False

    def paint(self, cr, W, H):
        a = self.data
        self.header(cr, W, "audio-volume-muted" if a.muted else "audio-volume-high")
        vol = "muted" if a.muted else (f"{a.volume}%" if a.volume is not None else "–")
        self.wide_level(cr, W, H, vol, a.volume, theme.DIM if a.muted else volume_colour(a.volume, theme.FG),
                        theme.DIM if a.muted else volume_colour(a.volume, theme.ACCENT))

    def on_tap(self, fx):
        step = abs(self.option("step"))
        self.data.change_volume(step if fx >= 0.5 else -step)


class MixerTile(Tile):
    """One row per playing app: left = quieter, middle = mute, right = louder."""

    type = "mixer"
    name = "App mixer"
    group = "Sound"
    description = "Volume per app: left −, right +, middle mutes. Best with `\"w\": 2, \"h\": 2`"
    source = {"audio": AudioSource, "processes": Processes, "steam": SteamGames}
    options = {"step": 5}
    PRESS_WHOLE = False
    TOP = 64
    ROW = 92

    def _rows(self, H):
        apps = self.audio.apps
        names = sorted(apps, key=str.lower)
        n = max(1, int((H - self.TOP - 8) // self.ROW))
        return names[:n], len(names) - n

    def _label(self, name, a):
        game = self.processes.game
        info = self.steam.get(game[0]) if game and a["wine"] else None
        return info["name"] if info else name

    def paint(self, cr, W, H):
        self.header(cr, W, ["audio-volume-high"])
        names, more = self._rows(H)
        if not names:
            text(cr, "No app is playing sound", W / 2, H / 2 + 10, 22, theme.DIM, max_w=W - 40)
            return
        if more > 0:
            text(cr, f"+{more} more", W - 20, 42, 17, theme.DIM, align="right")
        for i, name in enumerate(names):
            a = self.audio.apps.get(name)
            if not a:  # changed by the refresh thread meanwhile
                continue
            y = self.TOP + i * self.ROW
            muted = a["muted"]
            x, w = W * 0.18, W * 0.64
            px, py = self.press_xy if self.pressed else (-1, -1)
            hit = 0 <= py - y < self.ROW
            self.press_button(cr, "−", W * 0.09, y + 56, 48, hit and px < x)
            self.press_button(cr, "+", W * 0.91, y + 56, 48, hit and px > x + w)
            if hit and x <= px <= x + w:
                rounded(cr, x - 12, y + 8, w + 24, self.ROW - 16, 12)
                cr.set_source_rgb(*theme.TILE_PRESSED)
                cr.fill()
            text(cr, self._label(name, a), x, y + 40, 22, theme.DIM if muted else theme.FG,
                 bold=True, align="left", max_w=w - 90)
            text(cr, "muted" if muted else f"{a['volume']}%", x + w, y + 40, 22,
                 theme.RED if muted else volume_colour(a["volume"], theme.FG), bold=True, align="right")
            level_bar(cr, x, y + 54, w, 10, a["volume"],
                      theme.DIM if muted else volume_colour(a["volume"], theme.ACCENT))

    def on_tap(self, fx):
        names, _more = self._rows(self.paint_size()[1])
        i = int((self.tap_xy[1] - self.TOP) // self.ROW)
        if not 0 <= i < len(names):
            return
        step = abs(self.option("step"))
        if fx < 0.18:
            self.audio.change_app(names[i], -step)
        elif fx > 0.82:
            self.audio.change_app(names[i], step)
        else:
            self.audio.toggle_app(names[i])
