"""Tests for console.py: a paused console must never hold Rise up."""

import os
import subprocess
import sys
import threading
import time
import unittest

from console import BackgroundPrinter

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PausedStream:
    """A stand-in console whose writes wait until resume() is called."""

    def __init__(self):
        self.text = ""
        self._running = threading.Event()

    def resume(self):
        self._running.set()

    def write(self, text):
        self._running.wait()
        self.text += text

    def flush(self):
        pass


class BackgroundPrinterTest(unittest.TestCase):
    def test_show_does_not_wait_for_a_paused_console(self):
        stream = PausedStream()
        printer = BackgroundPrinter(stream)
        started = time.monotonic()
        for n in range(100):
            printer.show(f"line {n}")
        self.assertLess(time.monotonic() - started, 0.5)
        stream.resume()
        printer.close()

    def test_lines_come_out_in_order_once_the_console_resumes(self):
        stream = PausedStream()
        printer = BackgroundPrinter(stream)
        printer.show("first")
        printer.show()
        printer.show("third")
        stream.resume()
        printer.close()
        self.assertEqual(stream.text, "first\n\nthird\n")

    def test_close_gives_up_on_a_console_that_stays_paused(self):
        printer = BackgroundPrinter(PausedStream())
        printer.show("never printed")
        started = time.monotonic()
        printer.close(timeout=0.2)
        self.assertLess(time.monotonic() - started, 1.0)


class QuickEditOffTest(unittest.TestCase):
    def test_does_nothing_without_a_console(self):
        result = subprocess.run(
            [sys.executable, "-c", "import console; print(console.quick_edit_off())"],
            cwd=PROJECT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), "False", result.stderr)


if __name__ == "__main__":
    unittest.main()
