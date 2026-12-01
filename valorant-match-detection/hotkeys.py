"""Global hotkeys with RegisterHotKey (MVP.md, "Hotkeys").

RegisterHotKey is not a keyboard hook: Windows tells Rise only when one of its
own key combinations is pressed, and never about any other key. A background
thread registers the keys and waits for Windows' WM_HOTKEY messages, which go
to the thread that registered them. Each press calls on_press(action) from that
thread, so the app hands it over through a queue.

Checked against Microsoft's RegisterHotKey and WM_HOTKEY pages, 25 Nov 2026.
"""

import ctypes
import threading
from ctypes import wintypes

MODIFIERS = {"alt": 0x0001, "ctrl": 0x0002, "control": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000  # holding the keys down doesn't repeat the action
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_USER = 0x0400
PM_NOREMOVE = 0x0000
VK_F1 = 0x70

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                                wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL


def parse_hotkey(text):
    """'ctrl+alt+u' -> (modifier flags, virtual-key code). Raises ValueError if unusable.

    Keys: a letter, a digit, or F1 to F24 (not F12, which Windows reserves for
    debuggers), with at least one of ctrl, alt, shift or win, so that Rise
    never takes over an ordinary key.
    """
    parts = [part.strip().lower() for part in text.split("+")]
    *modifier_names, key = parts
    if not modifier_names:
        raise ValueError(f"hotkey {text!r} needs ctrl, alt, shift or win")
    flags = MOD_NOREPEAT
    for name in modifier_names:
        if name not in MODIFIERS:
            raise ValueError(f"hotkey {text!r}: unknown modifier {name!r}")
        flags |= MODIFIERS[name]
    if len(key) == 1 and (key.isascii() and key.isalnum()):
        return flags, ord(key.upper())  # virtual-key codes for A-Z and 0-9 are their ASCII codes
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        if key == "f12":
            raise ValueError("F12 is reserved by Windows for debuggers")
        return flags, VK_F1 + int(key[1:]) - 1
    raise ValueError(f"hotkey {text!r}: unknown key {key!r}")


def describe(text):
    """'ctrl+alt+u' -> 'Ctrl+Alt+U', for showing to people."""
    return "+".join(part.strip().capitalize() if len(part.strip()) > 1 else part.strip().upper()
                    for part in text.split("+"))


class Hotkeys:
    """Registers {action: 'ctrl+alt+u'} and calls on_press(action) when one is pressed."""

    def __init__(self, bindings, on_press):
        self.bindings = dict(bindings)
        self.failed = {}  # action -> why it couldn't be registered
        self._on_press = on_press
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread_id = None

    def start(self):
        """Register the hotkeys. Returns once they are registered (or have failed)."""
        self._thread.start()
        self._ready.wait(timeout=5)

    def stop(self):
        if self._thread_id is not None:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=5)

    def _run(self):
        kernel32 = ctypes.WinDLL("kernel32")
        self._thread_id = kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        # Create this thread's message queue now, so stop() can always reach it.
        user32.PeekMessageW(ctypes.byref(message), None, WM_USER, WM_USER, PM_NOREMOVE)
        actions = {}
        for number, (action, keys) in enumerate(self.bindings.items(), start=1):
            try:
                flags, key = parse_hotkey(keys)
            except ValueError as error:
                self.failed[action] = str(error)
                continue
            if user32.RegisterHotKey(None, number, flags, key):
                actions[number] = action
            else:
                self.failed[action] = (f"{describe(keys)} is already in use by another program"
                                       f" (Windows error {ctypes.get_last_error()})")
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY and message.wParam in actions:
                    self._on_press(actions[message.wParam])
        finally:
            for number in actions:
                user32.UnregisterHotKey(None, number)

