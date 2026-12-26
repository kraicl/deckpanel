# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiles made from what Steam stores on the Deck, without a login or a key."""
# edit mode offers the tiles in this order
from .profile import Account, ProfileTile  # isort: skip
from .recent import RecentGames, RecentTile  # isort: skip
from .running import GameTile  # isort: skip
from .downloads import Downloads, DownloadTile  # isort: skip
from .links import LinkTile  # isort: skip

__all__ = ["Account", "DownloadTile", "Downloads", "GameTile", "LinkTile", "ProfileTile", "RecentGames", "RecentTile"]
