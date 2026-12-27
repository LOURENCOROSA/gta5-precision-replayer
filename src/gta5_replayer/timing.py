from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_winmm = ctypes.WinDLL("winmm", use_last_error=True)

_kernel32.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_int64)]
_kernel32.QueryPerformanceCounter.restype = wintypes.BOOL

_kernel32.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_int64)]
_kernel32.QueryPerformanceFrequency.restype = wintypes.BOOL

_winmm.timeBeginPeriod.argtypes = [wintypes.UINT]
_winmm.timeBeginPeriod.restype = wintypes.UINT

_winmm.timeEndPeriod.argtypes = [wintypes.UINT]
_winmm.timeEndPeriod.restype = wintypes.UINT


class QpcClock:
    """Monotonic Windows QueryPerformanceCounter clock with microsecond output."""

    def __init__(self) -> None:
        freq = ctypes.c_int64(0)
        if not _kernel32.QueryPerformanceFrequency(ctypes.byref(freq)) or freq.value <= 0:
            raise RuntimeError("QueryPerformanceFrequency falhou ou retornou zero.")
        self._freq: int = int(freq.value)
        self._counter = ctypes.c_int64(0)

    @property
    def frequency_hz(self) -> int:
        return self._freq

    def now_ticks(self) -> int:
        _kernel32.QueryPerformanceCounter(ctypes.byref(self._counter))
        return int(self._counter.value)

    def now_us(self) -> int:
        ticks = self.now_ticks()
        # Integer arithmetic avoids float precision loss at high tick counts
        return (ticks * 1_000_000) // self._freq


class TimerPeriodGuard:
    """Requests 1 ms Windows scheduler timer resolution for the duration of a block."""

    def __init__(self, period_ms: int = 1) -> None:
        self._period_ms = max(1, int(period_ms))
        self._active = False

    def __enter__(self) -> "TimerPeriodGuard":
        if _winmm.timeBeginPeriod(self._period_ms) == 0:
            self._active = True
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        if self._active:
            _winmm.timeEndPeriod(self._period_ms)
            self._active = False


def wait_until_us(
    clock: QpcClock,
    target_us: int,
    abort_event: threading.Event | None = None,
    spin_window_us: int = 1800,
) -> bool:
    """Waits until clock.now_us() >= target_us with hybrid sleep + spin-wait.

    Returns False immediately if abort_event is set, True when target is reached.
    """
    while True:
        if abort_event is not None and abort_event.is_set():
            return False
        remaining_us = target_us - clock.now_us()
        if remaining_us <= 0:
            return True
        if remaining_us > spin_window_us:
            # Cap sleep chunks at 5 ms so abort_event stays responsive
            sleep_us = min(remaining_us - spin_window_us, 5000)
            if sleep_us > 1000:
                if abort_event is not None:
                    if abort_event.wait(sleep_us / 1_000_000.0):
                        return False
                else:
                    time.sleep(sleep_us / 1_000_000.0)
            else:
                # Short yield when close to spin window
                time.sleep(0)
        else:
            # Tight QPC spin-wait inside spin_window_us
            pass


class JitterStats:
    """Records signed scheduling errors (actual_us - expected_us)."""

    def __init__(self, max_samples: int = 200_000) -> None:
        self._max_samples = max_samples
        self._signed_errors: list[int] = []
        self._count = 0
        self._sum_signed = 0
        self._sum_abs = 0
        self._max_abs = 0

    def record(self, expected_us: int, actual_us: int) -> int:
        err = int(actual_us - expected_us)
        abs_err = abs(err)
        self._count += 1
        self._sum_signed += err
        self._sum_abs += abs_err
        if abs_err > self._max_abs:
            self._max_abs = abs_err
        if len(self._signed_errors) < self._max_samples:
            self._signed_errors.append(err)
        return err

    def summary(self) -> dict[str, int | float]:
        if self._count == 0:
            return {
                "count": 0,
                "mean_abs_us": 0.0,
                "p95_abs_us": 0.0,
                "max_abs_us": 0,
                "mean_signed_us": 0.0,
            }
        abs_vals = sorted(abs(e) for e in self._signed_errors)
        p95_idx = min(len(abs_vals) - 1, int(round(0.95 * (len(abs_vals) - 1))))
        p95_abs = float(abs_vals[p95_idx]) if abs_vals else 0.0
        return {
            "count": self._count,
            "mean_abs_us": round(self._sum_abs / self._count, 2),
            "p95_abs_us": round(p95_abs, 2),
            "max_abs_us": self._max_abs,
            "mean_signed_us": round(self._sum_signed / self._count, 2),
        }
