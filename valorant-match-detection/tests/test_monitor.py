"""Tests for the monitor's arithmetic (Windows only: monitor.py loads the ETW sensor)."""

import sys
import unittest

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from monitor import bytes_for_pids, mean_of_last


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class MonitorMathTest(unittest.TestCase):
    def test_bytes_for_pids_adds_up_only_the_wanted_processes(self):
        by_pid = {10: (100, 1000), 11: (5, 50), 99: (7, 7)}
        self.assertEqual(bytes_for_pids(by_pid, {10, 11}), (105, 1050))

    def test_bytes_for_pids_with_a_silent_process(self):
        self.assertEqual(bytes_for_pids({10: (1, 2)}, {10, 12}), (1, 2))
        self.assertEqual(bytes_for_pids({}, {10}), (0, 0))

    def test_mean_of_last_uses_only_the_most_recent_values(self):
        self.assertEqual(mean_of_last([100, 1, 2, 3], 3), 2)

    def test_mean_of_last_with_fewer_values_than_asked_for(self):
        self.assertEqual(mean_of_last([4, 6], 60), 5)

    def test_mean_of_last_with_no_values(self):
        self.assertEqual(mean_of_last([], 60), 0.0)


if __name__ == "__main__":
    unittest.main()
