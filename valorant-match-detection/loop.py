"""The sitting clock and break rules (MVP.md, "The loop"). Pure logic, no Windows calls.

It has no clock of its own: every call takes `now`, in seconds, so tests drive
it with made-up times (a fake clock) and the app passes time.monotonic().

It keeps track of:
- the sitting clock: seconds since the last break, or since Rise started;
- whether a break is due: the clock has reached the interval;
- what the prompt window shows (`window`): nothing (HIDDEN), the prompt asking
  you to stand (ASKING), the 2-minute countdown (STANDING), an open break
  (AWAY), or "Done" (DONE);
- the longest stretch without a break, for the session summary.

Two kinds of break:
- I'm up when the prompt asks starts the countdown. At 0:00 the break is
  complete and the clock restarts.
- I'm up at any other time starts an open break, for leaving the desk: it
  lasts until I'm back (the button, or I'm up again) or until a match starts.
  It counts as complete after stand_s, partial after partial_credit_s, and
  otherwise not at all; the clock restarts when it ends. I'm up during a
  countdown turns the countdown into an open break.

update(), im_up() and im_back() return events, named as in MVP.md's
events.csv, plus CHIME, which tells the window to play its sound.

Choices MVP.md leaves open:
- UNSURE hides the asking prompt ("UNSURE means no prompt"), but not a break
  in progress: only a match starting ends that.
- I'm up works even while the detector says a match is on, for example as you
  leave the desk after a match, before the detector has caught up.
"""

from detector import IN_MATCH, NOT_IN_MATCH

HIDDEN = "HIDDEN"
ASKING = "ASKING"
STANDING = "STANDING"
AWAY = "AWAY"
DONE = "DONE"

PROMPT_SHOWN = "PROMPT_SHOWN"
PROMPT_HIDDEN = "PROMPT_HIDDEN"
STAND_STARTED = "STAND_STARTED"  # a countdown or an open break began
STAND_OPENED = "STAND_OPENED"  # a countdown became an open break
IM_BACK = "IM_BACK"  # the player ended an open break
STAND_COMPLETED = "STAND_COMPLETED"
STAND_PARTIAL = "STAND_PARTIAL"
CHIME = "CHIME"

COUNTDOWN = "countdown"
OPEN_BREAK = "open break"

# --fast (MVP.md, Modes): times in seconds instead of minutes, for quick tests.
FAST_INTERVAL_S = 30
FAST_STAND_S = 12
FAST_PARTIAL_CREDIT_S = 6


class BreakLoop:
    def __init__(self, interval_s, stand_s, partial_credit_s, start,
                 remind_outside_games=True, repeat_chime_s=0, done_s=3):
        self.interval_s = interval_s
        self.stand_s = stand_s
        self.partial_credit_s = partial_credit_s
        self.remind_outside_games = remind_outside_games
        self.repeat_chime_s = repeat_chime_s
        self.done_s = done_s  # how long "Done" shows

        self.window = HIDDEN
        self.last_break_s = None  # length of the most recent break that counted
        self._last_break = start  # the sitting clock counts from here
        self._longest_stretch = 0.0
        self._stand_started = None
        self._done_until = None
        self._last_chime = None
        self._match_state = None  # the state given to the previous update()

    @classmethod
    def from_settings(cls, settings, start, fast=False):
        """A loop from config.json's settings; fast=True for --fast."""
        if fast:
            times = (FAST_INTERVAL_S, FAST_STAND_S, FAST_PARTIAL_CREDIT_S)
        else:
            times = (settings["interval_minutes"] * 60, settings["stand_seconds"],
                     settings["partial_credit_seconds"])
        return cls(*times, start=start,
                   remind_outside_games=settings["remind_outside_games"],
                   repeat_chime_s=settings["repeat_chime_s"])

    def sitting_s(self, now):
        """Seconds since the last break (or since Rise started)."""
        return now - self._last_break

    def is_due(self, now):
        return self.sitting_s(now) >= self.interval_s

    def stand_left_s(self, now):
        """Seconds left in the countdown, or None when there is no countdown."""
        if self.window != STANDING:
            return None
        return max(0.0, self._stand_started + self.stand_s - now)

    def break_so_far_s(self, now):
        """How long the current countdown or open break has lasted, or None."""
        if self.window not in (STANDING, AWAY):
            return None
        return now - self._stand_started

    def break_kind(self):
        return {STANDING: COUNTDOWN, AWAY: OPEN_BREAK}.get(self.window)

    def longest_stretch_s(self, now):
        """The longest time without a break so far, counting the stretch under way.

        A break in progress isn't sitting, so the current stretch stops growing
        while you stand; if that break then doesn't count, the time is added back.
        """
        current_end = self._stand_started if self.window in (STANDING, AWAY) else now
        return max(self._longest_stretch, current_end - self._last_break)

    def update(self, now, match_state, game_running):
        """Apply the rules at time `now`. Call it often: the app does, 4 times a second.

        match_state is the detector's state (IN_MATCH, NOT_IN_MATCH or UNSURE).
        """
        events = []
        match_started = match_state == IN_MATCH and self._match_state != IN_MATCH
        self._match_state = match_state

        # The countdown reaching 0:00 completes the break; "Done" shows briefly.
        if self.window == STANDING and now >= self._stand_started + self.stand_s:
            events += self._end_break(self._stand_started + self.stand_s)
        if self.window == DONE and now >= self._done_until:
            events += self._hide()

        # A match starting hides the window at once, and ends any break. The
        # break counts if it lasted long enough (partial credit, or complete
        # for an open break); otherwise it stays due and the prompt returns
        # after the match.
        if match_started and self.window != HIDDEN:
            if self.window in (STANDING, AWAY):
                events += self._end_break(now, show_done=False)
            events += self._hide()

        # The prompt asks only when no match can be on.
        may_ask = match_state == NOT_IN_MATCH and (game_running or self.remind_outside_games)
        if self.window == ASKING and not may_ask:
            events += self._hide()
        if self.window == HIDDEN and may_ask and self.is_due(now):
            self.window = ASKING
            self._last_chime = now
            events += [PROMPT_SHOWN, CHIME]
        elif (self.window == ASKING and self.repeat_chime_s
              and now - self._last_chime >= self.repeat_chime_s):
            self._last_chime = now
            events.append(CHIME)
        return events

    def im_up(self, now):
        """The I'm up button or hotkey.

        Asked to stand: starts the countdown. During the countdown: turns it
        into an open break. During an open break: means I'm back. Otherwise:
        starts an open break.
        """
        if self.window == AWAY:
            return self.im_back(now)
        if self.window == STANDING:
            self.window = AWAY
            return [STAND_OPENED]
        self.window = STANDING if self.window == ASKING else AWAY
        self._stand_started = now
        self._done_until = None
        return [STAND_STARTED]

    def im_back(self, now):
        """The player is back from an open break."""
        if self.window != AWAY:
            return []
        return [IM_BACK] + self._end_break(now)

    def _end_break(self, now, show_done=True):
        """End the countdown or open break at `now`, crediting it if it lasted long enough."""
        lasted = now - self._stand_started
        if lasted >= self.stand_s:
            credit = STAND_COMPLETED
        elif lasted >= self.partial_credit_s:
            credit = STAND_PARTIAL
        else:
            return self._hide() if show_done else []
        self._longest_stretch = max(self._longest_stretch, self._stand_started - self._last_break)
        self._last_break = now
        self.last_break_s = lasted
        if not show_done:
            return [credit]
        self.window = DONE
        self._done_until = now + self.done_s
        self._stand_started = None
        return [credit]

    def _hide(self):
        self.window = HIDDEN
        self._stand_started = None
        self._done_until = None
        return [PROMPT_HIDDEN]
