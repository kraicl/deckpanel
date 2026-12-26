# SPDX-License-Identifier: GPL-3.0-or-later
"""The choice of tiles in edit mode: groups with pages to swipe through."""
import time

import cairo
from gi.repository import Gdk, GLib, Gtk

from . import theme
from .draw import rounded, text
from .loader import make_tile
from .theme import override_colours


class Picker(Gtk.Box):
    """Shows `groups`: [(title, [(tile config, already on the panel?, action), ...]), ...].

    One drawing area moves finished pictures of the tiles, so that it follows the finger without stuttering."""

    COLS, ROWS = 4, 3
    FOOT = 56  # height of the line with the arrows
    SLIDE = 0.22  # seconds
    BUDGET = 0.008  # seconds per frame for drawing tiles that have no picture yet

    def __init__(self, app, groups):
        self.gap = theme.THEME.get("gap", 14)
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        self.pages = []  # (number of the group, [(tile, used, action), ...])
        self.tiles = []
        self.buttons = []
        head = Gtk.Box(spacing=8, margin=self.gap, margin_bottom=0)
        names = Gtk.Box()  # looks unlike the pages of the panel right above it
        names.get_style_context().add_class("groups")
        head.pack_start(names, False, False, 0)
        size = self.COLS * self.ROWS
        for g, (title, entries) in enumerate(groups):
            items = [(make_tile(app, cfg), used, action) for cfg, used, action in entries]
            self.tiles += [i[0] for i in items]
            self.pages += [(g, items[n:n + size]) for n in range(0, len(items), size)]
            self.buttons.append(self._button(title, lambda g=g: self.show_group(g), "group"))
            names.pack_start(self.buttons[-1], False, False, 0)
        head.pack_end(self._button("Back", app.close_picker, "tab", "tool"), False, False, 0)
        self.pack_start(head, False, False, 0)
        self.view = Gtk.DrawingArea()
        self.view.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                             | Gdk.EventMask.BUTTON_MOTION_MASK | Gdk.EventMask.SCROLL_MASK)
        self.view.connect("draw", lambda _w, cr: self.draw(cr))
        self.view.connect("button-press-event", lambda _w, ev: self.press(ev.x, ev.y))
        self.view.connect("motion-notify-event", lambda _w, ev: self.motion(ev.x, ev.y))
        self.view.connect("button-release-event", lambda _w, ev: self.release(ev.x, ev.y))
        self.view.connect("grab-broken-event", lambda *_: self._let_go())
        self.view.connect("scroll-event", self._wheel)
        self.pack_start(self.view, True, True, 0)
        self.page = 0
        self.at = 0.0  # page position on the screen, between two pages while sliding
        self._slide = None  # (from, start time)
        self._shots, self._stale = {}, set()
        self._touch = None  # (x, y, time, self.at) of the finger
        self._dragged = False
        self._hit = None  # item under the finger
        self._preparing = False
        self.go(0)

    @staticmethod
    def _button(label, action, *classes):
        b = Gtk.Button(label=label, can_focus=False)
        for name in classes:
            b.get_style_context().add_class(name)
        b.connect("clicked", lambda _b: action())
        return b

    # -- pages
    def show_group(self, group):
        self.go(next(i for i, (g, _items) in enumerate(self.pages) if g == group))

    def go(self, page):
        """Slide to a page; far ones come in from the side as if they were next to this one."""
        self.page = max(0, min(page, len(self.pages) - 1))
        for g, b in enumerate(self.buttons):
            ctx = b.get_style_context()
            (ctx.add_class if g == self.pages[self.page][0] else ctx.remove_class)("active")
        if self.app.offscreen:
            self.at = float(self.page)
        elif self.at != self.page:
            self.at = max(self.page - 1, min(self.page + 1, self.at))
            if not self._slide:
                self.view.add_tick_callback(self._tick)
            self._slide = self.at, time.monotonic()
        self.view.queue_draw()

    def _tick(self, *_):
        if not self._slide:
            return False
        start, since = self._slide
        t = min(1, (time.monotonic() - since) / self.SLIDE)
        self.at = self.page + (start - self.page) * (1 - t) ** 3
        self.view.queue_draw()
        if t == 1:
            self._slide = None
        return t < 1

    # -- touch
    def press(self, x, y):
        self._slide = None
        self._touch, self._dragged = (x, y, time.monotonic(), self.at), False
        self._hit = self._item_at(x, y) if self.at == self.page else None
        self.view.queue_draw()
        return True

    def motion(self, x, _y):
        if self._touch:
            dx = x - self._touch[0]
            if not self._dragged and abs(dx) > 14:
                self._dragged, self._hit = True, None
            if self._dragged:
                at = self._touch[3] - dx / max(1, self.view.get_allocated_width())
                last = len(self.pages) - 1
                self.at = at / 3 if at < 0 else last + (at - last) / 3 if at > last else at  # gives way at the ends
                self.view.queue_draw()
        return True

    def release(self, x, y):
        if not self._touch:
            return True
        x0, _y0, since, at = self._touch
        hit, dx = self._hit, x - x0
        self._touch = self._hit = None
        if self._dragged:
            quick = abs(dx) > 30 and abs(dx) / max(0.001, time.monotonic() - since) > 400  # pixels per second
            far = abs(dx) > self.view.get_allocated_width() * 0.2
            self.go(round(at) + (0 if not (quick or far) else 1 if dx < 0 else -1))
        elif hit and self._item_at(x, y) is hit:
            self.app.close_picker()
            hit[2]()
        elif self.at == self.page and y > self.view.get_allocated_height() - self.FOOT:
            self.go(self.page + (1 if x > self.view.get_allocated_width() / 2 else -1))
        else:
            self.go(self.page)
        return True

    def _let_go(self):
        self._touch = self._hit = None
        self.go(self.page)
        return False

    def _wheel(self, _w, ev):
        step = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.LEFT: -1,
                Gdk.ScrollDirection.DOWN: 1, Gdk.ScrollDirection.RIGHT: 1}.get(ev.direction, 0)
        if step and not self._slide:
            self.go(self.page + step)
        return True

    # -- drawing
    def cell(self, i):
        """Rectangle of the i-th tile of a page."""
        w = (self.view.get_allocated_width() - self.gap) / self.COLS
        h = (self.view.get_allocated_height() - self.FOOT - self.gap) / self.ROWS
        return self.gap + i % self.COLS * w, self.gap + i // self.COLS * h, w - self.gap, h - self.gap

    def _item_at(self, x, y):
        for i, item in enumerate(self.pages[self.page][1]):
            cx, cy, w, h = self.cell(i)
            if cx <= x <= cx + w and cy <= y <= cy + h:
                return item
        return None

    def invalidate(self):
        """Fresh values arrived. The old pictures stay until there are new ones."""
        self._stale = set(self._shots)
        self.view.queue_draw()

    def _shot(self, item):
        """Draw the picture of a tile, all in the same size, however wide the tile will be on the panel."""
        tile, used, _action = item
        _x, _y, cw, ch = self.cell(0)
        k = min(cw / 305, ch / 230)
        w, h = cw / k, ch / k
        surface = self.app.win.get_window().create_similar_surface(
            cairo.CONTENT_COLOR_ALPHA, max(1, round(cw)), max(1, round(ch)))
        cr = cairo.Context(surface)
        cr.save()
        cr.scale(k, k)
        with override_colours(tile.cfg):
            tile._draw_tile(cr, w, h)
        cr.restore()
        if used:
            cx, cy = cw - 20, 20
            cr.arc(cx, cy, 17, 0, 7)  # keeps apart what the tile shows there
            cr.set_source_rgb(*theme.TILE)
            cr.fill()
            cr.arc(cx, cy, 12, 0, 7)
            cr.set_source_rgb(*theme.ACCENT)
            cr.fill()
            cr.set_source_rgb(*theme.TILE)
            cr.set_line_width(3)
            cr.move_to(cx - 5, cy)
            cr.line_to(cx - 1.5, cy + 4)
            cr.line_to(cx + 5.5, cy - 4)
            cr.stroke()
        self._shots[id(tile)] = surface
        self._stale.discard(id(tile))

    def draw(self, cr):
        W, H = self.view.get_allocated_width(), self.view.get_allocated_height()
        if self._shots and self._size != (W, H):
            self._shots.clear()
        self._size = W, H
        moving = self._slide or self._dragged and self._touch
        end = time.monotonic() + self.BUDGET
        late = False
        for p, (_g, items) in enumerate(self.pages):
            left = (p - self.at) * W
            if abs(left) >= W:
                continue
            for i, item in enumerate(items):
                key = id(item[0])
                x, y, w, h = self.cell(i)
                if key not in self._shots or key in self._stale and not moving:
                    if self.app.offscreen or time.monotonic() < end:
                        self._shot(item)
                    else:
                        late = True
                if key not in self._shots:  # follows with the next frame
                    rounded(cr, left + x, y, w, h, theme.RADIUS)
                    cr.set_source_rgba(*theme.TILE, 0.5)
                    cr.fill()
                    continue
                cr.set_source_surface(self._shots[key], left + x, y)
                cr.paint_with_alpha(0.55 if item is self._hit else 1)
        self._draw_foot(cr, W, H)
        if late:
            GLib.idle_add(lambda: self.view.queue_draw() and False)
        elif not moving and not self._preparing and not self.app.offscreen:
            self._preparing = True
            GLib.idle_add(self._prepare, priority=GLib.PRIORITY_LOW)
        return True

    def _prepare(self):
        """Draw the neighbouring pages in advance, one tile at a time."""
        if self.app.picker is self and not self._touch and not self._slide:
            for _g, items in self.pages[max(0, self.page - 1):self.page + 2]:
                for item in items:
                    if id(item[0]) not in self._shots:
                        self._shot(item)
                        return True
        self._preparing = False
        return False

    def _draw_foot(self, cr, W, H):
        """Arrows, a dot for every page of the group and the page of the panel that gets the tile."""
        y = H - self.FOOT / 2
        if self.app.editor:
            name = self.app.editor.pages[self.app.page]["name"]
            text(cr, f"Adds to “{name}”", self.gap, y + 6, 17, theme.DIM, align="left", max_w=W * 0.3)
        group = [p for p, (g, _items) in enumerate(self.pages) if g == self.pages[self.page][0]]
        for sign, there in ((-1, self.page > 0), (1, self.page < len(self.pages) - 1)):
            if there:
                x = W / 2 + sign * (len(group) * 13 + 60)
                text(cr, "‹" if sign < 0 else "›", x, y + 13, 46, theme.DIM, bold=True)
        if len(group) > 1:
            for i, p in enumerate(group):
                cr.arc(W / 2 + (i - (len(group) - 1) / 2) * 26, y, 6, 0, 7)
                cr.set_source_rgb(*(theme.ACCENT if p == self.page else theme.TRACK))
                cr.fill()
