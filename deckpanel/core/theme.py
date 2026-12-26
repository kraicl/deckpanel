# SPDX-License-Identifier: GPL-3.0-or-later
"""Themes. The colours are variables of this module, so always write theme.FG:
`from ... import FG` would keep the colour of the theme that was active at that moment."""
import os
import re
import sys

from gi.repository import Gdk

_unknown = set()  # colours already complained about

# Every key can be overridden in config.json:  "theme": {"preset": "Nord", "accent": "#ff8800"}
PRESETS = {
    "Midnight": {
        "bg": "#0f1217", "tile": "#21232b", "tile_pressed": "#33384a", "border": "#00000000",
        "fg": "#eef0f5", "dim": "#8c94a3", "track": "#383a45", "accent": "#5b7cfa",
        "green": "#4dcc73", "yellow": "#f5c240", "red": "#f0544f", "blue": "#668cfa", "purple": "#5966f2",
        "font": "Noto Sans", "radius": 22, "gap": 14, "gradient": 0.05, "glow": 0,
        "icon_theme": "breeze-dark", "tile_alpha": 1.0,
    },
    "OLED": {
        "bg": "#000000", "tile": "#0a0a0a", "tile_pressed": "#1c1c1c", "border": "#262626",
        "fg": "#ffffff", "dim": "#7a7a7a", "track": "#1e1e1e", "accent": "#ffffff",
        "green": "#3ddc84", "yellow": "#ffcc00", "red": "#ff453a", "blue": "#0a84ff", "purple": "#bf5af2",
        "font": "Noto Sans", "radius": 26, "gap": 12, "gradient": 0, "glow": 0,
        "icon_theme": "breeze-dark", "tile_alpha": 1.0,
    },
    "Nord": {
        "bg": "#242933", "tile": "#2e3440", "tile_pressed": "#434c5e", "border": "#3b4252",
        "fg": "#eceff4", "dim": "#9aa5b8", "track": "#434c5e", "accent": "#88c0d0",
        "green": "#a3be8c", "yellow": "#ebcb8b", "red": "#bf616a", "blue": "#81a1c1", "purple": "#b48ead",
        "font": "Cantarell", "radius": 16, "gap": 14, "gradient": 0.03, "glow": 0,
        "icon_theme": "breeze-dark", "tile_alpha": 1.0,
    },
    "Cyberpunk": {
        "bg": "#07060d", "tile": "#110f1f", "tile_pressed": "#2a2140", "border": "#00f0ff",
        "fg": "#f2f2f2", "dim": "#9a8fbf", "track": "#251f3d", "accent": "#fcee0a",
        "green": "#00ff9f", "yellow": "#fcee0a", "red": "#ff2a6d", "blue": "#00f0ff", "purple": "#d300c5",
        "font": "Hack", "radius": 4, "gap": 12, "gradient": 0, "glow": 0.6,
        "icon_theme": "breeze-dark", "tile_alpha": 1.0,
    },
    "Discord": {
        "bg": "#1e1f22", "tile": "#2b2d31", "tile_pressed": "#404249", "border": "#00000000",
        "fg": "#f2f3f5", "dim": "#949ba4", "track": "#3f4147", "accent": "#5865f2",
        "green": "#23a55a", "yellow": "#f0b232", "red": "#f23f43", "blue": "#5865f2", "purple": "#eb459e",
        "font": "Noto Sans", "radius": 12, "gap": 12, "gradient": 0, "glow": 0,
        "icon_theme": "breeze-dark", "tile_alpha": 1.0,
    },
    "Light": {
        "bg": "#e6e8ee", "tile": "#ffffff", "tile_pressed": "#d4d9e6", "border": "#d0d4de",
        "fg": "#1b1e26", "dim": "#6a7080", "track": "#e1e4ea", "accent": "#3a63e0",
        "green": "#1f9d55", "yellow": "#d69200", "red": "#d93a35", "blue": "#3a63e0", "purple": "#6b4de6",
        "font": "Noto Sans", "radius": 22, "gap": 14, "gradient": 0, "glow": 0,
        "icon_theme": "breeze", "tile_alpha": 1.0,
    },
}


def hex_rgba(h):
    """(r, g, b, a) of "#rgb", "#rrggbb", "#rrggbbaa" or a colour name; grey if it is none of these."""
    h = str(h)
    digits = h.lstrip("#")
    if re.fullmatch("[0-9a-fA-F]{3}", digits):
        digits = "".join(c * 2 for c in digits)
    if re.fullmatch("[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", digits):
        r, g, b, a = (int(digits[i:i + 2] or "ff", 16) / 255 for i in (0, 2, 4, 6))
        return r, g, b, a
    c = Gdk.RGBA()
    if c.parse(h):
        return c.red, c.green, c.blue, c.alpha
    if h not in _unknown:
        _unknown.add(h)
        print(f"unknown colour: {h}", file=sys.stderr)
    return 0.5, 0.5, 0.5, 1.0


def rgb(h):
    return hex_rgba(h)[:3]


THEME = {}
# module-level colour names used by the drawing code; set by apply_theme()
BG = TILE = TILE_PRESSED = BORDER = FG = DIM = TRACK = ACCENT = None
GREEN = YELLOW = RED = BLUE = BLURPLE = None
FONT = "Noto Sans"
RADIUS = 22
WHITE = (1.0, 1.0, 1.0)


on_change = []  # called after a change of the theme, e.g. to empty caches


def resolve_theme(cfg_theme):
    if isinstance(cfg_theme, str):
        cfg_theme = {"preset": cfg_theme}
    cfg_theme = cfg_theme or {}
    name = cfg_theme.get("preset", "Midnight")
    name = "Light" if name == "Hell" else name  # its name in old configs
    theme = dict(PRESETS.get(name, PRESETS["Midnight"]))
    theme.update({k: v for k, v in cfg_theme.items() if k != "preset"})
    theme["name"] = name
    return theme


def apply_theme(theme):
    global BG, TILE, TILE_PRESSED, BORDER, FG, DIM, TRACK, ACCENT, GREEN, YELLOW, RED, BLUE, BLURPLE
    global FONT, RADIUS
    THEME.clear()
    THEME.update(theme)
    BG, TILE, TILE_PRESSED = rgb(theme["bg"]), rgb(theme["tile"]), rgb(theme["tile_pressed"])
    BORDER = hex_rgba(theme["border"])
    FG, DIM, TRACK, ACCENT = rgb(theme["fg"]), rgb(theme["dim"]), rgb(theme["track"]), rgb(theme["accent"])
    GREEN, YELLOW, RED = rgb(theme["green"]), rgb(theme["yellow"]), rgb(theme["red"])
    BLUE, BLURPLE = rgb(theme["blue"]), rgb(theme["purple"])
    FONT = theme.get("font", "Noto Sans")
    RADIUS = theme.get("radius", 22)
    for forget in on_change:
        forget()


def theme_css(theme):
    """GTK CSS for window background and the tab bar, generated from the theme."""
    bg_img = ""
    if theme.get("background_image"):
        dim = theme.get("background_dim", 0.5)
        path = os.path.expanduser(theme["background_image"]).replace('"', '\\"')
        bg_img = (f'background-image: linear-gradient(rgba(0,0,0,{dim}), rgba(0,0,0,{dim})), url("{path}");'
                  " background-size: cover; background-position: center;")
    ts = theme.get("tab_size", 1.4)  # scale of the tab buttons at the top
    tab_r = min(int(14 * ts), int(theme.get("radius", 22) * 0.65 * ts))
    pad_v, pad_h, font_px = round(6 * ts), round(22 * ts), round(17 * ts)
    return f"""
window {{ background-color: {css_col(theme['bg'])}; {bg_img} }}
.tabbar {{ padding: {round(8 * ts)}px {theme.get('gap', 14)}px 0 {theme.get('gap', 14)}px; }}
.tab {{
  background: {css_col(theme['tile'])}; border: 1px solid {css_col(theme['border'])}; border-radius: {tab_r}px;
  padding: {pad_v}px {pad_h}px; min-width: {round(40 * ts)}px; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none;
  background-image: none; outline: none;
}}
.tab label {{ color: {css_col(theme['dim'])}; font-family: "{theme.get('font', 'Noto Sans')}"; font-size: {font_px}px; font-weight: bold; }}
.tab.active {{ background: {css_col(theme['accent'])}; border-color: {css_col(theme['accent'])}; }}
.tab.active label {{ color: {on_accent(theme)}; }}
.tab.armed {{ background: {css_col(theme['yellow'])}; }}
.tab.armed label {{ color: #101010; }}
.editbar {{ padding: 0 {theme.get('gap', 14)}px {theme.get('gap', 14)}px {theme.get('gap', 14)}px; }}
.icon {{ padding-left: {round(12 * ts)}px; padding-right: {round(12 * ts)}px; min-width: {round(24 * ts)}px; }}
.narrow {{ padding: {pad_v}px {round(pad_h * 0.7)}px; }}
.tool {{ padding: {pad_v}px {round(pad_h * 0.6)}px; }}
.tool label {{ font-size: {round(font_px * 0.85)}px; }}
.groups {{ background: {css_col(theme['tile'])}; border: 1px solid {css_col(theme['border'])}; border-radius: {tab_r}px; padding: 0 8px; }}
.group {{ background: transparent; background-image: none; border: none; border-radius: 0; box-shadow: none; outline: none; text-shadow: none;
  padding: {pad_v}px {round(pad_h * 0.55)}px {pad_v - 4}px; border-bottom: 4px solid transparent; }}
.group label {{ color: {css_col(theme['dim'])}; font-family: "{theme.get('font', 'Noto Sans')}"; font-size: {round(font_px * 0.85)}px; font-weight: bold; }}
.group.active {{ border-bottom-color: {css_col(theme['accent'])}; }}
.group.active label {{ color: {css_col(theme['fg'])}; }}
.status {{ color: {css_col(theme['dim'])}; font-family: "{theme.get('font', 'Noto Sans')}"; font-size: 17px; }}
.field {{ color: {css_col(theme['fg'])}; font-family: "{theme.get('font', 'Noto Sans')}"; font-size: 30px; font-weight: bold; }}
.notes {{ color: {css_col(theme['fg'])}; font-family: "{theme.get('font', 'Noto Sans')}"; font-size: 22px; }}
.key:active, .key.hit {{ background: {css_col(theme['accent'])}; border-color: {css_col(theme['accent'])}; }}
.key:active label, .key.hit label {{ color: {on_accent(theme)}; }}
.key.active:active, .key.active.hit {{ background: {css_col(theme['tile_pressed'])}; }}
.key.active:active label, .key.active.hit label {{ color: {css_col(theme['fg'])}; }}
.tab:disabled {{ opacity: 0.4; }}
scrolledwindow, viewport {{ background: transparent; border: none; padding: 0; }}
""".encode()


def css_col(h):
    r, g, b, a = hex_rgba(h)
    return f"rgba({round(r * 255)},{round(g * 255)},{round(b * 255)},{a:.3f})"


def on_accent(theme):
    """Colour that can be read on the accent colour."""
    return theme.get("accent_fg", "#ffffff" if _lum(theme["accent"]) < 0.6 else "#101010")


def _lum(h):
    r, g, b = rgb(h)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class override_colours:
    """Temporarily apply per-tile colour overrides (bg/fg/dim/accent/...)."""
    MAP = {"bg": "TILE", "fg": "FG", "dim": "DIM", "accent": "ACCENT", "track": "TRACK",
           "green": "GREEN", "yellow": "YELLOW", "red": "RED", "blue": "BLUE"}

    def __init__(self, cfg):
        self.cfg = cfg
        self.saved = {}

    def __enter__(self):
        g = globals()
        for key, name in self.MAP.items():
            if key in self.cfg:
                self.saved[name] = g[name]
                g[name] = rgb(self.cfg[key])
        if self.cfg.get("image") and "fg" not in self.cfg:  # text on photos is always light
            self.saved.setdefault("FG", g["FG"])
            self.saved.setdefault("DIM", g["DIM"])
            g["FG"], g["DIM"] = (1.0, 1.0, 1.0), (0.85, 0.85, 0.85)
        if "bg" in self.cfg:
            self.saved["TILE_PRESSED"] = g["TILE_PRESSED"]
            g["TILE_PRESSED"] = tuple(min(1, c + 0.08) for c in rgb(self.cfg["bg"]))
        return self

    def __exit__(self, *exc):
        globals().update(self.saved)
        return False


def level_colour(pct):
    if pct is None:
        return DIM
    if pct <= 15:
        return RED
    if pct <= 30:
        return YELLOW
    return GREEN


def volume_colour(pct, normal):
    """Above 100 % the signal is amplified and may distort."""
    if pct is None or pct <= 100:
        return normal
    return RED if pct > 130 else YELLOW


def temp_colour(t):
    if t is None:
        return DIM
    return RED if t >= 85 else YELLOW if t >= 70 else DIM
