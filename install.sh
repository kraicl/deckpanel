#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Installs or updates DeckPanel for the current user. No root needed; survives SteamOS updates.
#   from a clone:  ./install.sh
#   directly:      curl -fsSL https://raw.githubusercontent.com/kraicl/deckpanel/main/install.sh | bash
set -euo pipefail

main() {  # as a function, so that a download cut off halfway runs nothing
repo=${DECKPANEL_REPO:-https://github.com/kraicl/deckpanel}
dest="$HOME/.local/share/deckpanel"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
unit=app-deckpanel@autostart.service

if ! python3 -c 'import cairo, gi
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, PangoCairo' 2>/dev/null; then
    echo "Python with GTK 3 and cairo is missing. SteamOS ships both; elsewhere install PyGObject, pycairo and GTK 3." >&2
    exit 1
fi

src=$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" && pwd)
if [ ! -d "$src/deckpanel/core" ]; then  # piped from curl: fetch the files first
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    echo "Downloading DeckPanel …"
    curl -fsSL -o "$tmp/files.tar.gz" "$repo/releases/latest/download/deckpanel.tar.gz" 2>/dev/null ||
        curl -fsSL -o "$tmp/files.tar.gz" "$repo/archive/refs/heads/main.tar.gz"  # nothing released yet
    tar -xz -C "$tmp" --strip-components=1 -f "$tmp/files.tar.gz"
    bash "$tmp/install.sh"
    exit
fi

if ! version=$(python3 -B "$src/deckpanel.py" --version); then  # before the running panel is touched
    echo "These files are damaged, nothing was changed." >&2
    exit 1
fi

systemctl --user stop "$unit" 'app-deckpanel@*.service' 2>/dev/null || true  # the latter: started from the menu
if [ "$src" != "$dest" ]; then
    mkdir -p "$dest/help" "$dest/docs"
    rm -rf "$dest/deckpanel.new"
    cp -r "$src/deckpanel" "$dest/deckpanel.new"
    find "$dest/deckpanel.new" -name __pycache__ -prune -exec rm -rf {} +
    rm -rf "$dest/deckpanel"  # no leftovers of removed modules; your own are in ~/.config/deckpanel/modules
    mv "$dest/deckpanel.new" "$dest/deckpanel"
    install -m 755 "$src/deckpanel.py" "$src/uninstall.sh" "$dest/"
    install -m 644 "$src/example.config.json" "$src/LICENSE" "$dest/"
    install -m 644 "$src/help/index.html" "$dest/help/"
    install -m 644 "$src/docs/modules.md" "$dest/docs/"
fi

# start menu and autostart in desktop mode
for dir in "$HOME/.local/share/applications" "$config/autostart"; do
    mkdir -p "$dir"
    cat > "$dir/deckpanel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=DeckPanel
Comment=Touch panel for the Steam Deck's screen
Exec=/usr/bin/python3 "$dest/deckpanel.py"
Icon=$dest/deckpanel/deckpanel.svg
Terminal=false
Categories=Utility;
X-KDE-autostart-after=panel
EOF
done
if command -v kbuildsycoca6 >/dev/null; then
    kbuildsycoca6 >/dev/null 2>&1 || true  # KDE doesn't notice changed files, the menu would start the old command
fi

# KWin rule: the panel never takes the keyboard focus from a game and stays out of the taskbar
if command -v kwriteconfig6 >/dev/null; then
    rule() { kwriteconfig6 --file kwinrulesrc --group "$1" --key "$2" "$3"; }
    rule deckpanel Description DeckPanel
    rule deckpanel wmclass deckpanel
    rule deckpanel wmclassmatch 1
    rule deckpanel acceptfocus false
    rule deckpanel acceptfocusrule 2
    for key in skippager skipswitcher skiptaskbar; do
        rule deckpanel "$key" true
        rule deckpanel "${key}rule" 2
    done
    rules=$(kreadconfig6 --file kwinrulesrc --group General --key rules)
    case ",$rules," in
        *,deckpanel,*) ;;
        *) rules="${rules:+$rules,}deckpanel"
           rule General rules "$rules"
           rule General count "$(tr ',' '\n' <<< "$rules" | wc -l)" ;;
    esac
    qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
fi

echo "$version is installed in $dest."
if systemctl --user daemon-reload 2>/dev/null && systemctl --user start "$unit" 2>/dev/null; then
    echo "It is running and starts by itself in desktop mode."
else
    echo "It starts the next time you log in to desktop mode."
fi
echo "The panel shows up on the Deck's screen as soon as an external monitor is attached."
}

main "$@"
