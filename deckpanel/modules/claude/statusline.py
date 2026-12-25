#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Claude Code status line: shows the usage limits and stores them for the DeckPanel tile "claude"."""
import json
import os
import sys
import tempfile
import time

CACHE = os.path.expanduser("~/.cache/deckpanel/claude.json")
WINDOWS = (("five_hour", "5 h"), ("seven_day", "week"))


def merge(old, new):
    """Several sessions report in parallel: keep the most recent window and its highest usage."""
    if not old:
        return new
    if abs(new["resets_at"] - old["resets_at"]) > 60:
        return max(old, new, key=lambda w: w["resets_at"])
    return max(old, new, key=lambda w: w["used_percentage"])


def main():
    limits = json.load(sys.stdin).get("rate_limits") or {}
    try:
        with open(CACHE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    found = False
    for key, _label in WINDOWS:
        w = limits.get(key) or {}
        if w.get("used_percentage") is not None and w.get("resets_at"):
            data[key] = merge(data.get(key), {k: w[k] for k in ("used_percentage", "resets_at")})
            found = True
    if found:
        data["updated"] = time.time()
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CACHE))
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, CACHE)
    print("  ·  ".join(f"{label}: {data[key]['used_percentage']:.0f} %" for key, label in WINDOWS
                       if key in data and data[key]["resets_at"] > time.time()))


if __name__ == "__main__":
    main()
