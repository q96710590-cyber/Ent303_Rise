"""ctypes copies of the Windows structures, constants and functions that ETW needs.

Declarations only; the logic is in etw_net.py. Everything here was checked
against Microsoft's documentation (learn.microsoft.com) on 11 Nov 2026:

- Structure layouts: the reference page for each structure below.
- LogFileMode flags: "Logging Mode Constants".
- EVENT_TRACE_FLAG_NETWORK_TCPIP: "EVENT_TRACE_PROPERTIES" (enables the TcpIp
  and UdpIp events).
- TcpIp / UdpIp GUIDs and event types: "TcpIp class", "UdpIp class" and
  "NT Kernel Logger Constants".
- PROCESS_TRACE_MODE_* and WNODE_FLAG_TRACED_GUID: the reference pages give only
  the names; the numbers are from Microsoft's generated Win32 bindings
  (microsoft.github.io/windows-docs-rs).
- EVENT_TRACE_CONTROL_STOP and _FLUSH: the reference pages give only the
  names; the numbers are from Microsoft's windows-sys bindings (docs.rs,
  checked 25 Nov 2026). STOP was also confirmed by a trial run.
- NOT found as a number in Microsoft's documentation, so written from memory
  of the Windows SDK header evntrace.h: the value of SystemTraceControlGuid.
  It is used only by the fallback session and has not been exercised.

tests/test_etw_net.py checks the 64-bit sizes and offsets, worked out by hand
from those documented layouts, so that a mistaken edit here is caught.
"""

import ctypes
import uuid
from ctypes import wintypes


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def guid_bytes(text):
    """A GUID written as text, as the 16 bytes Windows keeps in memory."""
    return uuid.UUID(text).bytes_le


def make_guid(text):
    return GUID.from_buffer_copy(guid_bytes(text))


# --- Constants ---------------------------------------------------------------

KERNEL_LOGGER_NAME = "NT Kernel Logger"
SYSTEM_TRACE_CONTROL_GUID = "9e814aad-3204-11d2-9a82-006008a86939"
TCPIP_GUID = "9a280ac0-c8e0-11d1-84e2-00c04fb998a2"
UDPIP_GUID = "bf3a50c5-a9c9-4988-a005-2df0b7c80f80"

WNODE_FLAG_TRACED_GUID = 0x00020000
CLOCK_QPC = 1  # Wnode.ClientContext: stamp events with the performance counter

EVENT_TRACE_REAL_TIME_MODE = 0x00000100
EVENT_TRACE_SYSTEM_LOGGER_MODE = 0x02000000  # Windows 8 and later
EVENT_TRACE_FLAG_NETWORK_TCPIP = 0x00010000
EVENT_TRACE_CONTROL_STOP = 1
EVENT_TRACE_CONTROL_FLUSH = 3  # value from Microsoft's windows-sys bindings

PROCESS_TRACE_MODE_REAL_TIME = 0x00000100
PROCESS_TRACE_MODE_RAW_TIMESTAMP = 0x00001000
PROCESS_TRACE_MODE_EVENT_RECORD = 0x10000000

# Event types (the Opcode of an event record) shared by TcpIp and UdpIp.
SEND_EVENT_TYPES = (10, 26)  # IPv4, IPv6
RECEIVE_EVENT_TYPES = (11, 27)  # IPv4, IPv6

ERROR_SUCCESS = 0
ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
ERROR_MORE_DATA = 234  # ControlTraceW: worked, but the properties didn't all fit

# OpenTraceW returns this on failure: (UINT64)UINTPTR_MAX, which depends on
# whether Python is a 32-bit or a 64-bit process.
INVALID_PROCESSTRACE_HANDLE = ctypes.c_size_t(-1).value

# Console control signals (HandlerRoutine).
CTRL_BREAK_EVENT = 1
CTRL_CLOSE_EVENT = 2
CTRL_LOGOFF_EVENT = 5
CTRL_SHUTDOWN_EVENT = 6


# --- Controlling a session (StartTraceW, ControlTraceW) ----------------------


class WNODE_HEADER(ctypes.Structure):
    _fields_ = [
        ("BufferSize", wintypes.ULONG),
        ("ProviderId", wintypes.ULONG),
        ("HistoricalContext", ctypes.c_uint64),
        ("TimeStamp", ctypes.c_int64),
        ("Guid", GUID),
        ("ClientContext", wintypes.ULONG),
        ("Flags", wintypes.ULONG),
    ]


class EVENT_TRACE_PROPERTIES(ctypes.Structure):
    _fields_ = [
        ("Wnode", WNODE_HEADER),
        ("BufferSize", wintypes.ULONG),
        ("MinimumBuffers", wintypes.ULONG),
        ("MaximumBuffers", wintypes.ULONG),
        ("MaximumFileSize", wintypes.ULONG),
        ("LogFileMode", wintypes.ULONG),
        ("FlushTimer", wintypes.ULONG),
        ("EnableFlags", wintypes.ULONG),
        ("AgeLimit", wintypes.LONG),
        ("NumberOfBuffers", wintypes.ULONG),
        ("FreeBuffers", wintypes.ULONG),
        ("EventsLost", wintypes.ULONG),
        ("BuffersWritten", wintypes.ULONG),
        ("LogBuffersLost", wintypes.ULONG),
        ("RealTimeBuffersLost", wintypes.ULONG),
        ("LoggerThreadId", wintypes.HANDLE),
        ("LogFileNameOffset", wintypes.ULONG),
        ("LoggerNameOffset", wintypes.ULONG),
    ]


class SessionProperties(ctypes.Structure):
    """EVENT_TRACE_PROPERTIES plus room for the two names Windows writes after
    it, laid out as in Microsoft's example (1,024 characters is the limit)."""

    _fields_ = [
        ("Props", EVENT_TRACE_PROPERTIES),
        ("LoggerName", wintypes.WCHAR * 1024),
        ("LogFileName", wintypes.WCHAR * 1024),
    ]


# --- Reading a session (OpenTraceW, ProcessTrace) ----------------------------


class EVENT_TRACE_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.USHORT),
        ("FieldTypeFlags", wintypes.USHORT),
        ("Version", wintypes.ULONG),
        ("ThreadId", wintypes.ULONG),
        ("ProcessId", wintypes.ULONG),
        ("TimeStamp", ctypes.c_int64),
        ("Guid", GUID),
        ("ProcessorTime", ctypes.c_uint64),
    ]


class EVENT_TRACE(ctypes.Structure):
    _fields_ = [
        ("Header", EVENT_TRACE_HEADER),
        ("InstanceId", wintypes.ULONG),
        ("ParentInstanceId", wintypes.ULONG),
        ("ParentGuid", GUID),
        ("MofData", ctypes.c_void_p),
        ("MofLength", wintypes.ULONG),
        ("ClientContext", wintypes.ULONG),
    ]


class TRACE_LOGFILE_HEADER(ctypes.Structure):
    _fields_ = [
        ("BufferSize", wintypes.ULONG),
        ("Version", wintypes.ULONG),
        ("ProviderVersion", wintypes.ULONG),
        ("NumberOfProcessors", wintypes.ULONG),
        ("EndTime", ctypes.c_int64),
        ("TimerResolution", wintypes.ULONG),
        ("MaximumFileSize", wintypes.ULONG),
        ("LogFileMode", wintypes.ULONG),
        ("BuffersWritten", wintypes.ULONG),
        ("LogInstanceGuid", GUID),
        ("LoggerName", ctypes.c_void_p),
        ("LogFileName", ctypes.c_void_p),
        # TIME_ZONE_INFORMATION: 172 bytes (43 x 4) that Rise never reads.
        ("TimeZone", wintypes.ULONG * 43),
        ("BootTime", ctypes.c_int64),
        ("PerfFreq", ctypes.c_int64),
        ("StartTime", ctypes.c_int64),
        ("ReservedFlags", wintypes.ULONG),
        ("BuffersLost", wintypes.ULONG),
    ]


class EVENT_DESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("Id", wintypes.USHORT),
        ("Version", ctypes.c_ubyte),
        ("Channel", ctypes.c_ubyte),
        ("Level", ctypes.c_ubyte),
        ("Opcode", ctypes.c_ubyte),  # for kernel events: the event type
        ("Task", wintypes.USHORT),
        ("Keyword", ctypes.c_uint64),
    ]


class EVENT_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.USHORT),
        ("HeaderType", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("EventProperty", wintypes.USHORT),
        ("ThreadId", wintypes.ULONG),
        ("ProcessId", wintypes.ULONG),
        ("TimeStamp", ctypes.c_int64),
        ("ProviderId", GUID),  # for kernel events: the event class (TcpIp, UdpIp)
        ("EventDescriptor", EVENT_DESCRIPTOR),
        ("ProcessorTime", ctypes.c_uint64),
        ("ActivityId", GUID),
    ]


class ETW_BUFFER_CONTEXT(ctypes.Structure):
    _fields_ = [
        ("ProcessorIndex", wintypes.USHORT),
        ("LoggerId", wintypes.USHORT),
    ]


class EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("EventHeader", EVENT_HEADER),
        ("BufferContext", ETW_BUFFER_CONTEXT),
        ("ExtendedDataCount", wintypes.USHORT),
        ("UserDataLength", wintypes.USHORT),
        ("ExtendedData", ctypes.c_void_p),
        ("UserData", ctypes.c_void_p),
        ("UserContext", ctypes.c_void_p),
    ]


class NetEventStart(ctypes.Structure):
    """How the data of every TcpIp and UdpIp send and receive event begins.

    Microsoft's TcpIp page says to use this PID, not the one in the event
    header, because some network events are logged by other threads.
    """

    _fields_ = [
        ("PID", wintypes.ULONG),
        ("size", wintypes.ULONG),  # bytes sent or received
    ]


EVENT_RECORD_CALLBACK = ctypes.WINFUNCTYPE(None, ctypes.POINTER(EVENT_RECORD))


class EVENT_TRACE_LOGFILEW(ctypes.Structure):
    _fields_ = [
        ("LogFileName", wintypes.LPWSTR),
        ("LoggerName", wintypes.LPWSTR),
        ("CurrentTime", ctypes.c_int64),
        ("BuffersRead", wintypes.ULONG),
        ("ProcessTraceMode", wintypes.ULONG),
        ("CurrentEvent", EVENT_TRACE),
        ("LogfileHeader", TRACE_LOGFILE_HEADER),
        ("BufferCallback", ctypes.c_void_p),
        ("BufferSize", wintypes.ULONG),
        ("Filled", wintypes.ULONG),
        ("EventsLost", wintypes.ULONG),
        ("EventRecordCallback", EVENT_RECORD_CALLBACK),
        ("IsKernelTrace", wintypes.ULONG),
        ("Context", ctypes.c_void_p),
    ]


# --- Functions ---------------------------------------------------------------

advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

TRACEHANDLE = ctypes.c_uint64

advapi32.StartTraceW.argtypes = [
    ctypes.POINTER(TRACEHANDLE), wintypes.LPCWSTR, ctypes.POINTER(SessionProperties)]
advapi32.StartTraceW.restype = wintypes.ULONG

advapi32.ControlTraceW.argtypes = [
    TRACEHANDLE, wintypes.LPCWSTR, ctypes.POINTER(SessionProperties), wintypes.ULONG]
advapi32.ControlTraceW.restype = wintypes.ULONG

advapi32.OpenTraceW.argtypes = [ctypes.POINTER(EVENT_TRACE_LOGFILEW)]
advapi32.OpenTraceW.restype = TRACEHANDLE

advapi32.ProcessTrace.argtypes = [
    ctypes.POINTER(TRACEHANDLE), wintypes.ULONG, ctypes.c_void_p, ctypes.c_void_p]
advapi32.ProcessTrace.restype = wintypes.ULONG

advapi32.CloseTrace.argtypes = [TRACEHANDLE]
advapi32.CloseTrace.restype = wintypes.ULONG

kernel32.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_int64)]
kernel32.QueryPerformanceCounter.restype = wintypes.BOOL
kernel32.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_int64)]
kernel32.QueryPerformanceFrequency.restype = wintypes.BOOL

CONSOLE_HANDLER = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
kernel32.SetConsoleCtrlHandler.argtypes = [CONSOLE_HANDLER, wintypes.BOOL]
kernel32.SetConsoleCtrlHandler.restype = wintypes.BOOL
