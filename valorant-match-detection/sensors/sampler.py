"""Takes one reading a second from all of Rise's sensors, on its own thread.

Each reading covers the second that has just ended: the game's traffic from
ETW (or whole-PC traffic when not admin), whether the game is running, its CPU
and I/O, whole-PC traffic, and the time since the last input. Readings go to
on_reading(reading), called from the sampler's thread.
"""

import threading
import time
from dataclasses import dataclass, field

from sensors.etw_net import EtwError, EtwNetSensor
from sensors.system import GameProcesses, PcTraffic, idle_seconds
from sensors.traffic_buckets import kbps

ETW = "etw"
PC_WIDE = "pc-wide"


@dataclass
class Reading:
    seconds: int  # how many seconds it covers: 1, unless Rise fell behind
    source: str  # ETW or PC_WIDE
    game_running: bool
    game_send_kbps: float | None  # None without ETW
    game_recv_kbps: float | None
    pc_kbps: float
    game_cpu: float | None
    game_io_read_kbps: float | None
    game_io_write_kbps: float | None
    game_io_other_kbps: float | None
    idle_s: float | None
    errors: list = field(default_factory=list)

    @property
    def game_kbps(self):
        if self.game_send_kbps is None:
            return None
        return self.game_send_kbps + self.game_recv_kbps

    @property
    def detector_kbps(self):
        """What the detector uses: the game's traffic, or whole-PC traffic in the fallback."""
        return self.game_kbps if self.source == ETW else self.pc_kbps


class Sampler:
    def __init__(self, process_names, on_reading):
        self.process_names = process_names
        self._on_reading = on_reading
        self._etw = None
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sampler", daemon=True)
        self.source = None
        self.etw_problem = None  # why ETW couldn't start, when falling back
        self._told_flush = False

    def start(self):
        """Start the sensors. Falls back to whole-PC traffic if ETW can't start."""
        sensor = EtwNetSensor()
        try:
            sensor.start()
            self._etw = sensor
            self.source = ETW
        except EtwError as error:
            self.etw_problem = error
            self.source = PC_WIDE
        self._game = GameProcesses(self.process_names)
        self._pc = PcTraffic()
        self._thread.start()

    @property
    def etw_session(self):
        return self._etw.session_name if self._etw else None

    def stop(self):
        self._stopping.set()
        self._thread.join(timeout=5)
        if self._etw:
            self._etw.stop()

    def _run(self):
        next_second = time.monotonic() + 1
        while not self._stopping.is_set():
            if self._etw:
                self._stopping.wait(self._etw.seconds_until_next_read())
                if self._stopping.is_set():
                    return
                seconds, by_pid = self._etw.read()
                if seconds == 0:
                    continue
                if not self._etw.is_running():
                    self._on_reading(None)  # the trace has stopped: the app treats this as no data
                    return
            else:
                self._stopping.wait(max(0.0, next_second - time.monotonic()))
                next_second = max(next_second + 1, time.monotonic())
                seconds, by_pid = 1, None
            self._on_reading(self._take(seconds, by_pid))

    def _take(self, seconds, by_pid):
        game = self._game.read()
        send = recv = None
        errors = list(game.errors)
        if by_pid is not None:
            sent = sum(by_pid[pid][0] for pid in game.pids if pid in by_pid)
            received = sum(by_pid[pid][1] for pid in game.pids if pid in by_pid)
            send, recv = kbps(sent, seconds), kbps(received, seconds)
        if self._etw and self._etw.flush_error and not self._told_flush:
            errors.append(f"Windows refused to flush the trace ({self._etw.flush_error});"
                          " readings are now about 2 s behind")
            self._told_flush = True
        return Reading(
            seconds=seconds, source=self.source, game_running=game.running,
            game_send_kbps=send, game_recv_kbps=recv, pc_kbps=sum(self._pc.read()),
            game_cpu=game.cpu, game_io_read_kbps=game.io_read_kbps,
            game_io_write_kbps=game.io_write_kbps, game_io_other_kbps=game.io_other_kbps,
            idle_s=idle_seconds(), errors=errors)
