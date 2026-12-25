# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit mode, driven through the same calls as by touch."""
import unittest

from common import Silence, app, config, panel_with, read_config, wait_for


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
        self.panel.close_picker()
        self.assertEqual(self.panel.stack.get_visible_child_name(), "edit")


if __name__ == "__main__":
    unittest.main()
