"""Tests for replay: reading recordings, and MVP.md's stage 2 check on the 21 Oct fixture."""

import os
import tempfile
import unittest

import config
from detector import IN_MATCH, MATCH_STARTED, NOT_IN_MATCH, UNSURE, Detector
from replay import Second, read_seconds, replay

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "fixtures", "valorant_cn_deathmatch_2026-10-21.csv")
LOBBY = "lobby, party voice"
DEATHMATCH = "deathmatch, party voice"


class FixtureTest(unittest.TestCase):
    def test_stage_2_check(self):
        """MVP.md, build stage 2: with the default settings, UNSURE -> NOT_IN_MATCH
        about 23 s into the lobby recording, then IN_MATCH about 15 s into the
        deathmatch recording, with no other switches (allowing +-2 s)."""
        detector = Detector.from_settings(config.DEFAULTS["detector"])
        switches = replay(read_seconds(FIXTURE), detector)
        self.assertEqual([(s.old_state, s.new_state) for s in switches],
                         [(UNSURE, NOT_IN_MATCH), (NOT_IN_MATCH, IN_MATCH)])
        to_lobby, to_match = switches
        self.assertEqual(to_lobby.second.recording, LOBBY)
        self.assertAlmostEqual(to_lobby.second.t, 23, delta=2)
        self.assertEqual(to_match.second.recording, DEATHMATCH)
        self.assertAlmostEqual(to_match.second.t, 15, delta=2)
        self.assertEqual(to_match.events, [MATCH_STARTED])

    def test_fixture_is_read_once_a_second_as_one_stream(self):
        seconds = read_seconds(FIXTURE)
        self.assertEqual([s.t for s in seconds if s.recording == LOBBY], list(range(29)))
        self.assertEqual([s.t for s in seconds if s.recording == DEATHMATCH], list(range(40)))
        self.assertEqual(seconds[0].recording, LOBBY)  # lobby first
        self.assertTrue(all(s.game_running for s in seconds))
        self.assertAlmostEqual(seconds[29].kbps, 100)  # 0.1 Mbps


class RiseLogTest(unittest.TestCase):
    def test_reads_a_monitor_log(self):
        text = ("t,wall_time,pids,send_kbps,recv_kbps,game_kbps,source,pc_kbps\n"
                "1,x,2,1.0,1.0,2.0,etw,10\n"
                "2,x,2,100.0,200.0,300.0,etw,10\n"
                "5,x,2,10.0,38.5,48.5,etw,10\n"  # Rise fell behind: covers seconds 3 to 5
                "6,x,0,0.0,0.0,0.0,etw,10\n"  # the game had closed
                "7,x,2,,,,pc-wide,10\n")  # no per-process reading
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "monitor.csv")
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)
            seconds = read_seconds(path)
        self.assertEqual(seconds, [
            Second("", 1, True, 2.0),
            Second("", 2, True, 300.0),
            Second("", 3, True, None),
            Second("", 4, True, None),
            Second("", 5, True, None),
            Second("", 6, False, 0.0),
            Second("", 7, True, None),
        ])

    def test_reads_a_session_log(self):
        text = ("t,game_running,game_kbps,source,pc_kbps\n"
                "1.2,1,350.0,etw,9000.0\n"
                "2.2,0,0.0,etw,9000.0\n"
                "3.2,1,,pc-wide,800.0\n"
                "4.2,1,,simulate,\n")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "readings.csv")
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)
            seconds = read_seconds(path)
        self.assertEqual(seconds, [Second("", 1, True, 350.0), Second("", 2, False, 0.0),
                                   Second("", 3, True, 800.0), Second("", 4, True, None)])

    def test_unknown_layout_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "other.csv")
            with open(path, "w", encoding="utf-8") as file:
                file.write("a,b\n1,2\n")
            with self.assertRaises(ValueError):
                read_seconds(path)


class ReplayTest(unittest.TestCase):
    def test_reports_each_switch_and_calls_back_every_second(self):
        seconds = [Second("", t, True, 500) for t in range(1, 4)]
        seen = []
        switches = replay(seconds, Detector(window_s=1, enter_hold_s=2, exit_hold_s=2),
                          lambda second, detector, events: seen.append(detector.state))
        self.assertEqual(seen, [UNSURE, IN_MATCH, IN_MATCH])
        self.assertEqual([(s.second.t, s.new_state, s.events) for s in switches],
                         [(2, IN_MATCH, [MATCH_STARTED])])


if __name__ == "__main__":
    unittest.main()
