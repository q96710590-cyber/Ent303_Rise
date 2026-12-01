"""Per-second byte totals for each process ID, and the timing arithmetic for
reading them. Pure logic: no Windows calls.

ETW hands network events to Rise in batches, so counting bytes as they arrive
would smear them across readings: one reading could get no batch and the next
could get two. Instead every event is filed under the second in which it
happened, and a second is handed out only once all of its events have had
time to arrive.
"""

import math
from collections import deque


def kbps(byte_count, seconds):
    """Bytes over a number of seconds, as kbit/s (1 kbit = 1,000 bits)."""
    if seconds <= 0:
        return 0.0
    return byte_count * 8 / 1000 / seconds


def last_whole_second_before(moment_s):
    """The last whole second that had ended by `moment_s`.

    Second n covers the time from n up to n + 1, so at 102.3 the last one to
    have ended is second 101.
    """
    return math.floor(moment_s) - 1


def seconds_until_next_second(now_s, offset_s=0.0):
    """How long from `now_s` until `offset_s` after the start of the next whole second.

    At 102.5 with an offset of 0.02 that is 0.52. Just after a whole second,
    inside the offset (102.01 with 0.02), it is the moment just ahead (0.01).
    """
    target = math.floor(now_s - offset_s) + 1 + offset_s
    return target - now_s


class WaitTuner:
    """How long to wait after asking Windows to flush, tuned to how fast this PC delivers.

    On 25 Nov 2026 Derrick's laptop delivered most events more than 0.2 s
    after the flush, so a fixed wait was wrong. After each read, update() is
    told how many events arrived and how many of them came late (after their
    second was handed out). More than `late_limit` of them late: wait 0.1 s
    longer. `quiet_reads` reads in a row without that: try 0.05 s shorter.
    The wait stays within [min_s, max_s]; max_s keeps it to one read a second.
    """

    def __init__(self, min_s=0.2, max_s=0.9, late_limit=0.01, quiet_reads=30):
        self.min_s, self.max_s = min_s, max_s
        self.late_limit = late_limit
        self.quiet_reads = quiet_reads
        self.wait_s = min_s
        self._quiet = 0

    def update(self, events, late):
        if events and late / events > self.late_limit:
            self.wait_s = min(self.max_s, round(self.wait_s + 0.1, 2))
            self._quiet = 0
        else:
            self._quiet += 1
            if self._quiet >= self.quiet_reads:
                self.wait_s = max(self.min_s, round(self.wait_s - 0.05, 2))
                self._quiet = 0
        return self.wait_s


class ArrivalLags:
    """How long after the end of its second each recent event arrived, in seconds."""

    def __init__(self, keep=20_000):
        self._lags = deque(maxlen=keep)

    def add(self, lag_s):
        self._lags.append(lag_s)

    def percentile(self, share):
        """The lag that `share` (0 to 1) of recent events arrived within, or None."""
        if not self._lags:
            return None
        ordered = sorted(self._lags)
        return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


class SecondBuckets:
    """Sent and received bytes per process ID, one bucket per whole second."""

    def __init__(self, first_second):
        self._next = first_second  # the earliest second not yet handed out
        self._buckets = {}  # second -> {pid: [sent_bytes, received_bytes]}
        self.late_events = 0  # events that arrived after their second was handed out

    def add(self, second, pid, sent, received):
        """Count one event's bytes under the second in which it happened."""
        if second < self._next:
            # The event's second was already handed out, so it arrived late.
            # Count it in the next second, so that no bytes are ever lost.
            self.late_events += 1
            second = self._next
        totals = self._buckets.setdefault(second, {}).setdefault(pid, [0, 0])
        totals[0] += sent
        totals[1] += received

    def take(self, last_second):
        """Hand out, and forget, every second up to and including last_second.

        Returns (seconds, {pid: (sent_bytes, received_bytes)}). `seconds` is
        how many whole seconds the totals cover: normally 1, more if the
        caller fell behind, and 0 if there is nothing new yet.
        """
        seconds = last_second - self._next + 1
        if seconds <= 0:
            return 0, {}
        totals = {}
        for second in sorted(s for s in self._buckets if s <= last_second):
            for pid, (sent, received) in self._buckets.pop(second).items():
                so_far = totals.get(pid, (0, 0))
                totals[pid] = (so_far[0] + sent, so_far[1] + received)
        self._next = last_second + 1
        return seconds, totals
