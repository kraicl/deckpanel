# SPDX-License-Identifier: GPL-3.0-or-later
"""Load, temperatures, fan, network and disk space."""
import os
import time

from deckpanel import Source, StatTile, Tile, human_bytes, ring, sparkline, text, theme
from deckpanel.core.draw import HISTORY
from deckpanel.core.theme import rgb, temp_colour


def hwmon(name):
    base = "/sys/class/hwmon"
    try:
        for h in os.listdir(base):
            with open(f"{base}/{h}/name") as f:
                if f.read().strip() == name:
                    return f"{base}/{h}"
    except OSError:
        pass
    return None


def read_num(path, div=1.0):
    try:
        with open(path) as f:
            return int(f.read().strip()) / div
    except (OSError, ValueError, TypeError):
        return None


class SystemStats(Source):
    """CPU, GPU, RAM, fan, network and disks with their recent history."""

    def __init__(self, app=None):
        super().__init__(app)
        self.cpu = self.cpu_temp = self.gpu = self.gpu_temp = self.gpu_power = None
        self.fan = self.nvme_temp = None
        self.ram_used = self.ram_total = None
        self.rx = self.tx = 0.0
        self.disk = {}
        self.hist = {k: [] for k in ("cpu", "gpu", "ram", "rx", "tx")}
        self._cpu_prev = None
        self._net_prev = None
        self.mon = {n: hwmon(n) for n in ("k10temp", "amdgpu", "steamdeck_hwmon", "nvme")}

    def _push(self, key, val):
        if val is None:
            return
        h = self.hist[key]
        h.append(val)
        del h[:-HISTORY]

    def refresh(self):
        # CPU
        try:
            with open("/proc/stat") as f:
                vals = [int(v) for v in f.readline().split()[1:]]
            idle, total = vals[3] + vals[4], sum(vals)
            if self._cpu_prev:
                di, dt = idle - self._cpu_prev[0], total - self._cpu_prev[1]
                self.cpu = max(0.0, 100.0 * (1 - di / dt)) if dt else 0.0
            self._cpu_prev = (idle, total)
        except (OSError, ValueError):
            pass
        m = self.mon
        self.cpu_temp = read_num(f"{m['k10temp']}/temp1_input", 1000) if m["k10temp"] else None
        if m["amdgpu"]:
            self.gpu_temp = read_num(f"{m['amdgpu']}/temp1_input", 1000)
            self.gpu_power = read_num(f"{m['amdgpu']}/power1_average", 1e6)
            self.gpu = read_num(f"{m['amdgpu']}/device/gpu_busy_percent")
        self.fan = read_num(f"{m['steamdeck_hwmon']}/fan1_input") if m["steamdeck_hwmon"] else None
        self.nvme_temp = read_num(f"{m['nvme']}/temp1_input", 1000) if m["nvme"] else None
        # RAM
        try:
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    info[k] = int(v.split()[0]) * 1024
            self.ram_total = info["MemTotal"]
            self.ram_used = info["MemTotal"] - info["MemAvailable"]
        except (OSError, KeyError, ValueError):
            pass
        # network
        try:
            rx = tx = 0
            with open("/proc/net/dev") as f:
                for line in f.readlines()[2:]:
                    iface, data = line.split(":", 1)
                    if iface.strip() == "lo":
                        continue
                    cols = data.split()
                    rx += int(cols[0])
                    tx += int(cols[8])
            now = time.monotonic()
            if self._net_prev:
                dt = now - self._net_prev[2]
                if dt > 0:
                    self.rx = max(0.0, (rx - self._net_prev[0]) / dt)
                    self.tx = max(0.0, (tx - self._net_prev[1]) / dt)
            self._net_prev = (rx, tx, now)
        except (OSError, ValueError, IndexError):
            pass
        for p in self.wanted("path"):
            try:
                st = os.statvfs(p)
                self.disk[p] = (st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize)
            except OSError:
                pass
        self._push("cpu", self.cpu)
        self._push("gpu", self.gpu)
        if self.ram_total:
            self._push("ram", 100.0 * self.ram_used / self.ram_total)
        self._push("rx", self.rx)
        self._push("tx", self.tx)

    def demo(self):
        self.cpu, self.cpu_temp, self.gpu, self.gpu_temp, self.gpu_power = 34, 61, 72, 66, 11.4
        self.fan, self.nvme_temp = 3900, 44
        self.ram_total, self.ram_used = 15.5e9, 8.2e9
        self.rx, self.tx, self.disk = 8.4e6, 6.2e5, {"/home": (1.0e12, 3.8e11)}

        def wave(base, height, k):
            return [base + height * abs(((i * k) % 23) / 11.5 - 1) for i in range(HISTORY)]
        self.hist = {"cpu": wave(18, 34, 3), "gpu": wave(48, 36, 2), "ram": wave(50, 5, 1),
                     "rx": wave(2e6, 8e6, 3), "tx": wave(2e5, 6e5, 5)}


class CpuTile(StatTile):
    type = "cpu"
    name = "CPU"
    group = "System"
    description = "CPU load over time, with temperature"
    source = SystemStats

    def paint(self, cr, W, H):
        s = self.data
        val = f"{s.cpu:.0f}%" if s.cpu is not None else "–"
        sub = f"{s.cpu_temp:.0f} °C" if s.cpu_temp is not None else ""
        self.stat(cr, W, H, "cpu", self.label, val, sub,
                  s.hist["cpu"], theme.BLUE, sub_colour=temp_colour(s.cpu_temp))


class GpuTile(StatTile):
    type = "gpu"
    name = "GPU / APU"
    group = "System"
    description = "GPU load over time, with temperature and power"
    source = SystemStats

    def paint(self, cr, W, H):
        s = self.data
        val = f"{s.gpu:.0f}%" if s.gpu is not None else "–"
        parts = []
        if s.gpu_temp is not None:
            parts.append(f"{s.gpu_temp:.0f} °C")
        if s.gpu_power is not None:
            parts.append(f"{s.gpu_power:.1f} W")
        self.stat(cr, W, H, "gpu", self.label, val,
                  "  ·  ".join(parts), s.hist["gpu"], theme.BLURPLE, sub_colour=temp_colour(s.gpu_temp))


class RamTile(StatTile):
    type = "ram"
    name = "RAM"
    group = "System"
    description = "Memory in use over time"
    source = SystemStats

    def paint(self, cr, W, H):
        s = self.data
        if s.ram_total:
            pct = 100 * s.ram_used / s.ram_total
            val = f"{pct:.0f}%"
            sub = f"{s.ram_used / 2**30:.1f} / {s.ram_total / 2**30:.1f} GB"
        else:
            val, sub = "–", ""
        self.stat(cr, W, H, "memory", self.label, val, sub,
                  s.hist["ram"], theme.GREEN)


class FanTile(Tile):
    type = "fan"
    name = "Fan"
    group = "System"
    description = "Fan speed as a ring (`max` = rpm for 100 %)"
    source = SystemStats
    options = {"max": 7300}

    def paint(self, cr, W, H):
        rpm = self.data.fan
        self.header(cr, W, "fan")
        pct = 100 * rpm / self.option("max") if rpm is not None else None
        colour = rgb(self.cfg["accent"]) if "accent" in self.cfg else \
            theme.RED if pct and pct > 85 else theme.YELLOW if pct and pct > 60 else theme.GREEN
        cx, cy, r = W / 2, H / 2 + 18, min(W, H) * 0.29
        ring(cr, cx, cy, r, pct, colour, width=max(8, r * 0.16))
        text(cr, f"{rpm:.0f}" if rpm is not None else "–", cx, cy + 6, r * 0.5, theme.FG, bold=True)
        text(cr, "rpm", cx, cy + 28, 15, theme.DIM)


class NetTile(Tile):
    type = "net"
    name = "Network"
    group = "System"
    description = "Download and upload over time"
    source = SystemStats

    def paint(self, cr, W, H):
        s = self.data
        self.header(cr, W, "network")
        vmax = max(s.hist["rx"] + s.hist["tx"] + [100_000])
        sparkline(cr, 14, H * 0.4, W - 28, H * 0.47, s.hist["rx"], theme.GREEN, vmax)
        sparkline(cr, 14, H * 0.4, W - 28, H * 0.47, s.hist["tx"], theme.BLUE, vmax)
        size = min(30, W * 0.068)
        text(cr, "↓ " + human_bytes(s.rx, True), W * 0.27, H * 0.4, size, theme.GREEN, bold=True, max_w=W * 0.45)
        text(cr, "↑ " + human_bytes(s.tx, True), W * 0.74, H * 0.4, size, theme.BLUE, bold=True, max_w=W * 0.45)


class DiskTile(Tile):
    type = "disk"
    name = "SSD"
    group = "System"
    description = "Free space (`path`) and SSD temperature"
    source = SystemStats
    options = {"path": "/home"}

    def paint(self, cr, W, H):
        s = self.data
        path = self.option("path")
        self.header(cr, W, "ssd")
        total, free = s.disk.get(path, (0, 0))
        pct = 100 * (total - free) / total if total else None
        cx, cy, r = W / 2, H / 2 + 14, min(W, H) * 0.25
        ring(cr, cx, cy, r, pct, theme.RED if pct and pct > 90 else theme.BLUE, width=max(8, r * 0.16))
        text(cr, human_bytes(free), cx, cy + 4, r * 0.36, theme.FG, bold=True)
        text(cr, "free", cx, cy + 26, 15, theme.DIM)
        sub = f"{s.nvme_temp:.0f} °C" if s.nvme_temp is not None else ""
        text(cr, sub, cx, H - 14, 17, temp_colour(s.nvme_temp))
