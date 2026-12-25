# SPDX-License-Identifier: GPL-3.0-or-later
"""Rules for all modules, faulty modules, refreshing."""
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest

from common import ROOT, Silence, app, config, loader, paint, panel_with, wait_for
from deckpanel import Source, Tile
from deckpanel.core.theme import resolve_theme


class Layout(unittest.TestCase):
    def test_default_tiles_are_known_and_fit(self):
        loader.load_modules()
        for page in config.DEFAULT_CONFIG["pages"]:
            for t in page["tiles"]:
                self.assertIn(t["type"], loader.TILE_TYPES)
            self.assertLessEqual(config.arrange(page["tiles"], 4)[1], config.MAX_ROWS)

    def test_old_theme_name(self):
        self.assertEqual(resolve_theme("Hell")["name"], "Light")


class Modules(unittest.TestCase):
    """What every module in deckpanel/modules has to fulfil."""

    @classmethod
    def setUpClass(cls):
        cls.panel = panel_with([])

    def test_all_can_be_loaded_and_don_t_collide(self):
        self.assertEqual(loader.BROKEN, {})
        kinds = [c.type for name in loader._names(loader.BUILTIN_DIR)
                 for c in loader.tiles_of(loader._import(loader.BUILTIN_DIR, name))]
        self.assertEqual(len(kinds), len(set(kinds)), "two modules use the same type")

    def test_tiles_are_described(self):
        for kind, cls in loader.TILE_TYPES.items():
            with self.subTest(kind):
                self.assertRegex(kind, r"^[a-z][a-z0-9_]*$")
                self.assertTrue(cls.name and cls.description)
                self.assertNotIn("|", cls.description, "breaks the table in the README")

    def test_modules_leave_the_colours_alone(self):
        """`from … import FG` would freeze the colour of the first theme."""
        for folder, _dirs, files in os.walk(loader.BUILTIN_DIR):
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name)) as f:
                        self.assertIsNone(re.search(r"^from .*theme import .*\b[A-Z]{2,}\b", f.read(), re.M), name)

    def test_every_tile_draws_and_takes_a_tap(self):
        for kind, cls in loader.TILE_TYPES.items():
            for preset in cls.presets or [{}]:
                for W, H in ((305, 230), (624, 230), (305, 150), (624, 475), (150, 120)):
                    with self.subTest(kind, preset=preset, size=(W, H)):
                        tile = loader.make_tile(self.panel, {"type": kind, **preset})
                        self.assertIs(type(tile), cls)
                        paint(tile, W, H)
                        tile.paint_size = lambda W=W, H=H, t=tile: (W / t.zoom(H), H / t.zoom(H))
                        for fx, fy in ((0.1, 0.9), (0.5, 0.5), (0.9, 0.9)):
                            tile.press_xy = tile.tap_xy = (W * fx / tile.zoom(H), H * fy / tile.zoom(H))
                            tile.pressed = True
                            paint(tile, W, H)
                            tile.pressed = False
                            tile.on_tap(fx)
                            paint(tile, W, H)
                        self.assertEqual(tile._problems, set())

    def test_sources_can_start_without_arguments(self):
        for src in self.panel._sources:
            self.assertIn("app", inspect.signature(src).parameters)


class BadModules(unittest.TestCase):
    """A bug in one module must not harm the rest of the panel."""

    def setUp(self):
        app.DEMO = False
        self.addCleanup(setattr, app, "DEMO", True)
        self.enterContext(Silence())

    def write(self, name, code):
        folder = os.path.join(config.MODULE_DIR, name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "__init__.py"), "w") as f:
            f.write("import time\nfrom deckpanel import Source, Tile, text\n" + code)
        self.addCleanup(os.remove, os.path.join(folder, "__init__.py"))

    def test_the_rest_keeps_working(self):
        self.write("syntax", "def (:\n")
        self.write("quits", "raise SystemExit\n")
        self.write("missing_package", "import does_not_exist\n")
        self.write("bad_init", "class T(Tile):\n    type = 'bad_init'\n    def __init__(self, app, cfg):\n        1 / 0\n")
        self.write("bad_paint", "class T(Tile):\n    type = 'bad_paint'\n    def paint(self, cr, W, H):\n        1 / 0\n")
        self.write("bad_tap", "class T(Tile):\n    type = 'bad_tap'\n    def on_tap(self, fx):\n        1 / 0\n")
        self.write("bad_source", "class S(Source):\n    interval = 900\n    def refresh(self):\n        1 / 0\n"
                                 "class T(Tile):\n    type = 'bad_source'\n    source = S\n")
        self.write("slow", "class S(Source):\n    def refresh(self):\n        time.sleep(4)\n"
                           "class T(Tile):\n    type = 'slow'\n    source = S\n")
        self.write("good", "class S(Source):\n    n = 0\n    def refresh(self):\n        self.n += 1\n"
                           "class T(Tile):\n    type = 'good'\n    source = S\n"
                           "    def paint(self, cr, W, H):\n        text(cr, str(self.data.n), 9, 9, 9)\n")
        kinds = ["syntax", "quits", "missing_package", "bad_init", "bad_paint", "bad_tap", "bad_source", "slow",
                 "good", "never_heard_of"]
        panel = panel_with([{"type": k} for k in kinds])
        self.assertEqual(set(loader.BROKEN), {"syntax", "quits", "missing_package"})
        tiles = dict(zip(kinds, panel.page_tiles[0], strict=True))
        for t in tiles.values():
            paint(t)
        for k in ("syntax", "quits", "missing_package", "bad_init", "never_heard_of"):
            self.assertIsInstance(tiles[k], loader.ProblemTile)
        good = tiles["good"].data
        self.assertTrue(wait_for(lambda: good._answered))
        for n in (2, 3):  # the slow one is still busy with its first answer
            panel._waiting.clear()
            good._next = 0
            panel.refresh()
            self.assertTrue(wait_for(lambda n=n: good.n == n))
        self.assertTrue(tiles["slow"].data._busy)
        self.assertIsInstance(tiles["bad_source"].data._error, ZeroDivisionError)
        self.assertLess(tiles["bad_source"].data._next, time.monotonic() + 31, "must be tried again soon")
        self.assertEqual(tiles["good"]._problems, set())

        class Event:
            x = y = x_root = y_root = 5
        tiles["bad_tap"]._press(None, Event)
        tiles["bad_tap"]._release(None, Event)
        self.assertEqual({where for where, _ in tiles["bad_tap"]._problems}, {"on_tap"})
        self.assertEqual({where for where, _ in tiles["bad_paint"]._problems}, {"paint"})


class Refresh(unittest.TestCase):
    def test_only_used_sources_are_asked(self):
        class Here(Source):
            interval = 10

        class T(Tile):
            type = "t"
            source = Here
            options = {"city": "Berlin"}
        panel = panel_with([{"type": "timer"}])
        self.assertEqual([type(s).__name__ for s in panel._used_sources()], ["Timers"])
        tiles = [T(panel, {}), T(panel, {"city": "Paris"}), T(panel, {"city": "Berlin"})]
        self.assertEqual(len({t.data for t in tiles}), 1)
        self.assertNotIn(tiles[0].data, panel._used_sources())
        panel.page_tiles[0] += tiles
        self.assertIn(tiles[0].data, panel._used_sources())
        self.assertEqual(tiles[0].data.wanted("city"), ["Berlin", "Paris"])


class CommandLine(unittest.TestCase):
    def call(self, home, *args):
        return subprocess.run([sys.executable, os.path.join(ROOT, "deckpanel.py"), *args], cwd=home,
                              env={**os.environ, "HOME": home}, capture_output=True, text=True, timeout=60)

    def test_first_start_draws_every_page(self):
        with tempfile.TemporaryDirectory() as home:
            res = self.call(home, f"--render={home}/out")
            self.assertNotRegex(res.stderr, "(?m)^tile ")  # sources may lack their devices
            with open(os.path.join(home, ".config/deckpanel/config.json")) as f:
                pages = json.load(f)["pages"]
            self.assertEqual(len(os.listdir(f"{home}/out")), len(pages))

    def test_new_module_can_be_previewed(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(self.call(home, "new-module", "my_weather").returncode, 0)
            self.assertNotEqual(self.call(home, "new-module", "my_weather").returncode, 0)
            self.assertNotEqual(self.call(home, "new-module", "../evil").returncode, 0)
            for live in ([], ["--live"]):
                res = self.call(home, "preview", "my_weather", *live)
                self.assertEqual((res.returncode, "Traceback" in res.stderr), (0, False), res.stderr)
                self.assertTrue(os.path.getsize(f"{home}/my_weather.png"))


if __name__ == "__main__":
    unittest.main()
