"""Tests for the session logs and summary (runs on any OS)."""

import csv
import os
import tempfile
import unittest
from datetime import datetime

from logger import SessionLog, cell, clock_text, match_marks, summary_text


class MatchMarksTest(unittest.TestCase):
    def test_pairs_each_mark_with_the_nearest_end_within_60_s(self):
        pairs, missed, unmarked = match_marks(marks=[100, 1000], detected=[131, 140, 2000])
        self.assertEqual(pairs, [(100, 131)])
        self.assertEqual(missed, [1000])
        self.assertEqual(unmarked, [140, 2000])

    def test_a_detected_end_counts_for_one_mark_only(self):
        pairs, missed, _ = match_marks(marks=[100, 105], detected=[130])
        self.assertEqual(pairs, [(100, 130)])
        self.assertEqual(missed, [105])

    def test_detection_can_come_before_a_late_mark(self):
        pairs, _, _ = match_marks(marks=[200], detected=[180])
        self.assertEqual(pairs, [(200, 180)])


class SummaryTest(unittest.TestCase):
    def test_summary_counts_and_delays(self):
        events = [(0, "APP_START", ""), (1800, "PROMPT_SHOWN", ""), (1830, "STAND_STARTED", ""),
                  (1950, "STAND_COMPLETED", ""), (2400, "TESTER_MATCH_END", ""),
                  (2431, "MATCH_ENDED", ""), (3000, "WRONG_TIME", ""), (3100, "STAND_PARTIAL", "")]
        text = summary_text(events, session_s=3725, longest_stretch_s=1830, mode_line="Mode: test",
                            started=datetime(2026, 11, 25, 18, 0, 0), stopped=datetime(2026, 11, 25, 19, 2, 5))
        self.assertIn("(1:02:05)", text)
        self.assertIn("Longest stretch without a break: 30:30", text)
        self.assertIn("Prompts shown: 1", text)
        self.assertIn("Breaks completed: 1, partial: 1", text)
        self.assertIn("Wrong-time flags: 1", text)
        self.assertIn("1 of 1; average delay 31 s", text)

    def test_clock_text(self):
        self.assertEqual(clock_text(59.6), "1:00")
        self.assertEqual(clock_text(3725), "1:02:05")


class SessionLogTest(unittest.TestCase):
    def test_writes_the_folder(self):
        with tempfile.TemporaryDirectory() as root:
            log = SessionLog(root, suffix="_test")
            log.reading({"t": 1.04, "game_running": True, "state": "UNSURE", "m10": None})
            log.event(1.5, "APP_START", "mode test")
            log.close("summary\n")
            log.event(2.0, "IGNORED")  # after close: ignored, not an error
            names = sorted(os.listdir(log.folder))
            self.assertEqual(names, ["config.json", "events.csv", "readings.csv", "summary.txt"])
            with open(os.path.join(log.folder, "readings.csv"), encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual((rows[0]["t"], rows[0]["game_running"], rows[0]["m10"]), ("1.0", "1", ""))
            with open(os.path.join(log.folder, "events.csv"), encoding="utf-8") as file:
                self.assertEqual([row["event"] for row in csv.DictReader(file)], ["APP_START"])

    def test_cell(self):
        self.assertEqual([cell(None), cell(False), cell(2.345), cell(7)], ["", "0", "2.3", "7"])


if __name__ == "__main__":
    unittest.main()
