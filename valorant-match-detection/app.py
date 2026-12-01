"""Runs Rise: the break loop with its prompt window, hotkeys and session logs
(MVP.md, build stages 3 and 4).

Two modes:
- normal (python rise.py): the detector decides whether a match is on, from
  the game's network traffic. That needs admin (run_rise_admin.bat); without
  it Rise falls back to whole-PC traffic, for development only.
- simulate (--simulate): no game or detector; the game counts as running and
  Ctrl+Alt+S toggles a pretend match.

tkinter runs on the main thread and calls tick() 10 times a second. The
sensors (normal mode) and the hotkeys run on their own threads and hand over
their readings and key presses through queues, so the detector, the loop and
the logs are used from the main thread only. The one exception: if the console
window is closed, the summary is written from Windows' close handler.
"""

import queue
import signal
import time
import tkinter as tk
import traceback
import winsound
from datetime import datetime

import console
from console import BackgroundPrinter
from detector import IN_MATCH, NOT_IN_MATCH, UNSURE, Detector
from hotkeys import Hotkeys, describe
from logger import SessionLog, now_text, summary_text
from loop import (ASKING, AWAY, CHIME, DONE, IM_BACK, PROMPT_HIDDEN, PROMPT_SHOWN, STAND_COMPLETED,
                  STAND_OPENED, STAND_PARTIAL, STAND_STARTED, STANDING, BreakLoop)
from sensors.sampler import ETW, Sampler
from sensors.system import idle_seconds
from ui import PromptWindow, format_clock, format_duration, format_elapsed, format_since

NORMAL = "normal"
SIMULATE = "simulate"
TICK_MS = 100
TEST_PROMPT_S = 5  # how long Ctrl+Alt+T shows the window

HOTKEY_NAMES = {
    "im_up": "I'm up (and I'm back)",
    "wrong_time": "wrong time",
    "match_end_mark": "a match just ended",
    "test_prompt": "test prompt",
    "simulate_toggle": "pretend match on/off",
}


def elapsed(seconds):
    """Time since Rise started, as h:mm:ss or mm:ss, for the console."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60:02d}:{rest % 60:02d}"


def fmt(value, unit=""):
    return "-" if value is None else f"{value:.0f}{unit}"


class App:
    def __init__(self, settings, mode=NORMAL, fast=False, log_root="logs"):
        self.mode = mode
        self.fast = fast
        self.printer = BackgroundPrinter()
        self.started = time.monotonic()
        self.loop = BreakLoop.from_settings(settings, start=self.started, fast=fast)
        self.process_names = settings["game_process_names"]
        self.keys = {action: keys for action, keys in settings["hotkeys"].items()
                     if mode == SIMULATE or action != "simulate_toggle"}
        self.presses = queue.Queue()
        self.readings = queue.Queue()
        self.hotkeys = Hotkeys(self.keys, self.presses.put)
        if mode == NORMAL:
            self.detector = Detector.from_settings(settings["detector"])
            self.sampler = Sampler(self.process_names, self.readings.put)
            self.match_state = UNSURE  # until the first reading
            self.game_running = False
        else:
            self.detector = None
            self.sampler = None
            self.match_state = NOT_IN_MATCH
            self.game_running = True
        self.last_reading = None
        self.test_until = None
        self.status_every = 10 if fast or mode == SIMULATE else 60
        self.next_status = self.started + self.status_every
        self.next_simulated_row = self.started + 1
        self.stopping = False
        self.window = PromptWindow(on_button=lambda: self.handle("im_up", time.monotonic()))
        self.root = self.window.root
        self.log = SessionLog(log_root, suffix="_simulate" if mode == SIMULATE else "")

    # --- Starting and stopping ---------------------------------------------

    def run(self):
        self.hotkeys.start()
        if self.sampler:
            self.sampler.start()
        self.say_intro()
        failed = "; ".join(f"{action}: {why}" for action, why in self.hotkeys.failed.items())
        self.log_event(time.monotonic(), "APP_START",
                       self.mode_line() + (f"; hotkeys not registered: {failed}" if failed else ""))
        signal.signal(signal.SIGINT, lambda signum, frame: setattr(self, "stopping", True))
        console.on_close(self.finish_log)
        self.root.after(0, self.tick)
        try:
            self.root.mainloop()
        finally:
            self.shutdown()
        return 0

    def shutdown(self):
        self.hotkeys.stop()
        if self.sampler:
            self.sampler.stop()
        self.finish_log()
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        self.say(f"Stopped. Logs: {self.log.folder}")
        self.printer.close()

    def finish_log(self):
        """APP_STOP, then summary.txt. Called on Ctrl+C, or when the console window closes."""
        now = time.monotonic()
        self.log_event(now, "APP_STOP")
        self.log.close(summary_text(
            list(self.log.events), now - self.started, self.loop.longest_stretch_s(now),
            self.mode_line(), self.log.started, datetime.now()))

    # --- Every tick ----------------------------------------------------------

    def tick(self):
        if self.stopping:
            self.root.quit()
            return
        try:
            now = time.monotonic()
            while not self.presses.empty():
                self.handle(self.presses.get(), now)
            readings = []
            while not self.readings.empty():
                readings.append(self.readings.get())
            for reading in readings:
                self.feed_detector(reading, now)
            self.report(self.loop.update(now, self.match_state, self.game_running), now)
            for reading in readings:
                if reading is not None:
                    self.write_rows(reading, now)
            if self.mode == SIMULATE and now >= self.next_simulated_row:
                self.write_rows(None, now)
                self.next_simulated_row += 1
            self.draw(now)
            if now >= self.next_status:
                self.say(f"[{elapsed(now - self.started)}] {self.status(now)}")
                self.next_status += self.status_every
        except Exception:
            self.say("ERROR: Rise stopped because of a bug:\n" + traceback.format_exc())
            self.stopping = True
        self.root.after(TICK_MS, self.tick)

    def feed_detector(self, reading, now):
        if reading is None:  # the sampler's ETW trace stopped
            self.log_event(now, "SENSOR_ERROR", "the ETW trace stopped; no prompts until Rise is restarted")
            self.match_state = UNSURE
            return
        for error in reading.errors:
            self.log_event(now, "SENSOR_ERROR", error)
        if reading.seconds > 1:
            self.log_event(now, "SENSOR_ERROR", f"Rise fell behind: one reading covers {reading.seconds} s")
        for _ in range(reading.seconds):
            for event in self.detector.update(reading.game_running, reading.detector_kbps):
                self.log_event(now, event, f"m10 {fmt(self.detector.m10)} kbit/s")
        self.match_state = self.detector.state
        self.game_running = reading.game_running
        self.last_reading = reading

    def write_rows(self, reading, now):
        """readings.csv: one row per second the reading covers (simulate mode: one row a second)."""
        loop = self.loop
        seconds = reading.seconds if reading else 1
        for i in range(seconds):
            row = {
                "t": now - self.started - (seconds - 1 - i), "wall_time": now_text(),
                "state": self.match_state, "sitting_s": loop.sitting_s(now), "due": loop.is_due(now),
                "prompt_visible": self.window.is_visible(), "window": loop.window,
                "countdown_s": loop.stand_left_s(now),
            }
            if self.detector:
                row.update(m10=self.detector.m10, enter_kbps=self.detector.enter_kbps,
                           exit_kbps=self.detector.exit_kbps)
            if reading:
                row.update(
                    game_running=reading.game_running, game_kbps=reading.game_kbps,
                    game_send_kbps=reading.game_send_kbps, game_recv_kbps=reading.game_recv_kbps,
                    source=reading.source, pc_kbps=reading.pc_kbps, game_cpu=reading.game_cpu,
                    game_io_read_kbps=reading.game_io_read_kbps, game_io_write_kbps=reading.game_io_write_kbps,
                    game_io_other_kbps=reading.game_io_other_kbps, idle_s=reading.idle_s)
            else:
                row.update(game_running=True, source="simulate", idle_s=idle_seconds())
            self.log.reading(row)

    # --- Key presses and events ----------------------------------------------

    def handle(self, action, now):
        """A hotkey or the window's button."""
        if action == "im_up":
            break_lasted = self.loop.break_so_far_s(now)
            self.report(self.loop.im_up(now), now, break_lasted)
        elif action == "wrong_time":
            self.log_event(now, "WRONG_TIME", self.status(now))
        elif action == "match_end_mark":
            self.log_event(now, "TESTER_MATCH_END", self.status(now))
        elif action == "test_prompt":
            self.test_until = now + TEST_PROMPT_S
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
            self.say(f"[{elapsed(now - self.started)}] test prompt for {TEST_PROMPT_S} s")
        elif action == "simulate_toggle" and self.mode == SIMULATE:
            self.match_state = NOT_IN_MATCH if self.match_state == IN_MATCH else IN_MATCH
            started = self.match_state == IN_MATCH
            self.log_event(now, "MATCH_STARTED" if started else "MATCH_ENDED", "pretend match (Ctrl+Alt+S)")
            self.report(self.loop.update(now, self.match_state, self.game_running), now)
        self.draw(now)

    def report(self, events, now, break_lasted=None):
        """Log the loop's events, and play the chime."""
        loop = self.loop
        for event in events:
            if event == CHIME:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
                continue
            details = {
                PROMPT_SHOWN: f"{format_since(loop.sitting_s(now))} since the last break",
                PROMPT_HIDDEN: f"match state {self.match_state}",
                STAND_STARTED: loop.break_kind() or "",
                STAND_OPENED: "the countdown became an open break",
                IM_BACK: f"after {format_elapsed(break_lasted)}" if break_lasted is not None else "",
                STAND_COMPLETED: f"lasted {format_elapsed(loop.last_break_s or 0)}",
                STAND_PARTIAL: f"lasted {format_elapsed(loop.last_break_s or 0)}",
            }.get(event, "")
            self.log_event(now, event, details)

    def log_event(self, now, name, details=""):
        self.log.event(round(now - self.started, 1), name, details)
        self.say(f"[{elapsed(now - self.started)}] {name:<16} {details}")

    # --- The window ----------------------------------------------------------

    def draw(self, now):
        loop = self.loop
        im_up_keys = describe(self.keys["im_up"])
        if loop.window == ASKING:
            self.window.show(f"Time to stand up: {format_duration(loop.stand_s)}",
                             f"{format_since(loop.sitting_s(now))} since your last break",
                             button=f"I'm up   {im_up_keys}")
        elif loop.window == STANDING:
            self.window.show(f"Standing… {format_clock(loop.stand_left_s(now))} left")
        elif loop.window == AWAY:
            self.window.show(f"On a break · {format_elapsed(loop.break_so_far_s(now))}",
                             "No prompts until you're back", button=f"I'm back   {im_up_keys}")
        elif loop.window == DONE:
            self.window.show("Done")
        elif self.test_until and now < self.test_until:
            self.window.show("Test prompt", f"Rise's prompt window. It closes in {TEST_PROMPT_S} s.")
        else:
            self.window.hide()

    # --- Console ---------------------------------------------------------------

    def status(self, now):
        parts = [f"match: {self.match_state}"]
        if self.detector:
            game = self.last_reading.detector_kbps if self.last_reading else None
            parts.append(f"traffic {fmt(game)} kbit/s, m10 {fmt(self.detector.m10)}")
        parts += [f"since last break: {format_since(self.loop.sitting_s(now))}",
                  f"due: {'yes' if self.loop.is_due(now) else 'no'}", f"window: {self.loop.window}"]
        return ", ".join(parts)

    def mode_line(self):
        fast = " (--fast)" if self.fast else ""
        if self.mode == SIMULATE:
            return f"Mode: simulate{fast}: pretend match toggled with Ctrl+Alt+S"
        detector = self.detector
        thresholds = (f"in a match at >= {detector.enter_kbps:g} kbit/s for {detector.enter_hold_s} s,"
                      f" out at <= {detector.exit_kbps:g} for {detector.exit_hold_s} s")
        if self.sampler.source == ETW:
            return (f"Mode: normal{fast}: game traffic from ETW ({self.sampler.etw_session});"
                    f" game: {', '.join(self.process_names)}; {thresholds}")
        return (f"Mode: normal{fast}, FALLBACK: whole-PC traffic because ETW couldn't start"
                f" (development only); {thresholds}")

    def say_intro(self):
        loop = self.loop
        self.say(f"Rise. {self.mode_line()}")
        if self.sampler and self.sampler.source != ETW:
            self.say(f"WARNING: no per-process traffic: {self.sampler.etw_problem}")
            self.say("Real-match tests need administrator rights: use run_rise_admin.bat")
        self.say(f"Break every {format_duration(loop.interval_s)}, stand {format_duration(loop.stand_s)},"
                 f" partial credit after {format_duration(loop.partial_credit_s)}.")
        for action, keys in self.keys.items():
            if action in self.hotkeys.failed:
                self.say(f"  WARNING: {HOTKEY_NAMES.get(action, action)}: {self.hotkeys.failed[action]}")
            else:
                self.say(f"  {describe(keys):<12} {HOTKEY_NAMES.get(action, action)}")
        self.say(f"Logs: {self.log.folder}")
        self.say("Press Ctrl+C in this window to stop.")
        self.say()

    def say(self, text=""):
        self.printer.show(text)
