# SPDX-License-Identifier: GPL-3.0-or-later
"""Measures what a module costs: drawing blocks the panel, queries use CPU all the time."""
import resource
import statistics
import time

import cairo

from .theme import override_colours

# A module above these limits is noticeable on a Steam Deck
PAINT_MS = 10  # drawing one large tile; a page has up to 16 and is drawn every two seconds
START_MS = 100  # Source.start(), blocks the panel once
LOAD = 1.0  # % of one CPU core that a source uses permanently
SIZE = 624, 475  # tile of 2x2


def _cpu():
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + children.ru_utime + children.ru_stime


def paint_ms(tile, rounds=30):
    """Typical time for drawing the tile, without the first time, which loads icons and fonts."""
    times = []
    for _ in range(rounds + 1):
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *SIZE)
        cr = cairo.Context(surface)
        start = time.perf_counter()
        with override_colours(tile.cfg):
            tile._draw_tile(cr, *SIZE)
        surface.flush()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times[1:])


def start_ms(src):
    start = time.perf_counter()
    src.start()
    return (time.perf_counter() - start) * 1000


def query(src, tick=2, rounds=15):
    """(typical ms, longest ms, % of a CPU core) of refresh(), programs it starts included."""
    if src.interval is None:
        return None
    times, cpu = [], _cpu()
    for _ in range(rounds):
        start = time.perf_counter()
        src.refresh()
        times.append((time.perf_counter() - start) * 1000)
    load = 100 * (_cpu() - cpu) / rounds / max(src.interval, tick)
    return statistics.median(times), max(times), load


def report(panel, tiles):
    """Print the costs of these tiles and their sources; returns what is above the limits."""
    slow = []

    def judge(name, what, value, limit):
        if value > limit:
            slow.append(f"{name}: {what} {value:.1f}, should be below {limit}")
            return " !"
        return "  "
    print(f"\n{'Source':<18}{'every':>7}{'start':>11}{'query':>11}{'longest':>11}{'CPU load':>11}")
    seen = []
    for src in dict.fromkeys(s for t in tiles for s in t.sources):
        name = type(src).__name__
        seen.append(src)
        fresh = type(src)(panel)  # the panel's own object may already be busy
        fresh.tiles = [t for t in tiles if src in t.sources]
        try:
            begin = start_ms(fresh)
            line = f"{begin:>6.1f} ms{judge(name, 'start() in ms', begin, START_MS)}"
            res = query(fresh)
        except Exception as e:
            slow.append(f"{name}: {type(e).__name__}: {e}")
            print(f"{name:<18}{type(e).__name__}")
            continue
        if res is None:
            print(f"{name:<18}{'never':>7}{line}")
            continue
        every = f"{src.interval or 2:g} s"
        print(f"{name:<18}{every:>7}{line}{res[0]:>6.1f} ms  {res[1]:>6.1f} ms  "
              f"{res[2]:>6.2f} %{judge(name, 'CPU load in %', res[2], LOAD)}")
    print(f"\n{'Tile':<22}{'drawing':>11}")
    for tile in tiles:
        ms = paint_ms(tile)
        name = tile.cfg["type"]
        print(f"{name:<22}{ms:>8.2f} ms{judge(name, 'drawing in ms', ms, PAINT_MS)}")
        slow += [f"{name}: {kind.__name__} in {where}" for where, kind in tile._problems]
    print("\nToo slow or broken:\n  " + "\n  ".join(slow) if slow else "\nEverything is fast enough.")
    return slow
