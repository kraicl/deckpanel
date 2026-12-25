# SPDX-License-Identifier: GPL-3.0-or-later
"""Small helpers for sources and tiles."""
import shlex
import shutil
import subprocess
import sys
import time

from gi.repository import Gio, GLib

DEBUG = "--debug" in sys.argv
DEMO = "--demo" in sys.argv or (sys.argv[1:2] == ["preview"] and "--live" not in sys.argv)  # invented data, no actions


def run(cmd, timeout=2):
    """Output of a command, "" if it fails. Blocks: only for Source.refresh()."""
    if DEMO:
        return ""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def spawn(cmd):
    """Start a program without waiting for it."""
    if DEMO:
        return
    try:
        subprocess.Popen(cmd if isinstance(cmd, list) else shlex.split(cmd),
                         start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("spawn failed:", e, file=sys.stderr)


def listen(cmd):
    """Lines of a program that keeps running and reports events, for a thread of a source.

    Starts it again if it ends; yields None whenever events may have been missed. The program ends together with
    the panel, even if that crashes: otherwise every start would leave one behind.
    """
    if shutil.which("setpriv"):
        cmd = ["setpriv", "--pdeathsig", "TERM", *cmd]
    failed = False
    while True:
        proc = None
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, errors="replace")
            yield from proc.stdout
        except OSError as e:
            if not failed:
                print(f"{cmd[0]} failed:", e, file=sys.stderr)
            failed = True
        finally:
            if proc:
                proc.terminate()
                proc.wait()
                proc.stdout.close()
        yield None
        time.sleep(5)


def open_url(url):
    spawn(["xdg-open", url])


def get_props(bus, service, path, iface):
    return bus.call_sync(service, path, "org.freedesktop.DBus.Properties", "GetAll",
                         GLib.Variant("(s)", (iface,)), GLib.VariantType("(a{sv})"),
                         Gio.DBusCallFlags.NO_AUTO_START, 1000, None).unpack()[0]


def human_bytes(n, per_s=False):
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    n = float(n or 0)
    while n >= 1000 and i < len(units) - 1:
        n /= 1000
        i += 1
    s = f"{n:.0f}" if n >= 100 or i == 0 else f"{n:.1f}"
    return f"{s} {units[i]}" + ("/s" if per_s else "")
