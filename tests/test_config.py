# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading and saving config.json, themes, pages, notices."""
import os
import unittest
from unittest import mock

from common import Silence, app, config, loader, panel_with, read_config, wait_for, write_config
from deckpanel import Tile, theme
from deckpanel.core.theme import PRESETS, hex_rgba, override_colours


class Check(unittest.TestCase):
    def test_good_ones(self):
        for cfg in ({}, config.DEFAULT_CONFIG, {"theme": "Nord", "pages": []}, {"tiles": [{"type": "clock"}]},
                    {"theme": {"preset": "OLED", "radius": 0}, "pages": [{"tiles": [{"w": 2, "h": 3}]}]}):
            config.check(cfg)

    def test_bad_ones_name_the_place(self):
        for cfg, place in (([], "the file"), ({"columns": 0}, "columns"), ({"columns": True}, "columns"),
                           ({"theme": 5}, "theme"), ({"theme": {"gap": "14"}}, "gap"), ({"pages": {"a": 1}}, "pages"),
                           ({"pages": ["x"]}, "page 1"), ({"pages": [{"tiles": 1}]}, "page 1, tiles"),
                           ({"pages": [{}, {"tiles": [{}, {"w": "2"}]}]}, "page 2, tile 2, w")):
            with self.subTest(place), self.assertRaisesRegex(ValueError, place):
                config.check(cfg)


class BrokenFile(unittest.TestCase):
    def test_start_shows_the_reason_and_recovers(self):
        for content in ("", '{"pages": [,]}', '{"pages": [{"name": "a", "tiles": [{"w": "2"}]}]}'):
            with self.subTest(content), Silence():
                write_config(content)
                panel = app.DeckPanel()
                tile = panel.page_tiles[0][0]
                self.assertIsInstance(tile, loader.ProblemTile)
                panel.start_editing()  # must not lead to overwriting the file
                self.assertIsNone(panel.editor)
                with open(config.CONFIG_PATH) as f:
                    self.assertEqual(f.read(), content)
                write_config({"pages": [{"name": "Good", "tiles": [{"type": "clock"}]}]})
                panel._reload_config()
                self.assertEqual(panel.page_tiles[0][0].cfg["type"], "clock")
                panel.start_editing()
                self.assertIsNotNone(panel.editor)

    def test_a_typo_keeps_the_layout(self):
        panel = panel_with([{"type": "clock"}])
        before = panel.page_tiles
        with Silence():
            write_config("{")
            panel._reload_config()
        self.assertIs(panel.page_tiles, before)

    def test_saved_file_is_noticed(self):
        panel = panel_with([{"type": "clock"}])
        write_config({"pages": [{"name": "New", "tiles": [{"type": "timer"}]}]})
        with Silence():
            self.assertTrue(wait_for(lambda: panel.page_tiles[0][0].cfg["type"] == "timer"))

    def test_failed_save_leaves_the_old_file(self):
        write_config({"columns": 5})
        with mock.patch("os.replace", side_effect=OSError), self.assertRaises(OSError):
            config.save({"columns": 6})
        self.assertEqual(read_config(), {"columns": 5})

    def test_symlink_stays_a_symlink(self):
        real = config.CONFIG_PATH + ".real"
        write_config({"columns": 5})
        os.replace(config.CONFIG_PATH, real)
        os.symlink(real, config.CONFIG_PATH)
        self.addCleanup(os.remove, config.CONFIG_PATH)
        config.save({"columns": 6})
        self.assertTrue(os.path.islink(config.CONFIG_PATH))
        self.assertEqual(read_config(), {"columns": 6})


class Themes(unittest.TestCase):
    def test_colours(self):
        self.assertEqual(hex_rgba("#ff0000"), (1, 0, 0, 1))
        self.assertEqual(hex_rgba("#f00"), (1, 0, 0, 1))
        self.assertEqual(hex_rgba("#ff000000"), (1, 0, 0, 0))
        self.assertEqual(hex_rgba("red"), (1, 0, 0, 1))
        with Silence():
            self.assertEqual(hex_rgba("no colour"), (0.5, 0.5, 0.5, 1))
            self.assertEqual(hex_rgba(7), (0.5, 0.5, 0.5, 1))

    def test_colours_of_a_tile_don_t_leak(self):
        before = theme.FG, theme.TILE
        with self.assertRaises(ZeroDivisionError), override_colours({"fg": "#010203", "bg": "#ffffff"}):
            self.assertNotEqual((theme.FG, theme.TILE), before)
            raise ZeroDivisionError
        self.assertEqual((theme.FG, theme.TILE), before)

    def test_brush_goes_through_all_and_saves(self):
        panel = panel_with([{"type": "clock"}])
        seen = []
        for _ in PRESETS:
            panel.cycle_theme()
            seen.append(read_config()["theme"])
        self.assertEqual(sorted(seen), sorted(PRESETS))

    def test_brush_keeps_own_values(self):
        panel = panel_with([])
        write_config({"theme": {"preset": "Midnight", "radius": 3}})
        with Silence():
            panel._reload_config()
        panel.cycle_theme()
        self.assertEqual(read_config()["theme"], {"preset": "OLED", "radius": 3})


class Pages(unittest.TestCase):
    def test_switching_wraps_around(self):
        panel = panel_with([], [], [])
        panel.switch_page(-1)
        self.assertEqual(panel.page, 2)
        panel.switch_page(1)
        self.assertEqual(panel.page, 0)

    def test_swipe_and_tap(self):
        panel = panel_with([{"type": "clock"}], [])
        tile, taps = panel.page_tiles[0][0], []
        tile.on_tap = taps.append

        def touch(x0, x1, y1=100):
            tile._press(None, mock.Mock(x=x0, y=100, x_root=x0, y_root=100))
            tile._release(None, mock.Mock(x=x1, y=y1, x_root=x1, y_root=y1))
        touch(100, 105)
        self.assertEqual((len(taps), panel.page), (1, 0))
        touch(100, 180)  # neither a tap nor a swipe
        self.assertEqual((len(taps), panel.page), (1, 0))
        touch(300, 100)
        self.assertEqual((len(taps), panel.page), (1, 1))

    def test_notice_covers_the_tiles_and_goes_away(self):
        panel = panel_with([], [])
        panel.show_notice(Tile(panel, {}), 40)
        self.assertEqual(panel.stack.get_visible_child_name(), "notice")
        panel.show_notice(Tile(panel, {}), 40)  # a second call replaces the first
        panel.close_notice()
        self.assertEqual(panel.stack.get_visible_child_name(), "0")
        self.assertIsNone(panel._notice_timer)

    def test_hidden_without_a_second_monitor(self):
        panel = panel_with([])
        panel.offscreen = False
        display = mock.Mock()
        with mock.patch.object(app.Gdk.Display, "get_default", return_value=display):
            for monitors, visible in ((1, False), (2, True)):
                display.get_n_monitors.return_value = monitors
                self.assertEqual(panel._wanted(), visible)
            display.get_n_monitors.return_value = 1
            panel._place()
        self.assertFalse(panel.win.get_visible())


if __name__ == "__main__":
    unittest.main()
