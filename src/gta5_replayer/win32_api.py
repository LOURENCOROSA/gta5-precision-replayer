from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
EPHS_EXTRA_INFO = 0x45504853  # 'EPHS' tag to ignore our own injected events

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000

XBUTTON1 = 0x0001
XBUTTON2 = 0x0002

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

# Raw Input
RIM_TYPEMOUSE = 0
RIM_TYPEKEYBOARD = 1
RIM_TYPEHID = 2

RID_INPUT = 0x10000003
RIDEV_INPUTSINK = 0x00000100
RIDEV_REMOVE = 0x00000001

HID_USAGE_PAGE_GENERIC = 0x01
HID_USAGE_GENERIC_MOUSE = 0x02
HID_USAGE_GENERIC_KEYBOARD = 0x06

RI_KEY_MAKE = 0x0000
RI_KEY_BREAK = 0x0001
RI_KEY_E0 = 0x0002
RI_KEY_E1 = 0x0004

RI_MOUSE_LEFT_BUTTON_DOWN = 0x0001
RI_MOUSE_LEFT_BUTTON_UP = 0x0002
RI_MOUSE_RIGHT_BUTTON_DOWN = 0x0004
RI_MOUSE_RIGHT_BUTTON_UP = 0x0008
RI_MOUSE_MIDDLE_BUTTON_DOWN = 0x0010
RI_MOUSE_MIDDLE_BUTTON_UP = 0x0020
RI_MOUSE_BUTTON_4_DOWN = 0x0040
RI_MOUSE_BUTTON_4_UP = 0x0080
RI_MOUSE_BUTTON_5_DOWN = 0x0100
RI_MOUSE_BUTTON_5_UP = 0x0200
RI_MOUSE_WHEEL = 0x0400
RI_MOUSE_HWHEEL = 0x0800

MAPVK_VK_TO_VSC_EX = 3

# Messages & Window
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
WM_INPUT = 0x00FF
WM_HOTKEY = 0x0312
HWND_MESSAGE = ctypes.c_void_p(-3)

MOD_NOREPEAT = 0x4000

VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79

CONTROL_HOTKEY_VKS = frozenset({VK_F7, VK_F8, VK_F9, VK_F10})
CONTROL_HOTKEY_SCANCODES = frozenset({0x41, 0x42, 0x43, 0x44})  # F7, F8, F9, F10

# Process / Token
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
ERROR_ACCESS_DENIED = 5

# SystemParametersInfo
SPI_GETMOUSE = 0x0003
SPI_SETMOUSE = 0x0004
SPI_GETMOUSESPEED = 0x0070

# ShowWindow
SW_RESTORE = 9

# Monitor / Cursor / Overlay
MONITORINFOF_PRIMARY = 0x00000001
CURSOR_SHOWING = 0x00000001

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011

GTA5_EXE_NAMES = frozenset({"gta5.exe", "gta5_enhanced.exe", "playgtav.exe"})
GTA5_WINDOW_CLASSES = frozenset({"grcwindow"})
OPERA_EXE_NAMES = frozenset({"opera.exe", "opera_gx.exe"})
BROWSER_EXE_NAMES = frozenset(
    {"opera.exe", "opera_gx.exe", "chrome.exe", "msedge.exe", "brave.exe", "firefox.exe"}
)
GTA5_TITLE_KEYWORDS = (
    "grand theft auto",
    "gta v",
    "gta 5",
    "gta5",
    "xbox cloud",
    "geforce now",
    "boosteroid",
)

# ---------------------------------------------------------------------------
# Exact x64 Win32 ctypes structures
# ---------------------------------------------------------------------------
ULONG_PTR = ctypes.c_size_t
LONG_PTR = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
LRESULT = ctypes.c_ssize_t
HANDLE = ctypes.c_void_p
HWND = ctypes.c_void_p


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class POINT(ctypes.Structure):
    _fields_ = [
        ("x", wintypes.LONG),
        ("y", wintypes.LONG),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", HWND),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", HANDLE),
        ("wParam", WPARAM),
    ]


class _RAWMOUSE_BUTTON_STRUCT(ctypes.Structure):
    _fields_ = [
        ("usButtonFlags", wintypes.USHORT),
        ("usButtonData", wintypes.USHORT),
    ]


class _RAWMOUSE_BUTTON_UNION(ctypes.Union):
    _fields_ = [
        ("ulButtons", wintypes.ULONG),
        ("buttons", _RAWMOUSE_BUTTON_STRUCT),
    ]


class RAWMOUSE(ctypes.Structure):
    _anonymous_ = ("button_union",)
    _fields_ = [
        ("usFlags", wintypes.USHORT),
        ("button_union", _RAWMOUSE_BUTTON_UNION),
        ("ulRawButtons", wintypes.ULONG),
        ("lLastX", wintypes.LONG),
        ("lLastY", wintypes.LONG),
        ("ulExtraInformation", wintypes.ULONG),
    ]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("Reserved", wintypes.USHORT),
        ("VKey", wintypes.USHORT),
        ("Message", wintypes.UINT),
        ("ExtraInformation", wintypes.ULONG),
    ]


class _RAWINPUT_DATA(ctypes.Union):
    _fields_ = [
        ("mouse", RAWMOUSE),
        ("keyboard", RAWKEYBOARD),
    ]


class RAWINPUT(ctypes.Structure):
    _fields_ = [
        ("header", RAWINPUTHEADER),
        ("data", _RAWINPUT_DATA),
    ]


WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, wintypes.UINT, WPARAM, LPARAM)
ENUMWINDOWSPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HANDLE, HANDLE, ctypes.POINTER(RECT), LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", HANDLE),
        ("hIcon", HANDLE),
        ("hCursor", HANDLE),
        ("hbrBackground", HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", HANDLE),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", HWND),
        ("message", wintypes.UINT),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


class TOKEN_ELEVATION_STRUCT(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wintypes.DWORD)]


class CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", HANDLE),
        ("ptScreenPos", POINT),
    ]


def get_struct_sizes() -> dict[str, int]:
    return {
        "MOUSEINPUT": ctypes.sizeof(MOUSEINPUT),
        "KEYBDINPUT": ctypes.sizeof(KEYBDINPUT),
        "HARDWAREINPUT": ctypes.sizeof(HARDWAREINPUT),
        "INPUT": ctypes.sizeof(INPUT),
        "RAWINPUTDEVICE": ctypes.sizeof(RAWINPUTDEVICE),
        "RAWINPUTHEADER": ctypes.sizeof(RAWINPUTHEADER),
        "RAWMOUSE": ctypes.sizeof(RAWMOUSE),
        "RAWKEYBOARD": ctypes.sizeof(RAWKEYBOARD),
        "RAWINPUT": ctypes.sizeof(RAWINPUT),
        "CURSORINFO": ctypes.sizeof(CURSORINFO),
    }


def verify_x64_struct_sizes() -> None:
    if sys.platform != "win32" or ctypes.sizeof(ctypes.c_void_p) != 8:
        return
    expected = {
        "MOUSEINPUT": 32,
        "KEYBDINPUT": 24,
        "HARDWAREINPUT": 8,
        "INPUT": 40,
        "RAWINPUTDEVICE": 16,
        "RAWINPUTHEADER": 24,
        "RAWMOUSE": 24,
        "RAWKEYBOARD": 16,
        "RAWINPUT": 48,
        "CURSORINFO": 24,
    }
    actual = get_struct_sizes()
    mismatches = {k: (actual[k], v) for k, v in expected.items() if actual[k] != v}
    if mismatches:
        raise RuntimeError(f"Layout ctypes x64 invalido: {mismatches}")


# ---------------------------------------------------------------------------
# DLL binding with explicit argtypes/restype
# ---------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

user32.SetProcessDPIAware.argtypes = []
user32.SetProcessDPIAware.restype = wintypes.BOOL

if hasattr(user32, "SetProcessDpiAwarenessContext"):
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL

user32.EnumWindows.argtypes = [ENUMWINDOWSPROC, LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.IsWindow.argtypes = [HWND]
user32.IsWindow.restype = wintypes.BOOL

user32.IsWindowVisible.argtypes = [HWND]
user32.IsWindowVisible.restype = wintypes.BOOL

user32.IsIconic.argtypes = [HWND]
user32.IsIconic.restype = wintypes.BOOL

user32.GetWindowTextLengthW.argtypes = [HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int

user32.GetWindowTextW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

user32.GetClassNameW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(RECT)]
user32.GetClientRect.restype = wintypes.BOOL

user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(POINT)]
user32.ClientToScreen.restype = wintypes.BOOL

user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = HWND

user32.SetForegroundWindow.argtypes = [HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL

user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL

user32.GetCursorInfo.argtypes = [ctypes.POINTER(CURSORINFO)]
user32.GetCursorInfo.restype = wintypes.BOOL

user32.GetParent.argtypes = [HWND]
user32.GetParent.restype = HWND

user32.GetWindowLongPtrW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = LONG_PTR

user32.SetWindowLongPtrW.argtypes = [HWND, ctypes.c_int, LONG_PTR]
user32.SetWindowLongPtrW.restype = LONG_PTR

user32.SetWindowDisplayAffinity.argtypes = [HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT

user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
user32.SystemParametersInfoW.restype = wintypes.BOOL

user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
user32.RegisterRawInputDevices.restype = wintypes.BOOL

user32.GetRawInputData.argtypes = [HANDLE, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT), wintypes.UINT]
user32.GetRawInputData.restype = wintypes.UINT

user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM

user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, HANDLE]
user32.UnregisterClassW.restype = wintypes.BOOL

user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    HWND,
    HANDLE,
    HANDLE,
    ctypes.c_void_p,
]
user32.CreateWindowExW.restype = HWND

user32.DestroyWindow.argtypes = [HWND]
user32.DestroyWindow.restype = wintypes.BOOL

user32.DefWindowProcW.argtypes = [HWND, wintypes.UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT

user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int

user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = wintypes.BOOL

user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT

user32.PostMessageW.argtypes = [HWND, wintypes.UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = wintypes.BOOL

user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, WPARAM, LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.PostQuitMessage.restype = None

user32.RegisterHotKey.argtypes = [HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL

user32.UnregisterHotKey.argtypes = [HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL

user32.EnumDisplayMonitors.argtypes = [HANDLE, ctypes.POINTER(RECT), MONITORENUMPROC, LPARAM]
user32.EnumDisplayMonitors.restype = wintypes.BOOL

user32.GetMonitorInfoW.argtypes = [HANDLE, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL

kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = HANDLE

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = HANDLE

kernel32.CloseHandle.argtypes = [HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

kernel32.QueryFullProcessImageNameW.argtypes = [
    HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

advapi32.OpenProcessToken.argtypes = [HANDLE, wintypes.DWORD, ctypes.POINTER(HANDLE)]
advapi32.OpenProcessToken.restype = wintypes.BOOL

advapi32.GetTokenInformation.argtypes = [
    HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
]
advapi32.GetTokenInformation.restype = wintypes.BOOL

shell32.IsUserAnAdmin.argtypes = []
shell32.IsUserAnAdmin.restype = wintypes.BOOL

verify_x64_struct_sizes()


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
def classify_window(exe_name: str, class_name: str, title: str) -> tuple[bool, bool, bool]:
    """Returns (is_gta5, is_opera, is_browser) from process, class, and title."""
    exe_l = (exe_name or "").lower()
    cls_l = (class_name or "").lower()
    title_l = (title or "").lower()
    is_opera = exe_l in OPERA_EXE_NAMES
    is_browser = exe_l in BROWSER_EXE_NAMES
    is_gta5 = (
        exe_l in GTA5_EXE_NAMES
        or cls_l in GTA5_WINDOW_CLASSES
        or (is_browser and any(kw in title_l for kw in GTA5_TITLE_KEYWORDS))
    )
    return is_gta5, is_opera, is_browser


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    pid: int
    exe_name: str
    exe_path: str
    class_name: str
    title: str
    client_rect: tuple[int, int, int, int]  # (left, top, right, bottom) screen coords
    is_gta5: bool
    is_opera: bool = False
    is_browser: bool = False

    @property
    def width(self) -> int:
        return self.client_rect[2] - self.client_rect[0]

    @property
    def height(self) -> int:
        return self.client_rect[3] - self.client_rect[1]

    def display_label(self) -> str:
        if self.is_gta5 and self.is_opera:
            tag = "[OPERA / GTA] "
        elif self.is_gta5:
            tag = "[GTA V] "
        elif self.is_opera:
            tag = "[OPERA] "
        elif self.is_browser:
            tag = "[BROWSER] "
        else:
            tag = ""
        exe = self.exe_name or "?"
        return f"{tag}{self.title} ({exe}, {self.width}x{self.height}, HWND=0x{self.hwnd:X})"


@dataclass(frozen=True)
class MonitorRect:
    left: int
    top: int
    right: int
    bottom: int
    is_primary: bool

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


# ---------------------------------------------------------------------------
# DPI & System helpers
# ---------------------------------------------------------------------------
_dpi_initialized = False


def enable_dpi_awareness() -> str:
    global _dpi_initialized
    if _dpi_initialized:
        return "already_initialized"
    _dpi_initialized = True
    # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
    if hasattr(user32, "SetProcessDpiAwarenessContext"):
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per_monitor_v2"
    if user32.SetProcessDPIAware():
        return "system_dpi_aware"
    return "unchanged"


def is_current_process_admin() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_process_elevated(pid: int) -> bool | None:
    """Returns True/False if readable, or None if access denied (likely elevated/protected)."""
    if pid <= 0:
        return None
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid))
    if not hproc:
        err = ctypes.get_last_error()
        if err == ERROR_ACCESS_DENIED:
            return None
        return None
    htoken = HANDLE()
    try:
        if not advapi32.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(htoken)):
            return None
        elev = TOKEN_ELEVATION_STRUCT()
        ret_len = wintypes.DWORD(0)
        ok = advapi32.GetTokenInformation(
            htoken,
            TOKEN_ELEVATION,
            ctypes.byref(elev),
            ctypes.sizeof(elev),
            ctypes.byref(ret_len),
        )
        if not ok:
            return None
        return bool(elev.TokenIsElevated)
    finally:
        if htoken.value:
            kernel32.CloseHandle(htoken)
        kernel32.CloseHandle(hproc)


def get_mouse_settings() -> dict[str, int | bool | list[int]]:
    speed = ctypes.c_int(0)
    ok_speed = bool(user32.SystemParametersInfoW(SPI_GETMOUSESPEED, 0, ctypes.byref(speed), 0))
    mouse_params = (ctypes.c_int * 3)(0, 0, 0)
    ok_mouse = bool(user32.SystemParametersInfoW(SPI_GETMOUSE, 0, ctypes.byref(mouse_params), 0))
    params_list = [int(mouse_params[0]), int(mouse_params[1]), int(mouse_params[2])]
    return {
        "speed": int(speed.value) if ok_speed else -1,
        "params": params_list if ok_mouse else [],
        "enhance_pointer_precision": bool(params_list[2] != 0) if ok_mouse else False,
    }


def enumerate_monitors() -> list[MonitorRect]:
    monitors: list[MonitorRect] = []

    def _cb(hmon: HANDLE, _hdc: HANDLE, _lprect: ctypes.POINTER(RECT), _lparam: LPARAM) -> bool:
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            monitors.append(
                MonitorRect(
                    left=int(r.left),
                    top=int(r.top),
                    right=int(r.right),
                    bottom=int(r.bottom),
                    is_primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
                )
            )
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(_cb), 0)
    return monitors


# ---------------------------------------------------------------------------
# Window inspection & focus helpers
# ---------------------------------------------------------------------------
def _query_process_image(pid: int) -> str:
    if pid <= 0:
        return ""
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid))
    if not hproc:
        return ""
    try:
        buf_len = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(buf_len)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(hproc)


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(HWND(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(HWND(hwnd), buf, length + 1)
    return buf.value


def _get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    n = user32.GetClassNameW(HWND(hwnd), buf, 256)
    return buf.value if n > 0 else ""


def _get_client_rect_screen(hwnd: int) -> tuple[int, int, int, int] | None:
    rc = RECT()
    if not user32.GetClientRect(HWND(hwnd), ctypes.byref(rc)):
        return None
    w = int(rc.right - rc.left)
    h = int(rc.bottom - rc.top)
    if w <= 0 or h <= 0:
        return None
    pt_tl = POINT(rc.left, rc.top)
    pt_br = POINT(rc.right, rc.bottom)
    if not user32.ClientToScreen(HWND(hwnd), ctypes.byref(pt_tl)):
        return None
    if not user32.ClientToScreen(HWND(hwnd), ctypes.byref(pt_br)):
        return None
    return (int(pt_tl.x), int(pt_tl.y), int(pt_br.x), int(pt_br.y))


def is_window_valid(hwnd: int) -> bool:
    return bool(hwnd) and bool(user32.IsWindow(HWND(hwnd)))


def get_window_info(hwnd: int, require_non_iconic: bool = True) -> WindowInfo | None:
    if not is_window_valid(hwnd):
        return None
    if require_non_iconic and user32.IsIconic(HWND(hwnd)):
        return None
    rect = _get_client_rect_screen(hwnd)
    if rect is None:
        return None
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(HWND(hwnd), ctypes.byref(pid))
    exe_path = _query_process_image(int(pid.value))
    exe_name = os.path.basename(exe_path) if exe_path else ""
    class_name = _get_class_name(hwnd)
    title = _get_window_title(hwnd)
    is_gta5, is_opera, is_browser = classify_window(exe_name, class_name, title)
    return WindowInfo(
        hwnd=int(hwnd),
        pid=int(pid.value),
        exe_name=exe_name,
        exe_path=exe_path,
        class_name=class_name,
        title=title,
        client_rect=rect,
        is_gta5=is_gta5,
        is_opera=is_opera,
        is_browser=is_browser,
    )


def list_windows() -> list[WindowInfo]:
    found: list[WindowInfo] = []

    def _cb(hwnd_ptr: HWND, _lparam: LPARAM) -> bool:
        hwnd = int(hwnd_ptr or 0)
        if not hwnd:
            return True
        if not user32.IsWindowVisible(HWND(hwnd)):
            return True
        if user32.IsIconic(HWND(hwnd)):
            return True
        title = _get_window_title(hwnd)
        if not title.strip():
            return True
        info = get_window_info(hwnd, require_non_iconic=True)
        if info is None or info.width < 100 or info.height < 100:
            return True
        found.append(info)
        return True

    user32.EnumWindows(ENUMWINDOWSPROC(_cb), 0)
    found.sort(key=lambda w: (not w.is_gta5, not w.is_opera, not w.is_browser, w.title.lower()))
    return found


def get_foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow() or 0)


def focus_window(hwnd: int) -> bool:
    if not is_window_valid(hwnd):
        return False
    if user32.IsIconic(HWND(hwnd)):
        user32.ShowWindow(HWND(hwnd), SW_RESTORE)
    user32.SetForegroundWindow(HWND(hwnd))
    return get_foreground_hwnd() == int(hwnd)


def wait_for_focus(hwnd: int, timeout_s: float = 0.6, abort_event=None) -> bool:
    """Attempts to focus hwnd and waits briefly for DWM to actually switch foreground."""
    if not is_window_valid(hwnd):
        return False
    if get_foreground_hwnd() == int(hwnd):
        return True
    focus_window(hwnd)
    deadline = time.monotonic() + max(0.05, float(timeout_s))
    while time.monotonic() < deadline:
        if abort_event is not None and abort_event.is_set():
            return False
        if get_foreground_hwnd() == int(hwnd):
            return True
        if abort_event is not None:
            if abort_event.wait(0.025):
                return False
        else:
            time.sleep(0.025)
    return get_foreground_hwnd() == int(hwnd)


def is_cursor_visible() -> bool | None:
    """Returns True if Windows cursor is showing, False if hidden (e.g., Pointer Lock), None on API error."""
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    if not user32.GetCursorInfo(ctypes.byref(ci)):
        return None
    return bool(ci.flags & CURSOR_SHOWING)


def configure_clickthrough_overlay(
    hwnd: int,
    exclude_from_capture: bool = True,
) -> dict[str, int | bool]:
    """Configures a borderless window as topmost, click-through, no-activate and hidden from capture."""
    if not hwnd:
        return {"hwnd": 0, "clickthrough_ok": False, "excluded_from_capture": False}
    top = int(user32.GetParent(HWND(hwnd)) or hwnd)
    ex_style = int(user32.GetWindowLongPtrW(HWND(top), GWL_EXSTYLE))
    target_style = (
        ex_style
        | WS_EX_LAYERED
        | WS_EX_TRANSPARENT
        | WS_EX_NOACTIVATE
        | WS_EX_TOOLWINDOW
        | WS_EX_TOPMOST
    )
    ctypes.set_last_error(0)
    prev = user32.SetWindowLongPtrW(HWND(top), GWL_EXSTYLE, LONG_PTR(target_style))
    clickthrough_ok = (prev != 0) or (ctypes.get_last_error() == 0)

    excluded = False
    if exclude_from_capture:
        excluded = bool(user32.SetWindowDisplayAffinity(HWND(top), wintypes.DWORD(WDA_EXCLUDEFROMCAPTURE)))

    return {
        "hwnd": top,
        "clickthrough_ok": clickthrough_ok,
        "excluded_from_capture": excluded,
    }


def map_vk_to_scancode_ex(vk: int) -> tuple[int, bool]:
    sc = int(user32.MapVirtualKeyW(wintypes.UINT(vk), MAPVK_VK_TO_VSC_EX))
    if sc == 0:
        return (0, False)
    extended = (sc & 0xFF00) in (0xE000, 0xE100)
    return (sc & 0xFF, extended)


# ---------------------------------------------------------------------------
# SendInput dispatchers
# ---------------------------------------------------------------------------
def _send_single_input(inp: INPUT) -> bool:
    sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    return sent == 1


def send_key_scancode(scan_code: int, extended: bool, is_down: bool) -> bool:
    flags = KEYEVENTF_SCANCODE
    if extended:
        flags |= KEYEVENTF_EXTENDEDKEY
    if not is_down:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = 0
    inp.union.ki.wScan = int(scan_code) & 0xFF
    inp.union.ki.dwFlags = flags
    inp.union.ki.time = 0
    inp.union.ki.dwExtraInfo = EPHS_EXTRA_INFO
    return _send_single_input(inp)


def send_mouse_move(dx: int, dy: int) -> bool:
    if dx == 0 and dy == 0:
        return True
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = int(dx)
    inp.union.mi.dy = int(dy)
    inp.union.mi.mouseData = 0
    inp.union.mi.dwFlags = MOUSEEVENTF_MOVE
    inp.union.mi.time = 0
    inp.union.mi.dwExtraInfo = EPHS_EXTRA_INFO
    return _send_single_input(inp)


_BUTTON_MAP: dict[str, tuple[int, int, int]] = {
    # button -> (down_flag, up_flag, mouse_data)
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, 0),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP, 0),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, 0),
    "x1": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON1),
    "x2": (MOUSEEVENTF_XDOWN, MOUSEEVENTF_XUP, XBUTTON2),
}


def send_mouse_button(button: str, is_down: bool) -> bool:
    spec = _BUTTON_MAP.get(button)
    if spec is None:
        raise ValueError(f"Botao de mouse invalido: {button!r}")
    down_flag, up_flag, mouse_data = spec
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = 0
    inp.union.mi.dy = 0
    inp.union.mi.mouseData = mouse_data
    inp.union.mi.dwFlags = down_flag if is_down else up_flag
    inp.union.mi.time = 0
    inp.union.mi.dwExtraInfo = EPHS_EXTRA_INFO
    return _send_single_input(inp)


def send_mouse_wheel(delta: int, horizontal: bool = False) -> bool:
    if delta == 0:
        return True
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.union.mi.dx = 0
    inp.union.mi.dy = 0
    inp.union.mi.mouseData = wintypes.DWORD(ctypes.c_uint32(int(delta)).value)
    inp.union.mi.dwFlags = MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL
    inp.union.mi.time = 0
    inp.union.mi.dwExtraInfo = EPHS_EXTRA_INFO
    return _send_single_input(inp)


def click_client_roi_center(
    hwnd: int,
    roi: tuple[float, float, float, float] | None = None,
) -> bool:
    """Clicks the center of the target window client area (or normalized ROI) to engage browser Pointer Lock."""
    info = get_window_info(hwnd, require_non_iconic=True)
    if info is None:
        return False
    left, top, right, bottom = info.client_rect
    w = right - left
    h = bottom - top
    if w <= 0 or h <= 0:
        return False
    if roi is not None:
        x0, y0, x1, y1 = (max(0.0, min(1.0, float(v))) for v in roi)
        if x1 > x0 and y1 > y0:
            cx = left + int(round(((x0 + x1) * 0.5) * w))
            cy = top + int(round(((y0 + y1) * 0.5) * h))
        else:
            cx = left + w // 2
            cy = top + h // 2
    else:
        cx = left + w // 2
        cy = top + h // 2
    if not user32.SetCursorPos(cx, cy):
        return False
    ok_down = send_mouse_button("left", True)
    time.sleep(0.02)
    ok_up = send_mouse_button("left", False)
    return ok_down and ok_up


class TemporaryDisableEPP:
    """Temporarily disables Windows Enhance Pointer Precision in memory (fWinIni=0) and restores it on exit."""

    def __init__(self, enabled: bool = True) -> None:
        self._enabled = bool(enabled)
        self._saved: list[int] | None = None

    def __enter__(self) -> "TemporaryDisableEPP":
        if not self._enabled:
            return self
        params = (ctypes.c_int * 3)(0, 0, 0)
        if user32.SystemParametersInfoW(SPI_GETMOUSE, 0, ctypes.byref(params), 0):
            orig = [int(params[0]), int(params[1]), int(params[2])]
            if orig[2] != 0:
                updated = (ctypes.c_int * 3)(orig[0], orig[1], 0)
                if user32.SystemParametersInfoW(SPI_SETMOUSE, 0, ctypes.byref(updated), 0):
                    self._saved = orig
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        if self._saved is not None:
            restore = (ctypes.c_int * 3)(self._saved[0], self._saved[1], self._saved[2])
            user32.SystemParametersInfoW(SPI_SETMOUSE, 0, ctypes.byref(restore), 0)
            self._saved = None
