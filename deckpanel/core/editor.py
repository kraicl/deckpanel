# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit mode: arranging tiles by touch, choosing new ones, on-screen keyboard."""
import json
import math
import time

import cairo
from gi.repository import Gdk, GLib, Gtk, Pango

from .. import __version__
from . import config, haptic, theme
from .config import MAX_ROWS, arrange
from .draw import rounded, text
from .loader import TILE_TYPES, make_tile, offered_tiles
from .theme import override_colours


GROUPS = ("General", "System", "Sound", "Phone", "Steam", "Shortcuts")  # Tile.group; its own name makes another one


class Keyboard(Gtk.Box):
    """On-screen keyboard with a text field, "Back" and "OK"."""

    ROWS = ("1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm-&.")
    MAX = 20

    def __init__(self, title, value, on_done, on_cancel):
        gap = theme.THEME.get("gap", 14)
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=gap, margin=gap)
        self.value, self.on_done, self.on_cancel = value, on_done, on_cancel
        self.shift = not value
        self.letters = []
        head = Gtk.Box(spacing=10)
        caption = Gtk.Label(label=title)
        caption.get_style_context().add_class("status")
        head.pack_start(caption, False, False, 0)
        self.field = Gtk.Label(ellipsize=Pango.EllipsizeMode.START)
        self.field.get_style_context().add_class("field")
        head.pack_start(self.field, True, True, 0)
        self.ok = self._key("OK", self._done)
        self.ok.get_style_context().add_class("active")
        head.pack_end(self.ok, False, False, 0)
        head.pack_end(self._key("Back", on_cancel), False, False, 0)
        self.pack_start(head, False, False, 0)
        for row in self.ROWS:
            line = Gtk.Box(spacing=8, homogeneous=True)
            for c in row:
                b = self._key(c, lambda c=c: self._type(c), True)
                self.letters.append((b, c))
                line.pack_start(b, True, True, 0)
            self.pack_start(line, True, True, 0)
        line = Gtk.Box(spacing=8, homogeneous=True)
        self.shift_btn = self._key("Shift", self._toggle_shift, True)
        for b in (self.shift_btn, self._key("Space", lambda: self._type(" "), True),
                  self._key("Delete", self._backspace, True), self._key("Clear", self._clear, True)):
            line.pack_start(b, True, True, 0)
        self.pack_start(line, True, True, 0)
        self._update()

    @staticmethod
    def _key(label, action, at_once=False):
        """`at_once`: acts when touched, not when released, which suits fast typing."""
        b = Gtk.Button(label=label, can_focus=False)
        style = b.get_style_context()
        for name in ("tab", "tool", "key"):
            style.add_class(name)

        def feedback(_b):
            haptic.tick()
            style.add_class("hit")
            GLib.timeout_add(150, lambda: style.remove_class("hit") and False)
        b.connect("pressed", feedback)
        b.connect("pressed" if at_once else "clicked", lambda _b: action())
        return b

    def _update(self):
        self.field.set_text(self.value + "|")
        self.ok.set_sensitive(bool(self.value.strip()))
        for b, c in self.letters:
            b.set_label(c.upper() if self.shift else c)
        ctx = self.shift_btn.get_style_context()
        (ctx.add_class if self.shift else ctx.remove_class)("active")

    def _type(self, c):
        if len(self.value) < self.MAX:
            self.value += c.upper() if self.shift else c
            self.shift = c == " "  # next word starts with a capital
        self._update()

    def _toggle_shift(self):
        self.shift = not self.shift
        self._update()

    def _backspace(self):
        self.value = self.value[:-1]
        self.shift = not self.value
        self._update()

    def _clear(self):
        self.value, self.shift = "", True
        self._update()

    def _done(self):
        name = self.value.strip()
        if name:
            self.on_cancel()  # closes the keyboard
            self.on_done(name)


class Editor:
    """Edit mode: works on a copy of the pages, which is saved only with "Done".

    One drawing area shows the current page, so a tile stays under the finger while it changes pages."""

    HINT = "Drag to move (also onto tabs), tap to select"
    def __init__(self, app, pages):
        self.app = app
        self.pages = [{**p, "tiles": [dict(t) for t in p.get("tiles", [])]} for p in pages]
        self.original = [{**p, "tiles": [dict(t) for t in p["tiles"]]} for p in self.pages]
        self.selected = None  # the dicts themselves identify the tiles
        self.drag = None
        self.message, self.message_until = "", 0
        self._widgets, self._shots, self._pos = {}, {}, {}
        self._press_at = self._pressed = self._hover = None
        self._animating = False

    # -- widgets
    def build(self):
        self.view = Gtk.DrawingArea()
        self.view.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                             | Gdk.EventMask.BUTTON_MOTION_MASK)
        self.view.connect("draw", lambda _w, cr: self.draw(cr))
        self.view.connect("button-press-event", lambda _w, ev: self.press(ev.x, ev.y))
        self.view.connect("motion-notify-event", lambda _w, ev: self.motion(ev.x, ev.y))
        self.view.connect("button-release-event", lambda _w, ev: self.release(ev.x, ev.y))
        self.view.connect("grab-broken-event", lambda *_: self._drop())
        return self.view

    def build_toolbar(self):
        bar = Gtk.Box(spacing=8)
        bar.get_style_context().add_class("editbar")
        self.status = Gtk.Label(height_request=48, xalign=0, ellipsize=Pango.EllipsizeMode.END)  # room for two lines
        self.status.get_style_context().add_class("status")
        bar.pack_start(self.status, True, True, 0)
        self.tile_box, self.page_box = Gtk.Box(spacing=8), Gtk.Box(spacing=8)

        def add(box, label, action, *args):
            b = Gtk.Button(label=label, can_focus=False)
            b.get_style_context().add_class("tab")
            b.get_style_context().add_class("tool")
            b.connect("clicked", lambda _b: action(*args))
            box.pack_start(b, False, False, 0)
            return b
        for name, key in (("Width", "w"), ("Height", "h")):
            label = Gtk.Label(label=name)
            label.get_style_context().add_class("status")
            self.tile_box.pack_start(label, False, False, 6)
            add(self.tile_box, "−", self.resize, key, -1)
            add(self.tile_box, "+", self.resize, key, 1)
        add(self.tile_box, "Remove", self.remove)
        add(self.page_box, "Page ◀", self.move_page, -1)
        add(self.page_box, "Page ▶", self.move_page, 1)
        add(self.page_box, "Rename", self.rename_page)
        self.delete_btn = add(self.page_box, "Delete page", self.delete_page)
        for b in (self.tile_box, self.page_box):
            b.show_all()
            b.set_no_show_all(True)
            bar.pack_start(b, False, False, 0)
        add(bar, "+ Tile", self.pick_tile)
        self.update()
        return bar

    @property
    def tiles(self):
        return self.pages[self.app.page]["tiles"]

    def update(self):
        self.tile_box.set_visible(self.selected is not None)
        self.page_box.set_visible(self.selected is None)
        self.delete_btn.set_visible(not self.tiles and len(self.pages) > 1)
        hint = self.message if time.time() < self.message_until else \
            self.widget(self.selected).label or "Selected" if self.selected is not None else \
            f"{self.HINT}\nDeckPanel {__version__}"
        self.status.set_text(hint)
        self.view.queue_draw()

    def say(self, message):
        self.message, self.message_until = message, time.time() + 4
        self.update()
        GLib.timeout_add(4100, lambda: self.app.editor is self and self.update() and False)

    def page_changed(self):
        self.selected, self.message_until = None, 0
        self._pos.clear()
        self.update()

    def all_widgets(self):
        return [self.widget(t) for p in self.pages for t in p["tiles"]]

    def widget(self, t):
        if id(t) not in self._widgets:
            self._widgets[id(t)] = make_tile(self.app, t)
        return self._widgets[id(t)]

    def invalidate(self):
        """Fresh values arrived: draw the tiles anew."""
        if not self.drag:
            self._shots.clear()
            self.view.queue_draw()

    # -- geometry
    @property
    def cols(self):
        return self.app.cfg.get("columns", 4)

    def rects(self, tiles):
        """Pixel rectangles of the tiles, same layout as the real grid."""
        gap = theme.THEME.get("gap", 14)
        cells, rows = arrange(tiles, self.cols)
        cw = (self.view.get_allocated_width() - gap) / self.cols
        ch = (self.view.get_allocated_height() - gap) / rows
        return [(gap + x * cw, gap + y * ch, w * cw - gap, h * ch - gap) for x, y, w, h in cells]

    def fits(self, tiles, before=()):
        return arrange(tiles, self.cols)[1] <= max(MAX_ROWS, arrange(before, self.cols)[1])

    def tile_at(self, x, y):
        for t, (tx, ty, w, h) in zip(self.tiles, self.rects(self.tiles)):
            if tx <= x <= tx + w and ty <= y <= ty + h:
                return t, x - tx, y - ty
        return None

    # -- touch
    def press(self, x, y):
        self._press_at, self._pressed = (x, y), self.tile_at(x, y)
        return True

    def motion(self, x, y):
        if not self._press_at:
            return True
        if not self.drag:
            if not self._pressed or math.hypot(x - self._press_at[0], y - self._press_at[1]) < 18:
                return True
            t, dx, dy = self._pressed
            _x, _y, w, h = self.rects(self.tiles)[self._index(t)]
            self.drag = {"tile": t, "dx": dx / w, "dy": dy / h}
            self.selected = t
            self.update()
        self.drag["x"], self.drag["y"] = x, y
        tab = self.app.tab_at(self.view, x, y)
        if tab != self._hover:
            self._hover = tab
            if tab is not None and tab != self.app.page:
                GLib.timeout_add(350, self._hover_done, tab)
        if tab is None:
            self._reorder()
        self.view.queue_draw()
        return True

    def release(self, x, y):
        if self.drag:
            self._drop()
        elif self._press_at:
            hit = self._pressed
            self.selected = hit[0] if hit and hit[0] is not self.selected else None
            self.update()
        self._press_at = self._pressed = None
        return True

    def _drop(self):
        if self.drag:
            t = self.drag["tile"]
            self._pos[id(t)] = self._ghost()[:2]  # glides into its slot from here
            self.drag = self._hover = None
            self._press_at = self._pressed = None
            self.update()
        return False

    def _index(self, t):
        return next(i for i, o in enumerate(self.tiles) if o is t)

    def _ghost(self):
        _x, _y, w, h = self.rects(self.tiles)[self._index(self.drag["tile"])]
        return self.drag["x"] - self.drag["dx"] * w, self.drag["y"] - self.drag["dy"] * h, w, h

    def _reorder(self):
        """Put the dragged tile where its slot comes closest to the finger."""
        t, cur = self.drag["tile"], self._index(self.drag["tile"])
        rest = [o for o in self.tiles if o is not t]
        gx, gy, gw, gh = self._ghost()
        best, best_d = cur, None
        for i in [cur] + [i for i in range(len(rest) + 1) if i != cur]:
            order = rest[:i] + [t] + rest[i:]
            if i != cur and not self.fits(order, self.tiles):
                continue
            x, y, w, h = self.rects(order)[i]
            d = math.hypot(x + w / 2 - gx - gw / 2, y + h / 2 - gy - gh / 2)
            if best_d is None or d < best_d - 10:
                best, best_d = i, d
        if best != cur:
            self.tiles[:] = rest[:best] + [t] + rest[best:]

    def _hover_done(self, tab):
        if self.app.editor is not self or not self.drag or self._hover != tab or tab == self.app.page:
            return False
        t, target = self.drag["tile"], self.pages[tab]["tiles"]
        if not self.fits(target + [t], target):
            self.say(f"“{self.pages[tab].get('name', '')}” is full")
            return False
        self.tiles.pop(self._index(t))
        target.append(t)
        self.app.show_page(tab)
        self.selected = t
        self.update()
        return False

    # -- actions
    def resize(self, key, step):
        t = self.selected
        size = min(t.get(key, 1), self.cols if key == "w" else MAX_ROWS) + step
        if not 1 <= size <= (self.cols if key == "w" else 3):
            return
        changed = {**t, key: size}
        if not self.fits([changed if o is t else o for o in self.tiles], self.tiles):
            self.say("There is no room for that on this page")
            return
        t[key] = size
        if size == 1:
            del t[key]
        self.update()

    def remove(self):
        self.tiles.pop(self._index(self.selected))
        self.selected = None
        self.update()

    def add_tile(self, cfg):
        t = json.loads(json.dumps(cfg))
        if not self.fits(self.tiles + [t], self.tiles):
            self.say("Page is full: make room first or add a new page with “+” at the top")
            return
        if t["type"] == "timer":  # timers with the same label would share their countdown
            labels = {o.get("label", "Timer") for p in self.pages for o in p["tiles"] if o.get("type") == "timer"}
            base, n = t.get("label", "Timer"), 2
            while t.get("label", "Timer") in labels:
                t["label"], n = f"{base} {n}", n + 1
        self.tiles.append(t)
        self.selected, self.message_until = t, 0
        self.update()

    def move_page(self, step):
        i = self.app.page
        j = i + step
        if 0 <= j < len(self.pages):
            self.pages[i], self.pages[j] = self.pages[j], self.pages[i]
            self.app.page = j
            self.app._build_ui()

    def add_page(self, name):
        self.pages.append({"name": name, "tiles": []})
        self.app.page = len(self.pages) - 1
        self.app._build_ui()

    def delete_page(self):
        if not self.tiles and len(self.pages) > 1:
            self.pages.pop(self.app.page)
            self.app.page = max(0, self.app.page - 1)
            self.app._build_ui()

    # -- choosing something to add
    def new_page(self):
        self.app.show_keyboard("Name of the new page", "", self.add_page)

    def rename_page(self):
        page = self.pages[self.app.page]

        def rename(name):
            page["name"] = name
            self.app._build_ui()
        self.app.show_keyboard("Rename page", page.get("name", ""), rename)

    def pick_tile(self):
        """Offer everything there is, once and sorted into groups."""
        apps, games = config.installed_apps()
        used = {self._kind(t) for p in self.pages for t in p["tiles"]}
        used |= {self._kind(a) for a in (config.app_of(t, apps + games) for p in self.pages for t in p["tiles"]) if a}
        groups, seen = {name: [] for name in GROUPS}, set()
        # the tiles of this panel come first, also those just removed
        for page in self.original + self.pages + config.starter_config()["pages"] + [{"tiles": offered_tiles()}]:
            for t in page["tiles"]:
                kind = self._kind(t)
                if kind not in seen and not config.app_of(t, apps + games):
                    seen.add(kind)
                    groups.setdefault(getattr(TILE_TYPES.get(t.get("type")), "group", GROUPS[0]), []).append(t)
        groups.update(Apps=apps, Games=games)
        self.app.show_picker([(name, [(t, self._kind(t) in used, lambda t=t: self.add_tile(t)) for t in tiles])
                              for name, tiles in groups.items() if tiles])

    @staticmethod
    def _kind(t):
        """The same for tiles that show the same thing, whatever they are called and look like."""
        cls = TILE_TYPES.get(t.get("type"))
        if cls is None:
            return json.dumps(t, sort_keys=True)
        looks = ("running", "confirm", "mono")
        return json.dumps([t["type"], {k: t.get(k, v) for k, v in cls.options.items() if k not in looks}], sort_keys=True)

    # -- drawing
    def shot(self, t, w, h):
        """Picture of a tile, so that dragging stays smooth."""
        w, h = max(1, round(w)), max(1, round(h))
        s = self._shots.get(id(t))
        if not s or s[0] != (w, h):
            surface = self.app.win.get_window().create_similar_surface(cairo.CONTENT_COLOR_ALPHA, w, h)
            with override_colours(t):
                self.widget(t)._draw_tile(cairo.Context(surface), w, h)
            s = self._shots[id(t)] = ((w, h), surface)
        return s[1]

    def draw(self, cr):
        moving = False
        dragged = self.drag and self.drag["tile"]
        for t, (x, y, w, h) in zip(self.tiles, self.rects(self.tiles)):
            if t is dragged:
                rounded(cr, x + 2, y + 2, w - 4, h - 4, theme.RADIUS)
                cr.set_source_rgba(*theme.ACCENT, 0.18)
                cr.fill_preserve()
                cr.set_source_rgb(*theme.ACCENT)
                cr.set_line_width(3)
                cr.set_dash([10, 8])
                cr.stroke()
                cr.set_dash([])
                continue
            px, py = self._pos.get(id(t), (x, y))
            px, py = px + (x - px) * 0.3, py + (y - py) * 0.3
            if math.hypot(x - px, y - py) < 1:
                px, py = x, y
            else:
                moving = True
            self._pos[id(t)] = px, py
            cr.set_source_surface(self.shot(t, w, h), px, py)
            cr.paint()
            if t is self.selected:
                rounded(cr, px + 2, py + 2, w - 4, h - 4, theme.RADIUS)
                cr.set_source_rgb(*theme.ACCENT)
                cr.set_line_width(4)
                cr.stroke()
        if not self.tiles:
            text(cr, "Empty page: tap “+ Tile”", self.view.get_allocated_width() / 2,
                 self.view.get_allocated_height() / 2, 26, theme.DIM)
        if dragged:
            x, y, w, h = self._ghost()
            cr.set_source_surface(self.shot(dragged, w, h), x, y)
            cr.paint_with_alpha(0.85)
        if moving and not self._animating:
            self._animating = True
            GLib.timeout_add(16, self._animate)
        return True

    def _animate(self):
        self._animating = False
        self.view.queue_draw()
        return False
