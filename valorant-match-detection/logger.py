"""Session logs (MVP.md, "Logs"): one folder per session in logs/, holding

- readings.csv: one row per second;
- events.csv: one row per event;
- summary.txt: written when Rise stops;
- config.json: a copy of the settings the session ran with.

Times (`t`) are seconds since Rise started, in both CSV files. Logs stay on
this PC: logs/ is in .gitignore. No screenshots, audio, keystrokes or window
titles are ever recorded.
"""

import csv
import json
import os
import threading
from datetime import datetime

import config

READING_COLUMNS = [
    "t", "wall_time", "game_running", "game_kbps", "game_send_kbps", "game_recv_kbps", "source",
    "pc_kbps", "game_cpu", "game_io_read_kbps", "game_io_write_kbps", "game_io_other_kbps",
    "idle_s", "m10", "state", "enter_kbps", "exit_kbps", "sitting_s", "due", "prompt_visible",
    "window", "countdown_s",
]
EVENT_COLUMNS = ["t", "wall_time", "event", "details"]
MATCH_WITHIN_S = 60  # a detected match end within this of a tester's mark counts as found


def cell(value):
    """A value as written to the CSV files."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return f"{value:.1f}"
    return str(value)


class SessionLog:
    """Writes one session's log folder. Safe to use from more than one thread."""

    def __init__(self, root="logs", suffix="", readings_name="readings.csv",
                 reading_columns=READING_COLUMNS):
        self.folder = os.path.join(root, datetime.now().strftime("%Y-%m-%d_%H%M%S") + suffix)
        os.makedirs(self.folder)
        self.started = datetime.now()
        self.events = []  # (t, event, details), for the summary
        self.closed = False
        self._lock = threading.Lock()
        self._columns = reading_columns
        with open(os.path.join(self.folder, "config.json"), "w", encoding="utf-8") as file:
            json.dump(config.load(), file, indent=2)
        self._readings_file = open(os.path.join(self.folder, readings_name), "w", newline="", encoding="utf-8")
        self._events_file = open(os.path.join(self.folder, "events.csv"), "w", newline="", encoding="utf-8")
        self._readings = csv.writer(self._readings_file)
        self._events = csv.writer(self._events_file)
        self._readings.writerow(reading_columns)
        self._events.writerow(EVENT_COLUMNS)

    def reading(self, row):
        """Write one second's readings, given as {column: value}."""
        with self._lock:
            if self.closed:
                return
            self._readings.writerow([cell(row.get(column)) for column in self._columns])
            self._readings_file.flush()

    def event(self, t, name, details=""):
        with self._lock:
            if self.closed:
                return
            self.events.append((t, name, details))
            self._events.writerow([cell(float(t)), now_text(), name, details])
            self._events_file.flush()

    def close(self, summary=None):
        """Write summary.txt (if given) and close the files. Safe to call twice."""
        with self._lock:
            if self.closed:
                return
            self.closed = True
            self._readings_file.close()
            self._events_file.close()
            if summary is not None:
                with open(os.path.join(self.folder, "summary.txt"), "w", encoding="utf-8") as file:
                    file.write(summary)


def now_text():
    return datetime.now().isoformat(timespec="seconds")


def match_marks(marks, detected, within_s=MATCH_WITHIN_S):
    """Pair each tester match-end mark with the nearest detected match end within `within_s`.

    Each detected end pairs with at most one mark. Returns (pairs, unmatched
    marks, unmatched detected ends), where pairs are (mark, detected) times.
    """
    free = sorted(detected)
    pairs, missed = [], []
    for mark in sorted(marks):
        near = [end for end in free if abs(end - mark) <= within_s]
        if near:
            best = min(near, key=lambda end: abs(end - mark))
            free.remove(best)
            pairs.append((mark, best))
        else:
            missed.append(mark)
    return pairs, missed, free


def clock_text(seconds):
    """1:23:45 or 23:45."""
    whole = int(round(seconds))
    hours, rest = divmod(whole, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def summary_text(events, session_s, longest_stretch_s, mode_line, started, stopped):
    """summary.txt (MVP.md, Logs), from the session's events."""
    def times(name):
        return [t for t, event, _ in events if event == name]

    def count(name):
        return len(times(name))

    marks, ends = times("TESTER_MATCH_END"), times("MATCH_ENDED")
    pairs, missed, unmarked = match_marks(marks, ends)
    lines = [
        "Rise session summary",
        f"From {started:%Y-%m-%d %H:%M:%S} to {stopped:%H:%M:%S} ({clock_text(session_s)})",
        mode_line,
        "",
        f"Longest stretch without a break: {clock_text(longest_stretch_s)}"
        " (it can include time away from the PC; idle_s in readings.csv shows when)",
        f"Prompts shown: {count('PROMPT_SHOWN')}",
        f"Breaks completed: {count('STAND_COMPLETED')}, partial: {count('STAND_PARTIAL')}",
        f"Wrong-time flags: {count('WRONG_TIME')}",
        "",
        f"Tester match-end marks: {len(marks)}; match ends detected: {len(ends)}",
    ]
    if pairs:
        delays = [end - mark for mark, end in pairs]
        lines.append(f"  Detected within {MATCH_WITHIN_S} s of a mark: {len(pairs)} of {len(marks)};"
                     f" average delay {sum(delays) / len(delays):.0f} s"
                     f" (longest {max(delays):.0f} s; negative means detected before the mark)")
    if missed:
        lines.append("  Marks with no detected end nearby, at t = " + ", ".join(f"{t:.0f}" for t in missed))
    if unmarked:
        lines.append("  Detected ends with no mark nearby, at t = " + ", ".join(f"{t:.0f}" for t in unmarked))
    errors = times("SENSOR_ERROR")
    if errors:
        lines += ["", f"Sensor errors: {len(errors)} (see events.csv)"]
    return "\n".join(lines) + "\n"
