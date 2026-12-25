#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Removes DeckPanel. Your layout and own modules in ~/.config/deckpanel stay unless you pass --purge.
set -euo pipefail

main() {  # as a function, because the script deletes itself
config="${XDG_CONFIG_HOME:-$HOME/.config}"
systemctl --user stop app-deckpanel@autostart.service 'app-deckpanel@*.service' 2>/dev/null || true
rm -f "$HOME/.local/share/applications/deckpanel.desktop" "$config/autostart/deckpanel.desktop"
rm -rf "$HOME/.local/share/deckpanel"

if command -v kwriteconfig6 >/dev/null; then
    for key in Description wmclass wmclassmatch acceptfocus acceptfocusrule skippager skippagerrule \
               skipswitcher skipswitcherrule skiptaskbar skiptaskbarrule; do
        kwriteconfig6 --file kwinrulesrc --group deckpanel --key "$key" --delete
    done
    rules=$(kreadconfig6 --file kwinrulesrc --group General --key rules | tr ',' '\n' | grep -vx deckpanel | paste -sd, || true)
    count=0
    [ -z "$rules" ] || count=$(tr ',' '\n' <<< "$rules" | wc -l)
    kwriteconfig6 --file kwinrulesrc --group General --key rules "$rules"
    kwriteconfig6 --file kwinrulesrc --group General --key count "$count"
    qdbus6 org.kde.KWin /KWin reconfigure >/dev/null 2>&1 || true
fi

if [ "${1:-}" = "--purge" ]; then
    rm -rf "$HOME/.config/deckpanel" "$HOME/.cache/deckpanel"
    echo "DeckPanel and its settings are removed."
else
    echo "DeckPanel is removed. Your layout and own modules are still in ~/.config/deckpanel (--purge deletes them, too)."
fi
systemctl --user daemon-reload 2>/dev/null || true
}

main "$@"
