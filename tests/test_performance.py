# SPDX-License-Identifier: GPL-3.0-or-later
"""No module may slow the panel down. Real data on a real Deck: python3 deckpanel.py benchmark"""
import contextlib
import io
import time
import unittest

from common import loader, panel_with
from deckpanel import Source, Tile
from deckpanel.core import benchmark

SPARE = 3  # test machines may be slower than a Deck


class Performance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = panel_with([])

    def test_all_tiles_draw_quickly(self):
        for kind, cls in loader.TILE_TYPES.items():
            for preset in cls.presets or [{}]:
                with self.subTest(kind):
                    ms = benchmark.paint_ms(loader.make_tile(self.panel, {"type": kind, **preset}), 10)
                    self.assertLess(ms, benchmark.PAINT_MS * SPARE)

    def test_modules_are_loaded_quickly(self):
        start = time.perf_counter()
        loader.load_modules()
        self.assertLess(time.perf_counter() - start, 1)

    def test_slow_modules_are_found(self):
        class Waits(Source):
            def start(self):
                time.sleep(benchmark.START_MS / 1000 + 0.05)

            def refresh(self):  # waiting costs no CPU
                time.sleep(0.01)

        class Computes(Source):
            def refresh(self):
                end = time.process_time() + 0.04
                while time.process_time() < end:
                    pass

        class T(Tile):
            type = "slow"
            source = {"a": Waits, "b": Computes}

            def paint(self, cr, W, H):
                time.sleep(benchmark.PAINT_MS / 1000 + 0.005)
        with contextlib.redirect_stdout(io.StringIO()):
            slow = benchmark.report(self.panel, [T(self.panel, {"type": "slow"})])
        self.assertEqual([s.split(" ", 2)[:2] for s in slow],
                         [["Waits:", "start()"], ["Computes:", "CPU"], ["slow:", "drawing"]])


if __name__ == "__main__":
    unittest.main()
