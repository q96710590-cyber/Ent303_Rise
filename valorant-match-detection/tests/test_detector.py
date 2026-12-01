"""Tests for the match detector (pure logic; runs on any OS).

The detector has no clock: each update() is one second, so feeding it a list
of readings is the fake clock. Seconds are counted from 1 here.
"""

import unittest

import config
from detector import IN_MATCH, MATCH_ENDED, MATCH_STARTED, NOT_IN_MATCH, UNSURE, Detector


def feed(detector, readings, game_running=True):
    """Feed one reading per second. Returns [(state, events)] for each second."""
    history = []
    for kbps in readings:
        events = detector.update(game_running, kbps)
        history.append((detector.state, events))
    return history


def first_second_in(history, state, after=0):
    """The first second (counting from 1) after `after` whose state is `state`."""
    for second, (seen, _) in enumerate(history, start=1):
        if second > after and seen == state:
            return second
    return None


def events_of(history):
    """[(second, event)] for every event in the history."""
    return [(second, event)
            for second, (_, events) in enumerate(history, start=1) for event in events]


class DefaultRulesTest(unittest.TestCase):
    """MVP.md's defaults: median of 10 s, enter 200 kbit/s for 10 s, exit 130 for 15 s."""

    def test_starts_unsure_while_the_game_runs(self):
        detector = Detector()
        history = feed(detector, [50] * 5)
        self.assertEqual(history[-1][0], UNSURE)
        self.assertIsNone(detector.m10)

    def test_median_needs_a_full_window(self):
        detector = Detector()
        feed(detector, [10, 20, 30, 40, 50, 60, 70, 80, 90])
        self.assertIsNone(detector.m10)
        feed(detector, [1000])
        self.assertEqual(detector.m10, 55)  # median of 10..90 and 1000

    def test_quiet_traffic_is_not_a_match_after_the_window_and_the_hold(self):
        history = feed(Detector(), [50] * 30)
        # The 10th second fills the window; 15 quiet medians later is second 24.
        self.assertEqual(first_second_in(history, NOT_IN_MATCH), 24)
        self.assertEqual(events_of(history), [])  # no match had started

    def test_busy_traffic_starts_a_match(self):
        history = feed(Detector(), [50] * 30 + [400] * 30)
        # From the 5th busy second (35) the median is (50 + 400) / 2 = 225,
        # which is at least 200; ten such seconds in a row ends at second 44.
        self.assertEqual(first_second_in(history, IN_MATCH), 44)
        self.assertEqual(events_of(history), [(44, MATCH_STARTED)])

    def test_quiet_traffic_after_a_match_ends_it(self):
        history = feed(Detector(), [50] * 30 + [400] * 30 + [50] * 30)
        # From the 6th quiet second (66) the median is 50; 15 in a row ends at 80.
        self.assertEqual(first_second_in(history, NOT_IN_MATCH, after=44), 80)
        self.assertEqual(events_of(history), [(44, MATCH_STARTED), (80, MATCH_ENDED)])

    def test_spikes_in_the_menus_dont_start_a_match(self):
        spiky = [50, 1100, 50, 1100, 50, 50, 1100, 50, 1100, 50]  # 4 spikes in every 10 s
        history = feed(Detector(), spiky * 6)
        self.assertNotIn(IN_MATCH, [state for state, _ in history])
        self.assertEqual(history[-1][0], NOT_IN_MATCH)

    def test_dips_in_a_match_dont_end_it(self):
        dipping = [400, 0, 400, 0, 400, 400, 0, 400, 0, 400]  # 4 dips in every 10 s
        history = feed(Detector(), [400] * 20 + dipping * 6)
        self.assertEqual(first_second_in(history, IN_MATCH), 19)
        self.assertEqual([state for state, _ in history[18:]], [IN_MATCH] * 62)


class HoldTest(unittest.TestCase):
    """A one-second window makes the median the reading itself, to test the holds alone."""

    def test_a_hold_restarts_when_the_reading_crosses_back(self):
        detector = Detector(window_s=1, enter_hold_s=3, exit_hold_s=3)
        history = feed(detector, [0, 0, 0, 500, 500, 0, 500, 500, 500])
        self.assertEqual(first_second_in(history, NOT_IN_MATCH), 3)
        self.assertEqual(first_second_in(history, IN_MATCH), 9)

    def test_thresholds_count_as_reached(self):
        detector = Detector(window_s=1, enter_hold_s=1, exit_hold_s=1)
        self.assertEqual(feed(detector, [200]), [(IN_MATCH, [MATCH_STARTED])])
        self.assertEqual(feed(detector, [131]), [(IN_MATCH, [])])  # between: no change
        self.assertEqual(feed(detector, [130]), [(NOT_IN_MATCH, [MATCH_ENDED])])


class MissingReadingsTest(unittest.TestCase):
    def test_no_reading_makes_it_unsure_at_once(self):
        detector = Detector()
        feed(detector, [50] * 30)
        self.assertEqual(feed(detector, [None]), [(UNSURE, [])])
        self.assertIsNone(detector.m10)

    def test_after_a_gap_it_stays_unsure_until_a_switch(self):
        detector = Detector()
        feed(detector, [50] * 30 + [None])
        history = feed(detector, [50] * 30)
        self.assertEqual(first_second_in(history, NOT_IN_MATCH), 24)  # a fresh window and hold
        self.assertEqual(events_of(history), [])

    def test_unsure_in_the_middle_of_a_match_is_not_a_new_match(self):
        detector = Detector()
        history = feed(detector, [400] * 30 + [None] * 3 + [400] * 30 + [50] * 30)
        self.assertEqual(history[30][0], UNSURE)
        # Quiet from second 64; the median is low from the 6th quiet second
        # (69), and 15 such seconds in a row ends at 83.
        self.assertEqual(events_of(history), [(19, MATCH_STARTED), (83, MATCH_ENDED)])

    def test_a_match_that_ends_while_unsure_still_ends(self):
        detector = Detector()
        history = feed(detector, [400] * 30 + [None] + [50] * 30)
        self.assertEqual(events_of(history), [(19, MATCH_STARTED), (55, MATCH_ENDED)])


class GameRunningTest(unittest.TestCase):
    def test_game_not_running_is_not_in_a_match(self):
        detector = Detector()
        self.assertEqual(detector.update(False, 999), [])
        self.assertEqual(detector.state, NOT_IN_MATCH)

    def test_game_closing_mid_match_ends_the_match(self):
        detector = Detector()
        feed(detector, [400] * 20)
        self.assertEqual(detector.update(False, None), [MATCH_ENDED])
        self.assertEqual(detector.state, NOT_IN_MATCH)

    def test_game_starting_makes_it_unsure_until_a_switch(self):
        detector = Detector()
        detector.update(False, None)
        history = feed(detector, [50] * 24)
        self.assertEqual(history[0][0], UNSURE)
        self.assertEqual(first_second_in(history, NOT_IN_MATCH), 24)


class SettingsTest(unittest.TestCase):
    def test_from_settings_reads_the_detector_group_of_config(self):
        detector = Detector.from_settings(config.DEFAULTS["detector"])
        self.assertEqual((detector.window_s, detector.enter_kbps, detector.exit_kbps,
                          detector.enter_hold_s, detector.exit_hold_s), (10, 200, 130, 10, 15))

    def test_enter_must_be_above_exit(self):
        with self.assertRaises(ValueError):
            Detector(enter_kbps=130, exit_kbps=130)

    def test_window_and_holds_must_be_at_least_a_second(self):
        with self.assertRaises(ValueError):
            Detector(exit_hold_s=0)


if __name__ == "__main__":
    unittest.main()
