# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiles from the data of Steam."""
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from unittest import mock

from common import Silence, paint, panel_with, wait_for
from deckpanel.modules import apps
from deckpanel.modules.apps import Processes
from deckpanel.modules.steam import RecentGames, downloads, profile, running
from deckpanel.modules.steam.pictures import PNG, Picture, _chunk
from gi.repository import GdkPixbuf


class Steam(unittest.TestCase):
    """With an empty Steam folder."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        for name in ("steamapps", "logs", "config/avatarcache", "userdata/5/config"):
            os.makedirs(f"{self.root}/{name}")
        patch = mock.patch.object(apps, "STEAM_ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, path, content, mode="w"):
        with open(f"{self.root}/{path}", mode) as f:
            f.write(content)

    def manifest(self, appid, name, played=0, flags=4, more=""):
        self.write(f"steamapps/appmanifest_{appid}.acf",
                   f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"StateFlags"\t\t"{flags}"\n'
                   f'\t"LastPlayed"\t\t"{played}"\n{more}}}')

    def picture(self, path, w, h, kind="png"):
        os.makedirs(os.path.dirname(f"{self.root}/{path}"), exist_ok=True)
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, w, h).savev(f"{self.root}/{path}", kind, [], [])


class Recent(Steam):
    def test_last_played_first(self):
        self.picture("appcache/librarycache/2/abc/library_capsule.jpg", 600, 900, "jpeg")
        for args in ((1, "Old", 100), (2, "New", 200), (3, "Never", 0), (4, "Proton 9", 300), (5, "Gone", 400, 2)):
            self.manifest(*args)
        src = RecentGames()
        src.refresh()
        self.assertEqual(src.games, [("2", "New"), ("1", "Old")])
        self.assertEqual(src.covers["2"].get_height(), 450)
        self.assertIsNone(src.covers["1"])
        self.manifest(1, "Old", 1000)
        os.remove(f"{self.root}/steamapps/appmanifest_2.acf")
        src.refresh()
        self.assertEqual(src.games, [("1", "Old")])

    def test_tap_starts_a_game(self):
        tile = panel_with([{"type": "recent", "w": 2}]).page_tiles[0][0]
        tile.data, tile.processes = mock.Mock(games=[("7", "Seven"), ("8", "Eight")], covers={}), mock.Mock(game=None)
        tile.paint_size = lambda: (624, 230)

        def tap(i):
            x, y, w, h = tile.places(624, 230)[i]
            tile.tap_xy = x + w / 2, y + h / 2
            with mock.patch("deckpanel.modules.steam.recent.spawn") as spawn:
                tile.on_tap(0)
            return [c.args[0][1] for c in spawn.mock_calls]
        self.assertEqual(tap(2), [])  # empty place
        self.assertEqual(tap(0), ["steam://rungameid/7"])
        self.assertEqual(tap(0), [])  # is already starting
        tile.processes.game = ("7", 0)
        self.assertEqual(tap(0), [])  # is running
        self.assertEqual(tap(1), [])  # another one: only after a second tap
        self.assertEqual(tap(1), ["steam://rungameid/8"])
        for size in ((305, 230), (624, 230), (624, 475), (1260, 205)):
            paint(tile, *size)
        self.assertEqual(tile._problems, set())


class Downloading(Steam):
    def setUp(self):
        super().setUp()
        self.bytes_in = 0
        for name, value in (("steam_runs", lambda: True), ("received", lambda: self.bytes_in)):
            patch = mock.patch.object(downloads, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.manifest(7, "Seven", flags=1026)
        self.manifest(8, "Eight", flags=6)
        self.src = downloads.Downloads()

    def log(self, *lines):
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        self.write("logs/content_log.txt", "".join(f"[{now}] {x}\n" for x in lines), "a")
        self.src.refresh()
        return self.src.current

    def test_from_the_start_to_the_end(self):
        self.assertIsNone(self.log("Client version: 1"))
        self.log("AppID 8 state changed : Update Required,Fully Installed,Update Queued,",
                 "AppID 7 update started : download 100/1000, store 0/0, reuse 0/0",
                 "AppID 7 state changed : Update Required,Update Queued,Update Running,Update Started,")
        self.assertEqual(self.src.current, {"name": "Seven", "state": "loading", "done": 100, "total": 1000})
        self.assertEqual(self.src.waiting, 1)
        self.bytes_in += 300
        self.assertEqual(self.log()["done"], 400)
        self.assertGreater(self.src.speed, 0)
        self.manifest(7, "Seven", flags=1026, more='\t"BytesToDownload"\t\t"1000"\n\t"BytesDownloaded"\t\t"600"\n')
        self.assertEqual(self.log()["done"], 600)  # Steam knows better
        self.assertEqual(self.log("AppID 7 state changed : Update Required,Update Queued,Update Started,")["state"],
                         "paused")
        self.bytes_in += 5000  # not from Steam
        self.assertEqual(self.log()["done"], 600)
        self.log("AppID 7 state changed : Update Required,Update Queued,Update Running,Update Started,")
        self.bytes_in += 5000
        self.assertEqual(self.log()["done"], 990)  # not complete before Steam says so
        self.assertEqual(self.log("AppID 7 state changed : Fully Installed,Update Queued,Update Running,")["state"],
                         "installing")
        self.assertEqual(self.log("AppID 7 state changed : Fully Installed,Update Queued,",
                                  "AppID 7 state changed : Fully Installed,")["name"], "Eight")
        self.assertEqual(self.src.finished[0], "Seven")
        self.assertIsNone(self.log("Client version: 1"))  # Steam starts again

    def test_a_new_log_is_read_from_its_start(self):
        self.log("Client version: 1", *["filler"] * 50)
        os.remove(f"{self.root}/logs/content_log.txt")
        self.assertEqual(self.log("AppID 7 update started : download 0/1000, store 0/0",
                                  "AppID 7 state changed : Update Required,Update Running,")["name"], "Seven")

    def test_every_state_is_drawn(self):
        tile = panel_with([{"type": "downloads"}]).page_tiles[0][0]
        tile.data = self.src
        for state in ("loading", "installing", "paused", "waiting"):
            for total in (0, 1000):
                for speed in (0, 10_000_000):
                    self.src.current = {"name": "Seven", "state": state, "done": total // 2, "total": total}
                    self.src.speed = speed
                    for size in ((305, 230), (624, 230)):
                        paint(tile, *size)
        self.src.current, self.src.finished = None, ("Seven", time.time())
        paint(tile)
        self.assertEqual(tile._problems, set())


def animated_png(colours, dispose=0):
    """2 x 2 pixels; from the second picture on only the top left one changes."""
    def pixels(w, h, colour):
        return zlib.compress((b"\0" + bytes(colour) * w) * h)
    out = PNG + _chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0)) + \
        _chunk(b"acTL", struct.pack(">II", len(colours), 0))
    n = 0
    for i, colour in enumerate(colours):
        size = 1 if i else 2
        out += _chunk(b"fcTL", struct.pack(">IIIIIHHBB", n, size, size, 0, 0, 1, 10, dispose, 0))
        n += 1
        if i:
            out += _chunk(b"fdAT", struct.pack(">I", n) + pixels(size, size, colour))
            n += 1
        else:
            out += _chunk(b"IDAT", pixels(size, size, colour))
    return out + _chunk(b"IEND", b"")


class Profile(Steam):
    RED, BLUE = (255, 0, 0, 255), (0, 0, 255, 255)

    @staticmethod
    def pixel(surface, x, y):
        surface.flush()
        b, g, r, a = surface.get_data()[y * surface.get_stride() + 4 * x:][:4]
        return r, g, b, a

    def test_animated_png(self):
        self.write("a.png", animated_png([self.RED, self.BLUE]), "wb")
        pic = Picture(f"{self.root}/a.png", 100)
        self.assertTrue(pic.moves)
        first, second = pic.at(0.05)[0], pic.at(0.15)[0]
        self.assertEqual([self.pixel(first, 0, 0), self.pixel(first, 1, 1)], [self.RED, self.RED])
        self.assertEqual([self.pixel(second, 0, 0), self.pixel(second, 1, 1)], [self.BLUE, self.RED])
        self.assertIs(pic.at(0.25)[0], first)  # from the start again
        self.assertFalse(Picture(f"{self.root}/a.png", 100, animate=False).moves)
        self.write("a.png", animated_png([self.RED, self.BLUE], dispose=1), "wb")
        self.assertEqual(self.pixel(Picture(f"{self.root}/a.png", 100).at(0.15)[0], 1, 1), (0, 0, 0, 0))

    def test_animated_gif(self):
        def picture(colour):  # 1 x 1 pixel, 0.1 s
            return b"!\xf9\x04\x00\x0a\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02" + colour + b"\x00"
        self.write("a.gif", b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\x00\x00\x00\x00\xff"
                   b"!\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00" + picture(b"D\x01") + picture(b"L\x01") + b";", "wb")
        pic = Picture(f"{self.root}/a.gif", 100)
        self.assertEqual([self.pixel(s, 0, 0) for s, _wait in pic.frames], [self.RED, self.BLUE])
        self.assertAlmostEqual(pic.length, 0.2)

    def test_account(self):
        steamid = profile.FIRST_ID + 5
        item = r'{\"avatar_frame\":{\"image_small\":\"items/1/ab.png\",\"image_large\":\"items/1/cd.png\"}}'
        self.write("config/loginusers.vdf", f'''"users" {{
            "76561197960265729" {{ "PersonaName" "Other" "timestamp" "9" }}
            "{steamid}" {{ "PersonaName" "Kim \\"K\\"" "MostRecent" "1" "timestamp" "5" }} }}''')
        self.write("userdata/5/config/localconfig.vdf", f'''"UserLocalConfigStore" {{ "Software" {{ "Valve" {{ "Steam" {{
            "apps" {{ "7" {{ "Playtime" "90" "Playtime2wks" "60" "cloud" {{ "x" "y" }} }} }} }} }} }}
            "WebStorage" {{ "GetEquippedProfileItemsForUser{steamid}" "{item}" }} }}''')
        self.picture(f"config/avatarcache/{steamid}.png", 184, 184)
        src = profile.Account()
        panel = panel_with([{"type": "profile", "animate": False}, {"type": "profile"}])
        still, moving = panel.page_tiles[0]
        self.write("frame.png", animated_png([self.RED, self.BLUE]), "wb")
        asked = []

        def fetch(address):
            asked.append(address)
            return address and f"{self.root}/frame.png"
        with mock.patch.object(src, "_fetch", fetch), mock.patch.object(src, "DIR", f"{self.root}/none"):
            src.tiles = [still]
            src.refresh()
            self.assertEqual((src.name, src.playtime, src.lately), ('Kim "K"', {"7": 90}, 60))
            self.assertEqual(asked, [None, "items/1/cd.png"])  # the small file without animation
            self.assertFalse(src.frame.moves)
            src.tiles = [still, moving]
            src.refresh()
            self.assertTrue(src.avatar and src.frame.moves)
        for tile in (still, moving):
            tile.data = src
            wait_for(lambda: False, 0.3)
            for size in ((305, 230), (624, 230), (305, 475)):
                paint(tile, *size)
            self.assertEqual(tile._problems, set())
        self.assertIsNone(still._timer)

    def test_only_pictures_of_steam_are_fetched(self):
        src = profile.Account()
        with mock.patch("urllib.request.urlopen") as get:
            for address in (None, "", "https://example.com/x.png", "items/1/../../x.png"):
                self.assertIsNone(src._fetch(address))
            get.assert_not_called()

    def test_nobody_logged_in(self):
        src = profile.Account()
        src.refresh()
        self.assertIsNone(src.id)
        tile = panel_with([{"type": "profile"}]).page_tiles[0][0]
        tile.data = src
        paint(tile)
        self.assertEqual(tile._problems, set())


class Running(Steam):
    def start(self, *argv):
        """A process with this command line and a "game" that has a child of its own."""
        with open(f"{self.root}/SteamLaunch", "w") as f:
            f.write(f"import subprocess\nsubprocess.Popen([{sys.executable!r}, '-c', "
                    "'import subprocess; subprocess.run([\"sleep\", \"60\"])']).wait()")
        proc = subprocess.Popen(argv, executable=sys.executable, cwd=self.root)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.assertTrue(wait_for(lambda: len(running.descendants(proc.pid)) == 2))
        return proc

    def test_quit_ends_only_the_game(self):
        # Steam's launchers have the whole command line of the reaper as their arguments
        launcher = self.start("/x/launch-client", "SteamLaunch", "--", "/x/reaper", "SteamLaunch", "AppId=42", "--")
        game = self.start("/x/reaper", "SteamLaunch", "AppId=42", "--")
        src = Processes()
        with mock.patch.object(apps.os, "listdir", return_value=[str(launcher.pid), str(game.pid)]):
            src.refresh()
        self.assertEqual((src.game[0], src.game_pid), ("42", game.pid))
        with mock.patch.object(running, "DEMO", False):
            running.quit_game(launcher.pid)
            running.quit_game(game.pid)
        with Silence():
            self.assertEqual(game.wait(5), 0)  # the helper itself ends normally
        self.assertEqual(len(running.descendants(launcher.pid)), 2)
        for pid in running.descendants(launcher.pid):
            os.kill(pid, 9)

    def test_quit_takes_two_taps(self):
        tile = panel_with([{"type": "game", "w": 2}]).page_tiles[0][0]
        tile.processes = mock.Mock(game=("42", time.time() - 4000), game_pid=99)
        tile.steam = mock.Mock(get=lambda appid: {"name": "Example"})
        tile.paint_size = lambda: (624, 230)
        with mock.patch.object(running, "quit_game") as quit_game:
            tile.tap_xy = 100, 100
            tile.on_tap(0)
            self.assertEqual(tile.armed_until, 0)  # not on the button
            tile.tap_xy = 540, 200
            tile.on_tap(0)
            quit_game.assert_not_called()
            tile.on_tap(0)
            quit_game.assert_called_once_with(99, force=False)
            tile.on_tap(0)  # it needs a moment
            self.assertEqual(quit_game.call_count, 1)
            tile.asked = 99, time.time() - 20  # it hangs
            tile.on_tap(0)
            tile.on_tap(0)
            quit_game.assert_called_with(99, force=True)
        paint(tile, 624, 230)
        self.assertEqual(tile._problems, set())

    def test_no_game(self):
        src = Processes()
        with mock.patch.object(apps.os, "listdir", return_value=[]):
            src.refresh()
        self.assertIsNone(src.game)


if __name__ == "__main__":
    unittest.main()
