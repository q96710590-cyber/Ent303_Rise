"""Stops Rise's console window from holding Rise up.

A classic Windows console window pauses any program that writes to it while
the user is selecting text, and a single click in the window starts a
selection ("QuickEdit"). Rise then stops taking readings until the selection
ends: on 11 Nov the monitor lost 62 seconds of per-second readings that way.
So quick_edit_off() turns mouse selection off in Rise's window while Rise
runs, and BackgroundPrinter prints from its own thread, so that even a paused
console can't stop the readings.
"""

import atexit
import ctypes
import queue
import sys
import threading

STD_INPUT_HANDLE = -10
# Values from Microsoft's SetConsoleMode page, except ENABLE_EXTENDED_FLAGS:
# the page names it without a value, so it is from the SDK header wincon.h.
ENABLE_QUICK_EDIT_MODE = 0x0040
ENABLE_EXTENDED_FLAGS = 0x0080


def quick_edit_off():
    """Turn off mouse selection in this console window until Rise exits.

    Returns True if it did. Returns False, changing nothing, when there is no
    console to change, for example when input is redirected.
    """
    if sys.platform != "win32":
        return False
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel32.GetStdHandle.restype = wintypes.HANDLE
    kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetConsoleMode.restype = wintypes.BOOL
    kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.SetConsoleMode.restype = wintypes.BOOL

    handle = kernel32.GetStdHandle(STD_INPUT_HANDLE)
    mode = wintypes.DWORD()
    if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        return False
    new_mode = (mode.value | ENABLE_EXTENDED_FLAGS) & ~ENABLE_QUICK_EDIT_MODE
    if not kernel32.SetConsoleMode(handle, new_mode):
        return False
    # Give the window its mouse selection back once Rise is done, since
    # run_rise_admin.bat keeps the window open afterwards.
    atexit.register(kernel32.SetConsoleMode, handle, mode.value)
    return True


_close_handlers = []  # kept alive for as long as Windows may call them


def on_close(callback):
    """Call callback() before Windows ends Rise because its console window is
    closing, the user is logging off, Windows is shutting down, or Ctrl+Break.

    Windows allows about 5 seconds (Microsoft's HandlerRoutine page), enough to
    write a summary. Returns False if there is no console.
    """
    if sys.platform != "win32":
        return False
    from ctypes import wintypes
    handler_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

    def handler(signal):
        if signal in (1, 2, 5, 6):  # CTRL_BREAK, CTRL_CLOSE, CTRL_LOGOFF, CTRL_SHUTDOWN
            try:
                callback()
            except Exception:
                pass
        return False  # let the next handler, then Windows, carry on

    wrapped = handler_type(handler)
    _close_handlers.append(wrapped)
    return bool(ctypes.windll.kernel32.SetConsoleCtrlHandler(wrapped, True))


class BackgroundPrinter:
    """Prints lines on its own thread, so a paused console never holds up the caller."""

    def __init__(self, stream=None):
        self._stream = stream if stream is not None else sys.stdout
        self._lines = queue.Queue()
        self._thread = threading.Thread(target=self._print_lines, name="console", daemon=True)
        self._thread.start()

    def show(self, text=""):
        """Queue a line for printing. Never waits for the console."""
        self._lines.put(text)

    def close(self, timeout=3.0):
        """Print what is still queued, waiting at most `timeout` seconds for the console."""
        self._lines.put(None)
        self._thread.join(timeout)

    def _print_lines(self):
        while True:
            text = self._lines.get()
            if text is None:
                return
            self._stream.write(text + "\n")
            self._stream.flush()
