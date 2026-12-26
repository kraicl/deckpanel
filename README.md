# DeckPanel

**Turns the Steam Deck's own screen into a touch panel while you play or work on an external monitor.**
Think Stream Deck, but with the hardware you already have.

**[Website](https://kraicl.github.io/deckpanel/)** · **[Manual](https://kraicl.github.io/deckpanel/manual.html)**

![Status page with clock, batteries, Discord, media and volume](docs/img/page0.png)

- **Never gets in the way:** tapping a tile doesn't take the focus away from your game. Without an external monitor the panel hides, and it comes back when you plug one in.
- **Shows what matters:** batteries of Deck, mouse and headset, CPU, GPU, RAM, fan, network, SSD, running Steam game with play time.
- **Controls things:** volume (also per app), microphone, audio output, media, brightness, night light, do not disturb, timer, weather, apps and your own commands.
- **Knows your Steam account** without a login: recently played games to start, downloads, your profile with its animated frame, a button to quit a game that hangs.
- **Knows your phone** through KDE Connect: battery, notifications, incoming calls, clipboard, screenshots.
- **Extensible:** a new tile is one small Python class, or any script that prints a line.
- **Set up by touch:** drag, resize, add and remove tiles and pages right on the panel. Six themes included.

| | |
|---|---|
| ![Steam page](docs/img/steam.png) | ![System page](docs/img/page1.png) |
| ![Edit mode](docs/img/edit.png) | ![Cyberpunk theme](docs/img/theme-Cyberpunk.png) |

## Install

You need a Steam Deck with SteamOS 3 in desktop mode (KDE Plasma 6). Everything else ships with SteamOS: no root, no `pacman`, and it survives system updates. Open Konsole and paste:

```bash
curl -fsSL https://raw.githubusercontent.com/kraicl/deckpanel/main/install.sh | bash
```

Attach an external monitor and the panel appears on the Deck's screen. From then on it starts by itself in desktop mode. It doesn't run in gaming mode.

- **Update:** when there is a new release, a download symbol appears at the top of the panel; tap it, or run `python3 ~/.local/share/deckpanel/deckpanel.py update`. Your layout stays. See the [changes](CHANGELOG.md).
- **Remove:** `bash ~/.local/share/deckpanel/uninstall.sh` (add `--purge` to delete your layout, too)

Prefer to read the code first? Clone the repository and run `./install.sh` from there.

The installer copies the program to `~/.local/share/deckpanel`, adds it to the start menu and autostart, and creates a KWin window rule so that the panel never takes the keyboard focus. Only programs you have installed get a tile on the first start.

Other Linux systems with KDE Plasma 6 and a touchscreen may work, but are untested.

## Use

- **Change pages:** tap a tab or swipe across the tiles.
- **Edit:** the pencil at the top right. Drag tiles, tap one to resize or remove it, **+ Tile** adds more.
- **Theme:** the brush switches to the next one.
- **Manual with pictures:** the **?** button, or open `help/index.html`.
- **Quit:** tap ✕ twice.

Options for starting by hand: `--force` shows the panel fullscreen even without an external monitor, `--window` in a normal window. Quit the running panel first.

## Configuration

Everything is stored in `~/.config/deckpanel/config.json`. Save the file and the panel updates at once. Delete it to get the default layout back.

```json
{
  "theme": "Midnight",
  "columns": 4,
  "pages": [
    {"name": "Status", "tiles": [{"type": "clock", "w": 2}, {"type": "volume", "w": 2}]}
  ]
}
```

`"w"` and `"h"` make a tile wider or taller. `"label"` changes its title.

### Tile types

<!-- tiles: written by help/build.py -->
| type | What it does | Settings and their defaults |
|---|---|---|
| `brightness` | Brightness of a display: `"output": "eDP-1"` is the Deck, `"external"` the first external monitor that can be controlled | `output` `"eDP-1"`, `step` `10` |
| `claude` | Usage limits of a Claude subscription, needs [a small setup](deckpanel/modules/claude/README.md) |  |
| `clock` | Time and date, or the running Steam game with play time (`"game": false` turns that off) | `game` `true` |
| `command` | Any command: `{"type": "command", "label": "Steam", "icon": "steam", "command": "steam"}`. `running` is a part of the process's command line for the green dot, `"confirm": true` asks for a second tap | `command`, `running`, `confirm` `false`, `mono` `false` |
| `cpu` | CPU load over time, with temperature |  |
| `discord` | Unread Discord notifications and “In voice”; tap to open Discord | `command` `"flatpak run com.discordapp.Discord"` |
| `disk` | Free space (`path`) and SSD temperature | `path` `"/home"` |
| `dnd` | KDE's do not disturb |  |
| `downloads` | What Steam is downloading, with speed and remaining time (both estimated); tap to open the list |  |
| `fan` | Fan speed as a ring (`max` = rpm for 100 %) | `max` `7300` |
| `g321` | Battery of the Logitech G321 LIGHTSPEED headset, read from its dongle. `headset` includes it |  |
| `game` | The running Steam game with play time and a button to quit it, also if it hangs. Quitting takes two taps, what is not saved is lost |  |
| `gpu` | GPU load over time, with temperature and power |  |
| `headset` | Battery of the connected headset: Bluetooth, or the Logitech G321 with its dongle. With several, the one that plays the sound |  |
| `media` | Previous, play/pause, next, with cover and progress |  |
| `mic` | Mute and unmute the microphone |  |
| `mixer` | Volume per app: left −, right +, middle mutes. Best with `"w": 2, "h": 2` | `step` `5` |
| `multi` | Several actions: `"actions": [{"command": "…"}, {"dnd": true}, {"volume": 60}]` | `actions`, `confirm` `false`, `mono` `false` |
| `net` | Download and upload over time |  |
| `nightlight` | Pause and resume KDE's night light |  |
| `output` | Switch to the next audio output |  |
| `phone` | Phone battery and reception; tap to make it ring (`match` = part of its name) | `match` |
| `phone_clipboard` | Send the clipboard to the phone | `match` |
| `phone_notifications` | Phone notifications. Shows app and sender, the text only after a tap | `match` |
| `phone_screenshot` | Send a screenshot of the biggest monitor to the phone | `match` |
| `profile` | Your Steam name and avatar with its frame, animated if you use an animated one (`"animate": false` turns that off); tap to open your profile | `animate` `true` |
| `ram` | Memory in use over time |  |
| `recent` | The Steam games you played last, a tap starts one. While another game is running, it asks for a second tap |  |
| `script` | Output of your own `script`, run every `interval` seconds, see [docs/modules.md](docs/modules.md#without-python-the-script-tile). `command` is started by a tap | `script`, `interval` `30`, `command` |
| `steam` | Sets your Steam status or opens the friends list: `online`, `away`, `invisible` or `friends` | `open` `"friends"` |
| `timer` | Countdown (`minutes`). Several timers need different labels | `minutes` `10` |
| `upower` | Battery of a device. `match` is part of its model name, `BAT1` for the Deck, or simply `mouse`, `keyboard`, `gamepad`, `headset` | `match` |
| `volume` | Left half quieter, right half louder (`step`) | `step` `5` |
| `weather` | Weather in a `city`, with a forecast if the tile is wider or higher; tap to choose the city. `"fahrenheit": true` for °F. Data: [Open-Meteo.com](https://open-meteo.com/) | `city`, `fahrenheit` `false` |
<!-- /tiles -->

More tiles: put a module into `~/.config/deckpanel/modules/` or [write your own](docs/modules.md).

### Themes

`"theme"` is `Midnight`, `OLED`, `Nord`, `Cyberpunk`, `Discord` or `Light`, or a preset with your own values:

```json
"theme": {"preset": "Midnight", "accent": "#3ccbff", "radius": 18, "background_image": "~/Pictures/wallpaper.jpg", "tile_alpha": 0.75}
```

| Key | Meaning |
|---|---|
| `bg`, `tile`, `tile_pressed`, `border` | Colours of window, tiles and frames (`#rrggbb` or `#rrggbbaa`) |
| `fg`, `dim`, `track`, `accent` | Text, secondary text, background of rings and bars, active tab |
| `green`, `yellow`, `red`, `blue`, `purple` | Status colours |
| `font`, `font_scale` | Font and size factor |
| `radius`, `gap`, `tab_size` | Corner radius and spacing in px, size of the tabs (default `1.4`) |
| `gradient`, `glow` | Light gradient on tiles, neon glow of the border (0–1) |
| `background_image`, `background_dim`, `tile_alpha` | Background picture, how much it is darkened, opacity of the tiles |
| `icon_theme` | For example `breeze-dark` or `breeze` |

Single tiles also take `bg`, `fg`, `dim`, `accent`, `border`, `radius`, `alpha`, `icon`, `image` and `image_dim`; `command` and `multi` take `"mono": true` for a one-coloured icon. `"theme_button": false` at the top level hides the brush, `"vibration": false` turns off the ticks of the on-screen keyboard.

## Privacy

Once a day DeckPanel asks GitHub whether there is a new release; nothing is installed without your tap. `"update_check": false` at the top level of `config.json` turns that off. It sends no other data anywhere on its own. It reads notifications and phone data on the local system only. Three built-in tiles use the internet: the weather tile sends the city you typed in and its coordinates to [Open-Meteo.com](https://open-meteo.com/), the profile tile downloads the frame of your avatar and an animated avatar from Steam's picture server, and if a player reports a cover as a web address, the picture is downloaded from there. Pictures are kept in `~/.cache/deckpanel`. The other Steam tiles only read what Steam stores on the Deck.

## Development

Python, GTK 3 and cairo, no build step. `deckpanel/core` is the window, the edit mode and the drawing; every topic has its own folder in `deckpanel/modules`.

**New tiles are welcome as a pull request:** [docs/modules.md](docs/modules.md) shows how to write a module, [CONTRIBUTING.md](CONTRIBUTING.md) how to hand it in.

- `python3 deckpanel.py new-module NAME` creates a module to start from, `preview NAME` draws it as a picture, `benchmark NAME` shows whether it slows the panel down.
- `python3 deckpanel.py --render=/some/folder` draws all pages as PNG without opening a window, `--demo` uses invented data.
- `python3 -m unittest discover tests` runs the tests (in a desktop session).
- `python3 help/build.py` rebuilds the manual, the website in `docs/` (served by GitHub Pages) and the table of tile types above. Run it after visible changes or a new module.

**Release:** set `__version__` in `deckpanel/__init__.py`, add a section to `CHANGELOG.md`, commit, then push a tag such as `v0.2.0`. GitHub runs the tests and publishes the release.

## Licence

Copyright (C) 2026 KRAICL

DeckPanel is free software: you can redistribute it and/or modify it under the terms of the [GNU General Public License](LICENSE) as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version (`GPL-3.0-or-later`). It comes without any warranty.

The source of the Steam Deck drawing in the manual is `help/steamdeck.pcraft` (PhotoCraft).

This is an unofficial community project. It is not affiliated with Valve, Elgato, Discord, Logitech or Anthropic. Their names and logos belong to their owners.
