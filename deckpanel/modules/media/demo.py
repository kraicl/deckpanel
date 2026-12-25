# SPDX-License-Identifier: GPL-3.0-or-later
"""Invented album cover for pictures and tests."""
import cairo
from gi.repository import Gdk


def demo_cover():
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 400)
    cr = cairo.Context(s)
    g = cairo.LinearGradient(0, 0, 400, 400)
    g.add_color_stop_rgb(0, 0.16, 0.80, 0.95)
    g.add_color_stop_rgb(1, 0.10, 0.16, 0.55)
    cr.set_source(g)
    cr.paint()
    for r, a in ((190, 0.12), (130, 0.18), (70, 0.9)):
        cr.arc(270, 150, r, 0, 7)
        cr.set_source_rgba(0.90, 0.98, 1, a)
        cr.fill()
    cr.move_to(0, 400)
    for x, y in ((0, 300), (110, 220), (190, 290), (280, 210), (400, 320), (400, 400)):
        cr.line_to(x, y)
    cr.set_source_rgb(0.03, 0.06, 0.20)
    cr.fill()
    return Gdk.pixbuf_get_from_surface(s, 0, 0, 400, 400)
