from __future__ import annotations

import ctypes
import threading
from typing import Callable

from .win32_api import (
    MOD_NOREPEAT,
    MSG,
    VK_F10,
    VK_F7,
    VK_F8,
    VK_F9,
    WM_HOTKEY,
    WM_QUIT,
    kernel32,
    user32,
)

HOTKEY_RECORD_ID = 101
HOTKEY_REPLAY_ID = 102
HOTKEY_CHECKPOINT_ID = 103
HOTKEY_ABORT_ID = 104


class GlobalHotkeyManager:
    """Registers global F7/F8/F9/F10 hotkeys on a dedicated Win32 message thread."""

    def __init__(
        self,
        on_record: Callable[[], None],
        on_replay: Callable[[], None],
        on_checkpoint: Callable[[], None],
        on_abort: Callable[[], None],
        on_warning: Callable[[str], None] | None = None,
    ) -> None:
        self._callbacks = {
            HOTKEY_RECORD_ID: on_record,
            HOTKEY_REPLAY_ID: on_replay,
            HOTKEY_CHECKPOINT_ID: on_checkpoint,
            HOTKEY_ABORT_ID: on_abort,
        }
        self._specs = (
            (HOTKEY_RECORD_ID, VK_F7, "F7"),
            (HOTKEY_REPLAY_ID, VK_F8, "F8"),
            (HOTKEY_CHECKPOINT_ID, VK_F9, "F9"),
            (HOTKEY_ABORT_ID, VK_F10, "F10"),
        )
        self._on_warning = on_warning
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._ready = threading.Event()

    def start(self, timeout_s: float = 3.0) -> None:
        if self._thread is not None:
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="ephs-hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=timeout_s)

    def stop(self, timeout_s: float = 3.0) -> None:
        tid = self._thread_id
        if tid:
            user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)
            self._thread = None
        self._thread_id = 0

    def _run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        registered: list[int] = []
        try:
            for hk_id, vk, label in self._specs:
                if user32.RegisterHotKey(None, hk_id, MOD_NOREPEAT, vk):
                    registered.append(hk_id)
                elif self._on_warning is not None:
                    self._on_warning(f"Nao foi possivel registrar hotkey global {label} (ja em uso?).")
            self._ready.set()

            msg = MSG()
            while True:
                res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if res <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    cb = self._callbacks.get(int(msg.wParam))
                    if cb is not None:
                        try:
                            cb()
                        except Exception:
                            pass
        finally:
            for hk_id in registered:
                user32.UnregisterHotKey(None, hk_id)
            self._ready.set()
