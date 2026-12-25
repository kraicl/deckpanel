# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs the queries of the sources in the background."""
import sys
import threading
import time
import traceback
from collections import deque

from gi.repository import GLib


class Worker:
    """One thread does all jobs in turn, which costs far less CPU than doing them side by side.
    Another one only joins while a job takes long, so that a slow module doesn't hold up the others."""

    PATIENCE = 0.3  # seconds
    MAX = 16

    def __init__(self):
        self._jobs = deque()
        self._since = {}  # thread -> start of its current job
        self._checking = False

    def add(self, job):
        """To be called from the main thread."""
        self._jobs.append(job)
        self._help()
        if not self._checking:
            self._checking = True
            GLib.timeout_add(int(self.PATIENCE * 1000), self._check)

    def _check(self):
        self._checking = bool(self._jobs)
        if self._jobs:
            self._help()
        return self._checking

    def _help(self):
        now = time.monotonic()
        busy = list(self._since.values())
        if all(now - t >= self.PATIENCE for t in busy) and len(busy) < self.MAX:
            thread = threading.Thread(target=self._loop, daemon=True)
            self._since[thread] = now
            thread.start()

    def _loop(self):
        me = threading.current_thread()
        try:
            while True:
                try:
                    job = self._jobs.popleft()
                except IndexError:
                    return
                self._since[me] = time.monotonic()
                try:
                    job()
                except Exception:
                    traceback.print_exc(file=sys.stderr)
        finally:
            del self._since[me]
