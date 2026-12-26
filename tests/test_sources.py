# SPDX-License-Identifier: GPL-3.0-or-later
"""What the sources make of the data of the system, without needing the devices."""
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

from common import ROOT, Silence, app, paint, panel_with, read_config, wait_for
from deckpanel import Source, Tile
from deckpanel.core import draw
from deckpanel.modules import apps, audio, brightness, media, system, timer
from deckpanel.modules.apps import Processes
from deckpanel.modules.battery import UPowerSource
from deckpanel.modules.brightness import Brightness
from deckpanel.modules.discord import DiscordNotes
from deckpanel.modules.phone.call import show_call
from deckpanel.modules.phone.kdeconnect import HtmlText
from deckpanel.modules.script import Scripts, parse
from deckpanel.modules.weather import CODES, Weather, describe
from gi.repository import GdkPixbuf, Pango


class Headset(unittest.TestCase):
    def test_shows_the_connected_one(self):
        panel = panel_with([{"type": "headset"}])
        t = panel.page_tiles[0][0]
        shown = []
        t.battery_body = lambda cr, W, H, pct, sub, *_a, **_k: shown.append((pct, sub))

        def state(devices, g321, sinks, default):
            t.data.devices, t.audio.sinks, t.audio.default_sink = devices, sinks, default
            t.g321.percent, t.g321.last_seen = g321, time.time()
            paint(t)
            return shown[-1]
        buds = {"Model": "Buds", "Type": 17, "Percentage": 80, "State": 2, "BatteryLevel": 1}
        sink = ("bluez_output.1", "My buds")
        self.assertEqual(state([], 58, [], "alsa"), (58, "G321"))
        self.assertEqual(state([buds], None, [sink], "alsa"), (80, "Buds"))
        self.assertEqual(state([buds], 58, [sink], "alsa"), (58, "G321"))
        self.assertEqual(state([buds], 58, [sink], "bluez_output.1"), (80, "Buds"))
        self.assertEqual(state([], None, [sink], "bluez_output.1"), (None, "My buds"))
        t.g321.started = 0
        self.assertEqual(state([], None, [], "alsa"), (None, "not connected"))
        self.assertEqual(t._problems, set())


class WeatherTiles(unittest.TestCase):
    PLACE = {"results": [{"name": "Cologne", "latitude": 50.9, "longitude": 6.9}]}
    REPORT = {"current": {"temperature_2m": -0.4, "weather_code": 71, "is_day": 0},
              "daily": {"time": ["2026-01-01", "2026-01-02"], "weather_code": [71, 3],
                        "temperature_2m_min": [-5, None], "temperature_2m_max": [1, 2]}}

    def setUp(self):
        self.tile = panel_with([{"type": "weather", "city": "Koln"}]).page_tiles[0][0]
        self.src = Weather()
        self.src.tiles, self.tile.data = [self.tile], self.src
        self.shown = []
        self.tile.big_value = lambda cr, W, H, value, sub="", colour=None: self.shown.append(sub)

    def ask(self, *answers):
        self.src._due.clear()
        with mock.patch("deckpanel.modules.weather.fetch", side_effect=answers) as fetch:
            self.src.refresh()
            self.src.refresh()  # not due yet: must not ask again
        self.shown.clear()
        for size in ((305, 230), (624, 230), (305, 475)):
            paint(self.tile, *size)
        self.assertEqual(self.tile._problems, set())
        return fetch.call_count

    def test_weather_of_a_city(self):
        self.assertEqual(self.ask(self.PLACE, self.REPORT), 2)
        self.assertEqual(self.shown, [])
        self.assertEqual(self.tile.degrees(-0.4), "0°")
        self.tile.cfg["fahrenheit"] = True
        self.assertEqual(self.tile.degrees(100), "212°")
        # offline: the last values stay for a while
        self.assertEqual(self.ask(urllib.error.URLError("offline")), 1)
        self.assertEqual(self.shown, [])
        self.src.reports["Koln"]["time"] -= 4 * 3600
        self.ask(urllib.error.URLError("offline"))
        self.assertEqual(self.shown, ["No connection"] * 3)

    def test_problems_are_explained(self):
        self.ask(urllib.error.URLError("offline"))
        self.assertEqual(self.shown, ["No connection"] * 3)
        self.ask({"generationtime_ms": 1})
        self.assertEqual(self.shown, ["City not found, tap to change"] * 3)
        self.tile.cfg["city"] = ""
        self.assertEqual(self.ask(), 0)
        self.assertEqual(self.shown, ["Tap to set the city"] * 3)

    def test_city_is_chosen_on_the_panel(self):
        panel = panel_with([{"type": "clock"}], [{"type": "weather"}])
        panel.show_page(1)
        tile = panel.page_tiles[1][0]
        tile.on_tap(0.5)
        self.assertEqual(panel._current_view(), "picker")
        panel.show_page(0)  # another tab closes the keyboard
        self.assertIsNone(panel.picker)
        panel.show_page(1)
        tile.on_tap(0.5)
        panel.picker.value = "Bonn "
        panel.picker._done()
        self.assertIsNone(panel.picker)
        self.assertEqual(panel.stack.get_visible_child_name(), "1")
        self.assertEqual(tile.option("city"), "Bonn")
        self.assertEqual(read_config()["pages"][1]["tiles"], [{"type": "weather", "city": "Bonn"}])

    def test_every_code_has_a_picture(self):
        self.assertEqual([c[0] for c in CODES], sorted(c[0] for c in CODES))
        for _code, _name, day, night in CODES:
            for icon in (day, night):
                # older icon themes have some of them only in colour, draw_mono() takes these then
                self.assertIsNotNone(draw.load_icon([icon + "-symbolic", icon], 48), icon)
        self.assertEqual(describe(80, False), ("Showers", "weather-showers-night"))
        self.assertEqual(describe(None)[0], "")


class Sources(unittest.TestCase):
    def test_upower_by_model_and_kind(self):
        src = UPowerSource()
        src.devices = [{"Model": "Some Mouse X", "Type": 5}, {"Model": "Pad", "Type": 12}]
        self.assertEqual(src.find("mouse x")["Type"], 5)
        self.assertEqual(src.find("gamepad")["Model"], "Pad")
        self.assertIsNone(src.find("headset"))

    def test_external_monitor(self):
        src = Brightness()
        src.percent = {"eDP-1": 50, "HDMI-A-1": 70}
        self.assertEqual(src.output_name("external"), "HDMI-A-1")
        self.assertEqual(src.output_name("eDP-1"), "eDP-1")

    def test_script_output(self):
        self.assertEqual(parse("42\nanswer\n"), {"value": "42", "text": "answer"})
        self.assertEqual(parse(""), {"value": "", "text": ""})
        self.assertEqual(parse('{"value": 1, "color": "red"}')["color"], "red")

    def test_audio(self):
        def stream(name, i, volume, mute, **props):
            return {"index": i, "mute": mute, "volume": {"left": {"value_percent": f"{volume}%"}},
                    "properties": {"application.name": name, **props}}
        sinks = [{"name": "hdmi", "active_port": "p", "ports": [{"name": "p", "availability": "not available"}]},
                 {"name": "usb", "description": "Headset Analog Stereo"}]
        apps = [stream("Firefox", 1, 40, False), stream("Firefox", 2, 70, True),
                stream("WEBRTC VoiceEngine", 3, 90, False, **{"application.process.binary": "Discord"}),
                stream("Game.exe", 4, 100, False), stream("speech-dispatcher-dummy", 5, 1, False)]
        outs = [{"properties": {"application.process.binary": "Discord"}}]
        answers = ["usb\n", json.dumps(sinks), "Volume: front-left: 29491 /  45% / -20 dB", "Mute: no", "Mute: yes",
                   json.dumps(apps), json.dumps(outs)]
        src = audio.AudioSource()
        with mock.patch.object(audio, "run", side_effect=lambda cmd: answers[src.QUERIES.index(cmd)]):
            src.refresh()
        self.assertEqual((src.volume, src.muted, src.mic_muted, src.discord_voice), (45, False, True, True))
        self.assertEqual(src.sinks, [("usb", "Headset Analog Stereo")])
        self.assertEqual(src.sink_description(), "Headset")
        self.assertEqual(set(src.apps), {"Firefox", "Discord", "Game"})
        self.assertEqual(src.apps["Firefox"], {"ids": [1, 2], "volume": 70, "muted": False, "wine": False})
        self.assertTrue(src.apps["Game"]["wine"])

    def test_audio_answer_from_before_a_tap_is_ignored(self):
        src = audio.AudioSource()
        src.mic_muted = False
        with mock.patch.object(audio, "run", side_effect=lambda cmd: "Mute: no" if "mute" in cmd[1] else ""), \
                mock.patch.object(audio, "spawn"):
            src.toggle_mic()
            src.refresh()
        self.assertTrue(src.mic_muted)
        self.assertTrue(src.dirty, "must ask again")

    def test_audio_service_without_answer(self):
        """Used to show made-up values such as an active microphone."""
        src = audio.AudioSource()
        with mock.patch.object(audio, "run", return_value=""), self.assertRaises(ConnectionError):
            src.refresh()
        self.assertTrue(src.dirty, "must ask again")

    def test_listening_programs_end_with_the_panel(self):
        """Left-over `pactl subscribe` processes used up all connections of the audio service."""
        code = ("import sys, threading, time; sys.path.insert(0, sys.argv[1]); from deckpanel import listen\n"
                "def loop():\n"
                "    for line in listen(['sh', '-c', 'echo $$; exec sleep 1000']): print(line, end='', flush=True)\n"
                "threading.Thread(target=loop, daemon=True).start(); time.sleep(1000)")

        def alive(pid):
            try:
                with open(f"/proc/{pid}/stat") as f:
                    return f.read().rsplit(")", 1)[1].split()[0] != "Z"
            except OSError:
                return False
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with self.subTest(sig), subprocess.Popen([sys.executable, "-c", code, ROOT], text=True,
                                                     stdout=subprocess.PIPE) as panel:
                child = int(panel.stdout.readline())
                self.assertTrue(alive(child))
                panel.send_signal(sig)
                self.assertTrue(wait_for(lambda child=child: not alive(child)))

    def test_brightness(self):
        out = ("\x1b[01;32mOutput: \x1b[0;0m1 eDP-1 abc\n\tBrightness control: supported, set to 60% and dimming to 100%\n"
               "Output: 2 DP-1 def\n\tBrightness control: unsupported\n")
        src = brightness.Brightness()
        with mock.patch.object(brightness, "run", return_value=out):
            src.refresh()
        self.assertEqual(src.percent, {"eDP-1": 60})
        with mock.patch.object(brightness, "spawn") as spawn:
            src.set("eDP-1", 0)  # never completely dark
        self.assertEqual(spawn.call_args[0][0], ["kscreen-doctor", "output.eDP-1.brightness.1"])

    def test_discord_notifications(self):
        def block(app, summary):
            return ["method call time=1 sender=:1.2 -> destination=x member=Notify\n", f'   string "{app}"\n',
                    "   uint32 0\n", '   string "icon"\n', f'   string "{summary}"\n', '   string "secret text"\n']
        src = DiscordNotes(mock.Mock())
        src._parse(block("Discord", "Kim"))
        src._parse(block("Mail", "Somebody"))
        self.assertEqual((src.count, src.last_summary), (1, "Kim"))
        src.reset()
        self.assertEqual(src.count, 0)

    def test_phone_text_can_t_inject_markup(self):
        """Notifications come from outside: the result must always be valid Pango markup."""
        for given, plain in (("a <b>bold</b>", "a bold"), ("1 < 2 & 3", "1 < 2 & 3"), ("<b><i>x</b>y</i>", "xy"),
                             ("<foo>", "<foo>"), ("one<br>two", "one\ntwo"), ("&lt;b&gt;", "<b>"), (None, ""),
                             ("<span size='999999'>big</span>", "big"), ("<b", None), ("</i></b>x", None),
                             ("<a href='x'>link", "link")):
            with self.subTest(given):
                h = HtmlText(given)
                ok, _attrs, shown, _accel = Pango.parse_markup(h.markup, -1, "\0")
                self.assertTrue(ok)
                self.assertEqual(shown, h.plain)
                if plain is not None:
                    self.assertEqual(h.plain, plain)

    def test_phone_call_covers_the_panel(self):
        panel = panel_with([{"type": "phone"}])
        show_call(panel, "ringing", "+1 555 0123", "Kim")
        self.assertEqual(panel.stack.get_visible_child_name(), "notice")
        paint(panel.notice)
        self.assertEqual(panel.notice._problems, set())
        show_call(panel, "talking", "+1 555 0123", "Kim")
        self.assertIsNone(panel.notice)

    def test_system_on_this_machine(self):
        src = system.SystemStats()
        src.tiles = [mock.Mock(options={"path": "/"}, option=lambda _key: "/")]
        src.refresh()
        time.sleep(0.05)
        src.refresh()
        self.assertTrue(0 <= src.cpu <= 100)
        self.assertTrue(0 < src.ram_used < src.ram_total)
        self.assertGreater(src.disk["/"][0], 0)
        for _ in range(70):
            src._push("cpu", 1)
        self.assertEqual(len(src.hist["cpu"]), 60)

    def test_processes_on_this_machine(self):
        src = Processes()
        src.refresh()
        self.assertTrue(src.is_running(os.path.basename(sys.executable)))
        self.assertFalse(src.is_running("no such program running here" + "!"))
        self.assertFalse(src.is_running(None))

    def test_new_and_ended_processes_are_noticed(self):
        src = Processes()
        for _ in range(5):
            src.refresh()
        seconds = str(1000 + random.random())  # nobody else's command line contains this
        proc = subprocess.Popen(["sleep", seconds])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        src.refresh()
        time.sleep(0.2)  # by now it is no longer a copy of this process
        src.refresh()
        self.assertTrue(src.is_running("sleep " + seconds))
        proc.kill()
        proc.wait()
        src.refresh()
        self.assertFalse(src.is_running("sleep " + seconds))

    def test_running_steam_game(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with open(f"{folder.name}/SteamLaunch", "w") as f:
            f.write("import time; time.sleep(60)")
        proc = subprocess.Popen(["/x/reaper", "SteamLaunch", "AppId=42", "--"], executable=sys.executable,
                                cwd=folder.name)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        time.sleep(0.2)
        src = Processes()
        with mock.patch.object(apps.os, "listdir", return_value=[str(proc.pid)]):  # maybe a real game is running
            src.refresh()
        self.assertEqual(src.game[0], "42")
        self.assertAlmostEqual(src.game[1], time.time(), delta=3)

    def test_steam_game(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(apps, "STEAM_ROOT", root):
            os.makedirs(f"{root}/steamapps")
            with open(f"{root}/steamapps/appmanifest_42.acf", "w") as f:
                f.write('"AppState" {\n "appid" "42"\n "name" "Example Game"\n}')
            src = apps.SteamGames()
            src._load("42")
            src._load("43")
        self.assertEqual(src.get("42")["name"], "Example Game")
        self.assertEqual(src.get("43")["name"], "App 43")

    def test_covers_don_t_pile_up(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(media.ArtCache, "DIR", folder):
            for name, age in (("old", 40), ("new", 1)):
                open(f"{folder}/{name}", "w").close()
                os.utime(f"{folder}/{name}", (time.time() - age * 86400,) * 2)
            src = media.ArtCache(mock.Mock())
            src.start()
            self.assertEqual(os.listdir(folder), ["new"])
            for i in range(50):
                src._load(f"unknown:{i}")
        self.assertEqual(list(src.pix), [f"unknown:{i}" for i in range(30, 50)])

    def test_scaled_pictures_belong_to_their_original(self):
        """Python reuses the id of a deleted object; the cache must not mistake a new picture for the old one."""
        for i in range(30):
            pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 4, 4)
            pix.fill(i << 24 | 0xff)
            self.assertEqual(draw._scale(pix, 2, 2).get_pixels()[0], i)
            del pix

    def test_script_runs_and_reports_failure(self):
        for script, value in (("echo 42", "42"), ("false", "Failed"), ("/does/not/exist", "Failed")):
            src = Scripts(mock.Mock())
            src.tiles = [mock.Mock(option={"script": script, "interval": 30}.get)]
            src.refresh()
            self.assertTrue(wait_for(lambda src=src: src.results and not src._running))
            self.assertEqual(src.results[script]["value"], value)
            src.results.clear()
            src.refresh()  # not due again yet
            self.assertFalse(src._running)

    def test_timer(self):
        t = timer.Countdown(10, lambda: None)
        t.adjust(-1)
        self.assertEqual(t.minutes, 5)
        t.adjust(-1)
        self.assertEqual(t.minutes, 4)
        t.minutes = 0.002
        with mock.patch.object(timer, "spawn"):
            t.tap()
            self.assertTrue(wait_for(lambda: t.done))
        t.tap()
        self.assertFalse(t.done)

    def test_failed_start_is_tried_again(self):
        class S(Source):
            starts = 0

            def start(self):
                self.starts += 1
                if self.starts == 1:
                    raise OSError

            def refresh(self):
                pass

        class T(Tile):
            source = S
        with mock.patch.object(app, "DEMO", False), Silence():
            panel = panel_with([])
            t = T(panel, {})
            panel.page_tiles[0].append(t)
            panel.refresh()
            self.assertEqual((t.data.starts, t.data._answered), (1, False))
            t.data._next = 0
            panel.refresh()
            self.assertTrue(wait_for(lambda: t.data._answered))
        self.assertIsNone(t.data._error)


if __name__ == "__main__":
    unittest.main()
