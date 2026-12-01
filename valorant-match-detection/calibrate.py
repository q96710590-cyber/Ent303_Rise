"""--calibrate (MVP.md, Detector): measures this PC's game traffic in the menus
and in a match, then writes the detector's thresholds to config.json.

The lobby level L is the median of 60 seconds of game traffic in the menus,
and the match level M the median of 120 seconds in a match. Then
enter = L + 0.5 x (M - L) and exit = L + 0.25 x (M - L). It warns when
M < 2 x L: the levels are then too close for reliable detection.

Needs admin (ETW) and the game. The player starts each measurement with Enter
in the console, or with the match-mark hotkey from inside the game. The
readings go to logs/<time>_calibrate/.
"""

import copy
import json
import os
import queue
import statistics
import sys
import threading
import time

import config
from hotkeys import Hotkeys, describe
from logger import SessionLog, now_text
from sensors.etw_net import EtwError, EtwNetSensor
from sensors.system import find_pids
from sensors.traffic_buckets import kbps

LOBBY_S = 60
MATCH_S = 120
COLUMNS = ["t", "wall_time", "phase", "game_running", "game_kbps", "game_send_kbps", "game_recv_kbps"]


def thresholds(lobby_kbps, match_kbps):
    """(enter_kbps, exit_kbps, too_close) from the lobby and match levels."""
    spread = match_kbps - lobby_kbps
    enter = round(lobby_kbps + 0.5 * spread)
    exit_ = round(lobby_kbps + 0.25 * spread)
    return enter, exit_, match_kbps < 2 * lobby_kbps


def write_thresholds(enter_kbps, exit_kbps, path=config.CONFIG_PATH):
    """Set detector.enter_kbps and detector.exit_kbps in config.json, keeping everything else."""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            settings = json.load(file)
    else:
        settings = copy.deepcopy(config.DEFAULTS)
    settings.setdefault("detector", {}).update(enter_kbps=enter_kbps, exit_kbps=exit_kbps)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(settings, file, indent=2)
        file.write("\n")


class Calibration:
    def __init__(self, settings, config_path=config.CONFIG_PATH, log_root="logs"):
        self.names = settings["game_process_names"]
        self.mark_keys = settings["hotkeys"]["match_end_mark"]
        self.config_path = config_path
        self.log_root = log_root
        self.go = queue.Queue()
        self.started = time.monotonic()

    def run(self):
        sensor = EtwNetSensor()
        try:
            sensor.start()
        except EtwError as error:
            print(f"Can't calibrate: {error}")
            if error.needs_admin:
                print("Calibrating needs administrator rights: run_rise_admin.bat --calibrate")
            return 1
        self.sensor = sensor
        hotkey = Hotkeys({"go": self.mark_keys}, self.go.put)
        hotkey.start()
        threading.Thread(target=self._read_enter, daemon=True).start()
        self.log = SessionLog(self.log_root, suffix="_calibrate", readings_name="calibration.csv",
                              reading_columns=COLUMNS)
        mark = describe(self.mark_keys) + (" (not available: " + hotkey.failed["go"] + ")"
                                           if "go" in hotkey.failed else "")
        try:
            print(f"Calibrating the match detector for this PC. Game: {', '.join(self.names)}.")
            self.wait_for_game()
            print(f"\n1. Stay in VALORANT's menus and don't queue. Press Enter here, or {mark},"
                  f" to measure {LOBBY_S} s of menu traffic.")
            self.wait_for_go()
            lobby = self.measure("lobby", LOBBY_S)
            print(f"\n2. Now queue for a match (deathmatch is fine). Once you've spawned in, press {mark};"
                  f" Rise then measures {MATCH_S} s of play. Keep playing until it says it's done.")
            self.wait_for_go()
            match = self.measure("match", MATCH_S)
            enter, exit_, too_close = thresholds(lobby, match)
            print(f"\nDone. Lobby level {lobby:.0f} kbit/s, match level {match:.0f} kbit/s.")
            print(f"New thresholds: in a match at >= {enter} kbit/s, out at <= {exit_} kbit/s.")
            if too_close:
                print("WARNING: the match level is less than twice the lobby level, too close for"
                      " reliable detection. Check that the game was really in a match, and try again.")
            write_thresholds(enter, exit_, self.config_path)
            print(f"Written to {self.config_path}. Readings: {self.log.folder}")
            self.log.event(self.t(), "CALIBRATED", f"lobby {lobby:.0f} kbit/s, match {match:.0f} kbit/s,"
                           f" enter {enter}, exit {exit_}" + (", levels too close" if too_close else ""))
            return 0
        except (KeyboardInterrupt, GameClosed) as reason:
            print(f"\nCalibration stopped{': ' + str(reason) if str(reason) else ''}. config.json is unchanged.")
            return 1
        finally:
            hotkey.stop()
            sensor.stop()
            self.log.close()

    def t(self):
        return round(time.monotonic() - self.started, 1)

    def _read_enter(self):
        for _ in iter(sys.stdin.readline, ""):
            self.go.put("enter")

    def wait_for_game(self):
        if find_pids(self.names):
            return
        print("Waiting for VALORANT to start…")
        while not find_pids(self.names):
            time.sleep(1)

    def wait_for_go(self):
        while not self.go.empty():  # forget presses made too early
            self.go.get()
        while True:
            try:
                self.go.get(timeout=0.5)
                return
            except queue.Empty:
                continue

    def measure(self, phase, seconds):
        """The median of `seconds` seconds of the game's traffic, in kbit/s."""
        self.sensor.read()  # drop the traffic from before this measurement
        values = []
        print(f"Measuring {phase} traffic for {seconds} s…")
        while len(values) < seconds:
            time.sleep(self.sensor.seconds_until_next_read())
            covered, by_pid = self.sensor.read()
            if covered == 0:
                continue
            pids = find_pids(self.names)
            if not pids:
                raise GameClosed("the game closed")
            sent = sum(by_pid[pid][0] for pid in pids if pid in by_pid)
            received = sum(by_pid[pid][1] for pid in pids if pid in by_pid)
            send, recv = kbps(sent, covered), kbps(received, covered)
            values += [send + recv] * covered
            self.log.reading({"t": self.t(), "wall_time": now_text(), "phase": phase, "game_running": True,
                              "game_kbps": send + recv, "game_send_kbps": send, "game_recv_kbps": recv})
            if len(values) % 10 == 0:
                print(f"  {len(values)} s: median so far {statistics.median(values):.0f} kbit/s")
        return statistics.median(values[:seconds])


class GameClosed(Exception):
    pass


def run(settings):
    return Calibration(settings).run()
