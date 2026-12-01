"""The --replay mode: feeds recorded traffic into the detector, one second at a time.

It reads two kinds of CSV:

- The team's Task Manager recordings in tests/fixtures/ (columns `recording`,
  `t_seconds`, `valorant_network_mbps`, ...). They have a row every 0.5 s, so
  only the rows on whole seconds are used, and the recordings in a file play
  one after another as a single stream.
- Rise's own monitor.csv logs: one row per second, with `game_kbps` and the
  number of game processes found (`pids`). A row that covers several seconds,
  because Rise fell behind, counts as no reading for each of those seconds.
- Rise's session logs, readings.csv: one row per second, with `game_running`.
  The detector's input is `game_kbps` (source etw) or `pc_kbps` (source
  pc-wide); a simulate-mode log has no traffic to replay.

No Windows calls, so its tests run anywhere.
"""

import csv
import os
import time
from dataclasses import dataclass

from detector import Detector


@dataclass
class Second:
    recording: str  # the recording's name; "" for Rise's own logs
    t: int  # seconds into that recording
    game_running: bool
    kbps: float | None  # None: no traffic reading for this second


@dataclass
class Switch:
    second: Second
    old_state: str
    new_state: str
    events: list


def read_seconds(path):
    """The recording at `path` as a list of Seconds, in order."""
    with open(path, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    columns = rows[0].keys() if rows else ()
    if "valorant_network_mbps" in columns:
        return _fixture_seconds(rows)
    if "game_running" in columns:
        return _session_seconds(rows)
    if "game_kbps" in columns:
        return _rise_log_seconds(rows)
    raise ValueError(f"{path}: not a fixture or a Rise log (columns: {', '.join(columns)})")


def _fixture_seconds(rows):
    seconds = []
    for row in rows:
        t = float(row["t_seconds"])
        if t.is_integer():
            mbps = row["valorant_network_mbps"]
            kbps = float(mbps) * 1000 if mbps else None  # 1 Mbps = 1,000 kbit/s
            seconds.append(Second(row["recording"], int(t), True, kbps))
    return seconds


def _rise_log_seconds(rows):
    seconds = []
    previous_t = 0
    for row in rows:
        t = int(row["t"])
        running = int(row["pids"]) > 0
        covers_one_second = t - previous_t == 1
        kbps = float(row["game_kbps"]) if row["game_kbps"] and covers_one_second else None
        for missing in range(previous_t + 1, t):
            seconds.append(Second("", missing, running, None))
        seconds.append(Second("", t, running, kbps))
        previous_t = t
    return seconds


def _session_seconds(rows):
    seconds = []
    for row in rows:
        column = {"etw": "game_kbps", "pc-wide": "pc_kbps"}.get(row["source"])
        value = row[column] if column else ""
        seconds.append(Second("", round(float(row["t"])), row["game_running"] == "1",
                              float(value) if value else None))
    return seconds


def replay(seconds, detector, on_second=None):
    """Feed every second to the detector. Returns the state switches, as Switches.

    on_second(second, detector, events) is called after each second, if given.
    """
    switches = []
    for second in seconds:
        old_state = detector.state
        events = detector.update(second.game_running, second.kbps)
        if detector.state != old_state:
            switches.append(Switch(second, old_state, detector.state, events))
        if on_second:
            on_second(second, detector, events)
    return switches


def where(second):
    if second.recording:
        return f"{second.recording}, {second.t} s"
    return f"t {second.t}"


def run(path, detector_settings, speed=1.0):
    """Replay a recording, printing each second. speed 0 means no pauses."""
    seconds = read_seconds(path)
    detector = Detector.from_settings(detector_settings)
    pace = "no pauses" if speed == 0 else f"{speed:g}x real time"
    print(f"Replaying {os.path.basename(path)}: {len(seconds)} s, {pace}.")
    print(f"Detector: median of {detector.window_s} s; in a match once it is >= "
          f"{detector.enter_kbps:g} kbit/s for {detector.enter_hold_s} s, out once it is <= "
          f"{detector.exit_kbps:g} kbit/s for {detector.exit_hold_s} s.")
    print()
    print(f"{'where':>32}  {'kbit/s':>8}  {'median':>8}  state")
    next_tick = time.monotonic()

    def show(second, detector, events):
        nonlocal next_tick
        kbps = "-" if second.kbps is None else f"{second.kbps:.0f}"
        m10 = "-" if detector.m10 is None else f"{detector.m10:.0f}"
        marks = "".join(f"  <-- {event}" for event in events)
        print(f"{where(second):>32}  {kbps:>8}  {m10:>8}  {detector.state}{marks}", flush=True)
        if speed:
            next_tick += 1 / speed
            time.sleep(max(0.0, next_tick - time.monotonic()))

    switches = replay(seconds, detector, show)
    print()
    print("State switches:")
    for switch in switches:
        events = f" ({', '.join(switch.events)})" if switch.events else ""
        print(f"  {where(switch.second)}: {switch.old_state} -> {switch.new_state}{events}")
    if not switches:
        print("  none")
    return 0
