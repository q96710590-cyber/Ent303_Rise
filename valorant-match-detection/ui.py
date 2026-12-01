"""The prompt window (MVP.md, "The prompt window"): small, always on top,
top-centre of the main screen, no taskbar button, and never takes keyboard
focus from the game.

tkinter draws it. A few Windows calls keep it out of the game's way (checked
against Microsoft's documentation on 25 Nov 2026: Extended Window Styles,
SetWindowLongPtrW, SetWindowPos, SetProcessDpiAwareness):

- WS_EX_NOACTIVATE: clicking it doesn't make it the active window, so the
  game keeps keyboard focus.
- WS_EX_TOOLWINDOW: no taskbar button, and not in Alt+Tab.
- It is shown and hidden only with SetWindowPos and SWP_NOACTIVATE, placed
  above other windows with HWND_TOPMOST. tkinter's own show and raise calls
  could activate it, so they are never used after the window is set up.
- tkinter makes its window the active one as it starts, even a window that
  is never shown (tested on Derrick's laptop, 25 Nov 2026). So PromptWindow
  starts tkinter itself, and then hands keyboard focus back to the window
  that had it (SetForegroundWindow, allowed because Rise has just taken it).
"""

import ctypes
import math
import tkinter as tk
from ctypes import wintypes

WIDTH, HEIGHT = 420, 140  # at 100% display scaling
TOP_MARGIN = 40
BACKGROUND = "#1f2933"
TEXT = "#f5f7fa"
DIM_TEXT = "#c3cdd6"
BUTTON = "#3e7cb1"
FONT = "Segoe UI"

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
PROCESS_SYSTEM_DPI_AWARE = 1

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL


def use_sharp_text():
    """Ask Windows not to stretch Rise's windows on scaled displays, so text stays sharp.

    Microsoft prefers an app manifest for this, which a Python script can't
    have; if the call fails, the window still works, just a little blurry.
    Call it before creating any window.
    """
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(PROCESS_SYSTEM_DPI_AWARE)
    except OSError:
        pass


def format_duration(seconds):
    """120 -> '2 minutes', 60 -> '1 minute', 12 -> '12 seconds'."""
    if seconds % 60 == 0:
        minutes = seconds // 60
        return f"{minutes} minute" if minutes == 1 else f"{minutes} minutes"
    return f"{seconds} seconds"


def format_since(seconds):
    """Time since the last break: '45 s' under 2 minutes, then whole minutes ('34 min')."""
    if seconds < 120:
        return f"{int(seconds)} s"
    return f"{int(seconds // 60)} min"


def format_clock(seconds):
    """Seconds left as m:ss, rounded up so the countdown starts at 2:00 and ends at 0:01."""
    whole = math.ceil(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def format_elapsed(seconds):
    """Time on an open break: m:ss, or h:mm:ss from an hour."""
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    if hours:
        return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"
    return f"{rest // 60}:{rest % 60:02d}"


class PromptWindow:
    """The window itself, and tkinter's main window (`root`, for after() and mainloop()).

    show() and hide() never take focus from the game.
    """

    def __init__(self, on_button):
        had_focus = user32.GetForegroundWindow()
        use_sharp_text()
        self.root = root = tk.Tk()
        root.title("Rise")
        scale = root.winfo_fpixels("1i") / 96  # 1.25 at 125% display scaling
        width, height = round(WIDTH * scale), round(HEIGHT * scale)
        x = (root.winfo_screenwidth() - width) // 2
        root.overrideredirect(True)  # no title bar
        root.geometry(f"{width}x{height}+{x}+{round(TOP_MARGIN * scale)}")
        root.configure(bg=BACKGROUND)
        root.attributes("-alpha", 0.0)  # invisible while it is set up, so it doesn't flash

        body = tk.Frame(root, bg=BACKGROUND)  # kept in the middle, whatever it holds
        body.place(relx=0.5, rely=0.5, anchor="center")
        self._title = tk.Label(body, font=(FONT, 18, "bold"), fg=TEXT, bg=BACKGROUND)
        self._detail = tk.Label(body, font=(FONT, 12), fg=DIM_TEXT, bg=BACKGROUND)
        self._button = tk.Button(body, command=on_button, font=(FONT, 12, "bold"),
                                 fg=TEXT, bg=BUTTON, activeforeground=TEXT, activebackground=BUTTON,
                                 relief="flat", padx=16, pady=2, cursor="hand2", takefocus=0)
        self._layout = None
        self._arrange(detail=True, button=True)

        root.update()  # creates the Windows window
        self._hwnd = int(root.wm_frame(), 16)  # the outer window tkinter wraps around its widgets
        self._set_position(SWP_HIDEWINDOW | SWP_NOMOVE | SWP_NOSIZE)
        root.attributes("-alpha", 1.0)
        style = user32.GetWindowLongPtrW(self._hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(self._hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        # Windows applies a changed style at the next SetWindowPos (SWP_FRAMECHANGED).
        self._set_position(SWP_HIDEWINDOW | SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED)
        root.update()
        if had_focus and user32.GetForegroundWindow() != had_focus:
            user32.SetForegroundWindow(had_focus)  # see the note at the top

    @property
    def hwnd(self):
        return self._hwnd

    def show(self, title, detail="", button=None):
        """Show the window with this text, above other windows, without activating it.

        `button` is the button's text, or None for no button.
        """
        self._title.config(text=title)
        self._detail.config(text=detail)
        if button:
            self._button.config(text=button)
        self._arrange(detail=bool(detail), button=bool(button))
        if not self.is_visible():
            self._set_position(SWP_SHOWWINDOW | SWP_NOMOVE | SWP_NOSIZE)

    def _arrange(self, detail, button):
        """Show only the parts in use, in order: title, detail line, button."""
        if self._layout == (detail, button):
            return
        self._layout = (detail, button)
        for part in (self._title, self._detail, self._button):
            part.pack_forget()
        self._title.pack()
        if detail:
            self._detail.pack()
        if button:
            self._button.pack(pady=(10, 0))

    def hide(self):
        if self.is_visible():
            self._set_position(SWP_HIDEWINDOW | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER)

    def is_visible(self):
        return bool(user32.IsWindowVisible(self._hwnd))

    def _set_position(self, flags):
        user32.SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags | SWP_NOACTIVATE)
