from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from .capture import ScreenCapturer
from .config_store import (
    DEFAULT_CONFIG_PATH,
    PROFILES,
    default_config,
    get_app_data_dir,
    is_frozen,
    load_config,
    roi_from_mode,
    save_config,
)
from .engine import RecorderConfig, RecorderEngine, ReplayConfig, ReplayEngine
from .session_io import clear_all_sessions, delete_session, list_sessions
from .timing import QpcClock
from .vision_sync import compute_similarity, to_fingerprint
from .win32_api import (
    enable_dpi_awareness,
    enumerate_monitors,
    get_mouse_settings,
    get_struct_sizes,
    is_current_process_admin,
    list_windows,
)

DEFAULT_SESSIONS_ROOT = get_app_data_dir() / "sessions"


def _parse_roi_arg(raw: str | None) -> tuple[float, float, float, float] | None:
    if not raw:
        return None
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("--roi precisa de 4 floats separados por virgula (x0,y0,x1,y1).")
    return (float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3]))


def _resolve_target_hwnd(explicit_hwnd: str | None, prefer_opera: bool = False) -> int:
    if explicit_hwnd:
        return int(explicit_hwnd, 0)
    wins = list_windows()
    for w in wins:
        if w.is_gta5:
            return w.hwnd
    if prefer_opera:
        for w in wins:
            if w.is_opera:
                return w.hwnd
    raise RuntimeError(
        "Nenhuma janela do GTA V" + (" ou Opera" if prefer_opera else "") + " encontrada. Passe --hwnd 0x... manualmente."
    )


def _cmd_list_windows(_args: argparse.Namespace) -> int:
    enable_dpi_awareness()
    wins = list_windows()
    if not wins:
        print("Nenhuma janela visivel encontrada.")
        return 0
    for w in wins:
        print(w.display_label())
    return 0


def _cmd_list_sessions(args: argparse.Namespace) -> int:
    sessions = list_sessions(Path(args.sessions_dir))
    if not sessions:
        print("Nenhuma sessao encontrada.")
        return 0
    for s in sessions:
        print(
            f"{s.get('_name')} | exe={s.get('target_exe')} | "
            f"res={s.get('client_width')}x{s.get('client_height')} | "
            f"events={s.get('event_count')} | frames={s.get('frame_count')} | "
            f"dur={s.get('duration_s')}s"
        )
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    cfg_path = Path(args.config)
    if args.profile:
        cfg = default_config(args.profile)
        save_config(cfg_path, cfg)
        print(f"Perfil salvo em {cfg_path}: {args.profile}")
    else:
        cfg = load_config(cfg_path)
    print(json.dumps(cfg, indent=2, ensure_ascii=False))
    return 0


def _cmd_record(args: argparse.Namespace) -> int:
    enable_dpi_awareness()
    base_cfg = default_config(args.profile) if args.profile else load_config(DEFAULT_CONFIG_PATH)
    prefer_opera = bool(args.pick_opera or base_cfg.get("target_preference") == "opera")
    hwnd = _resolve_target_hwnd(args.hwnd, prefer_opera=prefer_opera)
    roi = _parse_roi_arg(args.roi)
    if roi is None:
        roi = roi_from_mode(str(base_cfg.get("roi_mode", "fullscreen")), base_cfg.get("custom_roi"))  # type: ignore[arg-type]
    cfg = RecorderConfig(
        target_hwnd=hwnd,
        sessions_root=Path(args.sessions_dir),
        session_name=args.name,
        profile=str(base_cfg.get("profile", "opera_cloud")),
        backend=args.backend or str(base_cfg.get("backend", "auto")),
        fps=args.fps or int(base_cfg.get("fps", 30)),
        image_format=args.format or str(base_cfg.get("image_format", "jpg")),
        duration_s=args.duration,
        record_only_when_focused=not args.any_focus,
        roi=roi,
        temp_disable_epp=bool(args.temp_disable_epp or base_cfg.get("temp_disable_epp", False)),
    )
    rec = RecorderEngine(cfg, on_log=lambda m: print(m, flush=True))
    session_dir = rec.start()
    print(f"Sessao: {session_dir}", flush=True)
    print("Pressione Ctrl+C para encerrar a gravacao.", flush=True)
    try:
        while rec.is_running:
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nEncerrando gravacao...", flush=True)
    res = rec.stop()
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("status") == "completed" else 1


def _cmd_delete_session(args: argparse.Namespace) -> int:
    root = Path(args.sessions_dir)
    target = Path(args.session)
    if delete_session(root, target):
        print(f"Sessao excluida: {target}")
        return 0
    print(f"Sessao nao encontrada: {target}")
    return 1


def _cmd_clear_sessions(args: argparse.Namespace) -> int:
    if not args.yes:
        print("Use --yes para confirmar a exclusao de todas as sessoes.")
        return 2
    deleted = clear_all_sessions(Path(args.sessions_dir))
    print(f"Sessoes excluidas: {deleted}")
    return 0


def _cmd_replay(args: argparse.Namespace) -> int:
    enable_dpi_awareness()
    base_cfg = default_config(args.profile) if args.profile else load_config(DEFAULT_CONFIG_PATH)
    prefer_opera = bool(args.pick_opera or base_cfg.get("target_preference") == "opera")
    target_hwnd: int | None = None
    if not args.dry_run:
        target_hwnd = _resolve_target_hwnd(args.hwnd, prefer_opera=prefer_opera)
    roi = _parse_roi_arg(args.roi)
    thresh = args.threshold if args.threshold is not None else float(base_cfg.get("start_threshold", 0.82))
    cp_thresh = min(thresh, float(base_cfg.get("checkpoint_threshold", max(0.5, thresh - 0.03))))
    use_start_gate = False if args.no_start_gate else bool(args.start_gate or base_cfg.get("use_start_gate", True))
    use_minimap = False if args.no_minimap else bool(base_cfg.get("use_minimap_check", True))
    cfg = ReplayConfig(
        session_dir=Path(args.session),
        target_hwnd=target_hwnd,
        backend=args.backend or str(base_cfg.get("backend", "auto")),
        speed=args.speed,
        loops=args.loops,
        dry_run=args.dry_run,
        use_start_gate=use_start_gate,
        start_threshold=thresh,
        start_timeout_s=float(args.start_timeout or base_cfg.get("start_timeout_s", 60.0)),
        start_hold_steady_s=float(args.hold_steady or base_cfg.get("start_hold_steady_s", 0.4)),
        use_minimap_check=use_minimap,
        minimap_threshold=float(base_cfg.get("minimap_threshold", 0.78)),
        show_ghost_overlay=False,
        use_checkpoints=args.checkpoints,
        checkpoint_threshold=cp_thresh,
        roi=roi,
        zncc_weight=float(base_cfg.get("zncc_weight", 0.5)),
        click_canvas_for_pointer_lock=bool(
            args.pointer_lock_click or base_cfg.get("click_canvas_for_pointer_lock", False)
        ),
        pointer_lock_delay_ms=int(base_cfg.get("pointer_lock_delay_ms", 250)),
        temp_disable_epp=bool(args.temp_disable_epp or base_cfg.get("temp_disable_epp", False)),
        trim_leading_idle=not args.no_trim_idle,
    )
    last_print = [0.0]

    def _on_align(st) -> None:
        now = time.monotonic()
        if now - last_print[0] >= 0.5 or st.aligned:
            last_print[0] = now
            mm = f" | mm={st.minimap_score * 100:.1f}%" if st.minimap_score is not None else ""
            print(f"[ALIGN] cena={st.scene_score * 100:.1f}%{mm} | {st.hint}", flush=True)

    eng = ReplayEngine(cfg, on_log=lambda m: print(m, flush=True), on_alignment=_on_align)
    try:
        res = eng.run()
    except KeyboardInterrupt:
        eng.abort()
        return 130
    print(json.dumps(res.__dict__, indent=2, ensure_ascii=False))
    return 0 if res.status == "completed" else 1


def _cmd_self_check(args: argparse.Namespace) -> int:
    dpi_mode = enable_dpi_awareness()
    clock = QpcClock()
    sizes = get_struct_sizes()
    mouse = get_mouse_settings()
    monitors = enumerate_monitors()

    # Pure vision check
    rng = np.random.default_rng(42)
    a = rng.integers(0, 256, size=(90, 160, 3), dtype=np.uint8)
    b = a.copy()
    fp_a = to_fingerprint(a)
    fp_b = to_fingerprint(b)
    sim_same = compute_similarity(fp_a, fp_b)
    black = np.zeros((90, 160, 3), dtype=np.uint8)
    sim_black = compute_similarity(to_fingerprint(black), to_fingerprint(black))

    # Capture probe
    cap_status: dict[str, object] = {}
    for backend in ("mss", "dxcam"):
        try:
            with ScreenCapturer(backend=backend) as cap:
                rect = (
                    (monitors[0].left, monitors[0].top, monitors[0].left + 160, monitors[0].top + 90)
                    if monitors
                    else (0, 0, 160, 90)
                )
                frame = cap.grab_region(rect)
                cap_status[backend] = {
                    "ok": frame is not None,
                    "shape": list(frame.shape) if frame is not None else None,
                    "active": cap.backend_name,
                }
        except Exception as exc:
            cap_status[backend] = {"ok": False, "error": str(exc)}

    gui_smoke_ok: bool | None = None
    gui_smoke_error: str | None = None
    if getattr(args, "include_gui", False):
        import tempfile
        import tkinter as tk
        from .gui import ReplayerApp

        try:
            with tempfile.TemporaryDirectory(prefix="ephs_selfcheck_gui_") as td:
                cfg_p = Path(td) / "config.json"
                save_config(cfg_p, default_config("opera_cloud"))
                root = tk.Tk()
                root.withdraw()
                app = ReplayerApp(root, sessions_root=Path(td) / "sessions", config_path=cfg_p, register_hotkeys=False)
                root.update_idletasks()
                app.on_close()
            gui_smoke_ok = True
        except Exception as exc:
            gui_smoke_ok = False
            gui_smoke_error = str(exc)

    report: dict[str, object] = {
        "python": sys.version,
        "frozen": is_frozen(),
        "executable": sys.executable,
        "app_data_dir": str(get_app_data_dir()),
        "dpi_mode": dpi_mode,
        "is_admin": is_current_process_admin(),
        "qpc_freq_hz": clock.frequency_hz,
        "struct_sizes": sizes,
        "mouse_settings": mouse,
        "monitors": [m.__dict__ for m in monitors],
        "vision_check": {
            "identical_score": round(sim_same.score, 6),
            "black_flat_score": round(sim_black.score, 6),
        },
        "capture_probe": cap_status,
    }
    if gui_smoke_ok is not None:
        report["gui_smoke_ok"] = gui_smoke_ok
    if gui_smoke_error is not None:
        report["gui_smoke_error"] = gui_smoke_error

    text = json.dumps(report, indent=2, ensure_ascii=False)
    out_path = getattr(args, "out", None)
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if (gui_smoke_ok is not False) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gta5-precision-replayer")
    sub = parser.add_subparsers(dest="command")

    p_gui = sub.add_parser("gui", help="Abre a interface grafica.")
    p_gui.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_ROOT))
    p_gui.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))

    p_cfg = sub.add_parser("config", help="Exibe ou altera o perfil salvo em config.json.")
    p_cfg.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    p_cfg.add_argument("--show", action="store_true")
    p_cfg.add_argument("--profile", choices=tuple(PROFILES.keys()), default=None)

    sub.add_parser("list-windows", help="Lista janelas visiveis e detecta GTA V / Opera.")

    p_ls = sub.add_parser("list-sessions", help="Lista sessoes gravadas.")
    p_ls.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_ROOT))

    p_del = sub.add_parser("delete-session", help="Exclui uma sessao gravada.")
    p_del.add_argument("--session", required=True)
    p_del.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_ROOT))

    p_clr = sub.add_parser("clear-sessions", help="Exclui todas as sessoes gravadas.")
    p_clr.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_ROOT))
    p_clr.add_argument("--yes", action="store_true")

    p_rec = sub.add_parser("record", help="Grava tela e Raw Input da janela alvo.")
    p_rec.add_argument("--name", default="gta5_rota")
    p_rec.add_argument("--hwnd", default=None)
    p_rec.add_argument("--profile", choices=tuple(PROFILES.keys()), default=None)
    p_rec.add_argument("--pick-opera", action="store_true")
    p_rec.add_argument("--roi", default=None, help="x0,y0,x1,y1 normalizado (0..1).")
    p_rec.add_argument("--fps", type=int, default=None)
    p_rec.add_argument("--format", choices=("jpg", "png"), default=None)
    p_rec.add_argument("--backend", choices=("auto", "dxcam", "mss"), default=None)
    p_rec.add_argument("--duration", type=float, default=None)
    p_rec.add_argument("--any-focus", action="store_true")
    p_rec.add_argument("--temp-disable-epp", action="store_true")
    p_rec.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_ROOT))

    p_rep = sub.add_parser("replay", help="Reproduz uma sessao gravada.")
    p_rep.add_argument("--session", required=True)
    p_rep.add_argument("--hwnd", default=None)
    p_rep.add_argument("--profile", choices=tuple(PROFILES.keys()), default=None)
    p_rep.add_argument("--pick-opera", action="store_true")
    p_rep.add_argument("--roi", default=None, help="x0,y0,x1,y1 normalizado (0..1).")
    p_rep.add_argument("--backend", choices=("auto", "dxcam", "mss"), default=None)
    p_rep.add_argument("--speed", type=float, default=1.0)
    p_rep.add_argument("--loops", type=int, default=1)
    p_rep.add_argument("--dry-run", action="store_true")
    p_rep.add_argument("--start-gate", action="store_true")
    p_rep.add_argument("--no-start-gate", action="store_true")
    p_rep.add_argument("--no-minimap", action="store_true")
    p_rep.add_argument("--start-timeout", type=float, default=None)
    p_rep.add_argument("--hold-steady", type=float, default=None)
    p_rep.add_argument("--checkpoints", action="store_true")
    p_rep.add_argument("--pointer-lock-click", action="store_true")
    p_rep.add_argument("--temp-disable-epp", action="store_true")
    p_rep.add_argument("--no-trim-idle", action="store_true")
    p_rep.add_argument("--threshold", type=float, default=None)

    p_sc = sub.add_parser("self-check", help="Executa diagnostico local (structs x64, QPC, visao, captura).")
    p_sc.add_argument("--out", default=None, help="Salva o relatorio JSON em arquivo.")
    p_sc.add_argument("--include-gui", action="store_true", help="Testa inicializacao headless da GUI.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cmd = args.command or "gui"

    if cmd == "gui":
        from .gui import run_gui

        sessions_dir = Path(getattr(args, "sessions_dir", str(DEFAULT_SESSIONS_ROOT)))
        config_path = Path(getattr(args, "config", str(DEFAULT_CONFIG_PATH)))
        return run_gui(sessions_dir, config_path=config_path)
    if cmd == "config":
        return _cmd_config(args)
    if cmd == "list-windows":
        return _cmd_list_windows(args)
    if cmd == "list-sessions":
        return _cmd_list_sessions(args)
    if cmd == "delete-session":
        return _cmd_delete_session(args)
    if cmd == "clear-sessions":
        return _cmd_clear_sessions(args)
    if cmd == "record":
        return _cmd_record(args)
    if cmd == "replay":
        return _cmd_replay(args)
    if cmd == "self-check":
        return _cmd_self_check(args)

    parser.print_help()
    return 2
