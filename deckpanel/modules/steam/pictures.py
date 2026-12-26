# SPDX-License-Identifier: GPL-3.0-or-later
"""Animated pictures. GdkPixbuf plays GIF, but not animated PNG (Steam's avatar frames)."""
import struct
import zlib

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib

MOST = 300  # pictures of one animation
PNG = b"\x89PNG\r\n\x1a\n"


def _pixbuf(data):
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(data)
    finally:
        loader.close()
    return loader.get_pixbuf()


def _scaled(source, w, h, size):
    """A copy that fits into size x size; `source` is a pixbuf or a surface."""
    k = min(1, size / max(w, h))
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, round(w * k)), max(1, round(h * k)))
    cr = cairo.Context(out)
    cr.scale(k, k)
    if isinstance(source, cairo.Surface):
        cr.set_source_surface(source, 0, 0)
    else:
        Gdk.cairo_set_source_pixbuf(cr, source, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_GOOD)
    cr.paint()
    return out


def _chunks(data):
    pos = len(PNG)
    while pos + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        yield kind, data[pos + 8:pos + 8 + n]
        pos += n + 12


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _png_frames(data, size, most):
    """https://www.w3.org/TR/png-3/#apng-frame-based-animation"""
    head, shared, parts = None, b"", []  # parts: [(control data, picture data)]
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            head = body
        elif kind in (b"PLTE", b"tRNS", b"gAMA", b"sRGB"):
            shared += _chunk(kind, body)
        elif kind == b"fcTL":
            parts.append((struct.unpack(">IIIIIHHBB", body), []))
        elif kind == b"IDAT" and parts:
            parts[-1][1].append(body)
        elif kind == b"fdAT":
            parts[-1][1].append(body[4:])
    W, H = struct.unpack(">II", head[:8])
    canvas = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    cr = cairo.Context(canvas)
    out = []
    for (_n, w, h, x, y, num, den, dispose, blend), body in parts[:most]:
        pix = _pixbuf(PNG + _chunk(b"IHDR", struct.pack(">II", w, h) + head[8:]) + shared
                      + _chunk(b"IDAT", b"".join(body)) + _chunk(b"IEND", b""))
        before = None
        if dispose == 2:
            before = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
            c = cairo.Context(before)
            c.set_source_surface(canvas, 0, 0)
            c.paint()
        cr.save()
        cr.rectangle(x, y, w, h)
        cr.clip()
        cr.set_operator(cairo.OPERATOR_OVER if blend else cairo.OPERATOR_SOURCE)
        Gdk.cairo_set_source_pixbuf(cr, pix, x, y)
        cr.paint()
        out.append((_scaled(canvas, W, H, size), num / (den or 100)))
        if dispose:
            cr.set_operator(cairo.OPERATOR_SOURCE)
            if before:
                cr.set_source_surface(before, 0, 0)
            else:
                cr.set_source_rgba(0, 0, 0, 0)
            cr.paint()
        cr.restore()
    return out


def _gif_length(data):
    """Number of pictures; GdkPixbuf doesn't tell and begins again at the end."""
    def table(flags):
        return 3 << (flags & 7) + 1 if flags & 0x80 else 0
    pos, found = 13 + table(data[10]), 0
    while pos < len(data) and data[pos] in b"!,":
        if data[pos] == 0x2c:
            found += 1
            pos += 11 + table(data[pos + 9])
        else:
            pos += 2
        while pos < len(data) and data[pos]:  # blocks, each with its length in front
            pos += data[pos] + 1
        pos += 1
    return found


def _gif_frames(path, data, size, most):
    movie = GdkPixbuf.PixbufAnimation.new_from_file(path)
    now = GLib.TimeVal()
    now.tv_sec = now.tv_usec = passed = 0
    step, out = movie.get_iter(now), []
    for _i in range(min(most, _gif_length(data))):
        pix, ms = step.get_pixbuf(), max(20, step.get_delay_time())
        out.append((_scaled(pix, pix.get_width(), pix.get_height(), size), ms / 1000))
        passed += ms * 1000
        now.tv_sec, now.tv_usec = divmod(passed, 1_000_000)
        step.advance(now)
    return out


class Picture:
    """A picture from a file, still or animated, at most size x size."""

    def __init__(self, path, size, animate=True):
        with open(path, "rb") as f:
            data = f.read()
        most = MOST if animate else 1
        if data.startswith(PNG) and b"acTL" in data[:200]:
            frames = _png_frames(data, size, most)
        elif data.startswith(b"GIF8"):
            frames = _gif_frames(path, data, size, most)
        else:
            pix = GdkPixbuf.Pixbuf.new_from_file(path)
            frames = [(_scaled(pix, pix.get_width(), pix.get_height(), size), 0)]
        if not frames:
            raise ValueError("no picture in it")
        self.frames = [(s, max(0.03, seconds)) for s, seconds in frames]
        self.length = sum(seconds for _s, seconds in self.frames)

    @classmethod
    def of(cls, pix, size):
        """A still one from a pixbuf."""
        self = cls.__new__(cls)
        self.frames = [(_scaled(pix, pix.get_width(), pix.get_height(), size), 0)]
        return self

    @property
    def moves(self):
        return len(self.frames) > 1

    def at(self, now):
        """(surface, seconds until the next one)"""
        if not self.moves:
            return self.frames[0][0], None
        now %= self.length
        for surface, seconds in self.frames:
            if now < seconds:
                break
            now -= seconds
        return surface, max(0.01, seconds - now)
