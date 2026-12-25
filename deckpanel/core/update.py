# SPDX-License-Identifier: GPL-3.0-or-later
"""Looks for a new release on GitHub and installs it if the user wants that."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request

from gi.repository import GLib, Gtk, Pango

from .. import __version__
from . import config, theme
from .draw import symbol
from .util import DEBUG, DEMO

LATEST = "https://api.github.com/repos/kraicl/deckpanel/releases/latest"  # without drafts and pre-releases
ASSET = "deckpanel.tar.gz"  # made by .github/workflows/release.yml
INSTALLED = os.path.expanduser("~/.local/share/deckpanel")
WORK_DIR = os.path.expanduser("~/.cache/deckpanel/update")
MAX_BYTES = 50_000_000


class UpdateError(Exception):
    """With a message for the user."""


def number(version):
    """"v1.2.3" -> (1, 2, 3); None for anything else."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    return m and tuple(map(int, m.groups()))


def is_installed():
    """False in a clone of the repository, which is updated with git."""
    return os.path.realpath(config.ROOT) == os.path.realpath(INSTALLED)


def _open(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "DeckPanel"}), timeout=20)


def find():
    """{"version", "notes", "url", "sha256"} of a newer release, otherwise None."""
    try:
        with _open(LATEST) as r:
            release = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # nothing released yet
            return None
        raise UpdateError(f"GitHub answers with error {e.code}") from e
    except (OSError, ValueError) as e:
        raise UpdateError("GitHub can't be reached") from e
    new = number(release.get("tag_name"))
    asset = next((a for a in release.get("assets", []) if a["name"] == ASSET), None)
    if not new or not asset or new <= number(__version__):
        return None
    digest = asset.get("digest") or ""
    return {"version": ".".join(map(str, new)), "notes": (release.get("body") or "").strip(),
            "url": asset["browser_download_url"], "sha256": digest.removeprefix("sha256:")}


def download(release):
    """Fetch and check the release; returns the folder with its files."""
    shutil.rmtree(WORK_DIR, ignore_errors=True)
    files = os.path.join(WORK_DIR, "files")
    try:
        os.makedirs(files)
        with _open(release["url"]) as r:
            data = r.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != release["sha256"]:
            raise UpdateError("The download is damaged")
        archive = os.path.join(WORK_DIR, ASSET)
        with open(archive, "wb") as f:
            f.write(data)
        with tarfile.open(archive) as tar:
            tar.extractall(files, filter="data")  # nothing outside of the folder
    except (OSError, tarfile.TarError) as e:
        raise UpdateError("The download failed") from e
    root = os.path.join(files, "deckpanel")  # the archive holds one folder of this name
    if not os.path.isfile(os.path.join(root, "install.sh")):
        raise UpdateError("The download is incomplete")
    return root


def install(root):
    """Run the installer of the downloaded version. It ends this panel, so it must not be a part of it."""
    script = 'bash "$1/install.sh"; code=$?; rm -rf "$2"; exit $code'
    try:
        res = subprocess.run(["systemd-run", "--user", "--collect", "--wait", "--quiet", "--unit=deckpanel-update",
                              "bash", "-c", script, "update", root, WORK_DIR], stdin=subprocess.DEVNULL)
    except OSError as e:
        raise UpdateError("The installer can't be started") from e
    if res.returncode:
        raise UpdateError("The installer failed, see: journalctl --user -u deckpanel-update")


class Updater:
    """Asks once a day and shows a button at the top if there is something new."""

    FIRST = 20  # seconds after the start
    EVERY = 24 * 3600

    def __init__(self, app):
        self.app = app
        self.release = self.button = self.view = None
        self._next = 0
        self._busy = False
        if is_installed() and not app.offscreen and not DEMO:
            GLib.timeout_add_seconds(self.FIRST, lambda: self.check() and False)
            GLib.timeout_add_seconds(3600, self.check)  # the timer stands still while the Deck sleeps

    def check(self):
        if self._busy or time.time() < self._next or not self.app.cfg.get("update_check", True):
            return True

        def done(release, error):
            if error:
                if DEBUG:
                    print("update check:", error, file=sys.stderr)
                return  # again in an hour
            self._next = time.time() + self.EVERY
            self.release = release
            self.show_button()
        self._in_background(find, done)
        return True

    def _in_background(self, job, done):
        self._busy = True

        def finish(result, error):
            self._busy = False
            done(result, error)
            return False

        def work():
            result = error = None
            try:
                result = job()
            except Exception as e:
                error = e
            GLib.idle_add(finish, result, error)
        self.app._worker.add(work)

    def make_button(self):
        self.button = Gtk.Button(can_focus=False)
        self.button.add(symbol("download", theme.rgb(theme.on_accent(theme.THEME))))
        for name in ("tab", "icon", "active"):
            self.button.get_style_context().add_class(name)
        self.button.connect("clicked", lambda _b: self.open())
        self.button.get_child().show()
        self.button.set_no_show_all(True)
        self.show_button()
        return self.button

    def show_button(self):
        if self.button:
            self.button.set_visible(bool(self.release))

    def open(self):
        """What is new, and the question whether to install it."""
        gap = theme.THEME.get("gap", 14)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=gap)

        def label(text, css):
            w = Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
            w.get_style_context().add_class(css)
            return w

        def button(text, action):
            b = Gtk.Button(label=text, can_focus=False)
            b.get_style_context().add_class("tab")
            b.connect("clicked", lambda _b: action())
            head.pack_end(b, False, False, 0)
            return b
        head = Gtk.Box(spacing=10)
        head.pack_start(label(f"DeckPanel {self.release['version']}", "field"), False, False, 0)
        install_btn = button("Install", self.start)
        install_btn.get_style_context().add_class("active")
        later = button("Later", self.app.close_notice)
        box.pack_start(head, False, False, 0)
        status = label(f"You have {__version__}. Your layout and your own modules stay.", "status")
        box.pack_start(status, False, False, 0)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(label(re.sub(r"(?m)^[-*] ", "• ", self.release["notes"]), "notes"))
        scroll.get_child().set_valign(Gtk.Align.START)
        box.pack_start(scroll, True, True, 0)
        box.show_all()
        self.view = status, (install_btn, later)
        self.app.show_notice(box, 300)

    def start(self):
        if self._busy:
            return
        status, buttons = self.view
        gone = []
        status.connect("destroy", gone.append)

        def say(text, busy):
            if not gone:
                status.set_text(text)
                for b in buttons:
                    b.set_sensitive(not busy)
            return False

        def job():
            root = download(self.release)
            GLib.idle_add(say, "Installing … the panel restarts in a moment.", True)
            install(root)

        def done(_result, error):  # after a success the panel has already been replaced
            if error:
                print("update:", error, file=sys.stderr)
                say(f"{error}." if isinstance(error, UpdateError) else "The update failed.", False)
        say("Downloading …", True)
        self._in_background(job, done)


def command(args):
    """deckpanel.py update [--check]"""
    if not is_installed():
        sys.exit("This is not the installed DeckPanel. Update a clone with: git pull")
    try:
        release = find()
        if not release:
            print(f"DeckPanel {__version__} is up to date.")
            return
        print(f"DeckPanel {release['version']} is available, you have {__version__}.\n\n{release['notes']}\n")
        if "--check" not in args:
            install(download(release))
            print("Installed.")
    except UpdateError as e:
        sys.exit(f"{e}.")
