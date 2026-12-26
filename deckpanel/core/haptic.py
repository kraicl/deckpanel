# SPDX-License-Identifier: GPL-3.0-or-later
"""Short vibration of the Steam Deck, felt through the trackpads."""
import fcntl
import glob
import os
import struct
import threading

from .util import DEMO

enabled = True  # "vibration" in config.json
_lock = threading.Lock()


def _steam_runs():
    """Opening the controller while nobody uses it would make the kernel switch it over. Steam has it open anyway."""
    try:
        with open(os.path.expanduser("~/.steam/steam.pid")) as f:
            pid = int(f.read())
        with open(f"/proc/{pid}/comm") as f:
            return f.read().strip() == "steam"
    except (OSError, ValueError):
        return False


def _device():
    """The controller part of the Deck among its three HID interfaces."""
    for path in glob.glob("/sys/class/hidraw/*"):
        try:
            with open(path + "/device/uevent") as f:
                lines = f.read().split("\n")
        except OSError:
            continue
        if any(x.endswith("000028DE:00001205") for x in lines) and \
                any(x.startswith("HID_PHYS=") and x.endswith("/input2") for x in lines):
            return "/dev/" + os.path.basename(path)
    return None


def _send(strength):
    if not _lock.acquire(blocking=False):  # still busy with the last one
        return
    try:
        path = _device() if _steam_runs() else None
        if path:
            fd = os.open(path, os.O_RDWR)
            try:
                for pad in (0, 1):  # same command as in the kernel's hid-steam: pad, µs on, µs off, count, gain
                    report = struct.pack("<xBBBHHHB", 0x8F, 8, pad, strength, 0, 1, 0).ljust(65, b"\0")
                    fcntl.ioctl(fd, 0xC0004806 | len(report) << 16, report)  # HIDIOCSFEATURE
            finally:
                os.close(fd)
    except OSError:
        pass  # another device or no permission: simply no vibration
    finally:
        _lock.release()


def tick(strength=0x190):
    """One short tick; does nothing where that isn't possible."""
    if enabled and not DEMO:
        threading.Thread(target=_send, args=(strength,), daemon=True).start()
