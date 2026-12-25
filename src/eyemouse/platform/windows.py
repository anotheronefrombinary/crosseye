"""Windows adapter. The only module that talks to the Windows API.

- Coordinates are physical pixels: the process is made per-monitor DPI aware (v2)
  before anything else, so positions are the same on every display and scaling.
- The cursor is moved with SetCursorPos (exact pixels); buttons are sent with SendInput.
- Physical mouse use is detected with Raw Input: events that come from a real
  device carry a device handle, injected events (ours included) do not.
- Windows running as administrator cannot be controlled by a normal process.
  We detect that and report it; we do not try to get around it.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
from collections.abc import Callable

from eyemouse.core.types import Button
from eyemouse.platform.base import Rect

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
WM_INPUT, WM_HOTKEY, WM_QUIT = 0x00FF, 0x0312, 0x0012
RIDEV_INPUTSINK = 0x00000100
RID_HEADER = 0x10000005
HWND_MESSAGE = wt.HWND(-3)
MOD = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
ERROR_ACCESS_DENIED = 5
MONITORINFOF_PRIMARY = 1

_BUTTON_FLAGS = {
    (Button.LEFT, True): MOUSEEVENTF_LEFTDOWN,
    (Button.LEFT, False): MOUSEEVENTF_LEFTUP,
    (Button.RIGHT, True): MOUSEEVENTF_RIGHTDOWN,
    (Button.RIGHT, False): MOUSEEVENTF_RIGHTUP,
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("mi", MOUSEINPUT)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wt.USHORT),
        ("usUsage", wt.USHORT),
        ("dwFlags", wt.DWORD),
        ("hwndTarget", wt.HWND),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wt.DWORD), ("dwSize", wt.DWORD), ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM)]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.UINT),
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
        ("hIconSm", wt.HANDLE),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [
    wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wt.HWND, wt.HANDLE, wt.HINSTANCE, wt.LPVOID,
]  # fmt: skip
user32.CreateWindowExW.restype = wt.HWND
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wt.ATOM
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID, ctypes.POINTER(wt.UINT), wt.UINT]
user32.GetRawInputData.restype = wt.UINT
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.POINTER(wt.RECT), MONITORENUMPROC, wt.LPARAM]
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetForegroundWindow.restype = wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HINSTANCE
advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
advapi32.GetTokenInformation.argtypes = [
    wt.HANDLE,
    ctypes.c_int,
    wt.LPVOID,
    wt.DWORD,
    ctypes.POINTER(wt.DWORD),
]


def set_dpi_aware() -> None:
    """Per-monitor DPI awareness v2. Call before creating any window or reading any coordinate."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)


def _token_elevated(process: int | None) -> bool | None:
    """True/False for the process's token, or None if we are not allowed to look."""
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
        return None
    try:
        elevated, size = wt.DWORD(), wt.DWORD()
        ok = advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION, ctypes.byref(elevated), 4, ctypes.byref(size)
        )
        return bool(elevated.value) if ok else None
    finally:
        kernel32.CloseHandle(token)


def send_button(button: Button, down: bool) -> bool:
    """Inject one button event at the cursor. Used by the adapter and by the watchdog."""
    inp = INPUT(INPUT_MOUSE, MOUSEINPUT(0, 0, 0, _BUTTON_FLAGS[(button, down)], 0, 0))
    return bool(user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1)


def beep(freq: int, ms: int) -> None:
    """A short sound that does not block the caller."""
    import winsound

    threading.Thread(target=winsound.Beep, args=(freq, ms), daemon=True).start()


class WindowsAdapter:
    def __init__(self) -> None:
        set_dpi_aware()
        self._physical = threading.Event()
        self._hotkeys: dict[int, Callable[[], None]] = {}
        self._pending_hotkeys: list[tuple[int, int, int]] = []
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self.hotkey_errors: list[str] = []
        self.raw_input_ok = False
        self._self_elevated = bool(_token_elevated(kernel32.GetCurrentProcess()))
        self._displays = self._enum_displays()

    # ---- displays and cursor -------------------------------------------------------------

    def _enum_displays(self) -> list[Rect]:
        found: list[tuple[bool, Rect]] = []

        def cb(hmon: int, _hdc: int, _rect: object, _lp: int) -> int:
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcMonitor
                found.append(
                    (bool(info.dwFlags & MONITORINFOF_PRIMARY), Rect(r.left, r.top, r.right, r.bottom))
                )
            return 1

        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
        found.sort(key=lambda f: not f[0])
        return [r for _, r in found]

    def refresh_displays(self) -> None:
        self._displays = self._enum_displays()

    def displays(self) -> list[Rect]:
        return self._displays

    def cursor_pos(self) -> tuple[int, int]:
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def move_to(self, x: int, y: int) -> bool:
        # SetCursorPos takes exact physical pixels. SendInput with absolute coordinates would
        # need a 0..65535 conversion whose rounding Microsoft does not document.
        return bool(user32.SetCursorPos(int(x), int(y)))

    def button(self, button: Button, down: bool) -> bool:
        return send_button(button, down)

    # ---- physical mouse and hotkeys (one message thread) ---------------------------------

    def physical_mouse_activity(self) -> bool:
        if self._physical.is_set():
            self._physical.clear()
            return True
        return False

    def add_hotkey(self, modifiers: tuple[str, ...], key: str, callback: Callable[[], None]) -> None:
        """Register a global hotkey. Call before start()."""
        mods = MOD_NOREPEAT
        for m in modifiers:
            mods |= MOD[m.lower()]
        hk_id = len(self._pending_hotkeys) + 1
        self._hotkeys[hk_id] = callback
        self._pending_hotkeys.append((hk_id, mods, ord(key.upper())))

    def start(self) -> None:
        """Start listening for the physical mouse and the hotkeys."""
        self._thread = threading.Thread(target=self._message_loop, name="eyemouse-input", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def stop(self) -> None:
        if self._thread and self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(2)

    def _message_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == WM_INPUT:
                header = RAWINPUTHEADER()
                size = wt.UINT(ctypes.sizeof(header))
                got = user32.GetRawInputData(
                    lparam, RID_HEADER, ctypes.byref(header), ctypes.byref(size), ctypes.sizeof(header)
                )
                # Injected input (ours included) has no device handle.
                if got != 0xFFFFFFFF and header.hDevice:
                    self._physical.set()
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        self._wndproc = WNDPROC(wndproc)  # keep a reference for the lifetime of the window
        cls = WNDCLASSEXW()
        cls.cbSize = ctypes.sizeof(WNDCLASSEXW)
        cls.lpfnWndProc = self._wndproc
        cls.hInstance = kernel32.GetModuleHandleW(None)
        cls.lpszClassName = f"EyeMouseInput{os.getpid()}_{self._thread_id}"
        user32.RegisterClassExW(ctypes.byref(cls))
        hwnd = user32.CreateWindowExW(
            0, cls.lpszClassName, "EyeMouse", 0, 0, 0, 0, 0, HWND_MESSAGE, None, cls.hInstance, None
        )
        if hwnd:
            rid = RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, hwnd)  # generic desktop / mouse
            self.raw_input_ok = bool(user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)))
        for hk_id, mods, vk in self._pending_hotkeys:
            if not user32.RegisterHotKey(None, hk_id, mods, vk):
                self.hotkey_errors.append(
                    f"hotkey {hk_id} could not be registered (already used by another app?)"
                )
        self._ready.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                cb = self._hotkeys.get(int(msg.wParam))
                if cb:
                    cb()
            else:
                user32.DispatchMessageW(ctypes.byref(msg))
        for hk_id, _, _ in self._pending_hotkeys:
            user32.UnregisterHotKey(None, hk_id)
        if hwnd:
            user32.DestroyWindow(hwnd)

    # ---- administrator windows -----------------------------------------------------------

    def modifier_keys_down(self) -> bool:
        # VK_SHIFT, VK_CONTROL, VK_MENU (Alt), VK_LWIN, VK_RWIN
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def foreground_is_elevated(self) -> bool:
        if self._self_elevated:
            return False  # we run as administrator ourselves, so nothing is out of reach
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in (0, os.getpid()):
            return False
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not handle:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            elevated = _token_elevated(handle)
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED if elevated is None else elevated
        finally:
            kernel32.CloseHandle(handle)

    def double_click_time_s(self) -> float:
        """The system's double-click time."""
        return float(user32.GetDoubleClickTime()) / 1000.0

    def primary_scale(self) -> float:
        """Display scaling of the primary display, for example 1.25 at 125%."""
        try:
            return float(user32.GetDpiForSystem()) / 96.0
        except (AttributeError, OSError):
            return 1.0
