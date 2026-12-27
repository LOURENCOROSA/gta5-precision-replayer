from __future__ import annotations

import bisect
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from .capture import AsyncFrameWriter, ScreenCapturer
from .raw_input import RawInputEvent, RawInputListener
from .session_io import (
    FrameRecord,
    LoadedSession,
    SessionWriter,
    create_session_dir,
    load_session,
    save_replay_report,
    select_start_reference_frame,
)
from .timing import JitterStats, QpcClock, TimerPeriodGuard, wait_until_us
from .vision_sync import (
    GTA5_MINIMAP_ROI,
    build_alignment_hint,
    compute_drift_summary,
    compute_similarity,
    estimate_shift_2d,
    load_image_rgb,
    to_fingerprint,
)
from .win32_api import (
    TemporaryDisableEPP,
    click_client_roi_center,
    focus_window,
    get_foreground_hwnd,
    get_mouse_settings,
    get_window_info,
    is_current_process_admin,
    is_cursor_visible,
    is_process_elevated,
    is_window_valid,
    send_key_scancode,
    send_mouse_button,
    send_mouse_move,
    send_mouse_wheel,
    wait_for_focus,
)

LogCallback = Callable[[str], None]
StatsCallback = Callable[[dict[str, object]], None]
SimilarityCallback = Callable[[float, str], None]


@dataclass
class RecorderConfig:
    target_hwnd: int
    sessions_root: Path
    session_name: str = "gta5_session"
    profile: str = "opera_cloud"
    backend: str = "auto"
    fps: int = 30
    image_format: str = "jpg"
    jpeg_quality: int = 90
    duration_s: float | None = None
    record_only_when_focused: bool = True
    roi: tuple[float, float, float, float] | None = None
    temp_disable_epp: bool = False


@dataclass
class StartAlignmentStatus:
    scene_score: float
    minimap_score: float | None
    threshold: float
    minimap_threshold: float
    shift_dx: float
    shift_dy: float
    shift_confidence: float
    hint: str
    aligned: bool
    steady_progress: float


AlignmentCallback = Callable[[StartAlignmentStatus], None]
GhostCallback = Callable[[str, dict[str, object]], None]


@dataclass
class ReplayConfig:
    session_dir: Path
    target_hwnd: int | None = None
    backend: str = "auto"
    speed: float = 1.0
    loops: int = 1
    dry_run: bool = False
    auto_focus: bool = True
    use_start_gate: bool = True
    start_threshold: float = 0.82
    start_timeout_s: float = 60.0
    start_hold_steady_s: float = 0.4
    use_minimap_check: bool = True
    minimap_threshold: float = 0.78
    minimap_roi: tuple[float, float, float, float] | None = GTA5_MINIMAP_ROI
    show_ghost_overlay: bool = True
    ghost_opacity: float = 0.35
    use_checkpoints: bool = True
    checkpoint_threshold: float = 0.80
    checkpoint_timeout_s: float = 12.0
    monitor_drift: bool = True
    drift_interval_s: float = 0.5
    fingerprint_size: tuple[int, int] = (160, 90)
    roi: tuple[float, float, float, float] | None = None
    zncc_weight: float = 0.65
    click_canvas_for_pointer_lock: bool = False
    pointer_lock_delay_ms: int = 250
    temp_disable_epp: bool = False
    trim_leading_idle: bool = True


@dataclass
class ReplayResult:
    status: str  # "completed" | "aborted" | "focus_lost" | "window_closed" | "start_gate_timeout" | "error"
    reason: str
    loops_completed: int
    events_dispatched: int
    events_failed: int
    checkpoints_hit: int
    checkpoints_timed_out: int
    jitter: dict[str, int | float]
    drift: dict[str, int | float | None]
    warnings: list[str] = field(default_factory=list)
    report_path: str | None = None


def check_elevation_warning(target_pid: int) -> str | None:
    self_admin = is_current_process_admin()
    target_elev = is_process_elevated(target_pid)
    if target_elev is True and not self_admin:
        return (
            "AVISO (UIPI): O processo alvo esta rodando como Administrador, "
            "mas este programa nao. SendInput pode ser bloqueado pelo Windows."
        )
    if target_elev is None and not self_admin:
        return (
            "AVISO (UIPI): Nao foi possivel ler o token de elevacao do processo alvo "
            "(acesso negado). Se o jogo rodar como Administrador, execute este app como Administrador."
        )
    return None


class RecorderEngine:
    """Captures synchronized screen frames and Raw Input events into a session directory."""

    def __init__(
        self,
        config: RecorderConfig,
        on_log: LogCallback | None = None,
        on_stats: StatsCallback | None = None,
    ) -> None:
        self._cfg = config
        self._on_log = on_log or (lambda _m: None)
        self._on_stats = on_stats or (lambda _s: None)

        self._stop_event = threading.Event()
        self._checkpoint_queue: queue.Queue[str] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._result: dict[str, object] | None = None
        self._running = False
        self.session_dir: Path | None = None

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> Path:
        if self._running:
            raise RuntimeError("Gravacao ja esta em andamento.")
        info = get_window_info(self._cfg.target_hwnd, require_non_iconic=True)
        if info is None:
            raise RuntimeError("Janela alvo invalida, fechada ou minimizada.")

        elev_warn = check_elevation_warning(info.pid)
        if elev_warn:
            self._on_log(elev_warn)

        mouse_cfg = get_mouse_settings()
        if mouse_cfg.get("enhance_pointer_precision"):
            self._on_log(
                "AVISO: 'Aprimorar precisao do ponteiro' esta ATIVO no Windows. "
                "Desative para reproducao 1:1 mais precisa."
            )

        session_dir = create_session_dir(self._cfg.sessions_root, self._cfg.session_name)
        self.session_dir = session_dir
        self._stop_event.clear()
        self._result = None
        self._running = True

        self._thread = threading.Thread(
            target=self._run_capture_loop,
            args=(session_dir, info.hwnd, mouse_cfg),
            name="ephs-recorder",
            daemon=True,
        )
        self._thread.start()
        return session_dir

    def mark_checkpoint(self, label: str = "") -> None:
        if not self._running:
            return
        self._checkpoint_queue.put(label.strip() or f"cp_{datetime.now().strftime('%H%M%S')}")

    def stop(self, timeout_s: float = 20.0) -> dict[str, object]:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)
            self._thread = None
        self._running = False
        return self._result or {}

    def _run_capture_loop(
        self,
        session_dir: Path,
        target_hwnd: int,
        mouse_cfg: dict[str, object],
    ) -> None:
        fps = max(5, min(60, int(self._cfg.fps)))
        frame_interval_us = int(round(1_000_000 / fps))
        ext = "jpg" if self._cfg.image_format.lower().lstrip(".") in ("jpg", "jpeg") else "png"

        info = get_window_info(target_hwnd, require_non_iconic=True)
        if info is None:
            self._running = False
            self._result = {"status": "error", "reason": "Janela alvo indisponivel ao iniciar."}
            return

        capturer: ScreenCapturer | None = None
        writer: SessionWriter | None = None
        frame_writer: AsyncFrameWriter | None = None
        listener: RawInputListener | None = None

        try:
            # Wait for the target window to have foreground focus before grabbing frame #0
            # so our GUI window does not occlude the start frame or create dead air.
            if self._cfg.record_only_when_focused and get_foreground_hwnd() != target_hwnd:
                focus_window(target_hwnd)
                if get_foreground_hwnd() != target_hwnd:
                    self._on_log("Aguardando foco na janela alvo para iniciar gravacao...")
                    while not self._stop_event.is_set():
                        if not is_window_valid(target_hwnd):
                            self._result = {"status": "error", "reason": "Janela alvo fechada antes do foco."}
                            return
                        if get_foreground_hwnd() == target_hwnd:
                            break
                        self._stop_event.wait(0.05)
                if self._stop_event.is_set():
                    self._result = {"status": "aborted", "reason": "Cancelado antes do foco."}
                    return
                if self._stop_event.wait(0.2):
                    self._result = {"status": "aborted", "reason": "Cancelado durante estabilizacao."}
                    return
                refreshed = get_window_info(target_hwnd, require_non_iconic=True)
                if refreshed is not None:
                    info = refreshed

            capturer = ScreenCapturer(backend=self._cfg.backend)
            self._on_log(
                f"Gravacao iniciada em '{session_dir.name}' | backend={capturer.backend_name} | "
                f"FPS={fps} | rect={info.client_rect} ({info.width}x{info.height})"
            )

            initial_meta: dict[str, object] = {
                "name": self._cfg.session_name,
                "profile": self._cfg.profile,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "target_hwnd_at_record": info.hwnd,
                "target_pid_at_record": info.pid,
                "target_exe": info.exe_name,
                "target_exe_path": info.exe_path,
                "target_class": info.class_name,
                "target_title": info.title,
                "is_gta5": info.is_gta5,
                "is_opera": info.is_opera,
                "client_rect": list(info.client_rect),
                "client_width": info.width,
                "client_height": info.height,
                "roi": list(self._cfg.roi) if self._cfg.roi is not None else None,
                "capture_backend": capturer.backend_name,
                "target_fps": fps,
                "image_format": ext,
                "mouse_settings": mouse_cfg,
                "self_admin": is_current_process_admin(),
                "temp_disable_epp": self._cfg.temp_disable_epp,
                "record_only_when_focused": self._cfg.record_only_when_focused,
                "status": "recording",
            }
            writer = SessionWriter(session_dir, initial_meta)
            frame_writer = AsyncFrameWriter(
                session_dir / "frames",
                image_format=ext,
                jpeg_quality=self._cfg.jpeg_quality,
            )
            frame_writer.start()

            clock = QpcClock()
            with TimerPeriodGuard(1), TemporaryDisableEPP(enabled=self._cfg.temp_disable_epp):
                origin_us = clock.now_us()
                listener = RawInputListener(
                    clock=clock,
                    origin_us=origin_us,
                    on_event=lambda ev: writer.write_event(ev.to_dict()),  # type: ignore[union-attr]
                    only_when_hwnd_focused=target_hwnd if self._cfg.record_only_when_focused else None,
                )
                listener.start()

                frame_idx = 0
                checkpoints_count = 0
                next_frame_us = origin_us
                end_at_us = (
                    origin_us + int(self._cfg.duration_s * 1_000_000)
                    if self._cfg.duration_s is not None and self._cfg.duration_s > 0
                    else None
                )
                last_stats_push_us = origin_us

                while not self._stop_event.is_set():
                    now_us = clock.now_us()
                    if end_at_us is not None and now_us >= end_at_us:
                        self._on_log("Duracao configurada atingida; encerrando gravacao.")
                        break

                    cur_info = get_window_info(target_hwnd, require_non_iconic=False)
                    if cur_info is None:
                        self._on_log("Janela alvo fechada; encerrando gravacao.")
                        break

                    # Process manual checkpoint requests immediately
                    try:
                        while True:
                            cp_label = self._checkpoint_queue.get_nowait()
                            cp_frame = capturer.grab_region(cur_info.client_rect)
                            if cp_frame is not None:
                                rel_name = f"frame_{frame_idx:06d}.{ext}"
                                t_rel = max(0, clock.now_us() - origin_us)
                                keys, btns, dx, dy = listener.snapshot_state()
                                frame_writer.enqueue(rel_name, cp_frame)
                                writer.write_frame(
                                    FrameRecord(
                                        index=frame_idx,
                                        t_us=t_rel,
                                        file=rel_name,
                                        is_checkpoint=True,
                                        label=cp_label,
                                        held_keys=keys,
                                        held_buttons=btns,
                                        dx=dx,
                                        dy=dy,
                                    )
                                )
                                frame_idx += 1
                                checkpoints_count += 1
                                self._on_log(f"Checkpoint visual marcado: '{cp_label}' (t={t_rel/1e6:.2f}s)")
                    except queue.Empty:
                        pass

                    # Periodic frame capture
                    if now_us >= next_frame_us:
                        frame_rgb = capturer.grab_region(cur_info.client_rect)
                        if frame_rgb is not None:
                            rel_name = f"frame_{frame_idx:06d}.{ext}"
                            t_rel = max(0, clock.now_us() - origin_us)
                            keys, btns, dx, dy = listener.snapshot_state()
                            frame_writer.enqueue(rel_name, frame_rgb)
                            writer.write_frame(
                                FrameRecord(
                                    index=frame_idx,
                                    t_us=t_rel,
                                    file=rel_name,
                                    is_checkpoint=False,
                                    label="",
                                    held_keys=keys,
                                    held_buttons=btns,
                                    dx=dx,
                                    dy=dy,
                                )
                            )
                            frame_idx += 1
                        next_frame_us += frame_interval_us
                        if next_frame_us < clock.now_us():
                            next_frame_us = clock.now_us() + frame_interval_us

                    if now_us - last_stats_push_us >= 150_000:
                        last_stats_push_us = now_us
                        self._on_stats(
                            {
                                "elapsed_s": round((now_us - origin_us) / 1_000_000.0, 2),
                                "events": writer.event_count,
                                "frames": writer.frame_count,
                                "dropped_frames": frame_writer.dropped_count,
                                "checkpoints": checkpoints_count,
                            }
                        )

                    # Short responsive sleep (keeps checkpoint & stop latency ~8 ms)
                    sleep_us = max(1000, min(8000, next_frame_us - clock.now_us()))
                    self._stop_event.wait(sleep_us / 1_000_000.0)

                duration_us = max(0, clock.now_us() - origin_us)
                if listener is not None:
                    listener.stop()
                    listener = None
                if frame_writer is not None:
                    frame_writer.close()
                    saved_frames = frame_writer.saved_count
                    dropped_frames = frame_writer.dropped_count
                    writer_errors = frame_writer.error_count
                    frame_writer = None
                else:
                    saved_frames = 0
                    dropped_frames = 0
                    writer_errors = 0

                summary: dict[str, object] = {
                    "status": "completed",
                    "duration_us": duration_us,
                    "duration_s": round(duration_us / 1_000_000.0, 3),
                    "frames_saved": saved_frames,
                    "frames_dropped": dropped_frames,
                    "frame_writer_errors": writer_errors,
                    "checkpoints_count": checkpoints_count,
                }
                writer.finalize(summary)
                summary["session_dir"] = str(session_dir)
                summary["event_count"] = writer.event_count
                summary["frame_count"] = writer.frame_count
                self._result = summary
                self._on_log(
                    f"Gravacao finalizada: {writer.event_count} eventos, "
                    f"{saved_frames} frames salvos ({dropped_frames} descartados), "
                    f"{checkpoints_count} checkpoints, {summary['duration_s']}s."
                )
        except Exception as exc:
            self._result = {"status": "error", "reason": str(exc), "session_dir": str(session_dir)}
            self._on_log(f"ERRO na gravacao: {exc}")
            if writer is not None:
                writer.finalize({"status": "error", "error": str(exc)})
        finally:
            if listener is not None:
                listener.stop()
            if frame_writer is not None:
                frame_writer.close()
            if capturer is not None:
                capturer.close()
            self._running = False


class ReplayEngine:
    """Deterministic QPC-paced action replayer with visual start-gate, checkpoints and drift report."""

    def __init__(
        self,
        config: ReplayConfig,
        on_log: LogCallback | None = None,
        on_similarity: SimilarityCallback | None = None,
        on_stats: StatsCallback | None = None,
        on_alignment: AlignmentCallback | None = None,
        on_ghost: GhostCallback | None = None,
    ) -> None:
        self._cfg = config
        self._on_log = on_log or (lambda _m: None)
        self._on_similarity = on_similarity or (lambda _s, _p: None)
        self._on_stats = on_stats or (lambda _s: None)
        self._on_alignment = on_alignment or (lambda _st: None)
        self._on_ghost = on_ghost or (lambda _act, _payload: None)
        self._abort_event = threading.Event()
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def abort(self) -> None:
        self._abort_event.set()

    def _release_all(self, active_keys: set[tuple[int, bool]], active_buttons: set[str]) -> None:
        if self._cfg.dry_run:
            active_keys.clear()
            active_buttons.clear()
            return
        for sc, ext in list(active_keys):
            try:
                send_key_scancode(sc, ext, False)
            except Exception:
                pass
        active_keys.clear()
        for btn in list(active_buttons):
            try:
                send_mouse_button(btn, False)
            except Exception:
                pass
        active_buttons.clear()

    def _wait_for_visual_match(
        self,
        capturer: ScreenCapturer,
        target_hwnd: int,
        ref_fp: np.ndarray,
        threshold: float,
        timeout_s: float,
        phase: str,
        roi: tuple[float, float, float, float] | None,
    ) -> tuple[bool, float]:
        deadline = time.monotonic() + max(0.2, timeout_s)
        best_score = 0.0
        while not self._abort_event.is_set() and time.monotonic() < deadline:
            info = get_window_info(target_hwnd, require_non_iconic=True)
            if info is None:
                return False, best_score
            frame = capturer.grab_region(info.client_rect)
            if frame is not None:
                fp = to_fingerprint(frame, size=self._cfg.fingerprint_size, roi=roi)
                res = compute_similarity(fp, ref_fp, zncc_weight=self._cfg.zncc_weight)
                best_score = max(best_score, res.score)
                self._on_similarity(res.score, phase)
                if res.score >= threshold:
                    return True, res.score
            self._abort_event.wait(0.05)
        return False, best_score

    def _wait_for_start_alignment(
        self,
        capturer: ScreenCapturer,
        target_hwnd: int,
        ref_path: Path,
        ref_scene_fp: np.ndarray,
        ref_minimap_fp: np.ndarray | None,
        active_roi: tuple[float, float, float, float] | None,
    ) -> tuple[bool, float, float | None]:
        """Waits until live scene + optional minimap match reference continuously for start_hold_steady_s."""
        threshold = float(self._cfg.start_threshold)
        mm_threshold = float(self._cfg.minimap_threshold)
        hold_s = max(0.0, float(self._cfg.start_hold_steady_s))
        timeout_s = max(0.5, float(self._cfg.start_timeout_s))
        deadline = time.monotonic() + timeout_s
        aligned_since: float | None = None
        best_scene = 0.0
        best_minimap: float | None = 0.0 if ref_minimap_fp is not None else None

        init_info = get_window_info(target_hwnd, require_non_iconic=True)
        if self._cfg.show_ghost_overlay and init_info is not None:
            self._on_ghost(
                "show",
                {
                    "image_path": str(ref_path),
                    "rect": init_info.client_rect,
                    "opacity": float(self._cfg.ghost_opacity),
                    "minimap_roi": self._cfg.minimap_roi if (ref_minimap_fp is not None) else None,
                    "subtitle": "Encaixe a cena e o minimapa no Ghost | F10 = Abortar",
                },
            )

        try:
            while not self._abort_event.is_set() and time.monotonic() < deadline:
                info = get_window_info(target_hwnd, require_non_iconic=True)
                if info is None:
                    return False, best_scene, best_minimap
                frame = capturer.grab_region(info.client_rect)
                if frame is not None:
                    live_scene_fp = to_fingerprint(frame, size=self._cfg.fingerprint_size, roi=active_roi)
                    scene_res = compute_similarity(live_scene_fp, ref_scene_fp, zncc_weight=self._cfg.zncc_weight)
                    best_scene = max(best_scene, scene_res.score)

                    mm_score: float | None = None
                    mm_ok = True
                    if ref_minimap_fp is not None and self._cfg.minimap_roi is not None:
                        live_mm_fp = to_fingerprint(frame, size=(96, 64), roi=self._cfg.minimap_roi)
                        mm_res = compute_similarity(live_mm_fp, ref_minimap_fp, zncc_weight=self._cfg.zncc_weight)
                        mm_score = mm_res.score
                        best_minimap = mm_score if best_minimap is None else max(best_minimap, mm_score)
                        mm_ok = mm_score >= mm_threshold

                    shift = estimate_shift_2d(live_scene_fp, ref_scene_fp)
                    is_aligned = (scene_res.score >= threshold) and mm_ok
                    now_m = time.monotonic()
                    if is_aligned:
                        if aligned_since is None:
                            aligned_since = now_m
                        elapsed_hold = now_m - aligned_since
                        steady_progress = 1.0 if hold_s <= 0.0 else min(1.0, elapsed_hold / hold_s)
                        remaining = max(0.0, hold_s - elapsed_hold)
                    else:
                        aligned_since = None
                        steady_progress = 0.0
                        remaining = hold_s

                    hint = build_alignment_hint(shift, is_aligned, remaining)
                    self._on_similarity(scene_res.score, "alinhamento")
                    self._on_alignment(
                        StartAlignmentStatus(
                            scene_score=scene_res.score,
                            minimap_score=mm_score,
                            threshold=threshold,
                            minimap_threshold=mm_threshold,
                            shift_dx=shift.dx,
                            shift_dy=shift.dy,
                            shift_confidence=shift.confidence,
                            hint=hint,
                            aligned=is_aligned,
                            steady_progress=steady_progress,
                        )
                    )
                    if is_aligned and remaining <= 0.0:
                        return True, scene_res.score, mm_score
                self._abort_event.wait(0.055)
            return False, best_scene, best_minimap
        finally:
            if self._cfg.show_ghost_overlay:
                self._on_ghost("hide", {})
                self._abort_event.wait(0.08)

    def _build_frame_index(self, session: LoadedSession) -> tuple[list[int], list[FrameRecord]]:
        ts: list[int] = []
        frs: list[FrameRecord] = []
        for fr in session.frames:
            fp_path = session.frame_path(fr)
            if fp_path.is_file():
                ts.append(fr.t_us)
                frs.append(fr)
        return ts, frs

    def _check_compatibility(self, session: LoadedSession, live_rect: tuple[int, int, int, int] | None) -> list[str]:
        warnings = list(session.warnings)
        rec_w = session.metadata.get("client_width")
        rec_h = session.metadata.get("client_height")
        if live_rect is not None and rec_w and rec_h:
            lw = live_rect[2] - live_rect[0]
            lh = live_rect[3] - live_rect[1]
            # Tolerate <= 4 px browser/DWM border jitter (e.g., Opera 1920x1079 vs 1920x1080)
            if abs(int(rec_w) - lw) > 4 or abs(int(rec_h) - lh) > 4:
                warnings.append(
                    f"Resolucao divergente: sessao={rec_w}x{rec_h}, janela atual={lw}x{lh}. "
                    "A comparacao visual e a mira relativa podem divergir."
                )

        rec_mouse = session.metadata.get("mouse_settings")
        live_mouse = get_mouse_settings()
        if isinstance(rec_mouse, dict):
            if rec_mouse.get("speed") != live_mouse.get("speed"):
                warnings.append(
                    f"Velocidade do mouse divergente: sessao={rec_mouse.get('speed')}, "
                    f"atual={live_mouse.get('speed')}."
                )
            if bool(rec_mouse.get("enhance_pointer_precision")) != bool(
                live_mouse.get("enhance_pointer_precision")
            ):
                warnings.append(
                    "Estado de 'Aprimorar precisao do ponteiro' mudou desde a gravacao."
                )
        if live_mouse.get("enhance_pointer_precision"):
            warnings.append("'Aprimorar precisao do ponteiro' esta ATIVO no Windows.")
        return warnings

    def run(self) -> ReplayResult:
        if self._running:
            raise RuntimeError("Replay ja esta em andamento.")
        self._running = True
        self._abort_event.clear()

        jitter = JitterStats()
        active_keys: set[tuple[int, bool]] = set()
        active_buttons: set[str] = set()
        drift_samples: list[tuple[int, float]] = []
        warnings: list[str] = []

        events_dispatched = 0
        events_failed = 0
        checkpoints_hit = 0
        checkpoints_timed_out = 0
        loops_completed = 0
        status = "completed"
        reason = "ok"

        capturer: ScreenCapturer | None = None
        drift_stop = threading.Event()
        drift_thread: threading.Thread | None = None
        session: LoadedSession | None = None
        report_path: str | None = None

        try:
            speed = float(self._cfg.speed)
            if not (0.25 <= speed <= 4.0):
                raise ValueError("speed precisa estar entre 0.25 e 4.0.")
            loops = max(1, int(self._cfg.loops))

            session = load_session(self._cfg.session_dir)
            target_hwnd = self._cfg.target_hwnd

            live_rect: tuple[int, int, int, int] | None = None
            if not self._cfg.dry_run:
                if not target_hwnd:
                    raise ValueError("target_hwnd e obrigatorio fora de dry_run.")
                info = get_window_info(target_hwnd, require_non_iconic=True)
                if info is None:
                    return ReplayResult(
                        status="window_closed",
                        reason="Janela alvo invalida, fechada ou minimizada.",
                        loops_completed=0,
                        events_dispatched=0,
                        events_failed=0,
                        checkpoints_hit=0,
                        checkpoints_timed_out=0,
                        jitter=jitter.summary(),
                        drift=compute_drift_summary([]),
                        warnings=warnings,
                    )
                live_rect = info.client_rect
                elev_warn = check_elevation_warning(info.pid)
                if elev_warn:
                    warnings.append(elev_warn)
                if self._cfg.auto_focus:
                    wait_for_focus(target_hwnd, timeout_s=0.6, abort_event=self._abort_event)
                if not self._abort_event.is_set() and get_foreground_hwnd() != target_hwnd:
                    self._on_log(
                        "Clique na janela do Opera/GTA V para iniciar o replay (aguardando foco ate 10s)..."
                    )
                    focus_deadline = time.monotonic() + 10.0
                    while not self._abort_event.is_set() and time.monotonic() < focus_deadline:
                        if not is_window_valid(target_hwnd):
                            status = "window_closed"
                            reason = "Janela alvo fechou antes do inicio do replay."
                            raise InterruptedError(reason)
                        if get_foreground_hwnd() == target_hwnd:
                            break
                        self._abort_event.wait(0.05)
                    if self._abort_event.is_set():
                        status = "aborted"
                        reason = "Abortado aguardando foco."
                        raise InterruptedError(reason)
                    if get_foreground_hwnd() != target_hwnd:
                        status = "focus_lost"
                        reason = "Janela alvo nao recebeu foco em 10s."
                        self._on_log(reason)
                        raise InterruptedError(reason)

            warnings.extend(self._check_compatibility(session, live_rect))
            for w in warnings:
                self._on_log(w)

            # Inherit recorded ROI if caller did not explicitly specify one
            active_roi = self._cfg.roi
            if active_roi is None:
                rec_roi = session.metadata.get("roi")
                if isinstance(rec_roi, list) and len(rec_roi) == 4:
                    active_roi = (float(rec_roi[0]), float(rec_roi[1]), float(rec_roi[2]), float(rec_roi[3]))

            # Compute leading idle offset so playback starts immediately at first recorded action
            lead_offset_us = 0
            if self._cfg.trim_leading_idle and session.events:
                lead_offset_us = max(0, int(session.events[0]["t_us"]))
                if lead_offset_us >= 200_000:
                    self._on_log(f"Espera inicial cortada: {lead_offset_us / 1_000_000.0:.2f}s antes da primeira acao.")

            # Preload reference fingerprints
            start_ref_path: Path | None = None
            start_fp: np.ndarray | None = None
            start_minimap_fp: np.ndarray | None = None
            if self._cfg.use_start_gate and not self._cfg.dry_run and session.frames:
                ref_frame = select_start_reference_frame(session)
                if ref_frame is not None:
                    if ref_frame.index != session.frames[0].index:
                        self._on_log(
                            f"Trava inicial usando frame #{ref_frame.index} "
                            f"(t={ref_frame.t_us / 1_000_000.0:.2f}s, apos foco no jogo)."
                        )
                    candidate_path = session.frame_path(ref_frame)
                    if candidate_path.is_file():
                        ref_rgb = load_image_rgb(str(candidate_path))
                        start_ref_path = candidate_path
                        start_fp = to_fingerprint(
                            ref_rgb,
                            size=self._cfg.fingerprint_size,
                            roi=active_roi,
                        )
                        if self._cfg.use_minimap_check and self._cfg.minimap_roi is not None:
                            start_minimap_fp = to_fingerprint(
                                ref_rgb,
                                size=(96, 64),
                                roi=self._cfg.minimap_roi,
                            )

            checkpoints_data: list[tuple[int, str, np.ndarray | None]] = []
            if self._cfg.use_checkpoints:
                for cp in session.checkpoints:
                    cp_fp: np.ndarray | None = None
                    cp_path = session.frame_path(cp)
                    if cp_path.is_file() and not self._cfg.dry_run:
                        cp_fp = to_fingerprint(
                            load_image_rgb(str(cp_path)),
                            size=self._cfg.fingerprint_size,
                            roi=active_roi,
                        )
                    adj_cp_t = max(0, cp.t_us - lead_offset_us)
                    checkpoints_data.append((adj_cp_t, cp.label or f"cp_{cp.index}", cp_fp))

            if not self._cfg.dry_run and (start_fp is not None or any(c[2] is not None for c in checkpoints_data)):
                capturer = ScreenCapturer(backend=self._cfg.backend)

            # Start-position alignment gate with click-through Ghost Overlay + minimap check
            if start_fp is not None and start_ref_path is not None and capturer is not None and target_hwnd is not None:
                mm_info = f", minimapa>={self._cfg.minimap_threshold:.2f}" if start_minimap_fp is not None else ""
                self._on_log(
                    f"Trava de posicao inicial ativa (cena>={self._cfg.start_threshold:.2f}{mm_info}, "
                    f"estavel={self._cfg.start_hold_steady_s:.1f}s, timeout={self._cfg.start_timeout_s:.0f}s)..."
                )
                ok, sc_scene, sc_mm = self._wait_for_start_alignment(
                    capturer=capturer,
                    target_hwnd=target_hwnd,
                    ref_path=start_ref_path,
                    ref_scene_fp=start_fp,
                    ref_minimap_fp=start_minimap_fp,
                    active_roi=active_roi,
                )
                if self._abort_event.is_set():
                    status = "aborted"
                    reason = "Abortado durante alinhamento inicial."
                    raise InterruptedError(reason)
                if not ok:
                    mm_txt = f", minimapa={sc_mm:.3f}" if sc_mm is not None else ""
                    status = "start_gate_timeout"
                    reason = (
                        f"Posicao inicial nao alinhada em {self._cfg.start_timeout_s:.0f}s "
                        f"(melhor cena={sc_scene:.3f}{mm_txt})."
                    )
                    self._on_log(reason)
                    raise InterruptedError(reason)
                mm_txt = f", minimapa={sc_mm:.3f}" if sc_mm is not None else ""
                self._on_log(f"Posicao inicial travada (cena={sc_scene:.3f}{mm_txt}). Iniciando replay.")

            # Engage browser Pointer Lock on the game canvas only when the cursor is visible
            if not self._cfg.dry_run and self._cfg.click_canvas_for_pointer_lock and target_hwnd is not None:
                cursor_vis = is_cursor_visible()
                if cursor_vis is False:
                    self._on_log("Pointer Lock ja esta ativo (cursor oculto); pulando clique central.")
                elif click_client_roi_center(target_hwnd, active_roi):
                    self._on_log("Clique central enviado para engajar Pointer Lock no navegador.")
                    delay_s = max(0.0, int(self._cfg.pointer_lock_delay_ms) / 1000.0)
                    if delay_s > 0 and self._abort_event.wait(delay_s):
                        status = "aborted"
                        reason = "Abortado durante espera de Pointer Lock."
                        raise InterruptedError(reason)
                else:
                    self._on_log("AVISO: falha ao clicar no canvas para Pointer Lock.")

            frame_ts, frame_list = self._build_frame_index(session)
            clock = QpcClock()

            # Shared state for drift monitor thread
            current_origin_box = [0]
            drift_lock = threading.Lock()

            def _drift_worker() -> None:
                if self._cfg.dry_run or not target_hwnd or not frame_ts:
                    return
                drift_cap: ScreenCapturer | None = None
                fp_cache: dict[int, np.ndarray] = {}
                try:
                    drift_cap = ScreenCapturer(backend="mss")
                    interval = max(0.2, float(self._cfg.drift_interval_s))
                    while not drift_stop.is_set() and not self._abort_event.is_set():
                        info_now = get_window_info(target_hwnd, require_non_iconic=True)
                        if info_now is not None and get_foreground_hwnd() == target_hwnd:
                            with drift_lock:
                                orig = current_origin_box[0]
                            if orig > 0:
                                elapsed_session_us = lead_offset_us + int((clock.now_us() - orig) * speed)
                                pos = bisect.bisect_left(frame_ts, elapsed_session_us)
                                if pos >= len(frame_ts):
                                    pos = len(frame_ts) - 1
                                elif pos > 0 and abs(frame_ts[pos - 1] - elapsed_session_us) < abs(
                                    frame_ts[pos] - elapsed_session_us
                                ):
                                    pos -= 1
                                ref_fr = frame_list[pos]
                                ref_fp = fp_cache.get(ref_fr.index)
                                if ref_fp is None:
                                    ref_fp = to_fingerprint(
                                        load_image_rgb(str(session.frame_path(ref_fr))),
                                        size=self._cfg.fingerprint_size,
                                        roi=active_roi,
                                    )
                                    fp_cache[ref_fr.index] = ref_fp
                                live_img = drift_cap.grab_region(info_now.client_rect)
                                if live_img is not None:
                                    live_fp = to_fingerprint(
                                        live_img,
                                        size=self._cfg.fingerprint_size,
                                        roi=active_roi,
                                    )
                                    sim = compute_similarity(
                                        live_fp,
                                        ref_fp,
                                        zncc_weight=self._cfg.zncc_weight,
                                    )
                                    with drift_lock:
                                        drift_samples.append((elapsed_session_us, sim.score))
                                    self._on_similarity(sim.score, "replay")
                        drift_stop.wait(interval)
                except Exception:
                    pass
                finally:
                    if drift_cap is not None:
                        drift_cap.close()

            epp_enabled = bool(self._cfg.temp_disable_epp and not self._cfg.dry_run)
            with TimerPeriodGuard(1), TemporaryDisableEPP(enabled=epp_enabled):
                if self._cfg.monitor_drift and not self._cfg.dry_run and target_hwnd and frame_ts:
                    drift_thread = threading.Thread(target=_drift_worker, name="ephs-drift-monitor", daemon=True)
                    drift_thread.start()

                for loop_idx in range(loops):
                    if self._abort_event.is_set():
                        status = "aborted"
                        reason = "Abortado pelo usuario."
                        break

                    origin_us = clock.now_us()
                    with drift_lock:
                        current_origin_box[0] = origin_us
                    cp_cursor = 0
                    last_stats_us = origin_us

                    for ev in session.events:
                        if self._abort_event.is_set():
                            status = "aborted"
                            reason = "Abortado pelo usuario."
                            break

                        ev_t_us = max(0, int(ev["t_us"]) - lead_offset_us)

                        # Skip orphan initial mouse button UP left over from focusing the window
                        if (
                            ev.get("kind") == "mouse_btn"
                            and not bool(ev.get("is_down", False))
                            and str(ev.get("button", "")) not in active_buttons
                            and ev_t_us <= 300_000
                        ):
                            continue

                        # Handle any checkpoints at or before this event
                        while cp_cursor < len(checkpoints_data) and checkpoints_data[cp_cursor][0] <= ev_t_us:
                            cp_t_us, cp_label, cp_fp = checkpoints_data[cp_cursor]
                            cp_cursor += 1
                            cp_target_us = origin_us + int(round(cp_t_us / speed))
                            if not wait_until_us(clock, cp_target_us, self._abort_event):
                                status = "aborted"
                                reason = "Abortado aguardando checkpoint."
                                break
                            # Release held inputs before pausing for visual sync
                            self._release_all(active_keys, active_buttons)
                            if cp_fp is not None and capturer is not None and target_hwnd is not None:
                                self._on_log(f"Verificando checkpoint visual '{cp_label}'...")
                                ok_cp, sc_cp = self._wait_for_visual_match(
                                    capturer=capturer,
                                    target_hwnd=target_hwnd,
                                    ref_fp=cp_fp,
                                    threshold=self._cfg.checkpoint_threshold,
                                    timeout_s=self._cfg.checkpoint_timeout_s,
                                    phase=f"checkpoint:{cp_label}",
                                    roi=active_roi,
                                )
                                if self._abort_event.is_set():
                                    status = "aborted"
                                    reason = "Abortado em checkpoint visual."
                                    break
                                if ok_cp:
                                    checkpoints_hit += 1
                                    self._on_log(f"Checkpoint '{cp_label}' alinhado ({sc_cp:.3f}).")
                                else:
                                    checkpoints_timed_out += 1
                                    self._on_log(
                                        f"AVISO: Checkpoint '{cp_label}' expirou (melhor={sc_cp:.3f}); continuando."
                                    )
                                # Re-base clock so post-checkpoint timings stay exact
                                origin_us = clock.now_us() - int(round(cp_t_us / speed))
                                with drift_lock:
                                    current_origin_box[0] = origin_us
                            else:
                                checkpoints_hit += 1

                        if status != "completed":
                            break

                        target_us = origin_us + int(round(ev_t_us / speed))
                        if not wait_until_us(clock, target_us, self._abort_event):
                            status = "aborted"
                            reason = "Abortado pelo usuario."
                            break

                        actual_us = clock.now_us()
                        jitter.record(target_us, actual_us)

                        if not self._cfg.dry_run and target_hwnd is not None:
                            if not is_window_valid(target_hwnd):
                                status = "window_closed"
                                reason = "Janela alvo fechou durante o replay."
                                break
                            if get_foreground_hwnd() != target_hwnd:
                                status = "focus_lost"
                                reason = "Janela alvo perdeu foco; todas as teclas foram liberadas."
                                break

                        ok_send = self._dispatch_event(ev, active_keys, active_buttons)
                        if ok_send:
                            events_dispatched += 1
                        else:
                            events_failed += 1

                        if actual_us - last_stats_us >= 150_000:
                            last_stats_us = actual_us
                            self._on_stats(
                                {
                                    "loop": loop_idx + 1,
                                    "loops": loops,
                                    "dispatched": events_dispatched,
                                    "total_events": len(session.events),
                                    "failed": events_failed,
                                }
                            )

                    # Always release held inputs between loops
                    self._release_all(active_keys, active_buttons)
                    if status != "completed":
                        break
                    loops_completed += 1
        except InterruptedError:
            pass
        except Exception as exc:
            status = "error"
            reason = str(exc)
            self._on_log(f"ERRO no replay: {exc}")
        finally:
            self._release_all(active_keys, active_buttons)
            drift_stop.set()
            if drift_thread is not None:
                drift_thread.join(timeout=3.0)
            if capturer is not None:
                capturer.close()
            self._running = False

        jitter_summary = jitter.summary()
        drift_summary = compute_drift_summary(drift_samples)
        if session is not None:
            report_payload: dict[str, object] = {
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "status": status,
                "reason": reason,
                "dry_run": self._cfg.dry_run,
                "speed": self._cfg.speed,
                "loops_requested": self._cfg.loops,
                "loops_completed": loops_completed,
                "events_dispatched": events_dispatched,
                "events_failed": events_failed,
                "checkpoints_hit": checkpoints_hit,
                "checkpoints_timed_out": checkpoints_timed_out,
                "jitter": jitter_summary,
                "drift": drift_summary,
                "warnings": warnings,
            }
            try:
                rp = save_replay_report(session.session_dir, report_payload)
                report_path = str(rp)
            except Exception as exc:
                self._on_log(f"AVISO: falha ao salvar relatorio de replay: {exc}")

        self._on_log(
            f"Replay finalizado [{status}]: {events_dispatched} eventos enviados "
            f"({events_failed} falhas), jitter medio={jitter_summary['mean_abs_us']} us, "
            f"p95={jitter_summary['p95_abs_us']} us, max={jitter_summary['max_abs_us']} us."
        )
        if drift_summary["sample_count"]:
            self._on_log(
                f"Drift visual: media={drift_summary['mean_similarity']}, "
                f"min={drift_summary['min_similarity']}, amostras={drift_summary['sample_count']}."
            )

        return ReplayResult(
            status=status,
            reason=reason,
            loops_completed=loops_completed,
            events_dispatched=events_dispatched,
            events_failed=events_failed,
            checkpoints_hit=checkpoints_hit,
            checkpoints_timed_out=checkpoints_timed_out,
            jitter=jitter_summary,
            drift=drift_summary,
            warnings=warnings,
            report_path=report_path,
        )

    def _dispatch_event(
        self,
        ev: dict[str, object],
        active_keys: set[tuple[int, bool]],
        active_buttons: set[str],
    ) -> bool:
        kind = ev["kind"]
        if kind == "key":
            sc = int(ev.get("scan_code", 0))
            ext = bool(ev.get("extended", False))
            is_down = bool(ev.get("is_down", False))
            if sc <= 0:
                return False
            if is_down:
                active_keys.add((sc, ext))
            else:
                active_keys.discard((sc, ext))
            if self._cfg.dry_run:
                return True
            return send_key_scancode(sc, ext, is_down)

        if kind == "mouse_move":
            dx = int(ev.get("dx", 0))
            dy = int(ev.get("dy", 0))
            if self._cfg.dry_run:
                return True
            return send_mouse_move(dx, dy)

        if kind == "mouse_btn":
            btn = str(ev.get("button", ""))
            is_down = bool(ev.get("is_down", False))
            if is_down:
                active_buttons.add(btn)
            else:
                active_buttons.discard(btn)
            if self._cfg.dry_run:
                return True
            return send_mouse_button(btn, is_down)

        if kind == "mouse_wheel":
            delta = int(ev.get("wheel_delta", 0))
            horiz = bool(ev.get("horizontal", False))
            if self._cfg.dry_run:
                return True
            return send_mouse_wheel(delta, horizontal=horiz)

        return False
