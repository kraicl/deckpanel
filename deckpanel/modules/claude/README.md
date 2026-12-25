# Claude usage

Shows the 5-hour and weekly limits of a Claude subscription. Claude Code only reports them to its status line, so add this to `~/.claude/settings.json`:

```json
"statusLine": {"type": "command", "command": "python3 ~/.local/share/deckpanel/deckpanel/modules/claude/statusline.py"}
```

The values are updated while Claude Code is running. The script stores them in `~/.cache/deckpanel/claude.json`, nothing is sent anywhere.

The logo is from [Simple Icons](https://simpleicons.org) (CC0).
