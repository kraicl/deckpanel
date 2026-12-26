# Writing a module

Every tile comes from a module: a folder with an `__init__.py`. DeckPanel finds the folders by itself, there is no list to add your module to.

| Folder | For |
|---|---|
| `~/.config/deckpanel/modules/` | your own modules, they survive updates |
| `deckpanel/modules/` | modules that come with DeckPanel. This is where a pull request puts a new one |

> A module is a program with all rights of your user account. Only install modules you trust or have read.

## Start

```bash
cd ~/.local/share/deckpanel      # or your clone
python3 deckpanel.py new-module rate
python3 deckpanel.py preview rate
```

The first command creates `~/.config/deckpanel/modules/rate/__init__.py`, a small working module to change. With `--repo` it goes to `deckpanel/modules` of your clone instead. The second one draws its tiles with the example data into `rate.png`; add `--live` for real data. Neither touches the running panel.

To use the module, restart the panel and choose the tile with **+ Tile** in edit mode.

## Example

```python
"""Exchange rate of a currency."""
import json
import urllib.parse
import urllib.request

from deckpanel import Source, Tile, open_url, theme


class Rates(Source):
    interval = 900  # every 15 minutes

    def __init__(self, app=None):
        super().__init__(app)
        self.euros = {}  # currency -> its value in euros

    def refresh(self):
        for currency in self.wanted("currency"):
            url = "https://rates.example/api?currency=" + urllib.parse.quote(currency)
            with urllib.request.urlopen(url, timeout=10) as r:
                self.euros[currency] = json.load(r)["euros"]

    def demo(self):
        self.euros = {"USD": 0.92}


class RateTile(Tile):
    type = "rate"
    name = "Exchange rate"
    description = "Value of a `currency` in euros, from rates.example; tap for the website"
    source = Rates
    options = {"currency": "USD"}

    def paint(self, cr, W, H):
        self.header(cr, W, "office-chart-line")
        euros = self.data.euros.get(self.option("currency"))
        self.big_value(cr, W, H, "–" if euros is None else f"{euros:.2f} €", self.option("currency"),
                       theme.GREEN if euros is not None and euros > 1 else theme.FG)

    def on_tap(self, fx):
        open_url("https://rates.example/")
```

A complete module of this kind is [weather](../deckpanel/modules/weather/__init__.py): it asks for the city on the panel, draws a forecast if there is room and copes with a lost connection.

## Tile

| Attribute | Meaning |
|---|---|
| `type` | Name in `config.json`: small letters, digits, `_`. Must be unique |
| `name` | Title; the user can replace it with `"label"` |
| `description` | One line for the table in the README, Markdown allowed |
| `group` | Where edit mode offers the tile: `General` (default), `System`, `Sound`, `Phone`, `Steam` or `Shortcuts` |
| `source` | A `Source` class, available as `self.data`. For several: `{"audio": AudioSource, "notes": Notes}` gives `self.audio` and `self.notes`; name the most important one first, without its data the tile shows “No data” |
| `options` | Settings with their defaults, read with `self.option("currency")` |
| `presets` | Variants offered in edit mode, for example `[{"w": 2}]` |
| `PRESS_WHOLE` | `False` if the tile has several buttons and shouldn't shrink as a whole when touched |

| Method | Meaning |
|---|---|
| `paint(cr, W, H)` | Draw the content on a cairo context. A 1×1 tile is about 305 × 230 pixels, but use `W` and `H`: users resize tiles |
| `on_tap(fx)` | Tapped. `fx` runs from 0 (left edge) to 1 (right), `self.tap_xy` is the exact spot. Without it, a tap runs the `"command"` from the config |
| `header(cr, W, icon)` | Icon and title at the top |
| `big_value(cr, W, H, value, sub, colour)` | A large value with a line below |
| `battery_body(cr, W, H, percent, sub, colour)` | Ring with a percentage |
| `redraw()` | Draw again now, for example after a tap |
| `set_option(key, value)` | Change a setting and save it in `config.json`, for example after a tap. `self.app.show_keyboard(title, value, done)` asks for a short text and calls `done(text)` |

`StatTile` (value with curve) and `SwitchTile` (big icon with on/off) are ready-made base classes; `deckpanel/modules/system` and `deckpanel/modules/desktop` show how to use them.

`paint()` is called often and must be fast. Never read files, start programs or use the network in it, that is what the source is for.

## Source

All tiles naming the same source share one object. It is only created and queried while such a tile exists.

| Attribute or method | Meaning |
|---|---|
| `interval` | Seconds between two calls of `refresh()`. `0`: every two seconds, `None`: never |
| `after_tap` | `True`: also ask right after a tap, because a tap changes the values |
| `refresh()` | Fetch values and store them in `self`. Runs in a background thread, so it may take a moment, but it must not touch GTK |
| `start()` | Called once at the beginning, for connections or threads that wait for events |
| `changed()` | Redraw the tiles now. For sources that report by themselves |
| `demo()` | Fill in invented values. Used for previews, tests and the pictures in the manual. No real names or numbers, please |
| `wanted("currency")` | All values the tiles have for one of their options |

If `refresh()` or `paint()` fails, only the tile concerned says so; the panel goes on, prints the error once and asks a failed source again after 30 seconds at the latest. Start the panel with `python3 deckpanel.py --window` to see it.

## Helpers

`from deckpanel import …`

- **Drawing:** `text`, `ring`, `level_bar`, `sparkline`, `rounded`, `draw_mono` (one-coloured icon), `draw_icon`, `draw_cover`, `draw_contain`, `load_image`, and `register_icon(name, path)` for an SVG of your module
- **System:** `run(["cmd"])` returns the output (only in a source), `listen(["cmd"])` yields the lines of a program that keeps running and ends it together with the panel (only in a thread started by `start()`; `None` means events may have been missed), `spawn("cmd")` starts a program, `open_url(url)`, `get_props` reads D-Bus properties, `human_bytes`
- **Colours:** `theme.FG`, `DIM`, `ACCENT`, `TRACK`, `GREEN`, `YELLOW`, `RED`, `BLUE`, `BLURPLE`. Always write `theme.FG`; `from deckpanel.core.theme import FG` would keep the colour of the first theme

Sources of other modules can be used, too: `from deckpanel.modules.audio import AudioSource`.

## Is it fast enough?

```bash
python3 deckpanel.py benchmark rate
```

measures your module with real data on your Deck, `benchmark` alone measures all of them:

| Value | Limit | Why |
|---|---|---|
| drawing | 10 ms | The panel stands still while a tile is drawn. The built-in ones need about 1 ms |
| start | 100 ms | `start()` also holds up the panel, once |
| CPU load | 1 % of a core | What `refresh()` costs all the time, programs it starts included. A longer `interval` lowers it |

How long `refresh()` takes doesn't matter much, it runs in the background. The benchmark ends with an error if something is above a limit.

## Without Python: the script tile

The built-in type `script` shows what any program prints:

```json
{"type": "script", "label": "Living room", "icon": "temperature-normal", "script": "~/bin/temperature.sh", "interval": 60}
```

The first line of the output is the large value, the second one the text below. For more, print JSON:

```json
{"value": "21.5 °C", "text": "Living room", "color": "green", "percent": 60}
```

`color` is `red`, `yellow`, `green`, `blue`, `accent` or `dim`, `percent` adds a bar. The script must end within 30 seconds and is not run through a shell: for pipes write `bash -c '…'`. `"command"` sets what a tap starts.

## Contributing it

See [CONTRIBUTING.md](../CONTRIBUTING.md).
