"""Tests for the no-admin sensors, run against this Python process (Windows only)."""

import os
import sys
import time
import unittest

import psutil

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    from sensors.system import GameProcesses, idle_seconds


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class GameProcessesTest(unittest.TestCase):
    def test_reads_cpu_and_io_from_the_second_reading(self):
        own_name = psutil.Process(os.getpid()).name()
        game = GameProcesses([own_name])
        first = game.read()
        self.assertTrue(first.running)
        self.assertIn(os.getpid(), first.pids)
        self.assertIsNone(first.cpu)  # no baseline yet
        sum(i * i for i in range(200_000))  # some work to measure
        with open(__file__, "rb") as file:
            file.read()
        time.sleep(0.2)
        second = game.read()
        self.assertIsNotNone(second.cpu)
        self.assertGreaterEqual(second.cpu, 0)
        self.assertIsNotNone(second.io_read_kbps)
        self.assertEqual(second.errors, [])

    def test_no_game_running(self):
        reading = GameProcesses(["no-such-game-rise-test.exe"]).read()
        self.assertFalse(reading.running)
        self.assertIsNone(reading.cpu)


@unittest.skipUnless(ON_WINDOWS, "Windows only")
class IdleTest(unittest.TestCase):
    def test_idle_seconds_is_a_number(self):
        idle = idle_seconds()
        self.assertIsInstance(idle, float)
        self.assertGreaterEqual(idle, 0)


if __name__ == "__main__":
    unittest.main()
