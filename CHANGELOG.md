# Changelog

The section of a version is its description on GitHub and in the panel.

## 0.3.0

- New tiles in the group Steam:
  - Recently played: tap a cover to start the game
  - Profile: name and avatar with its frame, animated if yours is (`"animate": false` turns that off)
  - Downloads: progress, speed and remaining time
  - Running game: play time and a button to quit it, also if it hangs
  - Status (online, away, invisible) and friends list
- Choosing tiles: tap another page at the top and the choice stays open, the groups look different from the pages
- Small network and media tiles no longer overlap their own content, apps without an icon get a neutral one
- Edit mode shows the version of DeckPanel at the bottom left

## 0.2.0

- New tile: weather with a forecast. Tap it to choose the city; the data comes from Open-Meteo.com
- Choosing tiles in edit mode: sorted into groups, nothing listed twice, pages to swipe through, a check mark on what you already have
- On-screen keyboard: keys light up, the Deck vibrates briefly (`"vibration": false` turns that off)
- For modules: `group` tells where edit mode offers a tile, `set_option()` saves a setting, and the on-screen keyboard also works outside edit mode

## 0.1.0

First release.

- Touch panel for the Steam Deck's screen in desktop mode, visible while an external monitor is attached
- Tiles for batteries, system load, media, sound, brightness, phone, timer, Steam games, apps and own commands
- Edit mode by touch, six themes
- Own tiles as Python modules or scripts
- Updates right on the panel
- Free software under the GPL-3.0-or-later
