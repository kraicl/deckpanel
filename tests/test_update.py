# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding, downloading and offering a new release, with a small web server instead of GitHub."""
import hashlib
import http.server
import io
import json
import os
import re
import tarfile
import tempfile
import threading
import unittest
from unittest import mock

from common import ROOT, Silence, panel_with, wait_for
from deckpanel import __version__
from deckpanel.core import update


def archive(*names):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name in names:
            info = tarfile.TarInfo(name)
            info.size = 4
            tar.addfile(info, io.BytesIO(b"true"))
    return out.getvalue()


class Update(unittest.TestCase):
    def setUp(self):
        self.pages = {}
        pages = self.pages

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path in pages else 404)
                self.end_headers()
                self.wfile.write(pages.get(self.path, b""))

            def log_message(self, *_args):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("LATEST", self.url + "/latest"), ("WORK_DIR", tmp.name + "/update")):
            patch = mock.patch.object(update, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def release(self, tag="v99.0.0", data=None, digest=None):
        data = archive("deckpanel/install.sh") if data is None else data
        self.pages["/file"] = data
        digest = digest or hashlib.sha256(data).hexdigest()
        self.pages["/latest"] = json.dumps({"tag_name": tag, "body": "- faster\n", "assets": [
            {"name": update.ASSET, "browser_download_url": self.url + "/file", "digest": "sha256:" + digest}]}).encode()

    def test_only_newer_releases_count(self):
        self.assertIsNone(update.find())  # 404: nothing released yet
        for tag, found in (("v99.0.0", True), ("v" + __version__, False), ("v0.0.1", False), ("nightly", False)):
            self.release(tag)
            self.assertEqual(bool(update.find()), found, tag)
        self.assertLess(update.number("0.9.0"), update.number("v0.10.0"))
        self.pages["/latest"] = b"<html>"
        with self.assertRaises(update.UpdateError):
            update.find()

    def test_download(self):
        self.release()
        root = update.download(update.find())
        self.assertTrue(os.path.isfile(f"{root}/install.sh"))

    def test_bad_downloads_are_refused(self):
        for case in ({"digest": "0" * 64}, {"data": b"no archive"}, {"data": archive("deckpanel/README.md")},
                     {"data": archive("deckpanel/install.sh", "../../evil")}):
            with self.subTest(case):
                self.release(**case)
                with self.assertRaises(update.UpdateError):
                    update.download(update.find())
        self.assertFalse(os.path.exists(os.path.join(update.WORK_DIR, "..", "evil")))

    def test_button_leads_to_the_installer(self):
        self.release()
        panel = panel_with([{"type": "clock"}])
        up = panel.updater
        self.assertFalse(up.button.get_visible())
        up.check()
        self.assertTrue(wait_for(up.button.get_visible))
        panel._build_ui()  # e.g. another theme
        self.assertTrue(up.button.get_visible())
        up.button.clicked()
        self.assertEqual(panel.stack.get_visible_child_name(), "notice")
        status, buttons = up.view
        with mock.patch.object(update, "install", side_effect=update.UpdateError("It failed")) as install, Silence():
            buttons[0].clicked()
            self.assertFalse(buttons[0].get_sensitive())
            self.assertTrue(wait_for(lambda: status.get_text() == "It failed."))
        self.assertTrue(install.call_args[0][0].startswith(update.WORK_DIR))
        self.assertTrue(buttons[0].get_sensitive())
        buttons[1].clicked()
        self.assertIsNone(panel.notice)

    def test_check_can_be_turned_off(self):
        self.release()
        panel = panel_with([])
        panel.cfg["update_check"] = False
        panel.updater.check()
        self.assertFalse(panel.updater._busy)

    def test_changelog_has_this_version(self):
        with open(os.path.join(ROOT, "CHANGELOG.md")) as f:
            self.assertRegex(f.read(), rf"(?m)^## {re.escape(__version__)}$")


if __name__ == "__main__":
    unittest.main()
