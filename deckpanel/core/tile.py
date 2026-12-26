# SPDX-License-Identifier: GPL-3.0-or-later
"""Base classes for tiles."""
import sys
import time
import traceback

import cairo
from gi.repository import Gdk, Gtk

from . import theme
from .draw import draw_cover, draw_mono, level_bar, load_image, ring, rounded, sparkline, text
from .theme import hex_rgba, override_colours, rgb
from .util import spawn


class Tile(Gtk.DrawingArea):
    """Base class of all tiles. A module sets the attributes below and overrides paint() and on_tap()."""

    type = None  # name in config.json; without it the class is not offered as a tile
    name = ""  # title, the user can change it with "label"
    description = ""  # one line for the table in the README
    group = "General"  # where edit mode offers it: General, System, Sound, Phone, Steam or Shortcuts
    source = None  # a Source class -> self.data, or {"audio": AudioSource, ...} -> self.audio, ...
    options = {}  # settings in config.json with their default values, read with self.option("...")
    presets = None  # variants offered in edit mode, e.g. [{"w": 2}]; None: just the plain tile
    PRESS_WHOLE = True  # False: the tile animates only the touched button itself

    def __init__(self, app, cfg):
        super().__init__()
        self.app, self.cfg = app, cfg
        wanted = self.source if isinstance(self.source, dict) else {"data": self.source} if self.source else {}
        self.sources = []
        for attr, cls in wanted.items():
            self.sources.append(app.source(cls))
            setattr(self, attr, self.sources[-1])
        self._problem_until = 0
        self._problems = set()  # kinds of errors so far, each is logged once
        self.pressed = False
        self._frozen = None
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)

    @property
    def label(self):
        return self.cfg.get("label", self.name)

    def option(self, key):
        """Value from config.json or its default from `options`."""
        return self.cfg.get(key, self.options.get(key))

    def set_option(self, key, value):
        """Change a setting and save it in config.json, for example after a tap."""
        self.cfg[key] = value
        self.app.save_tiles()
        self.app.refresh()

    def _failed(self, where, e):
        """A bug in a module must not stop the panel: log it once."""
        if (where, type(e)) not in self._problems:
            self._problems.add((where, type(e)))
            print(f"tile {self.cfg.get('type')}, {where}:", file=sys.stderr)
            traceback.print_exception(e)

    def _paint_problem(self, cr, W, H, title, e):
        text(cr, title, W / 2, H / 2, 18, theme.RED, bold=True)
        text(cr, f"{self.label}: {type(e).__name__}", W / 2, H / 2 + 26, 15, theme.DIM, max_w=W - 20)

    def _press(self, w, ev):
        self.pressed = True
        z = self.zoom(self.get_allocated_height())
        self.press_xy = (ev.x / z, ev.y / z)
        self._start = (ev.x_root, ev.y_root)
        self.queue_draw()
        return True

    def _release(self, w, ev):
        if self.pressed:
            self.pressed = False
            dx = ev.x_root - self._start[0]
            dy = ev.y_root - self._start[1]
            if abs(dx) > 120 and abs(dx) > 2 * abs(dy):  # horizontal swipe = page switch
                self.app.switch_page(-1 if dx > 0 else 1)
            elif abs(dx) < 40 and abs(dy) < 40:
                alloc = self.get_allocation()
                z = self.zoom(alloc.height)
                self.tap_xy = (ev.x / z, ev.y / z)
                try:
                    self.on_tap(ev.x / max(alloc.width, 1))
                except Exception as e:
                    self._failed("on_tap", e)
                    self._problem, self._problem_until = e, time.monotonic() + 3
                self.app.refresh_soon()
        self.queue_draw()
        return True

    def _draw(self, w, cr):
        a = self.get_allocation()
        W, H = a.width, a.height
        if not self.app.stack.get_transition_running():
            self._frozen = None
            with override_colours(self.cfg):
                self._draw_tile(cr, W, H)
            return
        # while pages slide, only a finished picture of the tile is moved
        if self._frozen is None or self._frozen_size != (W, H):
            self.freeze(W, H)
        cr.set_source_surface(self._frozen, 0, 0)
        cr.paint()

    def freeze(self, W, H):
        self._frozen = self.app.win.get_window().create_similar_surface(cairo.CONTENT_COLOR_ALPHA, W, H)
        self._frozen_size = (W, H)
        with override_colours(self.cfg):
            self._draw_tile(cairo.Context(self._frozen), W, H)

    @staticmethod
    def zoom(H):
        """Flat tiles (four rows) are painted smaller instead of letting their texts overlap."""
        return min(1, H / 205)

    def paint_size(self):
        """Size of the tile in the coordinates of paint(), press_xy and tap_xy."""
        W, H = self.get_allocated_width(), self.get_allocated_height()
        return W / self.zoom(H), H / self.zoom(H)

    def press_button(self, cr, label, x, y, size, hit):
        """A −/+ button with baseline y; `hit` tells whether the finger is on it."""
        if hit:
            r = size * 0.8
            rounded(cr, x - r, y - size * 0.34 - r * 0.8, 2 * r, 1.6 * r, 14)
            cr.set_source_rgb(*theme.TILE_PRESSED)
            cr.fill()
        text(cr, label, x, y, size, theme.FG if hit else theme.DIM, bold=True)

    def side_buttons(self, cr, W, x, y, size):
        """− and + mirrored at x and W - x for tiles split into two halves."""
        right = self.pressed and self.press_xy[0] >= W / 2
        self.press_button(cr, "−", x, y, size, self.pressed and not right)
        self.press_button(cr, "+", W - x, y, size, right)

    def wide_level(self, cr, W, H, label, pct, fg, colour):
        """Body of a wide −/+ tile: value in the middle, bar below."""
        text(cr, label, W / 2, H / 2 + 20, 48, fg, bold=True)
        level_bar(cr, 24, H / 2 + 44, W - 48, 12, pct, colour)
        self.side_buttons(cr, W, W * 0.12, H / 2 + 22, 56)

    def _draw_tile(self, cr, W, H):
        if self.pressed and self.PRESS_WHOLE:  # small "push" animation
            cr.translate(W * 0.02, H * 0.02)
            cr.scale(0.96, 0.96)
        self.draw_background(cr, W, H)
        cr.save()
        z = self.zoom(H)
        W, H = W / z, H / z
        cr.scale(z, z)
        broken = next((s for s in self.sources[:1] if s._error and not s._answered), None)
        try:
            if time.monotonic() < self._problem_until:
                self._paint_problem(cr, W, H, "Tap failed", self._problem)
            elif broken:  # never got any data from the main source
                self._paint_problem(cr, W, H, "No data", broken._error)
            else:
                self.paint(cr, W, H)
        except Exception as e:
            cr.restore()
            cr.save()
            cr.scale(z, z)
            cr.new_path()
            self._failed("paint", e)
            self._paint_problem(cr, W, H, "Tile error", e)
        cr.restore()

    def draw_background(self, cr, W, H):
        R = self.cfg.get("radius", theme.RADIUS)
        base = theme.TILE_PRESSED if self.pressed and self.PRESS_WHOLE else theme.TILE
        alpha = self.cfg.get("alpha", theme.THEME.get("tile_alpha", 1.0))
        glow = theme.THEME.get("glow", 0)
        border = hex_rgba(self.cfg["border"]) if "border" in self.cfg else theme.BORDER
        if glow and border[3] > 0:  # neon glow: soft strokes around the tile
            for i, a in ((10, 0.05), (6, 0.08), (3, 0.14)):
                rounded(cr, 0, 0, W, H, R)
                cr.set_source_rgba(*border[:3], a * glow * 2)
                cr.set_line_width(i)
                cr.stroke()
        rounded(cr, 0, 0, W, H, R)
        g = theme.THEME.get("gradient", 0)
        if g:
            pat = cairo.LinearGradient(0, 0, 0, H)
            pat.add_color_stop_rgba(0, *(min(1, c + g) for c in base), alpha)
            pat.add_color_stop_rgba(1, *base, alpha)
            cr.set_source(pat)
        else:
            cr.set_source_rgba(*base, alpha)
        cr.fill()
        img = self.cfg.get("image")
        if img:
            pix = load_image(img)
            if pix:
                draw_cover(cr, pix, 0, 0, W, H, radius=R)
                rounded(cr, 0, 0, W, H, R)
                cr.set_source_rgba(0, 0, 0, self.cfg.get("image_dim", 0.45))
                cr.fill()
        if border[3] > 0:
            rounded(cr, 0.75, 0.75, W - 1.5, H - 1.5, R)
            cr.set_source_rgba(*border)
            cr.set_line_width(1.5)
            cr.stroke()

    def on_tap(self, fx):
        """The tile was tapped; `fx` is 0 at the left edge and 1 at the right, self.tap_xy the exact spot."""
        cmd = self.cfg.get("command")
        if cmd:
            spawn(cmd)

    def paint(self, cr, W, H):
        """Draw the content on the cairo context `cr`. A tile of 1x1 is about 305 x 230 pixels."""

    def redraw(self):
        self.queue_draw()
        return False

    def big_value(self, cr, W, H, value, sub="", colour=None):
        """One large value in the middle with an optional line below."""
        text(cr, value, W / 2, H / 2 + 28, min(56, H * 0.26), colour, bold=True, max_w=W - 24)
        text(cr, sub, W / 2, H - 22, 18, theme.DIM, max_w=W - 24)

    def header(self, cr, W, icon, label=None, colour=None):
        """Icon and title at the top; `icon` is a name from the icon theme or a list to choose from."""
        colour = colour or theme.DIM
        label = self.label if label is None else label
        icon = self.cfg.get("icon", icon)
        draw_mono(cr, icon, 20, 18, 32)
        text(cr, label, 62, 42, 20, colour, align="left", max_w=W - 80)

    def battery_body(self, cr, W, H, pct, sub, colour, charging=False, approx=False):
        cx, cy, r = W / 2, H / 2 + 10, min(W, H) * 0.25
        if pct is not None and pct <= 15 and not charging and int(time.time()) % 2 == 0:
            rounded(cr, 3, 3, W - 6, H - 6, max(0, theme.RADIUS - 3))  # blink: battery almost empty
            cr.set_source_rgb(*theme.RED)
            cr.set_line_width(5)
            cr.stroke()
        ring(cr, cx, cy, r, pct, colour, width=max(8, r * 0.16))
        label = "–" if pct is None else (f"~{pct}%" if approx else f"{pct}%")
        text(cr, label, cx, cy + 12, r * 0.55, theme.FG, bold=True)
        if charging:
            text(cr, "charging …", cx, H - 14, 17, theme.YELLOW)
        elif sub:
            text(cr, sub, cx, H - 14, 17, theme.DIM, max_w=W - 20)


class StatTile(Tile):
    """Generic tile: icon + title, big value, sub text, sparkline."""

    def stat(self, cr, W, H, icon, title, value, sub, hist, colour, vmax=100, sub_colour=None):
        colour = rgb(self.cfg["accent"]) if "accent" in self.cfg else colour
        self.header(cr, W, icon, title)
        sparkline(cr, 14, H * 0.45, W - 28, H * 0.42, hist, colour, vmax)
        text(cr, value, W / 2, H * 0.47, min(46, H * 0.2), theme.FG, bold=True)
        text(cr, sub, W / 2, H - 14, 17, sub_colour or theme.DIM, max_w=W - 20)


class SwitchTile(Tile):
    """Big icon, label and coloured on/off state."""

    def switch(self, cr, W, H, icon, label, state, colour, active):
        draw_mono(cr, self.cfg.get("icon", icon), W / 2 - 32, H / 2 - 82, 64, colour if active else theme.FG)
        text(cr, self.cfg.get("label", label), W / 2, H / 2 + 20, 20, theme.DIM, max_w=W - 20)
        text(cr, state, W / 2, H / 2 + 58, 24, colour, bold=True, max_w=W - 20)
