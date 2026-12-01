"""Tests for the per-second traffic buckets (pure logic; runs on any OS)."""

import unittest

from sensors.traffic_buckets import (ArrivalLags, SecondBuckets, WaitTuner, kbps,
                                     last_whole_second_before, seconds_until_next_second)


class KbpsTest(unittest.TestCase):
    def test_125_bytes_a_second_is_1_kbit(self):
        self.assertEqual(kbps(125, 1), 1.0)

    def test_divides_by_the_seconds_covered(self):
        self.assertEqual(kbps(250_000, 2), 1000.0)

    def test_no_time_gives_zero_instead_of_dividing_by_zero(self):
        self.assertEqual(kbps(1000, 0), 0.0)


class SecondBucketsTest(unittest.TestCase):
    def test_nothing_is_ready_before_the_first_second(self):
        buckets = SecondBuckets(first_second=100)
        buckets.add(100, pid=7, sent=10, received=20)
        self.assertEqual(buckets.take(99), (0, {}))

    def test_adds_up_a_second_per_process(self):
        buckets = SecondBuckets(first_second=100)
        buckets.add(100, pid=7, sent=10, received=0)
        buckets.add(100, pid=7, sent=0, received=300)
        buckets.add(100, pid=8, sent=5, received=0)
        self.assertEqual(buckets.take(100), (1, {7: (10, 300), 8: (5, 0)}))

    def test_a_second_is_handed_out_only_once(self):
        buckets = SecondBuckets(first_second=100)
        buckets.add(100, pid=7, sent=10, received=0)
        buckets.take(100)
        self.assertEqual(buckets.take(100), (0, {}))

    def test_a_quiet_second_still_counts_as_time(self):
        buckets = SecondBuckets(first_second=100)
        self.assertEqual(buckets.take(100), (1, {}))

    def test_later_seconds_wait_their_turn(self):
        buckets = SecondBuckets(first_second=100)
        buckets.add(100, pid=7, sent=10, received=0)
        buckets.add(101, pid=7, sent=99, received=0)
        self.assertEqual(buckets.take(100), (1, {7: (10, 0)}))
        self.assertEqual(buckets.take(101), (1, {7: (99, 0)}))

    def test_seconds_merge_when_the_caller_falls_behind(self):
        buckets = SecondBuckets(first_second=100)
        buckets.add(100, pid=7, sent=10, received=1)
        buckets.add(102, pid=7, sent=30, received=3)
        self.assertEqual(buckets.take(102), (3, {7: (40, 4)}))

    def test_a_late_event_counts_in_the_next_second_so_no_bytes_are_lost(self):
        buckets = SecondBuckets(first_second=100)
        buckets.take(100)
        buckets.add(100, pid=7, sent=10, received=0)  # second 100 is already gone
        buckets.add(101, pid=7, sent=1, received=0)
        self.assertEqual(buckets.take(101), (1, {7: (11, 0)}))
        self.assertEqual(buckets.late_events, 1)


class WaitTunerTest(unittest.TestCase):
    def test_waits_longer_while_events_come_late(self):
        tuner = WaitTuner()
        self.assertEqual(tuner.wait_s, 0.2)
        self.assertEqual(tuner.update(events=100, late=93), 0.3)
        for _ in range(10):
            tuner.update(events=100, late=50)
        self.assertEqual(tuner.wait_s, 0.9)  # never more: reads must stay one a second

    def test_a_few_late_events_are_tolerated(self):
        tuner = WaitTuner()
        self.assertEqual(tuner.update(events=200, late=1), 0.2)  # 0.5%, under the 1% limit

    def test_tries_shorter_after_a_quiet_spell(self):
        tuner = WaitTuner()
        tuner.update(100, 50)
        tuner.update(100, 50)  # 0.4
        for _ in range(29):
            tuner.update(100, 0)
        self.assertEqual(tuner.wait_s, 0.4)
        tuner.update(100, 0)  # the 30th quiet read
        self.assertEqual(tuner.wait_s, 0.35)
        for _ in range(300):
            tuner.update(100, 0)
        self.assertEqual(tuner.wait_s, 0.2)  # never less

    def test_no_events_counts_as_quiet(self):
        tuner = WaitTuner(quiet_reads=1)
        tuner.update(100, 50)
        self.assertEqual(tuner.update(0, 0), 0.25)


class ArrivalLagsTest(unittest.TestCase):
    def test_percentiles(self):
        lags = ArrivalLags()
        self.assertIsNone(lags.percentile(0.5))
        for lag in range(100):
            lags.add(lag / 100)
        self.assertEqual(lags.percentile(0.5), 0.5)
        self.assertEqual(lags.percentile(0.99), 0.99)
        self.assertEqual(lags.percentile(1.0), 0.99)


class TimingTest(unittest.TestCase):
    def test_last_whole_second_before(self):
        self.assertEqual(last_whole_second_before(102.3), 101)
        self.assertEqual(last_whole_second_before(102.0), 101)  # 102 has only just begun
        self.assertEqual(last_whole_second_before(101.999), 100)

    def test_seconds_until_next_second(self):
        self.assertAlmostEqual(seconds_until_next_second(102.5, 0.02), 0.52)
        self.assertAlmostEqual(seconds_until_next_second(102.01, 0.02), 0.01)
        self.assertAlmostEqual(seconds_until_next_second(102.03, 0.02), 0.99)
        self.assertAlmostEqual(seconds_until_next_second(102.25), 0.75)


if __name__ == "__main__":
    unittest.main()
