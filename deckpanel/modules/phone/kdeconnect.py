# SPDX-License-Identifier: GPL-3.0-or-later
"""Phones paired through KDE Connect."""
import html
import html.parser
import ipaddress
import sys
import threading

from gi.repository import Gio, GLib

from deckpanel import DEBUG, Source, get_props
from deckpanel.core.util import DEMO

from .call import show_call


class HtmlText(html.parser.HTMLParser):
    """Turns simple notification HTML into plain text and Pango markup.

    Unknown tags stay visible, they may be literal text like "<foo>"."""

    STYLES = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "s": "s", "strike": "s", "del": "s",
              "small": "small", "big": "big", "h1": "b", "h2": "b", "h3": "b"}
    BLOCKS = {"p", "div", "li", "h1", "h2", "h3"}
    IGNORED = {"a", "font", "span", "ul", "ol", "html", "body", "img", "tt", "code"}

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.parts, self.out, self.open = [], [], []
        self.feed(source or "")
        self.close()
        while self.open:
            self.out.append(f"</{self.open.pop()}>")
        self.plain = "".join(self.parts).strip()
        self.markup = "".join(self.out).strip()

    def handle_data(self, data):
        self.parts.append(data)
        self.out.append(GLib.markup_escape_text(data))

    def _newline(self):
        text_so_far = "".join(self.parts)
        if text_so_far and not text_so_far.endswith("\n"):
            self.handle_data("\n")

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.handle_data("\n")
            return
        if tag in self.BLOCKS:
            self._newline()
        if tag == "li":
            self.handle_data("• ")
        if tag in self.STYLES:
            self.open.append(self.STYLES[tag])
            self.out.append(f"<{self.STYLES[tag]}>")
        elif tag not in self.BLOCKS | self.IGNORED:
            self.handle_data(self.get_starttag_text())

    def handle_endtag(self, tag):
        style = self.STYLES.get(tag)
        if style in self.open:
            again = []
            while True:  # Pango needs proper nesting: close inner tags, reopen them after
                top = self.open.pop()
                self.out.append(f"</{top}>")
                if top == style:
                    break
                again.append(top)
            for t in reversed(again):
                self.open.append(t)
                self.out.append(f"<{t}>")
        if tag in self.BLOCKS:
            self._newline()
        elif tag not in self.STYLES and tag not in self.IGNORED and tag != "br":
            self.handle_data(f"</{tag}>")


class PhoneSource(Source):
    """Phones paired through KDE Connect."""

    SERVICE = "org.kde.kdeconnect"
    ROOT = "/modules/kdeconnect"
    IFACE = "org.kde.kdeconnect.device"

    interval = 10

    def __init__(self, app=None):
        super().__init__(app)
        self.phones = []
        self._pending = False
        self._lock = threading.Lock()

    def start(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe(self.SERVICE, None, None, None, None, Gio.DBusSignalFlags.NONE, self._signal)

    def _signal(self, _bus, _sender, path, iface, name, params):
        if name == "callReceived":
            show_call(self.app, *params.unpack())  # event, number, contact
        elif path.startswith(self.ROOT) and not self._pending:
            self._pending = True  # collect bursts of changes
            GLib.timeout_add(500, self._refresh_async)

    def _refresh_async(self):
        self._pending = False

        def work():
            self.refresh()
            self.changed()
        threading.Thread(target=work, daemon=True).start()
        return False

    def demo(self):
        def note(i, app, title, body, icon):
            return {"id": str(i), "app": app, "title": title, "markup": body, "icon": icon, "dismissable": True}
        self.phones = [{"id": "demo", "name": "My phone", "online": True, "charge": 78, "charging": False,
                        "signal": 3, "network": "5G", "wifi": True, "notes": [
                            note(4, "Messages", "Kim", "Online in 10 minutes. Can you start the server already?",
                                 "internet-mail"),
                            note(3, "Calendar", "Raid night, 20:00", "Reminder", "office-calendar"),
                            note(2, "Mail", "Parcel service", "Arriving tomorrow", "mail-message"),
                            note(1, "Weather", "Snow tomorrow", "-2 °C", "weather-snow")]}]

    def refresh(self):
        with self._lock:
            self._refresh()

    @staticmethod
    def _on_wifi(dev):
        """KDE Connect reports only the mobile network, but a phone linked over a private LAN address is on Wi-Fi."""
        def private(addr):
            try:
                return ipaddress.ip_address(addr.split("%")[0]).is_private
            except ValueError:
                return False
        return "LAN" in dev.get("activeProviderNames", []) and any(map(private, dev.get("reachableAddresses", [])))

    def _plugin(self, path, name):
        """Properties of a plugin; {} if it is disabled on the phone."""
        try:
            return get_props(self.bus, self.SERVICE, f"{path}/{name}", f"{self.IFACE}.{name}")
        except GLib.Error:
            return {}

    def _notifications(self, path):
        out = []
        try:
            ids = self.bus.call_sync(self.SERVICE, path + "/notifications", self.IFACE + ".notifications",
                                     "activeNotifications", None, GLib.VariantType("(as)"),
                                     Gio.DBusCallFlags.NO_AUTO_START, 1000, None).unpack()[0]
        except GLib.Error:
            return out
        for i in ids:
            try:
                n = get_props(self.bus, self.SERVICE, f"{path}/notifications/{i}",
                              self.IFACE + ".notifications.notification")
            except GLib.Error:  # just removed
                continue
            out.append({"id": i, "app": n.get("appName", ""), "title": HtmlText(n.get("title", "")).plain,
                        "markup": HtmlText(n.get("text", "") or n.get("ticker", "")).markup, "icon": n.get("iconPath", ""),
                        "dismissable": n.get("dismissable", False)})
        # ids count upwards: newest first
        return sorted(out, key=lambda n: int(n["id"]) if n["id"].isdigit() else 0, reverse=True)

    def _refresh(self):
        phones = []
        try:
            ids = self.bus.call_sync(self.SERVICE, self.ROOT, "org.kde.kdeconnect.daemon", "devices",
                                     GLib.Variant("(bb)", (False, True)), GLib.VariantType("(as)"),
                                     Gio.DBusCallFlags.NO_AUTO_START, 1000, None).unpack()[0]
        except GLib.Error as e:
            if DEBUG:
                print("kdeconnect:", e)
            ids = []
        for i in ids:
            path = f"{self.ROOT}/devices/{i}"
            try:
                d = get_props(self.bus, self.SERVICE, path, self.IFACE)
            except GLib.Error:
                continue
            ph = {"id": i, "name": d.get("name", "Phone"), "online": d.get("isReachable", False),
                  "charge": None, "charging": False, "signal": -1, "network": "",
                  "wifi": False, "notes": []}
            if ph["online"]:
                ph["wifi"] = self._on_wifi(d)
                b = self._plugin(path, "battery")
                if b.get("charge", -1) >= 0:
                    ph["charge"], ph["charging"] = b["charge"], b.get("isCharging", False)
                c = self._plugin(path, "connectivity_report")
                ph["signal"], ph["network"] = c.get("cellularNetworkStrength", -1), c.get("cellularNetworkType", "")
                ph["notes"] = self._notifications(path)
            phones.append(ph)
        self.phones = sorted(phones, key=lambda p: not p["online"])

    def find(self, match=""):
        return next((p for p in self.phones if match.lower() in p["name"].lower()), None)

    def _call(self, phone, plugin, method, args=None, sub="", on_done=None):
        if DEMO:
            return

        def done(bus, res):
            ok = True
            try:
                bus.call_finish(res)
            except GLib.Error as e:
                ok = False
                print(f"kdeconnect {method}:", e, file=sys.stderr)
            if on_done:
                on_done(ok)
        self.bus.call(self.SERVICE, f"{self.ROOT}/devices/{phone['id']}/{plugin}{sub and '/' + sub}",
                      f"{self.IFACE}.{plugin}{'.notification' if sub else ''}", method, args,
                      None, 0, 5000, None, done)

    def ring(self, phone, on_done):
        self._call(phone, "findmyphone", "ring", on_done=on_done)

    def send_clipboard(self, phone, on_done):
        self._call(phone, "clipboard", "sendClipboard", on_done=on_done)

    def send_file(self, phone, path, on_done):
        self._call(phone, "share", "shareUrl", GLib.Variant("(s)", (GLib.filename_to_uri(path),)),
                   on_done=on_done)

    def dismiss(self, phone, note_id):
        self._call(phone, "notifications", "dismiss", sub=note_id)
