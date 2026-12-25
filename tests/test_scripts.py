# SPDX-License-Identifier: GPL-3.0-or-later
"""install.sh, uninstall.sh and the status line, each in an empty home folder."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        stubs = os.path.join(tmp.name, "stubs")  # leave the running session alone
        os.makedirs(stubs)
        for name in ("systemctl", "qdbus6", "kbuildsycoca6"):
            with open(os.path.join(stubs, name), "w") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(os.path.join(stubs, name), 0o755)
        self.env = {**os.environ, "HOME": self.home, "XDG_CONFIG_HOME": f"{self.home}/.config",
                    "PATH": f"{stubs}:{os.environ['PATH']}"}
        self.dest = f"{self.home}/.local/share/deckpanel"

    def bash(self, script, *args):
        subprocess.run(["bash", script, *args], env=self.env, check=True, capture_output=True, timeout=60)

    def write(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("mine")

    def test_install_update_remove(self):
        own = f"{self.home}/.config/deckpanel/modules/mine/__init__.py"
        self.write(own)
        self.write(f"{self.dest}/deckpanel/modules/removed/__init__.py")
        for _ in range(2):  # the second time is an update
            self.bash(f"{ROOT}/install.sh")
        self.assertFalse(os.path.exists(f"{self.dest}/deckpanel/modules/removed"))
        for path in ("deckpanel.py", "help/index.html", "docs/modules.md", "deckpanel/modules/claude/claude.svg"):
            self.assertTrue(os.path.exists(f"{self.dest}/{path}"), path)
        for folder in (".config/autostart", ".local/share/applications"):
            with open(f"{self.home}/{folder}/deckpanel.desktop") as f:
                entry = f.read()
            self.assertIn(f'"{self.dest}/deckpanel.py"', entry)
            self.assertTrue(os.path.isfile(entry.split("Icon=")[1].split("\n")[0]))
        res = subprocess.run([sys.executable, f"{self.dest}/deckpanel.py", "--help"], capture_output=True, text=True,
                             env=self.env, check=True)
        self.assertIn("new-module", res.stdout)
        self.bash(f"{self.dest}/uninstall.sh")
        self.assertFalse(os.path.exists(self.dest))
        self.assertFalse(os.path.exists(f"{self.home}/.config/autostart/deckpanel.desktop"))
        self.assertTrue(os.path.exists(own))
        self.bash(f"{ROOT}/uninstall.sh", "--purge")
        self.assertFalse(os.path.exists(own))


class StatusLine(unittest.TestCase):
    def test_limits_are_stored_and_merged(self):
        with tempfile.TemporaryDirectory() as home:
            def call(data):
                return subprocess.run([sys.executable, f"{ROOT}/deckpanel/modules/claude/statusline.py"], text=True,
                                      input=json.dumps(data), env={**os.environ, "HOME": home}, check=True,
                                      capture_output=True).stdout

            def limits(percent, reset):
                return {"rate_limits": {"five_hour": {"used_percentage": percent, "resets_at": reset}}}
            cache = f"{home}/.cache/deckpanel/claude.json"
            now = time.time()
            call({})
            self.assertFalse(os.path.exists(cache))
            self.assertIn("40 %", call(limits(40, now + 1000)))
            self.assertIn("40 %", call(limits(30, now + 1000)))  # older report of another session
            self.assertIn("5 %", call(limits(5, now + 19000)))  # new window
            with open(cache) as f:
                self.assertEqual(json.load(f)["five_hour"]["used_percentage"], 5)


if __name__ == "__main__":
    unittest.main()
