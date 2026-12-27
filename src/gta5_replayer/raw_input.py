from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

from .timing import QpcClock
from .win32_api import (
    CONTROL_HOTKEY_SCANCODES,
    CONTROL_HOTKEY_VKS,
    EPHS_EXTRA_INFO,
    HANDLE,
    HID_USAGE_GENERIC_KEYBOARD,
    HID_USAGE_GENERIC_MOUSE,
    HID_USAGE_PAGE_GENERIC,
    HWND,
    HWND_MESSAGE,
    LPARAM,
    LRESULT,
    MSG,
    RAWINPUT,
    RAWINPUTDEVICE,
    RAWINPUTHEADER,
    RID_INPUT,
    RIDEV_INPUTSINK,
    RIDEV_REMOVE,
    RIM_TYPEKEYBOARD,
    RIM_TYPEMOUSE,
    RI_KEY_BREAK,
    RI_KEY_E0,
    RI_KEY_E1,
    RI_MOUSE_BUTTON_4_DOWN,
    RI_MOUSE_BUTTON_4_UP,
    RI_MOUSE_BUTTON_5_DOWN,
    RI_MOUSE_BUTTON_5_UP,
    RI_MOUSE_HWHEEL,
    RI_MOUSE_LEFT_BUTTON_DOWN,
    RI_MOUSE_LEFT_BUTTON_UP,
    RI_MOUSE_MIDDLE_BUTTON_DOWN,
    RI_MOUSE_MIDDLE_BUTTON_UP,
    RI_MOUSE_RIGHT_BUTTON_DOWN,
    RI_MOUSE_RIGHT_BUTTON_UP,
    RI_MOUSE_WHEEL,
    WM_DESTROY,
    WM_INPUT,
    WM_QUIT,
    WNDCLASSEXW,
    WNDPROC,
    WPARAM,
    get_foreground_hwnd,
    kernel32,
    map_vk_to_scancode_ex,
    user32,
)


@dataclass(frozen=True)
class RawInputEvent:
    t_us: int
    kind: str  # "key" | "mouse_move" | "mouse_btn" | "mouse_wheel"
    scan_code: int = 0
    extended: bool = False
    is_down: bool = False
    vk: int = 0
    dx: int = 0
    dy: int = 0
    button: str = ""
    wheel_delta: int = 0
    horizontal: bool = False

    def to_dict(self) -> dict[str, object]:
        if self.kind == "key":
            return {
                "t_us": self.t_us,
                "kind": "key",
                "scan_code": self.scan_code,
                "extended": self.extended,
                "is_down": self.is_down,
                "vk": self.vk,
            }
        if self.kind == "mouse_move":
            return {
                "t_us": self.t_us,
                "kind": "mouse_move",
                "dx": self.dx,
                "dy": self.dy,
            }
        if self.kind == "mouse_btn":
            return {
                "t_us": self.t_us,
                "kind": "mouse_btn",
                "button": self.button,
                "is_down": self.is_down,
            }
        return {
            "t_us": self.t_us,
            "kind": "mouse_wheel",
            "wheel_delta": self.wheel_delta,
            "horizontal": self.horizontal,
        }


_MOUSE_BTN_FLAGS: tuple[tuple[int, str, bool], ...] = (
    (RI_MOUSE_LEFT_BUTTON_DOWN, "left", True),
    (RI_MOUSE_LEFT_BUTTON_UP, "left", False),
    (RI_MOUSE_RIGHT_BUTTON_DOWN, "right", True),
    (RI_MOUSE_RIGHT_BUTTON_UP, "right", False),
    (RI_MOUSE_MIDDLE_BUTTON_DOWN, "middle", True),
    (RI_MOUSE_MIDDLE_BUTTON_UP, "middle", False),
    (RI_MOUSE_BUTTON_4_DOWN, "x1", True),
    (RI_MOUSE_BUTTON_4_UP, "x1", False),
    (RI_MOUSE_BUTTON_5_DOWN, "x2", True),
    (RI_MOUSE_BUTTON_5_UP, "x2", False),
)


class RawInputListener:
    """Listens to WM_INPUT hardware keyboard and relative mouse events on a dedicated thread."""

    def __init__(
        self,
        clock: QpcClock,
        origin_us: int,
        on_event: Callable[[RawInputEvent], None],
        only_when_hwnd_focused: int | None = None,
    ) -> None:
        self._clock = clock
        self._origin_us = origin_us
        self._on_event = on_event
        self._target_hwnd = only_when_hwnd_focused

        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._start_error: Exception | None = None
        self._hwnd: int = 0
        self._class_name = f"EphsRawInput_{id(self)}"
        self._wndproc_ref: WNDPROC | None = None
        self._hinst: HANDLE | None = None
        self._running = False

        self._state_lock = threading.Lock()
        self._held_keys: set[tuple[int, bool]] = set()
        self._held_buttons: set[str] = set()
        self._pending_dx = 0
        self._pending_dy = 0

    def snapshot_state(self) -> tuple[list[list[int | bool]], list[str], int, int]:
        """Returns (held_keys, held_buttons, accum_dx, accum_dy) and resets accumulators."""
        with self._state_lock:
            keys = [[sc, ext] for (sc, ext) in sorted(self._held_keys)]
            buttons = sorted(self._held_buttons)
            dx = self._pending_dx
            dy = self._pending_dy
            self._pending_dx = 0
            self._pending_dy = 0
        return keys, buttons, dx, dy

    def start(self, timeout_s: float = 5.0) -> None:
        if self._running:
            return
        self._ready.clear()
        self._start_error = None
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="ephs-raw-input", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=timeout_s):
            self._running = False
            raise RuntimeError("Timeout iniciando listener Raw Input.")
        if self._start_error is not None:
            self._running = False
            raise self._start_error

    def stop(self, timeout_s: float = 5.0) -> None:
        if not self._running and self._thread is None:
            return
        self._running = False
        hwnd = self._hwnd
        if hwnd:
            user32.PostMessageW(HWND(hwnd), WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)
            self._thread = None

    def _run_loop(self) -> None:
        hwnd_ptr = None
        registered_class = False
        registered_devices = False
        try:
            self._hinst = kernel32.GetModuleHandleW(None)
            self._wndproc_ref = WNDPROC(self._wnd_proc)

            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = self._hinst
            wc.lpszClassName = self._class_name

            atom = user32.RegisterClassExW(ctypes.byref(wc))
            if not atom:
                err = ctypes.get_last_error()
                raise OSError(err, f"RegisterClassExW falhou (erro {err}).")
            registered_class = True

            hwnd_ptr = user32.CreateWindowExW(
                0,
                self._class_name,
                "EphsRawInputSink",
                0,
                0,
                0,
                0,
                0,
                HWND_MESSAGE,
                None,
                self._hinst,
                None,
            )
            if not hwnd_ptr:
                err = ctypes.get_last_error()
                raise OSError(err, f"CreateWindowExW(HWND_MESSAGE) falhou (erro {err}).")
            self._hwnd = int(hwnd_ptr)

            devices = (RAWINPUTDEVICE * 2)()
            devices[0].usUsagePage = HID_USAGE_PAGE_GENERIC
            devices[0].usUsage = HID_USAGE_GENERIC_KEYBOARD
            devices[0].dwFlags = RIDEV_INPUTSINK
            devices[0].hwndTarget = hwnd_ptr

            devices[1].usUsagePage = HID_USAGE_PAGE_GENERIC
            devices[1].usUsage = HID_USAGE_GENERIC_MOUSE
            devices[1].dwFlags = RIDEV_INPUTSINK
            devices[1].hwndTarget = hwnd_ptr

            if not user32.RegisterRawInputDevices(devices, 2, ctypes.sizeof(RAWINPUTDEVICE)):
                err = ctypes.get_last_error()
                raise OSError(err, f"RegisterRawInputDevices falhou (erro {err}).")
            registered_devices = True

            self._ready.set()

            msg = MSG()
            while True:
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            self._start_error = exc
            self._ready.set()
        finally:
            if registered_devices:
                rem = (RAWINPUTDEVICE * 2)()
                rem[0].usUsagePage = HID_USAGE_PAGE_GENERIC
                rem[0].usUsage = HID_USAGE_GENERIC_KEYBOARD
                rem[0].dwFlags = RIDEV_REMOVE
                rem[0].hwndTarget = None
                rem[1].usUsagePage = HID_USAGE_PAGE_GENERIC
                rem[1].usUsage = HID_USAGE_GENERIC_MOUSE
                rem[1].dwFlags = RIDEV_REMOVE
                rem[1].hwndTarget = None
                user32.RegisterRawInputDevices(rem, 2, ctypes.sizeof(RAWINPUTDEVICE))
            if hwnd_ptr:
                user32.DestroyWindow(hwnd_ptr)
            self._hwnd = 0
            if registered_class and self._hinst is not None:
                user32.UnregisterClassW(self._class_name, self._hinst)
            self._wndproc_ref = None

    def _wnd_proc(self, hwnd: HWND, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_INPUT and self._running:
            self._handle_wm_input(lparam)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

    def _handle_wm_input(self, lparam: int) -> None:
        if self._target_hwnd is not None and get_foreground_hwnd() != self._target_hwnd:
            return

        hraw = HANDLE(lparam)
        size = wintypes.UINT(0)
        hdr_size = ctypes.sizeof(RAWINPUTHEADER)
        if user32.GetRawInputData(hraw, RID_INPUT, None, ctypes.byref(size), hdr_size) != 0:
            return
        if size.value < hdr_size:
            return

        buf = (ctypes.c_ubyte * size.value)()
        copied = user32.GetRawInputData(hraw, RID_INPUT, buf, ctypes.byref(size), hdr_size)
        if copied == 0xFFFFFFFF or copied < hdr_size:
            return

        raw = ctypes.cast(buf, ctypes.POINTER(RAWINPUT)).contents
        t_us = max(0, self._clock.now_us() - self._origin_us)

        if raw.header.dwType == RIM_TYPEKEYBOARD:
            kb = raw.data.keyboard
            if int(kb.ExtraInformation) == EPHS_EXTRA_INFO:
                return
            vk = int(kb.VKey)
            if vk == 0xFF or vk in CONTROL_HOTKEY_VKS:
                return
            flags = int(kb.Flags)
            is_down = (flags & RI_KEY_BREAK) == 0
            scan_code = int(kb.MakeCode)
            extended = bool(flags & (RI_KEY_E0 | RI_KEY_E1))
            if scan_code == 0:
                scan_code, extended = map_vk_to_scancode_ex(vk)
            if scan_code == 0 or (not extended and scan_code in CONTROL_HOTKEY_SCANCODES):
                return

            with self._state_lock:
                key_id = (scan_code, extended)
                if is_down:
                    self._held_keys.add(key_id)
                else:
                    self._held_keys.discard(key_id)

            self._on_event(
                RawInputEvent(
                    t_us=t_us,
                    kind="key",
                    scan_code=scan_code,
                    extended=extended,
                    is_down=is_down,
                    vk=vk,
                )
            )
            return

        if raw.header.dwType == RIM_TYPEMOUSE:
            ms = raw.data.mouse
            if int(ms.ulExtraInformation) == EPHS_EXTRA_INFO:
                return

            # Relative mouse motion (ignore absolute flags 0x01)
            if (int(ms.usFlags) & 0x01) == 0:
                dx = int(ms.lLastX)
                dy = int(ms.lLastY)
                if dx != 0 or dy != 0:
                    with self._state_lock:
                        self._pending_dx += dx
                        self._pending_dy += dy
                    self._on_event(RawInputEvent(t_us=t_us, kind="mouse_move", dx=dx, dy=dy))

            bflags = int(ms.buttons.usButtonFlags)
            if bflags == 0:
                return

            for flag_bit, btn_name, is_down in _MOUSE_BTN_FLAGS:
                if bflags & flag_bit:
                    with self._state_lock:
                        if is_down:
                            self._held_buttons.add(btn_name)
                        else:
                            self._held_buttons.discard(btn_name)
                    self._on_event(
                        RawInputEvent(
                            t_us=t_us,
                            kind="mouse_btn",
                            button=btn_name,
                            is_down=is_down,
                        )
                    )

            if bflags & RI_MOUSE_WHEEL:
                delta = int(ctypes.c_short(ms.buttons.usButtonData).value)
                if delta != 0:
                    self._on_event(
                        RawInputEvent(
                            t_us=t_us,
                            kind="mouse_wheel",
                            wheel_delta=delta,
                            horizontal=False,
                        )
                    )
            if bflags & RI_MOUSE_HWHEEL:
                delta = int(ctypes.c_short(ms.buttons.usButtonData).value)
                if delta != 0:
                    self._on_event(
                        RawInputEvent(
                            t_us=t_us,
                            kind="mouse_wheel",
                            wheel_delta=delta,
                            horizontal=True,
                        )
                    )
