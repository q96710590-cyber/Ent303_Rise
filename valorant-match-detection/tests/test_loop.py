"""Tests for the break loop (pure logic; runs on any OS).

The scenarios are MVP.md's table (interval 30 min, stand 2 min, partial credit
60 s). The detector is mocked: each scenario gives the states directly. The
fake clock ticks once a second; times are minutes:seconds from app start.
"""

import unittest

import config
from detector import IN_MATCH, NOT_IN_MATCH, UNSURE
from loop import (ASKING, AWAY, CHIME, DONE, HIDDEN, IM_BACK, PROMPT_HIDDEN, PROMPT_SHOWN,
                  STAND_COMPLETED, STAND_OPENED, STAND_PARTIAL, STAND_STARTED, STANDING, BreakLoop)


def at(text):
    """'30:10' -> 1810 seconds."""
    minutes, seconds = text.split(":")
    return int(minutes) * 60 + int(seconds)


def matches(*spans):
    """A state function: IN_MATCH during the given (start, end) spans, else NOT_IN_MATCH."""
    def state(t):
        return IN_MATCH if any(at(a) <= t < at(b) for a, b in spans) else NOT_IN_MATCH
    return state


def run(until, state=matches(), im_up_at=(), loop=None, game_running=True):
    """Tick once a second from 0:00 to `until`. Returns the loop and [(t, event)]."""
    loop = loop or BreakLoop(1800, 120, 60, start=0)
    presses = {at(p) for p in im_up_at}
    log = []
    for t in range(0, at(until) + 1):
        if t in presses:
            log += [(t, event) for event in loop.im_up(t)]
        log += [(t, event) for event in loop.update(t, state(t), game_running)]
    return loop, log


def times_of(log, event):
    return [t for t, e in log if e == event]


class ScenarioTest(unittest.TestCase):
    def test_1_no_match_prompts_at_30_00(self):
        _, log = run("40:00")
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00")])

    def test_2_match_from_20_00_to_45_00_prompts_when_it_ends(self):
        _, log = run("50:00", matches(("20:00", "45:00")))
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("45:00")])

    def test_3_countdown_completes_and_the_next_prompt_is_30_minutes_later(self):
        loop, log = run("65:00", im_up_at=["30:30"])
        self.assertEqual(times_of(log, STAND_STARTED), [at("30:30")])
        self.assertEqual(times_of(log, STAND_COMPLETED), [at("32:30")])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00"), at("62:30")])

    def test_4_match_after_80_s_standing_counts_a_partial_break(self):
        loop, log = run("31:30", matches(("31:30", "40:00")), im_up_at=["30:10"])
        self.assertEqual(times_of(log, PROMPT_HIDDEN), [at("31:30")])
        self.assertEqual(times_of(log, STAND_PARTIAL), [at("31:30")])
        self.assertEqual(loop.sitting_s(at("31:30")), 0)  # the clock reset at 31:30
        _, log = run("65:00", matches(("31:30", "40:00")), im_up_at=["30:10"])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00"), at("61:30")])

    def test_5_match_after_30_s_standing_leaves_the_break_due(self):
        loop, log = run("55:00", matches(("30:40", "50:00")), im_up_at=["30:10"])
        self.assertEqual(times_of(log, PROMPT_HIDDEN), [at("30:40")])
        self.assertEqual(times_of(log, STAND_PARTIAL), [])
        self.assertEqual(times_of(log, STAND_COMPLETED), [])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00"), at("50:00")])

    def test_6_unanswered_prompt_hides_for_a_match_and_returns_after(self):
        _, log = run("61:00", matches(("31:00", "60:00")))
        self.assertEqual(times_of(log, PROMPT_HIDDEN), [at("31:00")])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00"), at("60:00")])

    def test_7_no_prompt_while_unsure(self):
        def state(t):
            return UNSURE if at("25:00") <= t < at("40:00") else NOT_IN_MATCH
        _, log = run("45:00", state)
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("40:00")])

    def test_8_im_up_without_a_prompt_starts_an_open_break(self):
        loop, log = run("45:00", im_up_at=["10:00", "12:30"])  # the second press is I'm back
        self.assertEqual(times_of(log, STAND_STARTED), [at("10:00")])
        self.assertEqual(times_of(log, IM_BACK), [at("12:30")])
        self.assertEqual(times_of(log, STAND_COMPLETED), [at("12:30")])  # 2.5 min: complete
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("42:30")])

    def test_9_two_hours_away_is_one_break_and_no_prompts(self):
        loop, log = run("165:00", im_up_at=["10:00", "130:00"])
        self.assertEqual(times_of(log, STAND_COMPLETED), [at("130:00")])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("160:00")])
        # Away isn't sitting: the stretches are 0:00-10:00, then 130:00 onwards.
        self.assertEqual(loop.longest_stretch_s(at("135:00")), at("10:00"))
        self.assertEqual(loop.longest_stretch_s(at("165:00")), at("35:00"))

    def test_10_back_within_a_minute_does_not_count(self):
        _, log = run("35:00", im_up_at=["10:00", "10:30"])
        self.assertEqual(times_of(log, IM_BACK), [at("10:30")])
        self.assertEqual(times_of(log, STAND_COMPLETED) + times_of(log, STAND_PARTIAL), [])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00")])

    def test_11_a_match_ends_an_open_break(self):
        loop, log = run("45:00", matches(("11:30", "20:00")), im_up_at=["10:00"])
        self.assertEqual(times_of(log, STAND_PARTIAL), [at("11:30")])  # 90 s
        self.assertEqual(times_of(log, PROMPT_HIDDEN), [at("11:30")])
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("41:30")])

    def test_12_a_countdown_can_become_an_open_break(self):
        loop, log = run("80:00", im_up_at=["30:10", "31:00", "45:00"])
        self.assertEqual(times_of(log, STAND_OPENED), [at("31:00")])
        self.assertEqual(times_of(log, STAND_COMPLETED), [at("45:00")])
        self.assertEqual(loop.last_break_s, at("14:50"))
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00"), at("75:00")])


class WindowTest(unittest.TestCase):
    def test_what_the_window_shows_through_a_break(self):
        loop, _ = run("29:59")
        self.assertEqual(loop.window, HIDDEN)
        loop, _ = run("30:00")
        self.assertEqual(loop.window, ASKING)
        loop, _ = run("30:40", im_up_at=["30:30"])
        self.assertEqual(loop.window, STANDING)
        self.assertEqual(loop.stand_left_s(at("30:40")), 110)
        loop, _ = run("32:32", im_up_at=["30:30"])
        self.assertEqual(loop.window, DONE)  # "Done" for 3 seconds
        loop, log = run("32:33", im_up_at=["30:30"])
        self.assertEqual(loop.window, HIDDEN)
        self.assertEqual(times_of(log, PROMPT_HIDDEN), [at("32:33")])

    def test_open_break_shows_how_long_you_have_been_away(self):
        loop, _ = run("12:00", im_up_at=["10:00"])
        self.assertEqual(loop.window, AWAY)
        self.assertEqual(loop.break_so_far_s(at("12:00")), 120)
        self.assertEqual(loop.break_kind(), "open break")
        self.assertIsNone(loop.stand_left_s(at("12:00")))

    def test_im_back_only_ends_an_open_break(self):
        loop, _ = run("30:20", im_up_at=["30:10"])  # a countdown
        self.assertEqual(loop.im_back(at("30:20")), [])
        self.assertEqual(loop.window, STANDING)

    def test_im_back_after_a_long_enough_break_shows_done(self):
        loop, _ = run("13:00", im_up_at=["10:00"])
        self.assertEqual(loop.im_back(at("13:00")), [IM_BACK, STAND_COMPLETED])
        self.assertEqual(loop.window, DONE)
        self.assertEqual(loop.sitting_s(at("13:00")), 0)

    def test_longest_stretch(self):
        loop, _ = run("40:00", im_up_at=["30:30"])  # prompt at 30:00, stand 30:30 to 32:30
        self.assertEqual(loop.longest_stretch_s(at("40:00")), at("30:30"))
        self.assertEqual(loop.longest_stretch_s(at("70:00")), at("37:30"))  # 32:30 to 70:00

    def test_unsure_hides_the_prompt_but_not_a_countdown(self):
        def state(t):
            return UNSURE if t >= at("30:20") else NOT_IN_MATCH
        loop, log = run("30:21", state)
        self.assertEqual(times_of(log, PROMPT_HIDDEN), [at("30:20")])
        loop, log = run("30:21", state, im_up_at=["30:10"])
        self.assertEqual(loop.window, STANDING)

    def test_a_match_starting_hides_done(self):
        loop, log = run("32:31", matches(("32:31", "40:00")), im_up_at=["30:30"])
        self.assertEqual(loop.window, HIDDEN)
        self.assertEqual(times_of(log, STAND_COMPLETED), [at("32:30")])

    def test_im_up_during_a_match_still_starts_a_break(self):
        loop, log = run("41:00", matches(("20:00", "45:00")), im_up_at=["40:00"])
        self.assertEqual(loop.window, AWAY)
        self.assertEqual(times_of(log, PROMPT_SHOWN), [])  # it never asked


class SettingsTest(unittest.TestCase):
    def test_chime_when_the_prompt_appears_and_optionally_again(self):
        _, log = run("33:00")
        self.assertEqual(times_of(log, CHIME), [at("30:00")])
        loop = BreakLoop(1800, 120, 60, start=0, repeat_chime_s=60)
        _, log = run("33:00", loop=loop)
        self.assertEqual(times_of(log, CHIME), [at("30:00"), at("31:00"), at("32:00"), at("33:00")])

    def test_remind_outside_games_off(self):
        loop = BreakLoop(1800, 120, 60, start=0, remind_outside_games=False)
        _, log = run("40:00", loop=loop, game_running=False)
        self.assertEqual(times_of(log, PROMPT_SHOWN), [])
        _, log = run("40:00", game_running=False)  # on by default
        self.assertEqual(times_of(log, PROMPT_SHOWN), [at("30:00")])

    def test_from_settings_and_fast(self):
        loop = BreakLoop.from_settings(config.DEFAULTS, start=0)
        self.assertEqual((loop.interval_s, loop.stand_s, loop.partial_credit_s), (1800, 120, 60))
        loop = BreakLoop.from_settings(config.DEFAULTS, start=0, fast=True)
        self.assertEqual((loop.interval_s, loop.stand_s, loop.partial_credit_s), (30, 12, 6))

    def test_the_clock_starts_when_rise_starts(self):
        loop = BreakLoop(1800, 120, 60, start=500)
        self.assertEqual(loop.sitting_s(600), 100)
        self.assertFalse(loop.is_due(2299))
        self.assertTrue(loop.is_due(2300))


if __name__ == "__main__":
    unittest.main()
