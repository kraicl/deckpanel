# SPDX-License-Identifier: GPL-3.0-or-later
"""Shows what a script prints, for own tiles without any Python."""
import json
import os
import shlex
import subprocess
import threading
import time

from deckpanel import Source, Tile, level_bar, theme

COLOURS = {"red": "RED", "yellow": "YELLOW", "green": "GREEN", "blue": "BLUE", "dim": "DIM", "accent": "ACCENT"}


def parse(output):
    """A JSON object, or simply text: first line = value, second line = text below."""
    output = output.strip()
    if output.startswith("{"):
        return json.loads(output)
    lines = output.splitlines() + ["", ""]
    return {"value": lines[0], "text": lines[1]}


class Scripts(Source):
    """Runs every script at its own interval, each in its own thread."""

    TIMEOUT = 30

    def __init__(self, app=None):
        super().__init__(app)
        self.results = {}  # command -> dict
        self._due = {}  # command -> time.monotonic() of the next run
        self._running = set()

    def demo(self):
        self.results = {"": {"value": "21.5 °C", "text": "Living room", "color": "green", "percent": 60}}

    def refresh(self):
        intervals = {}
        for t in self.tiles:
            cmd = t.option("script")
            if cmd:
                intervals[cmd] = min(intervals.get(cmd, 86400), max(1, t.option("interval")))
        now = time.monotonic()
        for cmd, interval in intervals.items():
            if cmd not in self._running and now >= self._due.get(cmd, 0):
                self._due[cmd] = now + interval
                self._running.add(cmd)
                threading.Thread(target=self._run, args=(cmd,), daemon=True).start()

    def _run(self, cmd):
        try:
            parts = [os.path.expanduser(p) for p in shlex.split(cmd)]
            res = subprocess.run(parts, capture_output=True, text=True, timeout=self.TIMEOUT)
            if res.returncode:
                raise RuntimeError((res.stderr.strip().splitlines() or [f"exit code {res.returncode}"])[-1])
            self.results[cmd] = parse(res.stdout)
        except Exception as e:
            self.results[cmd] = {"value": "Failed", "text": str(e) or type(e).__name__, "color": "red"}
        finally:
            self._running.discard(cmd)
            self.changed()


class ScriptTile(Tile):
    type = "script"
    name = "Script"
    group = "Shortcuts"
    description = ("Output of your own `script`, run every `interval` seconds, see [docs/modules.md]"
                   "(docs/modules.md#without-python-the-script-tile). `command` is started by a tap")
    source = Scripts
    options = {"script": "", "interval": 30, "command": ""}

    def paint(self, cr, W, H):
        self.header(cr, W, "utilities-terminal")
        res = self.data.results.get(self.option("script"))
        if not res:
            self.big_value(cr, W, H, "…" if self.option("script") else "–",
                           "" if self.option("script") else "set “script” in config.json")
            return
        colour = getattr(theme, COLOURS.get(res.get("color"), "FG"))
        self.big_value(cr, W, H, str(res.get("value", "")), str(res.get("text", "")), colour)
        if isinstance(res.get("percent"), (int, float)):
            level_bar(cr, 24, H / 2 + 46, W - 48, 10, res["percent"], colour)
