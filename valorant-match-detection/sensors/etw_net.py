"""Per-process network traffic from Windows event tracing (ETW). Needs admin.

Starts a real-time kernel trace of TCP/IP and UDP/IP send and receive events
and adds up the bytes per process ID, second by second. This is read-only
system data: it never touches the game's process.

How it follows Microsoft's documentation (checked 11 Nov 2026; etw_structs.py
lists the pages):

- The session is a private "system logger" named RiseNetTrace with its own
  GUID, so it can't clash with other tools ("Configuring and Starting a
  SystemTraceProvider Session"; Windows 8+, up to 8 at once). If that fails,
  it falls back to the shared "NT Kernel Logger" session.
- Events are stamped with the performance counter (QPC), which Microsoft
  recommends for system loggers and which clock changes can't disturb.
- A real-time session delivers its events in batches, when its buffers are
  flushed: on a timer, once a second at the fastest (FlushTimer). So bytes are
  filed under the second in which each event happened (traffic_buckets.py),
  and a second is handed out only once its events have arrived.
- To avoid waiting for that timer, read() asks Windows to flush at once
  (ControlTraceW with EVENT_TRACE_CONTROL_FLUSH), waits for the events to
  arrive, then hands out every second that had ended before the flush. How
  long the events take to arrive can differ between PCs, so the wait tunes
  itself between 0.2 and 0.9 s (WaitTuner). On Derrick's laptop (28 Nov 2026)
  the flush made no difference: events arrived 1 to 2 s after their second
  either way, so most were counted a second late and readings were about
  1 to 2 s behind. That doesn't matter to the detector, which uses 10-second
  medians. If Windows refuses the flush, read() falls back to the timer.
- Events that still arrive after their second was handed out are counted in
  the next second, so no bytes are lost; late_events counts them, and
  arrival_lag_s() says how late events arrive, for checking on each PC.
- A session outlives the process that started it, so stop() must run on exit.
  start() also stops a RiseNetTrace session left behind by a crash.
"""

import atexit
import ctypes
import threading
import time

from sensors import etw_structs as w
from sensors.traffic_buckets import (ArrivalLags, SecondBuckets, WaitTuner, last_whole_second_before,
                                     seconds_until_next_second)

SESSION_NAME = "RiseNetTrace"
SESSION_GUID = "40066577-6d32-48e9-9917-0b6721facc09"  # Rise's own; made up once

# Without the flush: how long after a second ends before read() hands it out,
# the 1 s flush timer plus a margin for Windows to deliver the batch.
TIMER_DELAY_S = 1.3
# How long after each whole second the caller should call read().
READ_OFFSET_S = 0.02

_NET_EVENT_CLASSES = {w.guid_bytes(w.TCPIP_GUID), w.guid_bytes(w.UDPIP_GUID)}


class EtwError(Exception):
    """An ETW call failed. `code` is the Windows error code."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code

    @property
    def needs_admin(self):
        return self.code == w.ERROR_ACCESS_DENIED


def describe_error(code):
    return f"{ctypes.FormatError(code).strip().rstrip('.')} (Windows error {code})"


def net_event_direction(event_class, event_type):
    """'send' or 'receive' for a TCP/IP or UDP/IP data event, else None.

    event_class is the event's 16-byte class GUID; event_type is its type number.
    """
    if event_class not in _NET_EVENT_CLASSES:
        return None
    if event_type in w.SEND_EVENT_TYPES:
        return "send"
    if event_type in w.RECEIVE_EVENT_TYPES:
        return "receive"
    return None


def _new_properties(guid_text):
    data = w.SessionProperties()  # ctypes fills new structures with zeros
    data.Props.Wnode.BufferSize = ctypes.sizeof(data)
    data.Props.Wnode.Guid = w.make_guid(guid_text)
    data.Props.Wnode.Flags = w.WNODE_FLAG_TRACED_GUID
    data.Props.LoggerNameOffset = w.SessionProperties.LoggerName.offset
    data.Props.LogFileNameOffset = w.SessionProperties.LogFileName.offset
    return data


def start_session(name, guid_text, extra_mode):
    """Start a real-time trace of network events. Returns a Windows error code."""
    data = _new_properties(guid_text)
    props = data.Props
    props.Wnode.ClientContext = w.CLOCK_QPC
    props.LogFileMode = w.EVENT_TRACE_REAL_TIME_MODE | extra_mode
    props.EnableFlags = w.EVENT_TRACE_FLAG_NETWORK_TCPIP
    props.BufferSize = 64  # KB per buffer
    props.FlushTimer = 1  # seconds; the fastest ETW allows
    props.LogFileNameOffset = 0  # real time only: no log file
    handle = w.TRACEHANDLE()
    return w.advapi32.StartTraceW(ctypes.byref(handle), name, ctypes.byref(data))


def stop_session(name, guid_text):
    """Stop a session by name.

    Returns (Windows error code, events lost, real-time buffers lost).
    """
    data = _new_properties(guid_text)
    code = w.advapi32.ControlTraceW(0, name, ctypes.byref(data), w.EVENT_TRACE_CONTROL_STOP)
    return code, data.Props.EventsLost, data.Props.RealTimeBuffersLost


def flush_session(name, guid_text):
    """Ask Windows to deliver a session's buffered events now. Returns a Windows error code."""
    data = _new_properties(guid_text)
    code = w.advapi32.ControlTraceW(0, name, ctypes.byref(data), w.EVENT_TRACE_CONTROL_FLUSH)
    return w.ERROR_SUCCESS if code == w.ERROR_MORE_DATA else code


def _performance_counter():
    ticks = ctypes.c_int64()
    w.kernel32.QueryPerformanceCounter(ctypes.byref(ticks))
    return ticks.value


class EtwNetSensor:
    """Sent and received bytes per process ID, for each whole second."""

    def __init__(self):
        self.session_name = None  # set by start(): which session is in use
        self.events_seen = 0
        self.events_lost = 0  # filled in by stop()
        self.buffers_lost = 0  # filled in by stop()
        self.callback_errors = 0
        self.uses_event_times = None  # False if ETW's time stamps looked wrong
        self.flush_error = None  # why Windows refused a flush, if it ever did
        self.tuner = WaitTuner()  # how long read() waits after flushing
        self._lags = ArrivalLags()
        self._counted_at_last_read = (0, 0)  # (events, late events)
        self._session = None  # (name, guid) while our session is running
        self._buckets = None  # created by start()
        self._thread = None  # runs ProcessTrace, which delivers the events
        self._lock = threading.Lock()
        self._stop_lock = threading.Lock()
        frequency = ctypes.c_int64()
        w.kernel32.QueryPerformanceFrequency(ctypes.byref(frequency))
        self._ticks_per_second = frequency.value

    def start(self):
        """Start the trace. Raises EtwError, for example when not admin."""
        stop_session(SESSION_NAME, SESSION_GUID)  # left behind by a crash?
        session = (SESSION_NAME, SESSION_GUID)
        code = start_session(*session, w.EVENT_TRACE_SYSTEM_LOGGER_MODE)
        if code not in (w.ERROR_SUCCESS, w.ERROR_ACCESS_DENIED):
            private_problem = describe_error(code)
            session = (w.KERNEL_LOGGER_NAME, w.SYSTEM_TRACE_CONTROL_GUID)
            code = start_session(*session, 0)
            if code != w.ERROR_SUCCESS:
                in_use = " It may be in use by another tool." if code == w.ERROR_ALREADY_EXISTS else ""
                raise EtwError(
                    f"Could not start a network trace. {SESSION_NAME}: {private_problem}. "
                    f"{w.KERNEL_LOGGER_NAME}: {describe_error(code)}.{in_use}", code)
        if code != w.ERROR_SUCCESS:
            raise EtwError(f"Could not start the network trace: {describe_error(code)}.", code)
        self._session = session
        self.session_name = session[0]
        atexit.register(self.stop)
        self._console_handler = w.CONSOLE_HANDLER(self._on_console_signal)
        w.kernel32.SetConsoleCtrlHandler(self._console_handler, True)

        # Skip the second already under way: only whole seconds are handed out.
        self._first_second = _performance_counter() // self._ticks_per_second + 1
        self._buckets = SecondBuckets(self._first_second)

        logfile = w.EVENT_TRACE_LOGFILEW()
        logfile.LoggerName = self.session_name
        logfile.ProcessTraceMode = (
            w.PROCESS_TRACE_MODE_REAL_TIME
            | w.PROCESS_TRACE_MODE_EVENT_RECORD
            | w.PROCESS_TRACE_MODE_RAW_TIMESTAMP)
        # Keep the callback object alive for as long as Windows may call it.
        self._callback = w.EVENT_RECORD_CALLBACK(self._on_event)
        logfile.EventRecordCallback = self._callback
        self._trace_handle = w.advapi32.OpenTraceW(ctypes.byref(logfile))
        if self._trace_handle == w.INVALID_PROCESSTRACE_HANDLE:
            code = ctypes.get_last_error()
            self.stop()
            raise EtwError(f"Could not read the network trace: {describe_error(code)}.", code)
        self._thread = threading.Thread(target=self._deliver_events, name="etw-net", daemon=True)
        self._thread.start()

    def read(self):
        """Traffic for the seconds completed since the last call.

        Returns (seconds, {pid: (sent_bytes, received_bytes)}). `seconds` is
        normally 1; it is 0 when no new second is ready yet (as in the first
        second or two), and more than 1 if the caller fell behind. Takes the
        tuned wait (0.2 to 0.9 s) while the flushed events arrive.
        """
        events, late = self.events_seen, self.late_events
        self.tuner.update(events - self._counted_at_last_read[0], late - self._counted_at_last_read[1])
        self._counted_at_last_read = (events, late)
        session = self._session
        if session is not None and self.flush_error is None:
            flushed_at = self._now()
            code = flush_session(*session)
            if code == w.ERROR_SUCCESS:
                time.sleep(self.tuner.wait_s)
                last_complete = last_whole_second_before(flushed_at)
            else:
                self.flush_error = describe_error(code)
        if session is None or self.flush_error is not None:
            last_complete = last_whole_second_before(self._now() - TIMER_DELAY_S)
        with self._lock:
            return self._buckets.take(last_complete)

    def seconds_until_next_read(self):
        """How long to wait before the next read(), to get each second as early as possible."""
        return seconds_until_next_second(self._now(), READ_OFFSET_S)

    @property
    def late_events(self):
        """Events that arrived after their second was handed out (counted in the next)."""
        return self._buckets.late_events if self._buckets else 0

    def arrival_lag_s(self, share):
        """How long after the end of its second `share` (0 to 1) of recent events arrived."""
        return self._lags.percentile(share)

    def _now(self):
        return _performance_counter() / self._ticks_per_second

    def is_running(self):
        """False once the trace has ended, whether by stop() or unexpectedly."""
        return (self._session is not None and self._thread is not None
                and self._thread.is_alive())

    def stop(self):
        """Stop the session. Safe to call more than once, from any thread."""
        with self._stop_lock:
            if self._session is None:
                return
            _, self.events_lost, self.buffers_lost = stop_session(*self._session)
            self._session = None
        thread = self._thread
        if thread is not None:
            w.advapi32.CloseTrace(self._trace_handle)
            if thread is not threading.current_thread():
                thread.join(timeout=5)

    def _deliver_events(self):
        # ProcessTrace calls _on_event for every event and returns only when
        # the session stops.
        handle = w.TRACEHANDLE(self._trace_handle)
        w.advapi32.ProcessTrace(ctypes.byref(handle), 1, None, None)

    def _on_event(self, record_pointer):
        try:
            record = record_pointer.contents
            header = record.EventHeader
            direction = net_event_direction(
                bytes(header.ProviderId), header.EventDescriptor.Opcode)
            if direction is None or record.UserDataLength < ctypes.sizeof(w.NetEventStart):
                return
            data = w.NetEventStart.from_address(record.UserData)
            second = self._event_second(header.TimeStamp)
            if second < self._first_second:
                return
            sent, received = (data.size, 0) if direction == "send" else (0, data.size)
            self._lags.add(self._now() - (second + 1))
            with self._lock:
                self._buckets.add(second, data.PID, sent, received)
                self.events_seen += 1
        except Exception:  # an exception must never escape into Windows
            self.callback_errors += 1

    def _event_second(self, timestamp):
        """The whole second, on the performance counter, in which an event happened."""
        if self.uses_event_times is None:
            # First event: check that ETW's time stamps really are performance
            # counter readings. If not, fall back to the time of arrival.
            difference = abs(timestamp - _performance_counter())
            self.uses_event_times = difference < 30 * self._ticks_per_second
        if not self.uses_event_times:
            timestamp = _performance_counter()
        return timestamp // self._ticks_per_second

    def _on_console_signal(self, signal):
        # Closing the console window ends Python without running atexit, which
        # would leave the session running. Stop it, then let Windows carry on.
        if signal in (w.CTRL_BREAK_EVENT, w.CTRL_CLOSE_EVENT,
                      w.CTRL_LOGOFF_EVENT, w.CTRL_SHUTDOWN_EVENT):
            self.stop()
        return False
