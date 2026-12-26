# SPDX-License-Identifier: GPL-3.0-or-later
"""What Steam is downloading. Steam writes each step to a log; between two steps the network traffic is counted."""
import os
import re
import time

from deckpanel import Source, Tile, human_bytes, level_bar, spawn, text, theme
from deckpanel.core.haptic import steam_runs
from deckpanel.modules import apps

STEP = re.compile(r"\[(.{19})\] (?:AppID (\d+) (?:update started : download (\d+)/(\d+)|state changed : (.*))"
                  r"|(Client version))")


def received():
    """Bytes that came in through the network adapters (not those of virtual ones a second time)."""
    total = 0
    with open("/proc/net/dev") as f:
        for line in f.readlines()[2:]:
            name, values = line.split(":", 1)
            if os.path.exists(f"/sys/class/net/{name.strip()}/device"):
                total += int(values.split()[0])
    return total


class Downloads(Source):
    FIRST = 500_000  # bytes of the log to read at the start
    REMEMBER = 1800  # seconds to show what is finished

    def __init__(self, app=None):
        super().__init__(app)
        self.apps = {}  # Steam app id -> {"state", "done", "total"}
        self.current = None  # the one to show: {"name", "state", "done", "total"}
        self.waiting = 0  # number of the others
        self.finished = None  # (name, when)
        self.speed = 0  # bytes per second
        self._log = (None, 0)  # (inode, position)
        self._before = None  # (bytes received, when)
        self._names = {}

    def _manifest(self, appid):
        for lib in apps.steam_libraries():
            try:
                with open(f"{lib}/steamapps/appmanifest_{appid}.acf", errors="ignore") as f:
                    return dict(re.findall(r'^\s*"(name|StateFlags|BytesDownloaded|BytesToDownload)"\s+"([^"]*)"',
                                           f.read(), re.M))
            except OSError:
                continue
        return {}

    def _name(self, appid):
        if appid not in self._names:
            name = self._manifest(appid).get("name")
            if not name:
                return f"App {appid}"
            self._names[appid] = name
        return self._names[appid]

    def _new_lines(self):
        path = f"{apps.STEAM_ROOT}/logs/content_log.txt"
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            inode, pos = self._log
            if inode != st.st_ino or pos > st.st_size:  # Steam has begun a new one
                pos = max(0, st.st_size - self.FIRST) if inode is None else 0
            f.seek(pos)
            data = f.read()
        whole = data.rfind(b"\n") + 1  # the last line may be incomplete
        self._log = st.st_ino, pos + whole
        return data[:whole].decode(errors="ignore").splitlines()

    def _follow(self, line):
        m = STEP.match(line)
        if not m:
            return
        when, appid, done, total, state, start = m.groups()
        if start:  # Steam was started: whatever it did before is over
            self.apps.clear()
        elif total:
            self.apps.setdefault(appid, {"state": "loading"}).update(done=int(done), total=int(total))
        elif state is not None:
            flags = {s.strip() for s in state.split(",")}
            old = self.apps.get(appid, {"done": 0, "total": 0})
            if "Update Running" in flags:
                new = "loading" if "Update Required" in flags else "installing"
            elif "Update Queued" in flags:
                # "Fully Installed, Update Queued" alone comes right after an update
                new = "paused" if "Update Started" in flags else "waiting" if "Update Required" in flags else None
            else:
                new = None
            if new:
                self.apps[appid] = {**old, "state": new}
            elif self.apps.pop(appid, None) and old["total"] and "Update Required" not in flags \
                    and "Fully Installed" in flags:
                try:
                    self.finished = self._name(appid), time.mktime(time.strptime(when, "%Y-%m-%d %H:%M:%S"))
                except ValueError:
                    pass

    def refresh(self):
        if not steam_runs():
            self.apps.clear()
            self.current, self.waiting, self._before = None, 0, None
            return
        for line in self._new_lines():
            self._follow(line)
        order = [i for state in ("loading", "installing", "paused", "waiting")
                 for i, a in self.apps.items() if a["state"] == state]
        now, bytes_in = time.monotonic(), received()
        if self._before and now > self._before[1]:
            rate = max(0, bytes_in - self._before[0]) / (now - self._before[1])
            self.speed = rate if not self.speed else 0.7 * self.speed + 0.3 * rate
        if not order:
            self.current, self.waiting, self._before, self.speed = None, 0, None, 0
            return
        first = self.apps[order[0]]
        if first["state"] == "loading" and first["total"]:
            if self._before:
                first["done"] += max(0, bytes_in - self._before[0])
            manifest = self._manifest(order[0])
            if manifest.get("BytesToDownload") == str(first["total"]):
                first["done"] = max(first["done"], int(manifest.get("BytesDownloaded") or 0))
            first["done"] = min(first["done"], int(first["total"] * 0.99))  # Steam says when it is complete
        self._before = bytes_in, now
        self.current = {"name": self._name(order[0]), **first}
        self.waiting = len(order) - 1

    def demo(self):
        self.current = {"name": "Orbit Runner", "state": "loading", "done": 7_400_000_000, "total": 11_900_000_000}
        self.waiting, self.speed = 2, 38_000_000


class DownloadTile(Tile):
    type = "downloads"
    name = "Downloads"
    group = "Steam"
    description = "What Steam is downloading, with speed and remaining time (both estimated); tap to open the list"
    source = Downloads
    presets = [{"w": 2}]

    @staticmethod
    def remaining(seconds):
        mins = max(1, round(seconds / 60))
        return f"{mins // 60} h {mins % 60} min left" if mins >= 60 else f"{mins} min left"

    def paint(self, cr, W, H):
        d = self.data
        self.header(cr, W, "folder-download")
        now = d.current
        if not now:
            done = d.finished if d.finished and time.time() - d.finished[1] < d.REMEMBER else None
            text(cr, "Finished" if done else "Nothing to do", W / 2, H / 2 + 24, 28, theme.GREEN if done else theme.DIM,
                 bold=True, max_w=W - 24)
            text(cr, done[0] if done else "", W / 2, H - 22, 18, theme.DIM, max_w=W - 24)
            return
        text(cr, now["name"], 24, H / 2 - 8, 24, theme.FG, bold=True, align="left", max_w=W - 48)
        loading = now["state"] == "loading"
        pct = 100 * now["done"] / now["total"] if now["total"] else 0
        colour = theme.BLUE if loading else theme.GREEN if now["state"] == "installing" else theme.DIM
        level_bar(cr, 24, H / 2 + 12, W - 48, 12, 100 if now["state"] == "installing" else pct, colour)
        wide = W > 450
        if loading and now["total"]:
            left = f"{pct:.0f} %"
            if wide:
                left += f"  of {human_bytes(now['total'])}"
            right = self.remaining((now["total"] - now["done"]) / d.speed) if d.speed > 100_000 else ""
        else:
            left, right = {"loading": "Preparing", "installing": "Installing", "paused": "Paused",
                           "waiting": "Waiting"}[now["state"]], f"{pct:.0f} %" if now["state"] == "paused" else ""
        text(cr, left, 24, H / 2 + 54, 19, theme.FG, align="left", max_w=W * 0.5)
        text(cr, right, W - 24, H / 2 + 54, 19, theme.DIM, align="right", max_w=W * 0.5 - 30)
        more = f"{d.waiting} more waiting" if d.waiting else ""
        speed = human_bytes(d.speed, True) if loading and now["total"] else ""
        text(cr, speed, 24, H - 18, 17, theme.DIM, align="left", max_w=W / 2)
        text(cr, more if wide else f"+ {d.waiting}" if d.waiting else "", W - 24, H - 18, 17, theme.DIM, align="right")

    def on_tap(self, fx):
        spawn(["steam", "steam://open/downloads"])
