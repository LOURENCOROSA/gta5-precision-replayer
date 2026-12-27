from __future__ import annotations

import queue
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from .win32_api import MonitorRect, enumerate_monitors


def _intersection_area(
    a: tuple[int, int, int, int],
    b: tuple[int, int, int, int],
) -> int:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0
    return (ix1 - ix0) * (iy1 - iy0)


class ScreenCapturer:
    """High-speed screen region capturer using DXGI Desktop Duplication (dxcam) with mss fallback."""

    def __init__(self, backend: str = "auto") -> None:
        if backend not in ("auto", "dxcam", "mss"):
            raise ValueError(f"Backend de captura invalido: {backend!r}")
        self._requested_backend = backend
        self._active_backend: str = ""
        self._dxcam_module = None
        self._dxcam_cam = None
        self._dxcam_output_idx: int | None = None
        self._dxcam_monitor: MonitorRect | None = None
        self._last_dxcam_frame: np.ndarray | None = None
        self._last_dxcam_shape: tuple[int, int] | None = None
        self._mss = None
        self._mss_thread_id: int | None = None
        self._monitors: list[MonitorRect] = enumerate_monitors()
        self._init_backend(backend)

    @property
    def backend_name(self) -> str:
        return self._active_backend

    def _init_backend(self, backend: str) -> None:
        if backend in ("auto", "dxcam"):
            try:
                import dxcam  # type: ignore[import-untyped]

                self._dxcam_module = dxcam
                if self._monitors:
                    self._ensure_dxcam_for_rect(
                        (
                            self._monitors[0].left,
                            self._monitors[0].top,
                            self._monitors[0].right,
                            self._monitors[0].bottom,
                        )
                    )
                else:
                    self._dxcam_cam = dxcam.create(output_idx=0, output_color="RGB")
                    self._dxcam_output_idx = 0
                if self._dxcam_cam is not None:
                    self._active_backend = "dxcam"
                    return
            except Exception:
                self._release_dxcam()
                if backend == "dxcam":
                    raise
        self._ensure_mss()
        self._active_backend = "mss"

    def _ensure_mss(self):
        tid = threading.get_ident()
        if self._mss is None or self._mss_thread_id != tid:
            self._release_mss()
            import mss

            self._mss = mss.mss()
            self._mss_thread_id = tid
        return self._mss

    def _pick_monitor_for_rect(self, rect: tuple[int, int, int, int]) -> tuple[int, MonitorRect]:
        if not self._monitors:
            self._monitors = enumerate_monitors()
        if not self._monitors:
            raise RuntimeError("Nenhum monitor detectado.")
        best_idx = 0
        best_area = -1
        for idx, mon in enumerate(self._monitors):
            area = _intersection_area(rect, (mon.left, mon.top, mon.right, mon.bottom))
            if area > best_area:
                best_area = area
                best_idx = idx
        return best_idx, self._monitors[best_idx]

    def _ensure_dxcam_for_rect(self, rect: tuple[int, int, int, int]) -> None:
        if self._dxcam_module is None:
            return
        idx, mon = self._pick_monitor_for_rect(rect)
        if self._dxcam_cam is not None and self._dxcam_output_idx == idx:
            self._dxcam_monitor = mon
            return
        self._release_dxcam()
        cam = self._dxcam_module.create(output_idx=idx, output_color="RGB")
        if cam is None:
            raise RuntimeError(f"dxcam.create(output_idx={idx}) retornou None.")
        self._dxcam_cam = cam
        self._dxcam_output_idx = idx
        self._dxcam_monitor = mon
        self._last_dxcam_frame = None
        self._last_dxcam_shape = None

    def grab_region(self, rect: tuple[int, int, int, int]) -> np.ndarray | None:
        left, top, right, bottom = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        if right <= left or bottom <= top:
            return None

        if self._active_backend == "dxcam":
            try:
                frame = self._grab_dxcam((left, top, right, bottom))
                if frame is not None:
                    return frame
                # Fallback once to mss if dxcam had no cached frame yet
                if self._requested_backend == "auto":
                    return self._grab_mss((left, top, right, bottom))
                return None
            except Exception:
                self._release_dxcam()
                if self._requested_backend == "dxcam":
                    raise
                self._active_backend = "mss"
                return self._grab_mss((left, top, right, bottom))

        return self._grab_mss((left, top, right, bottom))

    def _grab_dxcam(self, rect: tuple[int, int, int, int]) -> np.ndarray | None:
        self._ensure_dxcam_for_rect(rect)
        cam = self._dxcam_cam
        mon = self._dxcam_monitor
        if cam is None or mon is None:
            return None

        x0 = max(0, min(mon.width - 1, rect[0] - mon.left))
        y0 = max(0, min(mon.height - 1, rect[1] - mon.top))
        x1 = max(x0 + 1, min(mon.width, rect[2] - mon.left))
        y1 = max(y0 + 1, min(mon.height, rect[3] - mon.top))
        if x1 <= x0 or y1 <= y0:
            return None

        frame = cam.grab(region=(x0, y0, x1, y1))
        expected_shape = (y1 - y0, x1 - x0)
        if frame is None:
            if self._last_dxcam_frame is not None and self._last_dxcam_shape == expected_shape:
                return self._last_dxcam_frame
            return None

        arr = np.asarray(frame, dtype=np.uint8)
        if arr.ndim != 3 or arr.shape[2] < 3:
            return None
        rgb = np.ascontiguousarray(arr[:, :, :3])
        self._last_dxcam_frame = rgb
        self._last_dxcam_shape = (rgb.shape[0], rgb.shape[1])
        return rgb

    def _grab_mss(self, rect: tuple[int, int, int, int]) -> np.ndarray | None:
        sct = self._ensure_mss()
        left, top, right, bottom = rect
        mon_dict = {
            "left": left,
            "top": top,
            "width": right - left,
            "height": bottom - top,
        }
        shot = sct.grab(mon_dict)
        arr = np.frombuffer(shot.raw, dtype=np.uint8).reshape((shot.height, shot.width, 4))
        return np.ascontiguousarray(arr[:, :, [2, 1, 0]])

    def _release_dxcam(self) -> None:
        cam = self._dxcam_cam
        self._dxcam_cam = None
        self._dxcam_output_idx = None
        self._dxcam_monitor = None
        self._last_dxcam_frame = None
        self._last_dxcam_shape = None
        if cam is not None:
            try:
                if hasattr(cam, "release"):
                    cam.release()
            except Exception:
                pass

    def _release_mss(self) -> None:
        sct = self._mss
        self._mss = None
        self._mss_thread_id = None
        if sct is not None:
            try:
                sct.close()
            except Exception:
                pass

    def close(self) -> None:
        self._release_dxcam()
        self._release_mss()

    def __enter__(self) -> "ScreenCapturer":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.close()


class AsyncFrameWriter:
    """Bounded background queue writing captured RGB frames to disk as JPEG or PNG."""

    def __init__(
        self,
        frames_dir: Path,
        image_format: str = "jpg",
        jpeg_quality: int = 90,
        max_queue: int = 120,
    ) -> None:
        fmt = image_format.lower().lstrip(".")
        if fmt not in ("jpg", "jpeg", "png"):
            raise ValueError(f"Formato de imagem invalido: {image_format!r}")
        self._frames_dir = Path(frames_dir)
        self._frames_dir.mkdir(parents=True, exist_ok=True)
        self._ext = "jpg" if fmt in ("jpg", "jpeg") else "png"
        self._jpeg_quality = max(40, min(100, int(jpeg_quality)))
        self._queue: queue.Queue[tuple[Path, np.ndarray] | None] = queue.Queue(maxsize=max(8, max_queue))
        self._saved_count = 0
        self._dropped_count = 0
        self._errors = 0
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._worker, name="ephs-frame-writer", daemon=True)
        self._started = False

    @property
    def saved_count(self) -> int:
        with self._lock:
            return self._saved_count

    @property
    def dropped_count(self) -> int:
        with self._lock:
            return self._dropped_count

    @property
    def error_count(self) -> int:
        with self._lock:
            return self._errors

    def start(self) -> None:
        if not self._started:
            self._started = True
            self._thread.start()

    def enqueue(self, rel_name: str, frame_rgb: np.ndarray) -> bool:
        path = self._frames_dir / rel_name
        try:
            self._queue.put_nowait((path, frame_rgb))
            return True
        except queue.Full:
            with self._lock:
                self._dropped_count += 1
            return False

    def _worker(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is None:
                    return
                path, frame_rgb = item
                img = Image.fromarray(frame_rgb, mode="RGB")
                if self._ext == "jpg":
                    img.save(path, format="JPEG", quality=self._jpeg_quality, optimize=False)
                else:
                    img.save(path, format="PNG", compress_level=1)
                with self._lock:
                    self._saved_count += 1
            except Exception:
                with self._lock:
                    self._errors += 1
            finally:
                self._queue.task_done()

    def close(self, timeout_s: float = 15.0) -> None:
        if not self._started:
            return
        try:
            self._queue.put(None, timeout=timeout_s)
        except queue.Full:
            pass
        self._thread.join(timeout=timeout_s)
        self._started = False
