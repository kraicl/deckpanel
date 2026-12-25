# Contributing

New modules are welcome. [docs/modules.md](docs/modules.md) explains how to write one.

## A new module

1. Fork and clone the repository, then `python3 deckpanel.py new-module NAME --repo`.
2. Write the module. The pull request should only add **one folder**, `deckpanel/modules/NAME/`.
3. Check it: `python3 deckpanel.py preview NAME`, `python3 deckpanel.py benchmark NAME` and `python3 -m unittest discover tests` (in a desktop session).
4. Open the pull request with the preview picture and the output of the benchmark. The tests run there again by themselves.

What a module needs to be merged:

- It works on SteamOS as it is: only Python's standard library, GTK 3 and programs that ship with SteamOS. If it needs something else (an app, a device), it says so in the tile instead of failing.
- It stays within the limits of `benchmark`.
- `description` and `demo()` are filled in, without real personal data.
- It doesn't send data anywhere unless that is its purpose. If it uses the network, the description names the service.
- No passwords or keys in the code; they belong in the user's `config.json`.
- It doesn't download and run code, and it needs no root rights.
- You wrote it or may publish it, and it is under [GPL-3.0-or-later](LICENSE) or a licence compatible with it, such as MIT. You keep your copyright. Without another note in the module, GPL-3.0-or-later applies. Logos and pictures need a licence that allows this, too.

More text than fits into the description goes into a `README.md` in the module's folder.

You don't need to touch the README, the manual or its pictures. The maintainer rebuilds them with `python3 help/build.py`.

## Bugs and other changes

For bugs, please add your SteamOS version and the output of `python3 deckpanel.py --debug`. Remove private data first: the output can contain senders of Discord messages. For larger changes to the core, open an issue before you start.
