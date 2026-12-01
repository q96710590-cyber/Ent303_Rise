"""Match detector: decides, once a second, whether a VALORANT match is on.

Pure logic with no Windows calls, so its tests run anywhere. It has no clock
either: each call to update() is one second, so a test drives it simply by
feeding it readings.

The rules are MVP.md's "Detector" section:

- Game not running: NOT_IN_MATCH.
- Game running but no traffic reading for this second: UNSURE.
- m10 is the median of the last `window_s` seconds of game traffic (kbit/s).
  It needs a full window of readings, so after a gap it takes `window_s`
  seconds to come back.
- Switch to IN_MATCH once m10 >= enter_kbps for `enter_hold_s` seconds in a
  row, and to NOT_IN_MATCH once m10 <= exit_kbps for `exit_hold_s` seconds in
  a row. Otherwise the state stays as it is, so after the game starts or the
  readings stop, it stays UNSURE until the first switch.
"""

import statistics
from collections import deque

IN_MATCH = "IN_MATCH"
NOT_IN_MATCH = "NOT_IN_MATCH"
UNSURE = "UNSURE"

MATCH_STARTED = "MATCH_STARTED"
MATCH_ENDED = "MATCH_ENDED"


class Detector:
    def __init__(self, window_s=10, enter_kbps=200, exit_kbps=130, enter_hold_s=10, exit_hold_s=15):
        if enter_kbps <= exit_kbps:
            raise ValueError(f"enter_kbps ({enter_kbps}) must be above exit_kbps ({exit_kbps})")
        if min(window_s, enter_hold_s, exit_hold_s) < 1:
            raise ValueError("window_s, enter_hold_s and exit_hold_s must be at least 1 second")
        self.window_s = window_s
        self.enter_kbps = enter_kbps
        self.exit_kbps = exit_kbps
        self.enter_hold_s = enter_hold_s
        self.exit_hold_s = exit_hold_s

        self.state = UNSURE
        self.m10 = None  # median of the window, once the window is full
        self._game_running = False
        self._window = deque(maxlen=window_s)
        self._seconds_high = 0  # in a row, m10 >= enter_kbps
        self._seconds_low = 0  # in a row, m10 <= exit_kbps
        # The last state that wasn't UNSURE, so that a short spell of UNSURE
        # in the middle of a match doesn't report the match twice.
        self._last_known = None

    @classmethod
    def from_settings(cls, settings):
        """A detector from the "detector" group of config.json."""
        return cls(**settings)

    def update(self, game_running, kbps):
        """Take one second's readings. Returns the events it caused, in a list.

        kbps is the game's traffic for that second, or None when the traffic
        sensor gave no reading.
        """
        if not game_running:
            self._game_running = False
            self._forget_readings()
            return self._switch(NOT_IN_MATCH)
        if not self._game_running:  # the game has just started
            self._game_running = True
            self._switch(UNSURE)
        if kbps is None:
            self._forget_readings()
            return self._switch(UNSURE)

        self._window.append(kbps)
        if len(self._window) < self.window_s:
            return []
        self.m10 = statistics.median(self._window)
        self._seconds_high = self._seconds_high + 1 if self.m10 >= self.enter_kbps else 0
        self._seconds_low = self._seconds_low + 1 if self.m10 <= self.exit_kbps else 0
        if self._seconds_high >= self.enter_hold_s:
            return self._switch(IN_MATCH)
        if self._seconds_low >= self.exit_hold_s:
            return self._switch(NOT_IN_MATCH)
        return []

    def _forget_readings(self):
        self._window.clear()
        self.m10 = None
        self._seconds_high = self._seconds_low = 0

    def _switch(self, new_state):
        """Change state. Only a change between in and not in a match is an
        event: a spell of UNSURE in between doesn't start or end a match."""
        if new_state == self.state:
            return []
        self.state = new_state
        if new_state == UNSURE:
            return []
        events = []
        if new_state == IN_MATCH and self._last_known != IN_MATCH:
            events.append(MATCH_STARTED)
        elif new_state == NOT_IN_MATCH and self._last_known == IN_MATCH:
            events.append(MATCH_ENDED)
        self._last_known = new_state
        return events
