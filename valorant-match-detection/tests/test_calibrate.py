"""Tests for --calibrate's arithmetic and how it updates config.json (Windows only: it loads ETW)."""

import json
import os
import sys
import tempfile
import unittest

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from calibrate import thresholds, write_thresholds


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class CalibrateTest(unittest.TestCase):
    def test_thresholds_follow_mvp_formulas(self):
        # 11 Nov levels: L = 6, M = 404 -> enter 6 + 199 = 205, exit 6 + 99.5 = 105.5
        enter, exit_, too_close = thresholds(6, 404)
        self.assertEqual(enter, 205)
        self.assertIn(exit_, (105, 106))
        self.assertFalse(too_close)

    def test_warns_when_levels_are_too_close(self):
        self.assertTrue(thresholds(100, 150)[2])
        self.assertFalse(thresholds(100, 200)[2])

    def test_writes_only_the_two_thresholds(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.json")
            with open(path, "w", encoding="utf-8") as file:
                json.dump({"interval_minutes": 45, "detector": {"window_s": 10, "enter_kbps": 200}}, file)
            write_thresholds(250, 140, path)
            with open(path, encoding="utf-8") as file:
                settings = json.load(file)
        self.assertEqual(settings, {"interval_minutes": 45,
                                    "detector": {"window_s": 10, "enter_kbps": 250, "exit_kbps": 140}})


if __name__ == "__main__":
    unittest.main()
