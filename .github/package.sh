#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Writes deckpanel.tar.gz: what a user needs, from the current commit.
set -euo pipefail
target=$(realpath -m "${1:-deckpanel.tar.gz}")
cd "$(dirname "${BASH_SOURCE[0]}")/.."
git archive --format=tar.gz --prefix=deckpanel/ -o "$target" HEAD \
    deckpanel deckpanel.py install.sh uninstall.sh example.config.json LICENSE README.md CHANGELOG.md \
    help/index.html docs/modules.md
