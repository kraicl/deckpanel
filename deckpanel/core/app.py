# SPDX-License-Identifier: GPL-3.0-or-later
"""The window: pages, tabs, refreshing the data, placement on the Deck's screen."""
import fcntl
import os
import sys
import time
import traceback

from gi.repository import Gdk, Gio, GLib, Gtk

from . import config, theme
from .config import arrange
from .draw import symbol
from .editor import Editor, Keyboard, Picker, PickerItem
from .loader import load_modules, make_tile
from .theme import PRESETS, apply_theme, resolve_theme, theme_css
from .update import Updater
from .util import DEMO, open_url
from .worker import Worker


class DeckPanel:
    def __init__(self):
        GLib.set_prgname("deckpanel")
        GLib.set_application_name("DeckPanel")
        self.cfg = self._load_config()
        load_modules()
        self._sources = {}
        self._worker = Worker()
        self._waiting = set()  # sources of the current round that haven't answered yet
        self.editor = self.picker = None
        self.notice = self._notice_timer = None
        self._refresh_pending = None
        self._refresh_late = False
        self._quit_armed = 0
        self.offscreen = sys.argv[1:2] in (["preview"], ["benchmark"]) or any(a.startswith("--render=") for a in sys.argv)

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.win = Gtk.OffscreenWindow() if self.offscreen else Gtk.Window(title="DeckPanel")
        self.win.connect("destroy", Gtk.main_quit)
        self.win.connect("key-press-event", self._key)
        self.win.set_default_size(1280, 800)
        if self.offscreen:
            self.win.set_size_request(1280, 800)
        self.page = 0
        self.updater = Updater(self)
        self._build_ui()
        self._watch_config()

        self.refresh()
        GLib.timeout_add_seconds(self.cfg.get("refresh_seconds", 2), self.refresh)
        start = self.cfg.get("start_page", 0)
        for arg in sys.argv:
            if arg.startswith("--page="):
                start = int(arg.split("=", 1)[1])
        self.show_page(start)
        self._place()
        screen = Gdk.Screen.get_default()
        screen.connect("monitors-changed", self._monitors_changed)

    def _build_ui(self):
        old = self.win.get_child()
        if old:
            self.close_notice()
            self.picker = None
            self.win.remove(old)
            old.destroy()
        look = resolve_theme(self.cfg.get("theme"))
        apply_theme(look)
        try:
            self.css.load_from_data(theme_css(look))
        except Exception as e:
            print("theme css:", e, file=sys.stderr)
        pages = self.cfg.get("pages") or [{"name": "Panel", "tiles": self.cfg.get("tiles", [])}]
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                               transition_duration=0 if self.offscreen else self.SLIDE_MS)
        self.stack.connect("notify::transition-running", self._slide_changed)
        if self.editor:
            pages = self.editor.pages
            self.page = min(self.page, len(pages) - 1)
            self.stack.add_named(self.editor.build(), "edit")
        self.page_tiles = []
        self.tabs = []
        tabbar = Gtk.Box(spacing=round(10 * theme.THEME.get("tab_size", 1.4)))
        tabbar.get_style_context().add_class("tabbar")
        tab_row = Gtk.Box(spacing=tabbar.get_spacing())
        for i, page in enumerate(pages):
            if not self.editor:
                grid, tiles = self._build_grid(page.get("tiles", []))
                self.stack.add_named(grid, str(i))
                self.page_tiles.append(tiles)
            btn = Gtk.Button(label=page.get("name", f"Page {i + 1}"), can_focus=False)
            btn.get_style_context().add_class("tab")
            btn.connect("clicked", lambda _b, idx=i: self._tab_clicked(idx))
            tab_row.pack_start(btn, False, False, 0)
            self.tabs.append(btn)
        # many pages: the tabs scroll instead of pushing the buttons off the screen
        self.tab_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                             vscrollbar_policy=Gtk.PolicyType.NEVER)
        self.tab_scroll.add(tab_row)
        tabbar.pack_start(self.tab_scroll, True, True, 0)

        def button(label, action):
            b = Gtk.Button(label=label, can_focus=False)
            b.get_style_context().add_class("tab")
            b.connect("clicked", action)
            tabbar.pack_end(b, False, False, 0)
            return b
        if self.editor:
            button("Done", lambda _b: self.stop_editing(True)).get_style_context().add_class("active")
            button("Cancel", lambda _b: self.stop_editing(False))
            button("+", lambda _b: self.editor.new_page()).get_style_context().add_class("icon")
        else:
            self.quit_btn = button("✕", self._quit_clicked)
            self.quit_btn.get_style_context().add_class("icon")
            edit_btn = button(None, lambda _b: self.start_editing())
            edit_btn.get_style_context().add_class("icon")
            edit_btn.add(symbol(["document-edit", "edit"], theme.DIM))
            button("?", self._help_clicked).get_style_context().add_class("icon")
            tabbar.pack_end(self.updater.make_button(), False, False, 0)
        if self.cfg.get("theme_button", True) and not self.editor:
            theme_btn = Gtk.Button(can_focus=False)
            content = Gtk.Box(spacing=10)
            content.pack_start(symbol(["palette", "color-management"], theme.DIM), False, False, 0)
            if len(pages) <= 5:  # otherwise the tabs need the space
                content.pack_start(Gtk.Label(label=look["name"]), False, False, 0)
            else:
                theme_btn.get_style_context().add_class("icon")
            theme_btn.add(content)
            theme_btn.get_style_context().add_class("tab")
            theme_btn.connect("clicked", lambda _b: self.cycle_theme())
            tabbar.pack_end(theme_btn, False, False, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(tabbar, False, False, 0)
        box.pack_start(self.stack, True, True, 0)
        if self.editor:
            self.toolbar = self.editor.build_toolbar()
            box.pack_start(self.toolbar, False, False, 0)
        self.win.add(box)
        box.show_all()
        if self.tabs:
            self.show_page(min(self.page, len(self.tabs) - 1))
        GLib.timeout_add(1200, self._warm_up)

    # -- edit mode
    def start_editing(self):
        if self.config_problem:  # saving would replace the user's pages by the error message
            return
        self.editor = Editor(self, self.cfg.get("pages") or [{"name": "Panel", "tiles": self.cfg.get("tiles", [])}])
        self._build_ui()

    def stop_editing(self, save):
        editor = self.editor
        if save and editor.pages != editor.original and not self._save_pages(editor.pages):
            editor.say("Saving failed: config.json is not readable or writable")
            return
        self.editor = None
        self._build_ui()
        self.refresh()

    def _save_pages(self, pages):
        """Write the pages to config.json; the previous version stays in config.json.bak."""
        try:
            cfg = config.load()
            cfg["pages"] = pages
            cfg.pop("tiles", None)
            config.save(cfg, backup=True)
        except (OSError, ValueError) as e:
            print("pages not saved:", e, file=sys.stderr)
            return False
        self.cfg = cfg
        return True

    def tab_at(self, view, x, y):
        """Index of the page tab at a position given relative to `view`."""
        for i, b in enumerate(self.tabs):
            pos = view.translate_coordinates(b, int(x), int(y))
            if pos and 0 <= pos[0] < b.get_allocated_width() and -20 <= pos[1] < b.get_allocated_height() + 4:
                return i
        return None

    def _tab_clicked(self, idx):
        if self.editor and idx == self.page and not self.picker:
            self.editor.rename_page()  # second tap on the open page
        else:
            self.show_page(idx)

    def _open_overlay(self, box):
        """Show `box` instead of the tiles until close_picker()."""
        self.close_picker()
        self.picker = box
        self.stack.add_named(box, "picker")
        box.show_all()
        self.toolbar.hide()
        self.stack.set_visible_child_name("picker")

    def show_keyboard(self, title, value, on_done):
        """On-screen keyboard for a short name; the panel never gets the keyboard focus."""
        self._open_overlay(Keyboard(title, value, on_done, self.close_picker))

    def show_picker(self, groups):
        """Let the user choose from [(title, [(tile config, action), ...]), ...]."""
        gap = theme.THEME.get("gap", 14)
        box = Picker(orientation=Gtk.Orientation.VERTICAL, spacing=gap, margin=gap)
        head, lists = Gtk.Box(spacing=10), Gtk.Stack()
        buttons = []

        def show(i):
            lists.set_visible_child_name(str(i))
            for j, b in enumerate(buttons):
                ctx = b.get_style_context()
                (ctx.add_class if i == j else ctx.remove_class)("active")

        def choose(action):
            self.close_picker()
            action()
        for i, (title, entries) in enumerate(groups):
            b = Gtk.Button(label=title, can_focus=False)
            b.get_style_context().add_class("tab")
            b.connect("clicked", lambda _b, i=i: show(i))
            head.pack_start(b, False, False, 0)
            buttons.append(b)
            table = Gtk.Grid(column_spacing=gap, row_spacing=gap, column_homogeneous=True, valign=Gtk.Align.START)
            table.attach(Gtk.Box(hexpand=True), 0, 0, 4, 1)  # always four columns
            for n, (cfg, action) in enumerate(entries):
                item = PickerItem(self, cfg, lambda action=action: choose(action))
                box.tiles.append(item.tile)
                table.attach(item, n % 4, n // 4, 1, 1)
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.add(table)
            lists.add_named(scroll, str(i))
        cancel = Gtk.Button(label="Back", can_focus=False)
        cancel.get_style_context().add_class("tab")
        cancel.connect("clicked", lambda _b: self.close_picker())
        head.pack_end(cancel, False, False, 0)
        box.pack_start(head, False, False, 0)
        box.pack_start(lists, True, True, 0)
        self._open_overlay(box)
        show(0)
        self.refresh()  # the previews may need data nobody asked for so far

    def close_picker(self):
        if self.picker:
            picker, self.picker = self.picker, None
            self.stack.set_visible_child_name("edit")
            self.toolbar.show()
            self.stack.remove(picker)
            GLib.idle_add(lambda: picker.destroy() and False)  # not while its button is still clicked

    def _current_view(self):
        return "picker" if self.picker else "edit" if self.editor else str(self.page)

    def _watch_config(self):
        """Rebuild the UI whenever config.json is saved."""
        self._cfg_monitor = Gio.File.new_for_path(config.CONFIG_PATH).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self._cfg_timer = None

        def changed(*_):
            if self._cfg_timer:
                GLib.source_remove(self._cfg_timer)
            self._cfg_timer = GLib.timeout_add(600, self._reload_config)
        self._cfg_monitor.connect("changed", changed)

    def cycle_theme(self):
        """Switch to the next preset and save it in config.json (keeps custom overrides)."""
        names = list(PRESETS)
        cur = self.cfg.get("theme")
        cur_name = cur if isinstance(cur, str) else (cur or {}).get("preset", "Midnight")
        nxt = names[(names.index(cur_name) + 1) % len(names)] if cur_name in names else names[0]
        if isinstance(cur, dict):
            cur["preset"] = nxt
        else:
            self.cfg["theme"] = nxt
        try:
            on_disk = config.load()  # don't clobber a file the user is editing
            on_disk["theme"] = self.cfg["theme"]
            self.cfg = on_disk
            config.save(on_disk)
        except (OSError, ValueError) as e:
            print("theme not saved (config.json unreadable?):", e, file=sys.stderr)
        self._build_ui()  # the file monitor will also fire; rebuilding twice is harmless

    def _reload_config(self):
        self._cfg_timer = None
        try:
            cfg = config.load()
        except (OSError, ValueError) as e:  # the layout so far stays
            print("config.json not reloaded:", e, file=sys.stderr)
            return False
        if cfg == self.cfg:  # saved by the panel itself
            return False
        self.cfg, self.config_problem = cfg, None
        self.editor = None  # its pages are outdated now
        self._build_ui()
        self.refresh()
        print("config reloaded", file=sys.stderr)
        return False

    def _build_grid(self, tiles_cfg):
        gap = theme.THEME.get("gap", 14)
        grid = Gtk.Grid(column_spacing=gap, row_spacing=gap, margin=gap,
                        column_homogeneous=True, row_homogeneous=True)
        tiles = []
        cols = self.cfg.get("columns", 4)
        cells, rows = arrange(tiles_cfg, cols)
        for t, (x, y, w, h) in zip(tiles_cfg, cells):
            tile = make_tile(self, t)
            tile.set_hexpand(True)
            tile.set_vexpand(True)
            grid.attach(tile, x, y, w, h)
            tiles.append(tile)
        # keeps the cell size on pages that aren't full
        grid.attach(Gtk.Box(hexpand=True, vexpand=True), 0, 0, cols, rows)
        return grid, tiles

    def show_page(self, idx):
        idx %= len(self.tabs)
        changed = idx != self.page
        if changed and not self.editor:
            for t in self.page_tiles[idx]:  # all drawing happens before the slide starts
                a = t.get_allocation()
                t._frozen = None
                if a.width > 1 and self.win.get_window():
                    t.freeze(a.width, a.height)
        self.page = idx
        self.close_notice()
        if self.editor:
            self.close_picker()
            if changed:
                self.editor.page_changed()
        self.stack.set_visible_child_name(self._current_view())
        GLib.idle_add(self._scroll_to_tab)
        for i, b in enumerate(self.tabs):
            ctx = b.get_style_context()
            (ctx.add_class if i == idx else ctx.remove_class)("active")
        self.redraw()

    def _scroll_to_tab(self):
        a = self.tabs[self.page].get_allocation()
        self.tab_scroll.get_hadjustment().clamp_page(a.x, a.x + a.width)
        return False

    SLIDE_MS = 180
    RETRY_SECONDS = 30  # after a failed query, e.g. without network

    def _warm_up(self):
        """Draw the hidden pages once, tile by tile, so that their icons are loaded already."""
        area = self.stack.get_allocation()
        gap, cols = theme.THEME.get("gap", 14), self.cfg.get("columns", 4)
        todo = [t for i, tiles in enumerate(self.page_tiles) if i != self.page for t in tiles]
        if area.width <= 1 or not self.win.get_window():
            return False

        def step():
            if not todo or todo[0].app.stack is not stack:
                return False
            t = todo.pop(0)
            w, h = t.cfg.get("w", 1), t.cfg.get("h", 1)
            rows = next(arrange([o.cfg for o in p], cols)[1] for p in self.page_tiles if t in p)
            cell_w, cell_h = (area.width - gap) / cols, (area.height - gap) / rows
            t.freeze(max(1, int(w * cell_w - gap)), max(1, int(h * cell_h - gap)))
            t._frozen = None
            return True
        stack = self.stack
        GLib.timeout_add(30, step, priority=GLib.PRIORITY_LOW)
        return False

    def _slide_changed(self, stack, _param):
        """Catch up on what was held back while the pages were sliding."""
        if stack is self.stack and not stack.get_transition_running():
            self.redraw()
            if self._refresh_late:
                self._refresh_late = False
                self.refresh()

    def show_notice(self, tile, seconds):
        """Cover all tiles with this one for a while, e.g. for an incoming call."""
        self.close_notice()
        self.notice = tile
        tile.set_property("margin", theme.THEME.get("gap", 14))
        self.stack.add_named(tile, "notice")
        tile.show()
        self.stack.set_visible_child_name("notice")
        self._notice_timer = GLib.timeout_add_seconds(seconds, self._notice_timeout)

    def _notice_timeout(self):
        self._notice_timer = None  # source ends by returning False
        self.close_notice()
        return False

    def close_notice(self):
        if self._notice_timer:
            GLib.source_remove(self._notice_timer)
            self._notice_timer = None
        if self.notice:
            view, self.notice = self.notice, None
            self.stack.set_visible_child_name(self._current_view())
            GLib.timeout_add(self.SLIDE_MS + 200, lambda: view.destroy() and False)  # after the slide

    def monitor_rects(self):
        display = Gdk.Display.get_default()
        return [display.get_monitor(i).get_geometry() for i in range(display.get_n_monitors())]

    def switch_page(self, delta):
        self.show_page(self.page + delta)

    def _help_clicked(self, btn):
        """Open the manual in the browser; the button lights up, as the browser takes a moment."""
        open_url(config.HELP_PATH)
        ctx = btn.get_style_context()
        ctx.add_class("active")
        GLib.timeout_add(1500, lambda: ctx.remove_class("active"))

    def _quit_clicked(self, btn):
        now = time.time()
        ctx = btn.get_style_context()
        if now < self._quit_armed:
            Gtk.main_quit()
            return
        self._quit_armed = now + 3
        btn.set_label("Quit?")
        ctx.add_class("armed")

        def disarm():
            btn.set_label("✕")
            ctx.remove_class("armed")
            return False
        GLib.timeout_add(3000, disarm)

    def _load_config(self):
        self.config_problem = None
        try:
            if not os.path.exists(config.CONFIG_PATH):
                config.save(config.starter_config())
            return config.load()
        except (OSError, ValueError) as e:  # show what is wrong instead of not starting at all
            print("config.json:", e, file=sys.stderr)
            self.config_problem = str(e)
            return {"theme_button": False, "pages": [{"name": "DeckPanel", "tiles": [
                {"type": "_problem", "title": "config.json can't be used", "detail": self.config_problem,
                 "w": 4, "h": 2}]}]}

    def _monitors_changed(self, *_):
        def vanish():
            if not self._wanted():
                self._place()
            return False
        GLib.timeout_add(300, vanish)
        GLib.timeout_add(1500, self._place)  # the new layout needs a moment

    def _wanted(self):
        """The panel is only visible while an external monitor is attached."""
        return (self.offscreen or "--window" in sys.argv or "--force" in sys.argv
                or Gdk.Display.get_default().get_n_monitors() >= 2)

    def _place(self):
        """Fullscreen on the smallest monitor (the Deck panel when docked), hidden without a second one."""
        if not self._wanted():
            self.win.hide()
            return False
        display = Gdk.Display.get_default()
        mons = [display.get_monitor(i) for i in range(display.get_n_monitors())]
        if "--window" in sys.argv or self.offscreen or not mons:
            self._appear()
            return False
        target = min(mons, key=lambda m: m.get_geometry().width * m.get_geometry().height)
        idx = mons.index(target)
        self.win.fullscreen_on_monitor(self.win.get_screen(), idx)
        self._appear()
        return False

    def _appear(self):
        if not self.win.get_visible():
            self.win.show()
            self.refresh()
            GLib.timeout_add(1200, self._warm_up)

    def _key(self, w, ev):
        if ev.keyval in (Gdk.KEY_Escape, Gdk.KEY_q) and ev.state & Gdk.ModifierType.CONTROL_MASK:
            Gtk.main_quit()

    def _all_tiles(self):
        if self.editor:
            return self.editor.all_widgets() + (self.picker.tiles if isinstance(self.picker, Picker) else [])
        return [t for tiles in self.page_tiles for t in tiles]

    # -- data
    def source(self, cls):
        """The shared object of a source class, created at the first use."""
        src = self._sources.get(cls)
        if src is None:
            src = self._sources[cls] = cls(self)
            self._start(src)
        return src

    def _start(self, src):
        try:
            src.demo() if DEMO else src.start()
            src._started = True
        except Exception as e:
            self._source_failed(src, e)
            src._next = time.monotonic() + self.RETRY_SECONDS
        return src._started

    def _source_failed(self, src, e):
        if type(e) is not type(src._error):  # log every kind of problem once, not every two seconds
            print(f"source {type(src).__name__}:", file=sys.stderr)
            traceback.print_exception(e)
        src._error = e

    def _used_sources(self):
        """Sources of all existing tiles; each one learns which tiles these are."""
        used = {}
        for t in self._all_tiles():
            for src in t.sources:
                used.setdefault(src, []).append(t)
        for src, tiles in used.items():
            src.tiles = tiles
        return used

    def refresh(self, quick=False):
        """Query the sources in the background; `quick`: only what a tap can change."""
        if not self.win.get_visible():
            return True
        if self.stack.get_transition_running():  # would make the animation stutter
            self._refresh_late = True
            return True
        now, tick = time.monotonic(), self.cfg.get("refresh_seconds", 2)
        due = []
        for src in self._used_sources():
            if not src._started and (now < src._next or not self._start(src)):
                continue
            if DEMO or src.interval is None or not (src.after_tap if quick else now >= src._next):
                continue
            if src._busy:  # still at it: don't pile up threads
                src._again = src._again or quick
                continue
            src._next = now + src.interval - tick / 2
            due.append(src)
        if not quick:  # a source that took longer than a round no longer holds up the others
            self._waiting.clear()
        self._waiting.update(due)
        for src in due:
            self._query(src)
        if not self._waiting:
            self.redraw()
        return True

    def _query(self, src):
        def work():
            error = None
            try:
                src.refresh()
            except Exception as e:
                error = e
            GLib.idle_add(done, error)

        def done(error):
            src._busy = False
            if error:
                self._source_failed(src, error)
                src._next = min(src._next, time.monotonic() + self.RETRY_SECONDS)
            else:
                src._error, src._answered = None, True
            if src._again:  # a tap came in meanwhile
                src._again = False
                self._query(src)
                return False
            self._waiting.discard(src)
            if not self._waiting:
                self.redraw()
            return False
        src._busy = True
        self._worker.add(work)

    def refresh_soon(self):
        """After a tap: check what really happened, and once more for slow players."""
        if self._refresh_pending:
            GLib.source_remove(self._refresh_pending)

        def first():
            for src in self._used_sources():
                try:
                    src.tapped()
                except Exception as e:
                    self._source_failed(src, e)
            self.refresh(quick=True)
            self._refresh_pending = GLib.timeout_add(500, second)
            return False

        def second():
            self._refresh_pending = None
            self.refresh(quick=True)
            return False
        self._refresh_pending = GLib.timeout_add(200, first)

    def redraw(self):
        if self.editor:
            self.editor.invalidate()
        elif 0 <= getattr(self, "page", -1) < len(self.page_tiles):
            for t in self.page_tiles[self.page]:
                t.queue_draw()
        return False


def main():
    if not any(a.startswith("--render=") for a in sys.argv):
        lock = open(os.path.join(GLib.get_user_runtime_dir(), "deckpanel.lock"), "w")  # held until exit
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("DeckPanel is already running. Without an external monitor it stays hidden; "
                     "to see it anyway, quit it and start it with --force.")
    panel = DeckPanel()
    if panel.offscreen:
        render(panel, [a.split("=", 1)[1] for a in sys.argv if a.startswith("--render=")][0])
    Gtk.main()
    sys.stdout.flush()
    os._exit(0)  # don't wait for a source that hangs


def render(panel, out_dir):
    """Save every page as a picture and quit."""
    os.makedirs(out_dir, exist_ok=True)

    def snap(i=0):
        if i >= len(panel.page_tiles):
            Gtk.main_quit()
            return False
        panel.show_page(i)

        def save():
            path = os.path.join(out_dir, f"page{i}.png")
            panel.win.get_pixbuf().savev(path, "png", [], [])
            GLib.timeout_add(100, snap, i + 1)
            return False
        GLib.timeout_add(500, save)
        return False
    GLib.timeout_add(500 if DEMO else 6000, snap)
