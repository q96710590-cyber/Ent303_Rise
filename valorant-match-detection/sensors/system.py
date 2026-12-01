"""Readings that need no admin rights: the game's processes, their CPU and I/O,
whole-PC network traffic, and the time since the last keyboard or mouse input.

The game's processes are read with psutil. MVP.md's rules allow opening the
game's process with PROCESS_QUERY_LIMITED_INFORMATION at most; psutil 7.2.2's
source (checked 25 Nov 2026) uses no more than that for everything read here:
the name (no handle at all), the start time, CPU times and I/O counters.
"""

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass, field

import psutil

from sensors.traffic_buckets import kbps


def find_pids(process_names):
    """Process IDs of every running process with one of these names.

    Windows process names are not case-sensitive. A process whose name can't
    be read (psutil reports it as None) is skipped.
    """
    wanted = {name.lower() for name in process_names}
    pids = set()
    for process in psutil.process_iter(["name"]):
        name = process.info["name"]
        if name and name.lower() in wanted:
            pids.add(process.pid)
    return pids


@dataclass
class GameReading:
    running: bool
    pids: set
    cpu: float | None = None  # % of the whole CPU, as Task Manager shows it
    io_read_kbps: float | None = None
    io_write_kbps: float | None = None
    io_other_kbps: float | None = None  # "other" I/O: whether it includes network is an open question
    errors: list = field(default_factory=list)  # problems to log, each reported once


class GameProcesses:
    """The game's processes, found by name, with their CPU and I/O since the last read().

    CPU and I/O need a previous reading, so a newly found process adds to them
    from its second reading. If anti-cheat protects a process and psutil is
    refused ("access denied"), that is reported once and the reading skipped.
    """

    def __init__(self, process_names, clock=time.monotonic):
        self.process_names = process_names
        self._clock = clock
        self._processes = {}  # pid -> psutil.Process, kept for CPU % baselines
        self._io = {}  # pid -> (time, read bytes, write bytes, other bytes)
        self._reported = set()
        self._cpus = psutil.cpu_count() or 1

    def read(self):
        pids = find_pids(self.process_names)
        for gone in set(self._processes) - pids:
            self._processes.pop(gone, None)
            self._io.pop(gone, None)
        reading = GameReading(running=bool(pids), pids=pids)
        cpu_total = io_read = io_write = io_other = 0.0
        cpu_seen = io_seen = False
        now = self._clock()
        for pid in pids:
            process = self._processes.get(pid)
            try:
                if process is None:
                    process = self._processes[pid] = psutil.Process(pid)
                    process.cpu_percent(None)  # sets the baseline; the first value means nothing
                else:
                    cpu_total += process.cpu_percent(None)
                    cpu_seen = True
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                self._report(reading, "CPU", pid)
            try:
                counters = process.io_counters()
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                self._report(reading, "I/O counters", pid)
                continue
            previous = self._io.get(pid)
            self._io[pid] = (now, counters.read_bytes, counters.write_bytes, counters.other_bytes)
            if previous:
                seconds = now - previous[0]
                io_read += kbps(counters.read_bytes - previous[1], seconds)
                io_write += kbps(counters.write_bytes - previous[2], seconds)
                io_other += kbps(counters.other_bytes - previous[3], seconds)
                io_seen = True
        if cpu_seen:
            reading.cpu = cpu_total / self._cpus
        if io_seen:
            reading.io_read_kbps, reading.io_write_kbps, reading.io_other_kbps = io_read, io_write, io_other
        return reading

    def _report(self, reading, what, pid):
        if (what, pid) not in self._reported:
            self._reported.add((what, pid))
            reading.errors.append(f"access denied reading {what} of game process {pid}; carrying on without it")


class PcTraffic:
    """Whole-PC network traffic between one read() and the next.

    It adds up the byte counters of every network adapter, so it covers all
    processes, and a VPN or other virtual adapter can make the same bytes
    count twice. That is fine for its job: a rough check in --monitor and the
    development-only fallback when Rise is not run as administrator.
    """

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._last = self._counters()

    def _counters(self):
        totals = psutil.net_io_counters()
        return self._clock(), totals.bytes_sent, totals.bytes_recv

    def read(self):
        """(send_kbps, receive_kbps) since the previous call."""
        now = self._counters()
        seconds = now[0] - self._last[0]
        sent = now[1] - self._last[1]
        received = now[2] - self._last[2]
        self._last = now
        return kbps(sent, seconds), kbps(received, seconds)


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def idle_seconds():
    """Seconds since the last keyboard or mouse input anywhere in this session.

    One number from GetLastInputInfo: never which keys or where the mouse is
    (MVP.md logs it, with no rule attached). None if Windows can't say.
    """
    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    milliseconds = (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    if milliseconds > 0x7FFFFFFF:  # Microsoft: the input time can be a little ahead of the tick count
        return 0.0
    return milliseconds / 1000
