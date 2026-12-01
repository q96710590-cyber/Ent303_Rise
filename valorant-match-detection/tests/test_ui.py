"""Tests for the prompt window's wording (Windows only: ui.py loads user32)."""

import sys
import unittest

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from ui import format_clock, format_duration, format_elapsed, format_since


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class WordingTest(unittest.TestCase):
    def test_stand_length(self):
        self.assertEqual(format_duration(120), "2 minutes")
        self.assertEqual(format_duration(60), "1 minute")
        self.assertEqual(format_duration(1800), "30 minutes")
        self.assertEqual(format_duration(12), "12 seconds")

    def test_time_since_the_last_break(self):
        self.assertEqual(format_since(45.7), "45 s")
        self.assertEqual(format_since(34 * 60 + 59), "34 min")

    def test_countdown_starts_at_2_00_and_ends_at_0_01(self):
        self.assertEqual(format_clock(120), "2:00")
        self.assertEqual(format_clock(83), "1:23")
        self.assertEqual(format_clock(82.4), "1:23")
        self.assertEqual(format_clock(0.2), "0:01")

    def test_time_on_an_open_break(self):
        self.assertEqual(format_elapsed(754.9), "12:34")
        self.assertEqual(format_elapsed(4325), "1:12:05")


if __name__ == "__main__":
    unittest.main()
