# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing helpers. All of them take a cairo context first and pixels as sizes."""
import math
import os
import sys

import cairo
from gi.repository import Gdk, GdkPixbuf, Gtk, Pango, PangoCairo

from . import theme

HISTORY = 60  # number of values a sparkline shows

_icon_cache = {}
_theme = None


def icon_theme():
    global _theme
    if _theme is None:
        _theme = Gtk.IconTheme()
        _theme.set_custom_theme(theme.THEME.get("icon_theme", "breeze-dark"))
    return _theme


def load_icon(name, size):
    key = (tuple(name) if isinstance(name, list) else name, size)
    if key not in _icon_cache:
        pix = None
        icons = icon_theme()
        for n in ([name] if isinstance(name, str) else name):
            if not n:
                continue
            try:
                if n.startswith("/"):
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_size(n, size, size)
                else:
                    pix = icons.load_icon(n, size, Gtk.IconLookupFlags.FORCE_SIZE)
                if pix:
                    break
            except Exception:
                continue
        _icon_cache[key] = pix
    return _icon_cache[key]


def draw_icon(cr, name, x, y, size):
    pix = load_icon(name, size)
    if pix:
        Gdk.cairo_set_source_pixbuf(cr, pix, x, y)
        cr.paint()


def draw_chip(cr, x, y, s):
    """CPU symbol."""
    u = s / 16
    cr.set_line_width(1.3 * u)
    cr.rectangle(x + 3.5 * u, y + 3.5 * u, 9 * u, 9 * u)
    cr.stroke()
    cr.rectangle(x + 6 * u, y + 6 * u, 4 * u, 4 * u)
    cr.fill()
    for i in (5.4, 8, 10.6):
        for px, py, dx, dy in ((i, 1, 0, 2.5), (i, 12.5, 0, 2.5), (1, i, 2.5, 0), (12.5, i, 2.5, 0)):
            cr.move_to(x + px * u, y + py * u)
            cr.rel_line_to(dx * u, dy * u)
    cr.stroke()


def draw_gpu(cr, x, y, s):
    """Graphics card symbol: board with two fans and a slot bracket."""
    u = s / 16
    cr.set_line_width(1.3 * u)
    cr.move_to(x + 1 * u, y + 2.5 * u)
    cr.rel_line_to(0, 11.5 * u)
    cr.rectangle(x + 2.6 * u, y + 4 * u, 12.4 * u, 7.4 * u)
    cr.move_to(x + 4.5 * u, y + 13.2 * u)
    cr.rel_line_to(6 * u, 0)
    cr.stroke()
    for cx in (6, 11.6):
        cr.new_path()
        cr.arc(x + cx * u, y + 7.7 * u, 1.7 * u, 0, 2 * math.pi)
        cr.stroke()


def draw_ram(cr, x, y, s):
    """Memory module symbol."""
    u = s / 16
    cr.set_line_width(1.3 * u)
    cr.rectangle(x + 1 * u, y + 4 * u, 14 * u, 6.5 * u)
    cr.stroke()
    for i in range(3):
        cr.rectangle(x + (3 + i * 3.8) * u, y + 5.9 * u, 2.4 * u, 2.8 * u)
        cr.fill()
    for i in range(6):
        cr.move_to(x + (2.4 + i * 2.24) * u, y + 10.5 * u)
        cr.rel_line_to(0, 2.4 * u)
    cr.stroke()


def draw_ssd(cr, x, y, s):
    """Drive symbol: flat box with label and status light."""
    u = s / 16
    cr.set_line_width(1.3 * u)
    rounded(cr, x + 1.5 * u, y + 3 * u, 13 * u, 10 * u, 1.6 * u)
    cr.stroke()
    cr.move_to(x + 1.5 * u, y + 9.3 * u)
    cr.rel_line_to(13 * u, 0)
    cr.stroke()
    cr.arc(x + 12 * u, y + 11.2 * u, 0.9 * u, 0, 2 * math.pi)
    cr.fill()


def draw_net(cr, x, y, s):
    """Network symbol: one node connected to two others."""
    u = s / 16
    cr.set_line_width(1.3 * u)
    for bx, by in ((5.5, 1.5), (1, 10), (10, 10)):
        cr.rectangle(x + bx * u, y + by * u, 5 * u, 4.5 * u)
    cr.stroke()
    cr.move_to(x + 8 * u, y + 6 * u)
    cr.rel_line_to(0, 2 * u)
    cr.move_to(x + 3.5 * u, y + 10 * u)
    cr.rel_line_to(0, -2 * u)
    cr.rel_line_to(9 * u, 0)
    cr.rel_line_to(0, 2 * u)
    cr.stroke()


def draw_download(cr, x, y, s):
    """Arrow pointing down into a tray; the lines lie on whole pixels at the size of the buttons."""
    u = s / 24
    cr.set_line_width(max(2, round(3 * u)))
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    for points in (((12.5, 3.5), (12.5, 14.5)), ((7.5, 10), (12.5, 15), (17.5, 10)),
                   ((3.5, 16.5), (3.5, 20.5), (21.5, 20.5), (21.5, 16.5))):
        for px, py in points:
            cr.line_to(x + px * u, y + py * u)
        cr.stroke()


_steam_mask = None


def draw_steam(cr, x, y, s):
    """Steam logo cut out of a disc, derived from the big coloured icon because
    the one-coloured original only exists in 48 px."""
    global _steam_mask
    if _steam_mask is None:
        pix = load_icon("steam", 256)
        if not pix or not pix.get_has_alpha():
            draw_mono(cr, "applications-games", x, y, s, cr.get_source().get_rgba()[:3])
            return
        n, src, row = pix.get_width(), pix.get_pixels(), pix.get_rowstride()
        mask = cairo.ImageSurface(cairo.FORMAT_A8, n, pix.get_height())
        out, stride = mask.get_data(), mask.get_stride()
        for j in range(pix.get_height()):
            for i in range(n):
                o = j * row + i * 4  # the logo is white, the disc blue: red tells them apart
                logo = min(1, max(0, (src[o] - 90) / 110))
                out[j * stride + i] = int(src[o + 3] * (1 - logo))
        mask.mark_dirty()
        _steam_mask = cairo.SurfacePattern(mask)
        _steam_mask.set_filter(cairo.FILTER_BEST)
    n = _steam_mask.get_surface().get_width()
    pad = s * 0.08  # same margin as the theme symbols
    cr.translate(x + pad, y + pad)
    cr.scale((s - 2 * pad) / n, (s - 2 * pad) / n)
    cr.mask(_steam_mask)


# symbols the icon themes don't offer (or not clearly) in one colour
DRAWN = {"steam": draw_steam, "ssd": draw_ssd, "network": draw_net,
         "cpu": draw_chip, "gpu": draw_gpu, "memory": draw_ram, "download": draw_download,
         "fan": lambda cr, x, y, s: draw_fan(cr, x + s / 2, y + s / 2, s)}
_mono_cache = {}


def draw_mono(cr, name, x, y, size, colour=None):
    """Draw an icon as one-coloured symbol so that all tiles share one style.

    Uses the "-symbolic" variant of the theme; falls back to the coloured icon."""
    size = int(size)
    names = [n for n in ([name] if isinstance(name, str) else name or []) if n]
    colour = colour or theme.FG
    for n in names:
        if n in DRAWN:
            cr.save()
            cr.set_source_rgb(*colour)
            cr.set_line_cap(cairo.LINE_CAP_BUTT)
            cr.new_path()
            DRAWN[n](cr, x, y, size)
            cr.restore()
            return
        key = (n, size, theme.THEME.get("icon_theme"))
        if key not in _mono_cache:
            pix = load_icon(n if n.startswith("/") else n.removesuffix("-symbolic") + "-symbolic", size)
            _mono_cache[key] = pix and Gdk.cairo_surface_create_from_pixbuf(pix, 1, None)
        if _mono_cache[key]:
            cr.set_source_rgb(*colour)
            cr.mask_surface(_mono_cache[key], x, y)
            return
    draw_icon(cr, names, x, y, size)


def symbol(name, colour):
    """A one-coloured icon as a widget for the buttons at the top."""
    size = round(24 * theme.THEME.get("tab_size", 1.4) / 1.4)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    draw_mono(cairo.Context(surface), name, 0, 0, size, colour)
    return Gtk.Image.new_from_surface(surface)


_scaled = {}
_images = {}


def register_icon(name, path):
    """Make a one-coloured SVG of your module usable as icon `name`."""
    def draw(cr, x, y, s):
        pad = round(s * 0.08)  # same margin as the theme symbols
        draw_mono(cr, path, x + pad, y + pad, s - 2 * pad, cr.get_source().get_rgba()[:3])
    DRAWN[name] = draw


def _forget():
    global _theme
    _theme = None  # icon theme is reloaded lazily
    _icon_cache.clear()
    _scaled.clear()


theme.on_change.append(_forget)


def load_image(path):
    path = os.path.expanduser(path)
    if path not in _images:
        try:
            _images[path] = GdkPixbuf.Pixbuf.new_from_file(path)
        except Exception as e:
            print("image:", e, file=sys.stderr)
            _images[path] = None
    return _images[path]


def _scale(pix, w, h):
    key = (id(pix), w, h)
    if key not in _scaled:
        if len(_scaled) > 40:
            _scaled.clear()
        # keeps the original, too: otherwise its id could soon belong to another picture
        _scaled[key] = pix, pix.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
    return _scaled[key][1]


def draw_cover(cr, pix, x, y, w, h, radius=0, align_y=0.5, alpha=1.0):
    """Draw pixbuf scaled to cover the rect (cropping overflow)."""
    if pix is None or w <= 0 or h <= 0:
        return
    pw, ph = pix.get_width(), pix.get_height()
    sc = max(w / pw, h / ph)
    sw, sh = max(1, int(pw * sc)), max(1, int(ph * sc))
    scaled = _scale(pix, sw, sh)
    cr.save()
    if radius:
        rounded(cr, x, y, w, h, radius)
    else:
        cr.rectangle(x, y, w, h)
    cr.clip()
    Gdk.cairo_set_source_pixbuf(cr, scaled, x + (w - sw) / 2, y + (h - sh) * align_y)
    cr.paint_with_alpha(alpha)
    cr.restore()


def draw_contain(cr, pix, x, y, w, h):
    """Draw pixbuf scaled to fit inside the rect, centred."""
    if pix is None:
        return
    pw, ph = pix.get_width(), pix.get_height()
    sc = min(w / pw, h / ph)
    sw, sh = max(1, int(pw * sc)), max(1, int(ph * sc))
    scaled = _scale(pix, sw, sh)
    Gdk.cairo_set_source_pixbuf(cr, scaled, x + (w - sw) / 2, y + (h - sh) / 2)
    cr.paint()


def rounded(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def text(cr, s, x, y, size, colour=None, bold=False, align="center", max_w=None, font=None):
    """Draw text with its baseline at y. Returns the drawn width."""
    if not s:
        return 0
    layout = PangoCairo.create_layout(cr)
    fd = Pango.FontDescription.from_string(font or theme.FONT)
    fd.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
    fd.set_absolute_size(size * theme.THEME.get("font_scale", 1.0) * Pango.SCALE)
    layout.set_font_description(fd)
    layout.set_text(str(s), -1)
    if max_w:
        layout.set_width(int(max_w * Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
    _ink, logical = layout.get_pixel_extents()
    w = logical.width
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    baseline = layout.get_baseline() / Pango.SCALE
    cr.set_source_rgb(*(colour or theme.FG))
    cr.move_to(x - logical.x, y - baseline)
    PangoCairo.show_layout(cr, layout)
    cr.new_path()
    return w


def ring(cr, cx, cy, r, pct, colour, width=10):
    cr.set_line_width(width)
    cr.set_line_cap(1)
    cr.new_path()
    cr.set_source_rgb(*theme.TRACK)
    cr.arc(cx, cy, r, 0, 2 * math.pi)
    cr.stroke()
    if pct is not None and pct > 0:
        cr.set_source_rgb(*colour)
        cr.new_path()
        cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * min(pct, 100) / 100)
        cr.stroke()


def draw_fan(cr, cx, cy, size):
    """Fan symbol: four curved blades around a hub (icon themes lack one)."""
    r = size / 2
    for i in range(4):
        cr.save()
        cr.translate(cx, cy)
        cr.rotate(i * math.pi / 2)
        cr.scale(r, r)
        cr.new_path()
        cr.move_to(0.05, -0.2)
        cr.curve_to(-0.12, -0.45, -0.3, -0.7, -0.12, -0.9)
        cr.curve_to(0.08, -1.08, 0.62, -0.95, 0.66, -0.6)
        cr.curve_to(0.68, -0.36, 0.35, -0.4, 0.2, -0.05)
        cr.close_path()
        cr.fill()
        cr.restore()
    cr.new_path()
    cr.arc(cx, cy, r * 0.17, 0, 2 * math.pi)
    cr.fill()


def level_bar(cr, x, y, w, h, pct, colour):
    rounded(cr, x, y, w, h, h / 2)
    cr.set_source_rgb(*theme.TRACK)
    cr.fill()
    if pct:
        rounded(cr, x, y, max(h, w * min(pct, 100) / 100), h, h / 2)
        cr.set_source_rgb(*colour)
        cr.fill()


def sparkline(cr, x, y, w, h, values, colour, vmax=None):
    """Curve of up to HISTORY values, the newest at the right."""
    if len(values) < 2:
        return
    vmax = vmax or max(max(values), 1e-9)
    step = w / (HISTORY - 1)
    x0 = x + w - step * (len(values) - 1)
    cr.new_path()
    cr.move_to(x0, y + h)
    for i, v in enumerate(values):
        cr.line_to(x0 + i * step, y + h - h * min(v, vmax) / vmax)
    cr.line_to(x0 + (len(values) - 1) * step, y + h)
    cr.close_path()
    cr.set_source_rgba(*colour, 0.18)
    cr.fill_preserve()
    cr.new_path()
    for i, v in enumerate(values):
        cr.line_to(x0 + i * step, y + h - h * min(v, vmax) / vmax)
    cr.set_source_rgb(*colour)
    cr.set_line_width(2.5)
    cr.stroke()
