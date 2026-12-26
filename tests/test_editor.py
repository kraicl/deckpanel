# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit mode, driven through the same calls as by touch."""
import unittest
from unittest import mock

import cairo
from common import Silence, app, config, panel_with, read_config, wait_for
from deckpanel import __version__


def kinds(tiles):
    return [t["type"] for t in tiles]


class Edit(unittest.TestCase):
    def start(self, *pages):
        self.panel = panel_with(*pages)
        self.panel.start_editing()
        self.e = self.panel.editor
        self.assertTrue(wait_for(lambda: self.e.view.get_allocated_width() > 100))
        return self.e

    def middle(self, i):
        x, y, w, h = self.e.rects(self.e.tiles)[i]
        return x + w / 2, y + h / 2

    def tap(self, i):
        self.e.press(*self.middle(i))
        self.e.release(*self.middle(i))

    def test_version_is_shown(self):
        e = self.start([{"type": "clock"}])
        height = e.view.get_allocated_height()
        self.assertIn(__version__, e.status.get_text())
        self.tap(0)
        self.assertNotIn(__version__, e.status.get_text())
        wait_for(lambda: False, 0.2)
        self.assertEqual(e.view.get_allocated_height(), height)  # the tiles don't jump

    def test_select_resize_remove(self):
        e = self.start([{"type": "clock"}, {"type": "cpu"}])
        self.tap(1)
        self.assertEqual(e.selected["type"], "cpu")
        e.resize("w", 1)
        e.resize("h", 1)
        self.assertEqual((e.selected["w"], e.selected["h"]), (2, 2))
        for _ in range(9):
            e.resize("w", 1)
        self.assertEqual(e.selected["w"], 4)
        for _ in range(9):
            e.resize("w", -1)
        self.assertNotIn("w", e.selected)
        self.tap(1)
        self.assertIsNone(e.selected)
        self.tap(0)
        e.remove()
        self.assertEqual(kinds(e.tiles), ["cpu"])

    def test_drag_changes_the_order(self):
        e = self.start([{"type": "clock"}, {"type": "cpu"}, {"type": "ram"}])
        start, target = self.middle(0), self.middle(2)
        e.press(*start)
        e.motion(start[0] + 5, start[1])
        self.assertIsNone(e.drag)  # a trembling finger is no drag
        e.motion(*target)
        self.panel.redraw()
        e.release(*target)
        self.assertEqual(kinds(e.tiles), ["cpu", "ram", "clock"])
        self.assertIsNone(e.drag)

    def test_drag_to_another_page(self):
        e = self.start([{"type": "clock"}, {"type": "cpu"}], [{"type": "ram"}])
        e.press(*self.middle(0))
        e.motion(*self.middle(1))
        e._hover = 1
        e._hover_done(1)
        self.assertEqual(self.panel.page, 1)
        e.release(0, 0)
        self.assertEqual([kinds(p["tiles"]) for p in e.pages], [["cpu"], ["ram", "clock"]])

    def test_full_page_takes_no_more(self):
        full = [{"type": "clock", "w": 4} for _ in range(4)]
        e = self.start([{"type": "cpu"}], full)
        e.press(*self.middle(0))
        e.motion(300, 300)
        e._hover = 1
        e._hover_done(1)
        self.assertEqual((self.panel.page, len(e.pages[1]["tiles"])), (0, 4))
        e.release(0, 0)
        self.panel.show_page(1)
        e.add_tile({"type": "cpu"})
        self.assertEqual(len(e.tiles), 4)

    def test_cancel_and_done(self):
        for save in (False, True):
            e = self.start([{"type": "clock"}])
            before = read_config()
            e.add_tile({"type": "cpu"})
            self.panel.stop_editing(save)
            self.assertIsNone(self.panel.editor)
            self.assertEqual(len(self.panel.page_tiles[0]), 2 if save else 1)
            self.assertEqual(read_config() == before, not save)
            self.assertEqual(kinds(read_config()["pages"][0]["tiles"]), ["clock", "cpu"] if save else ["clock"])

    def test_done_with_a_broken_file_keeps_the_changes(self):
        e = self.start([{"type": "clock"}])
        e.add_tile({"type": "cpu"})
        with Silence(), open(config.CONFIG_PATH, "w") as f:
            f.write("{")
            f.flush()
            self.panel.stop_editing(True)
        self.assertIs(self.panel.editor, e)

    def test_timers_get_different_names(self):
        e = self.start([{"type": "timer"}])
        e.add_tile({"type": "timer"})
        e.add_tile({"type": "timer"})
        self.assertEqual([t.get("label") for t in e.tiles], [None, "Timer 2", "Timer 3"])

    def test_pages(self):
        e = self.start([{"type": "clock"}])
        e.new_page()
        keyboard = self.panel.picker
        for c in "music":
            keyboard._type(c)
        keyboard._type(" ")
        keyboard._type("x")
        keyboard._backspace()
        keyboard._done()
        self.assertEqual([p["name"] for p in e.pages], ["Page 0", "Music"])
        self.assertEqual(self.panel.page, 1)
        e.move_page(-1)
        self.assertEqual([p["name"] for p in e.pages], ["Music", "Page 0"])
        e.delete_page()
        self.assertEqual([p["name"] for p in e.pages], ["Page 0"])
        e.delete_page()  # neither the last page nor one with tiles
        self.assertEqual(len(e.pages), 1)

    def test_empty_name_is_not_accepted(self):
        e = self.start([])
        e.rename_page()
        self.panel.picker._clear()
        self.panel.picker._type(" ")
        self.panel.picker._done()
        self.assertIsNotNone(self.panel.picker)
        self.panel.close_picker()
        self.assertEqual(e.pages[0]["name"], "Page 0")

    def test_choice_offers_every_type_once(self):
        e = self.start([{"type": "clock"}])
        e.pick_tile()
        self.assertIsInstance(self.panel.picker, app.Picker)
        offered = kinds(t.cfg for t in self.panel.picker.tiles if t.cfg["type"] not in ("command", "multi"))
        self.assertIn("headset", offered)
        self.assertIn("script", offered)
        self.assertEqual(offered.count("headset"), 1)
        self.assertNotIn("g321", offered)
        self.assertEqual({k: offered.count(k) for k in offered if offered.count(k) > 1}, {"upower": 4, "brightness": 2, "steam": 4})
        self.panel.close_picker()
        self.assertEqual(self.panel.stack.get_visible_child_name(), "edit")

    def test_choice_stays_open_for_another_page(self):
        e = self.start([{"type": "clock"}], [])
        e.pick_tile()
        choice = self.panel.picker
        choice.go(2)
        self.panel.tabs[1].clicked()
        self.assertIs(self.panel.picker, choice)
        self.assertEqual((self.panel._current_view(), choice.page), ("picker", 2))
        self.panel.tabs[1].clicked()  # not a wish to rename it
        self.assertIs(self.panel.picker, choice)
        self.panel.close_picker()
        e.add_tile({"type": "cpu"})
        self.assertEqual([kinds(p["tiles"]) for p in e.pages], [["clock"], ["cpu"]])
        e.rename_page()
        self.panel.tabs[0].clicked()  # the keyboard belongs to one page
        self.assertIsNone(self.panel.picker)

    def test_choice_lists_nothing_twice(self):
        apps = [{"type": "command", "label": "Mozilla Firefox", "command": ["gtk-launch", "org.mozilla.firefox.desktop"],
                 "running": "org.mozilla.firefox"}]
        own = {"type": "command", "label": "Lamp", "command": "lamp on"}
        with mock.patch.object(config, "installed_apps", lambda: (apps, [])):
            e = self.start([{"type": "upower", "match": "mouse", "label": "Maus"}, own,
                            {"type": "command", "label": "Web", "command": "flatpak run org.mozilla.firefox"},
                            {"type": "command", "label": "Sperren", "command": "loginctl lock-session"}])
            e.pick_tile()
        p = self.panel.picker
        items = [i for _g, page in p.pages for i in page]
        self.assertEqual([t.label for t, _u, _a in items if t.cfg.get("match") == "mouse"], ["Maus"])
        self.assertEqual({t.label for t, used, _a in items if used}, {"Maus", "Lamp", "Sperren", "Mozilla Firefox"})
        for twice in ("Firefox", "Lock"):
            self.assertNotIn(twice, [t.label for t, _u, _a in items])
        self.assertEqual([b.get_label() for b in p.buttons],
                         ["General", "System", "Sound", "Phone", "Steam", "Shortcuts", "Apps"])

    def test_choice_by_touch(self):
        e = self.start([])
        self.panel.show_picker([("A", [({"type": "cpu"}, False, lambda: e.add_tile({"type": "cpu"}))] * 13),
                                ("B", [({"type": "ram"}, True, lambda: e.add_tile({"type": "ram"}))])])
        p = self.panel.picker
        self.assertTrue(wait_for(lambda: p.view.get_allocated_width() > 100))
        W, H = p.view.get_allocated_width(), p.view.get_allocated_height()

        def swipe(dx):
            p.press(W / 2, 100)
            p.motion(W / 2 + dx, 100)
            p.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)))
            p.release(W / 2 + dx, 100)
        self.assertEqual([len(items) for _g, items in p.pages], [12, 1, 1])
        swipe(400)  # nothing before the first page
        self.assertEqual(p.page, 0)
        for page in (1, 2, 2):
            swipe(-400)
            self.assertEqual((p.page, p.at), (page, page))
        self.assertEqual(e.tiles, [])  # swiping chooses nothing
        self.assertTrue(p.buttons[1].get_style_context().has_class("active"))
        p.show_group(0)
        p.press(W * 0.7, H - 10)
        p.release(W * 0.7, H - 10)
        self.assertEqual(p.page, 1)
        p.show_group(1)
        x, y, w, h = p.cell(0)
        p.press(x + w / 2, y + h / 2)
        p.release(x + w / 2, y + h / 2)
        self.assertEqual(kinds(e.tiles), ["ram"])
        self.assertIsNone(self.panel.picker)

    def test_keys_light_up(self):
        e = self.start([])
        e.new_page()
        keyboard = self.panel.picker
        key = next(b for b, c in keyboard.letters if c == "m")
        key.emit("pressed")
        self.assertEqual(keyboard.value, "M")
        self.assertTrue(key.get_style_context().has_class("hit"))
        key.emit("released")
        self.assertEqual(keyboard.value, "M")
        self.assertTrue(wait_for(lambda: not key.get_style_context().has_class("hit")))


if __name__ == "__main__":
    unittest.main()
