from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from .config_store import (
    DEFAULT_CONFIG_PATH,
    PROFILES,
    default_config,
    get_resource_path,
    load_config,
    roi_from_mode,
    save_config,
)
from .engine import (
    RecorderConfig,
    RecorderEngine,
    ReplayConfig,
    ReplayEngine,
    StartAlignmentStatus,
    check_elevation_warning,
)
from .hotkeys import GlobalHotkeyManager
from .overlay import GhostOverlayWindow
from .session_io import (
    clear_all_sessions,
    delete_session,
    list_sessions,
    load_session,
    select_start_reference_frame,
)
from .vision_sync import GTA5_MINIMAP_ROI
from .win32_api import (
    WindowInfo,
    enable_dpi_awareness,
    get_mouse_settings,
    is_current_process_admin,
    list_windows,
)

BG = "#14161a"
PANEL = "#1d2026"
TEXT = "#e6e9ef"
MUTED = "#9aa3b2"
ACCENT = "#3b82f6"
GREEN = "#22c55e"
RED = "#ef4444"
AMBER = "#f59e0b"


class ReplayerApp:
    def __init__(
        self,
        root: tk.Tk,
        sessions_root: Path,
        config_path: Path = DEFAULT_CONFIG_PATH,
        register_hotkeys: bool = True,
    ) -> None:
        self.root = root
        self.sessions_root = Path(sessions_root)
        self.sessions_root.mkdir(parents=True, exist_ok=True)
        self.config_path = Path(config_path)
        self._config = load_config(self.config_path)

        self.root.title("EPHS — GTA V Precision Replayer (Opera / Native)")
        self.root.geometry("1080x780")
        self.root.minsize(940, 660)
        self.root.configure(bg=BG)
        ico_path = get_resource_path("assets/ephs_icon.ico")
        if ico_path.is_file():
            try:
                self.root.iconbitmap(str(ico_path))
            except Exception:
                pass

        self._windows: list[WindowInfo] = []
        self._sessions: list[dict[str, object]] = []
        self._recorder: RecorderEngine | None = None
        self._replayer: ReplayEngine | None = None
        self._replay_thread: threading.Thread | None = None
        self._ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._ghost = GhostOverlayWindow(self.root)
        self._closing = False

        self._configure_styles()
        self._build_ui()

        self._hotkeys: GlobalHotkeyManager | None = None
        if register_hotkeys:
            self._hotkeys = GlobalHotkeyManager(
                on_record=lambda: self._ui_queue.put(("hk_record", None)),
                on_replay=lambda: self._ui_queue.put(("hk_replay", None)),
                on_checkpoint=lambda: self._ui_queue.put(("hk_checkpoint", None)),
                on_abort=lambda: self._ui_queue.put(("hk_abort", None)),
                on_warning=lambda msg: self._ui_queue.put(("log", msg)),
            )
            self._hotkeys.start()

        self.refresh_windows()
        self.refresh_sessions()
        self._log_system_banner()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._poll_job = self.root.after(60, self._drain_ui_queue)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 9))
        style.configure("Panel.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI", 9))
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 8))
        style.configure("Header.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI Semibold", 10))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI Semibold", 12))
        style.configure("TCheckbutton", background=PANEL, foreground=TEXT, font=("Segoe UI", 9))
        style.map("TCheckbutton", background=[("active", PANEL)])
        style.configure(
            "Treeview",
            background="#111317",
            fieldbackground="#111317",
            foreground=TEXT,
            rowheight=22,
            font=("Segoe UI", 9),
        )
        style.configure("Treeview.Heading", background="#252932", foreground=TEXT, font=("Segoe UI Semibold", 9))
        style.map("Treeview.Heading", background=[("active", "#323846")], foreground=[("active", TEXT)])
        style.map("Treeview", background=[("selected", "#2b4d8a")])

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        # Header
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text="EPHS — GTA V Precision Replayer", style="Title.TLabel").pack(side="left")
        admin_txt = "Admin: SIM" if is_current_process_admin() else "Admin: NAO"
        self.lbl_state = tk.Label(
            header,
            text=f"PRONTO  |  {admin_txt}",
            bg=PANEL,
            fg=GREEN,
            font=("Segoe UI Semibold", 9),
            padx=10,
            pady=4,
        )
        self.lbl_state.pack(side="right")

        # Target Window Panel
        win_frame = ttk.Frame(outer, style="Panel.TFrame", padding=10)
        win_frame.pack(fill="x", pady=(0, 8))

        win_hdr = ttk.Frame(win_frame, style="Panel.TFrame")
        win_hdr.grid(row=0, column=0, columnspan=3, sticky="ew")
        ttk.Label(win_hdr, text="Janela Alvo", style="Header.TLabel").pack(side="left")
        ttk.Label(win_hdr, text="Perfil:", style="Panel.TLabel").pack(side="right", padx=(0, 4))
        self.var_profile = tk.StringVar(value=str(self._config.get("profile", "opera_cloud")))
        self.cmb_profile = ttk.Combobox(
            win_hdr,
            textvariable=self.var_profile,
            values=tuple(PROFILES.keys()),
            state="readonly",
            width=15,
        )
        self.cmb_profile.pack(side="right")
        self.cmb_profile.bind("<<ComboboxSelected>>", lambda _e: self._on_profile_changed())

        self.var_window = tk.StringVar()
        self.cmb_window = ttk.Combobox(win_frame, textvariable=self.var_window, state="readonly", width=78)
        self.cmb_window.grid(row=1, column=0, sticky="ew", padx=(0, 6), pady=(4, 2))
        self.cmb_window.bind("<<ComboboxSelected>>", lambda _e: self._update_target_badge())

        tk.Button(
            win_frame,
            text="Auto Opera / GTA",
            command=self.auto_pick_target,
            bg=ACCENT,
            fg="white",
            relief="flat",
            padx=10,
            pady=3,
        ).grid(row=1, column=1, padx=(0, 6), pady=(4, 2))
        tk.Button(
            win_frame,
            text="Atualizar",
            command=self.refresh_windows,
            bg="#2b303a",
            fg=TEXT,
            relief="flat",
            padx=10,
            pady=3,
        ).grid(row=1, column=2, pady=(4, 2))

        self.lbl_target_badge = ttk.Label(win_frame, text="Nenhuma janela selecionada.", style="Muted.TLabel")
        self.lbl_target_badge.grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 0))
        win_frame.columnconfigure(0, weight=1)

        # Two-column middle area: Record | Replay
        mid = ttk.Frame(outer)
        mid.pack(fill="both", expand=False, pady=(0, 8))
        mid.columnconfigure(0, weight=1)
        mid.columnconfigure(1, weight=2)

        # Recording panel
        rec = ttk.Frame(mid, style="Panel.TFrame", padding=10)
        rec.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ttk.Label(rec, text="Gravação (Raw Input + Tela)", style="Header.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6)
        )

        ttk.Label(rec, text="Nome da sessão:", style="Panel.TLabel").grid(row=1, column=0, sticky="w")
        self.var_session_name = tk.StringVar(value="gta5_rota")
        tk.Entry(
            rec, textvariable=self.var_session_name, bg="#111317", fg=TEXT, insertbackground=TEXT, relief="flat"
        ).grid(row=1, column=1, sticky="ew", pady=2)

        ttk.Label(rec, text="Backend:", style="Panel.TLabel").grid(row=2, column=0, sticky="w")
        self.var_backend = tk.StringVar(value=str(self._config.get("backend", "auto")))
        ttk.Combobox(
            rec, textvariable=self.var_backend, values=("auto", "dxcam", "mss"), state="readonly", width=12
        ).grid(row=2, column=1, sticky="w", pady=2)

        ttk.Label(rec, text="FPS de captura:", style="Panel.TLabel").grid(row=3, column=0, sticky="w")
        self.var_fps = tk.IntVar(value=int(self._config.get("fps", 30)))
        tk.Spinbox(
            rec, from_=10, to=60, textvariable=self.var_fps, width=8, bg="#111317", fg=TEXT, relief="flat"
        ).grid(row=3, column=1, sticky="w", pady=2)

        ttk.Label(rec, text="Formato frame:", style="Panel.TLabel").grid(row=4, column=0, sticky="w")
        self.var_format = tk.StringVar(value=str(self._config.get("image_format", "jpg")))
        ttk.Combobox(rec, textvariable=self.var_format, values=("jpg", "png"), state="readonly", width=12).grid(
            row=4, column=1, sticky="w", pady=2
        )

        self.var_opera_crop = tk.BooleanVar(value=(self._config.get("roi_mode") == "opera_windowed"))
        ttk.Checkbutton(
            rec,
            text="Crop barra/lateral Opera",
            variable=self.var_opera_crop,
            command=self._persist_options,
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.var_temp_disable_epp = tk.BooleanVar(value=bool(self._config.get("temp_disable_epp", False)))
        ttk.Checkbutton(
            rec,
            text="Desativar EPP só durante execução",
            variable=self.var_temp_disable_epp,
            command=self._persist_options,
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(2, 0))

        btn_row = ttk.Frame(rec, style="Panel.TFrame")
        btn_row.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 6))
        self.btn_record = tk.Button(
            btn_row,
            text="Gravar (F7)",
            command=self.toggle_record,
            bg=RED,
            fg="white",
            relief="flat",
            padx=10,
            pady=5,
        )
        self.btn_record.pack(side="left", padx=(0, 6))
        self.btn_cp = tk.Button(
            btn_row,
            text="Checkpoint (F9)",
            command=self.mark_checkpoint,
            bg=AMBER,
            fg="#111317",
            relief="flat",
            padx=10,
            pady=5,
        )
        self.btn_cp.pack(side="left", padx=(0, 6))
        self.btn_stop = tk.Button(
            btn_row,
            text="Parar (F10)",
            command=self.emergency_stop,
            bg="#3f4552",
            fg="white",
            relief="flat",
            padx=10,
            pady=5,
        )
        self.btn_stop.pack(side="left")

        self.lbl_rec_stats = ttk.Label(
            rec,
            text="Tempo: 0.00s | Eventos: 0 | Frames: 0 | Drop: 0 | CP: 0",
            style="Muted.TLabel",
        )
        self.lbl_rec_stats.grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 0))
        rec.columnconfigure(1, weight=1)

        # Replay panel
        rep = ttk.Frame(mid, style="Panel.TFrame", padding=10)
        rep.grid(row=0, column=1, sticky="nsew")
        top_rep = ttk.Frame(rep, style="Panel.TFrame")
        top_rep.pack(fill="x", pady=(0, 4))
        ttk.Label(top_rep, text="Sessões & Replay", style="Header.TLabel").pack(side="left")
        tk.Button(
            top_rep,
            text="Limpar Tudo",
            command=self.clear_sessions_ui,
            bg="#7f1d1d",
            fg="white",
            relief="flat",
            padx=8,
            pady=2,
        ).pack(side="right")
        tk.Button(
            top_rep,
            text="Excluir",
            command=self.delete_selected_session,
            bg="#991b1b",
            fg="white",
            relief="flat",
            padx=8,
            pady=2,
        ).pack(side="right", padx=(0, 5))
        self.btn_ghost_preview = tk.Button(
            top_rep,
            text="Prévia Ghost",
            command=self.toggle_ghost_preview,
            bg="#334155",
            fg=TEXT,
            relief="flat",
            padx=8,
            pady=2,
        )
        self.btn_ghost_preview.pack(side="right", padx=(0, 5))
        tk.Button(
            top_rep,
            text="Abrir Pasta",
            command=self.open_sessions_folder,
            bg="#2b303a",
            fg=TEXT,
            relief="flat",
            padx=8,
            pady=2,
        ).pack(side="right", padx=(0, 5))
        tk.Button(
            top_rep,
            text="Atualizar",
            command=self.refresh_sessions,
            bg="#2b303a",
            fg=TEXT,
            relief="flat",
            padx=8,
            pady=2,
        ).pack(side="right", padx=(0, 5))

        cols = ("name", "events", "frames", "res", "dur")
        self.tree = ttk.Treeview(rep, columns=cols, show="headings", height=6)
        self.tree.heading("name", text="Sessão")
        self.tree.heading("events", text="Eventos")
        self.tree.heading("frames", text="Frames")
        self.tree.heading("res", text="Resolução")
        self.tree.heading("dur", text="Duração")
        self.tree.column("name", width=220)
        self.tree.column("events", width=65, anchor="e")
        self.tree.column("frames", width=65, anchor="e")
        self.tree.column("res", width=90, anchor="center")
        self.tree.column("dur", width=65, anchor="e")
        self.tree.pack(fill="x", pady=(0, 6))

        opts = ttk.Frame(rep, style="Panel.TFrame")
        opts.pack(fill="x", pady=(0, 4))
        self.var_start_gate = tk.BooleanVar(value=bool(self._config.get("use_start_gate", True)))
        self.var_minimap_check = tk.BooleanVar(value=bool(self._config.get("use_minimap_check", True)))
        self.var_checkpoints = tk.BooleanVar(value=bool(self._config.get("use_checkpoints", True)))
        self.var_pointer_lock = tk.BooleanVar(value=bool(self._config.get("click_canvas_for_pointer_lock", True)))
        self.var_trim_idle = tk.BooleanVar(value=bool(self._config.get("trim_leading_idle", True)))
        self.var_dry_run = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Trava + Ghost Inicial", variable=self.var_start_gate, command=self._persist_options).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(opts, text="Checar Minimapa", variable=self.var_minimap_check, command=self._persist_options).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(opts, text="Checkpoints", variable=self.var_checkpoints, command=self._persist_options).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(opts, text="Pointer Lock", variable=self.var_pointer_lock, command=self._persist_options).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(opts, text="Pular espera", variable=self.var_trim_idle, command=self._persist_options).pack(side="left", padx=(0, 6))
        ttk.Checkbutton(opts, text="Dry-Run", variable=self.var_dry_run).pack(side="left")

        params = ttk.Frame(rep, style="Panel.TFrame")
        params.pack(fill="x", pady=(0, 6))
        ttk.Label(params, text="Vel.:", style="Panel.TLabel").pack(side="left")
        self.var_speed = tk.DoubleVar(value=1.0)
        tk.Spinbox(
            params,
            from_=0.25,
            to=4.0,
            increment=0.25,
            textvariable=self.var_speed,
            width=5,
            bg="#111317",
            fg=TEXT,
            relief="flat",
        ).pack(side="left", padx=(4, 10))

        ttk.Label(params, text="Limiar:", style="Panel.TLabel").pack(side="left")
        self.var_threshold = tk.DoubleVar(value=float(self._config.get("start_threshold", 0.82)))
        tk.Spinbox(
            params,
            from_=0.50,
            to=0.99,
            increment=0.01,
            textvariable=self.var_threshold,
            width=5,
            bg="#111317",
            fg=TEXT,
            relief="flat",
        ).pack(side="left", padx=(4, 10))

        ttk.Label(params, text="Opacidade Ghost:", style="Panel.TLabel").pack(side="left")
        self.var_ghost_opacity = tk.DoubleVar(value=float(self._config.get("ghost_opacity", 0.35)))
        tk.Spinbox(
            params,
            from_=0.15,
            to=0.70,
            increment=0.05,
            textvariable=self.var_ghost_opacity,
            width=5,
            bg="#111317",
            fg=TEXT,
            relief="flat",
            command=self._persist_options,
        ).pack(side="left", padx=(4, 10))

        self.btn_replay = tk.Button(
            params,
            text="Reproduzir (F8)",
            command=self.toggle_replay,
            bg=GREEN,
            fg="#111317",
            relief="flat",
            padx=12,
            pady=4,
        )
        self.btn_replay.pack(side="right")

        sim_row = ttk.Frame(rep, style="Panel.TFrame")
        sim_row.pack(fill="x")
        ttk.Label(sim_row, text="Match Visual:", style="Muted.TLabel").pack(side="left")
        self.var_sim_pct = tk.DoubleVar(value=0.0)
        self.progress_sim = ttk.Progressbar(sim_row, maximum=100.0, variable=self.var_sim_pct)
        self.progress_sim.pack(side="left", fill="x", expand=True, padx=8)
        self.lbl_sim = ttk.Label(sim_row, text="—", style="Muted.TLabel", width=18)
        self.lbl_sim.pack(side="right")

        # Log panel
        log_frame = ttk.Frame(outer, style="Panel.TFrame", padding=10)
        log_frame.pack(fill="both", expand=True)
        ttk.Label(log_frame, text="Log de Execução", style="Header.TLabel").pack(anchor="w", pady=(0, 4))
        self.txt_log = tk.Text(
            log_frame,
            height=12,
            bg="#0e1014",
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
        )
        scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=scroll.set)
        self.txt_log.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _log_system_banner(self) -> None:
        m = get_mouse_settings()
        epp = "ATIVADO (desative ou marque EPP temporario!)" if m.get("enhance_pointer_precision") else "desativado"
        self.append_log(
            f"Pronto | Perfil={self._config.get('profile')} | ZNCC_w={self._config.get('zncc_weight')} | "
            f"Mouse speed={m.get('speed')}, Enhance Pointer Precision={epp}."
        )
        self.append_log("Hotkeys: F7=Gravar, F8=Replay, F9=Checkpoint, F10=Abortar.")
        if not is_current_process_admin():
            self.append_log("Nota: rodando sem privilegios de Administrador (se o jogo/Opera rodar elevado, abra como Admin).")

    def _current_roi(self) -> tuple[float, float, float, float] | None:
        mode = "opera_windowed" if self.var_opera_crop.get() else "fullscreen"
        return roi_from_mode(mode, self._config.get("custom_roi"))  # type: ignore[arg-type]

    def _persist_options(self) -> None:
        self._config["profile"] = self.var_profile.get()
        self._config["backend"] = self.var_backend.get()
        self._config["fps"] = int(self.var_fps.get())
        self._config["image_format"] = self.var_format.get()
        self._config["roi_mode"] = "opera_windowed" if self.var_opera_crop.get() else "fullscreen"
        self._config["use_start_gate"] = bool(self.var_start_gate.get())
        self._config["use_minimap_check"] = bool(self.var_minimap_check.get())
        self._config["use_checkpoints"] = bool(self.var_checkpoints.get())
        self._config["click_canvas_for_pointer_lock"] = bool(self.var_pointer_lock.get())
        self._config["trim_leading_idle"] = bool(self.var_trim_idle.get())
        self._config["temp_disable_epp"] = bool(self.var_temp_disable_epp.get())
        self._config["ghost_opacity"] = float(self.var_ghost_opacity.get())
        self._config["start_threshold"] = float(self.var_threshold.get())
        try:
            save_config(self.config_path, self._config)
        except Exception as exc:
            self.append_log(f"AVISO: falha ao salvar config.json: {exc}")

    def _on_profile_changed(self) -> None:
        name = self.var_profile.get()
        if name not in PROFILES:
            return
        self._config = default_config(name)
        self.var_backend.set(str(self._config["backend"]))
        self.var_fps.set(int(self._config["fps"]))
        self.var_format.set(str(self._config["image_format"]))
        self.var_opera_crop.set(self._config["roi_mode"] == "opera_windowed")
        self.var_pointer_lock.set(bool(self._config["click_canvas_for_pointer_lock"]))
        self.var_trim_idle.set(bool(self._config.get("trim_leading_idle", True)))
        self.var_temp_disable_epp.set(bool(self._config["temp_disable_epp"]))
        self.var_start_gate.set(bool(self._config["use_start_gate"]))
        self.var_minimap_check.set(bool(self._config.get("use_minimap_check", True)))
        self.var_checkpoints.set(bool(self._config["use_checkpoints"]))
        self.var_threshold.set(float(self._config["start_threshold"]))
        self.var_ghost_opacity.set(float(self._config.get("ghost_opacity", 0.35)))
        self._persist_options()
        self.append_log(
            f"Perfil aplicado: {name} (roi_mode={self._config['roi_mode']}, "
            f"limiar={self._config['start_threshold']}, zncc_w={self._config['zncc_weight']}, "
            f"pointer_lock={self._config['click_canvas_for_pointer_lock']})."
        )

    def append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{ts}] {msg}\n")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _set_state_badge(self, text: str, color: str) -> None:
        admin_txt = "Admin: SIM" if is_current_process_admin() else "Admin: NAO"
        self.lbl_state.configure(text=f"{text}  |  {admin_txt}", fg=color)

    def refresh_windows(self) -> None:
        self._windows = list_windows()
        labels = [w.display_label() for w in self._windows]
        self.cmb_window["values"] = labels
        if self._windows:
            pick_idx = next((i for i, w in enumerate(self._windows) if w.is_gta5), None)
            if pick_idx is None:
                pick_idx = next((i for i, w in enumerate(self._windows) if w.is_opera), 0)
            self.cmb_window.current(pick_idx)
        else:
            self.var_window.set("")
        self._update_target_badge()

    def auto_pick_target(self) -> None:
        self.refresh_windows()
        for i, w in enumerate(self._windows):
            if w.is_gta5:
                self.cmb_window.current(i)
                self._update_target_badge()
                self.append_log(f"Alvo GTA V selecionado: {w.display_label()}")
                return
        for i, w in enumerate(self._windows):
            if w.is_opera:
                self.cmb_window.current(i)
                self._update_target_badge()
                self.append_log(f"Alvo Opera selecionado: {w.display_label()}")
                return
        self.append_log("Nenhuma janela do GTA V ou Opera detectada. Deixe aberto e clique em Atualizar.")

    def _get_selected_window(self) -> WindowInfo | None:
        idx = self.cmb_window.current()
        if 0 <= idx < len(self._windows):
            return self._windows[idx]
        return None

    def _update_target_badge(self) -> None:
        w = self._get_selected_window()
        if w is None:
            self.lbl_target_badge.configure(text="Nenhuma janela selecionada.")
            return
        parts = [f"PID={w.pid}", f"Classe={w.class_name}", f"Rect={w.client_rect}"]
        elev_warn = check_elevation_warning(w.pid)
        if elev_warn:
            parts.append("UIPI: verifique Admin!")
        mouse = get_mouse_settings()
        if mouse.get("enhance_pointer_precision"):
            parts.append("EPP: ATIVO")
        self.lbl_target_badge.configure(text=" | ".join(parts))

    def refresh_sessions(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._sessions = list_sessions(self.sessions_root)
        for idx, meta in enumerate(self._sessions):
            res = f"{meta.get('client_width', '?')}x{meta.get('client_height', '?')}"
            dur = f"{meta.get('duration_s', 0)}s"
            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    meta.get("_name", "?"),
                    meta.get("event_count", 0),
                    meta.get("frame_count", 0),
                    res,
                    dur,
                ),
            )
        if self._sessions:
            self.tree.selection_set("0")

    def _get_selected_session_meta(self) -> dict[str, object] | None:
        sel = self.tree.selection()
        if not sel:
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self._sessions):
            return self._sessions[idx]
        return None

    def delete_selected_session(self) -> None:
        if (self._recorder is not None and self._recorder.is_running) or (
            self._replayer is not None and self._replayer.is_running
        ):
            messagebox.showwarning("EPHS", "Pare a gravacao ou replay antes de excluir sessoes.")
            return
        meta = self._get_selected_session_meta()
        if meta is None:
            messagebox.showwarning("EPHS", "Selecione uma sessao para excluir.")
            return
        name = str(meta.get("_name", "?"))
        path = Path(str(meta["_path"]))
        if not messagebox.askyesno("Confirmar exclusão", f"Excluir permanentemente a sessão '{name}'?"):
            return
        self._ghost.hide()
        self.btn_ghost_preview.configure(text="Prévia Ghost")
        try:
            if delete_session(self.sessions_root, path):
                self.append_log(f"Sessao excluida: {name}")
            else:
                self.append_log(f"Sessao nao encontrada para excluir: {name}")
        except Exception as exc:
            self.append_log(f"ERRO ao excluir sessao: {exc}")
        self.refresh_sessions()

    def clear_sessions_ui(self) -> None:
        if (self._recorder is not None and self._recorder.is_running) or (
            self._replayer is not None and self._replayer.is_running
        ):
            messagebox.showwarning("EPHS", "Pare a gravacao ou replay antes de limpar sessoes.")
            return
        if not self._sessions:
            self.append_log("Nenhuma sessao para limpar.")
            return
        count = len(self._sessions)
        if not messagebox.askyesno(
            "Limpar todas as sessões",
            f"Excluir permanentemente todas as {count} sessões gravadas?",
        ):
            return
        self._ghost.hide()
        self.btn_ghost_preview.configure(text="Prévia Ghost")
        try:
            deleted = clear_all_sessions(self.sessions_root)
            self.append_log(f"Limpeza concluida: {deleted} sessao(oes) excluida(s).")
        except Exception as exc:
            self.append_log(f"ERRO ao limpar sessoes: {exc}")
        self.refresh_sessions()

    def toggle_ghost_preview(self) -> None:
        if self._ghost.is_visible:
            self._ghost.hide()
            self.btn_ghost_preview.configure(text="Prévia Ghost")
            return
        meta = self._get_selected_session_meta()
        if meta is None:
            messagebox.showwarning("EPHS", "Selecione uma sessao para exibir o Ghost.")
            return
        w = self._get_selected_window()
        if w is None:
            messagebox.showwarning("EPHS", "Selecione uma janela alvo para posicionar o Ghost.")
            return
        try:
            session = load_session(Path(str(meta["_path"])))
            ref = select_start_reference_frame(session)
            if ref is None:
                self.append_log("Sessao sem frames salvos para Ghost.")
                return
            ref_path = session.frame_path(ref)
            if not ref_path.is_file():
                self.append_log(f"Frame de referencia ausente: {ref_path.name}")
                return
            mm_roi = GTA5_MINIMAP_ROI if self.var_minimap_check.get() else None
            info = self._ghost.show(
                ref_path,
                w.client_rect,
                opacity=float(self.var_ghost_opacity.get()),
                minimap_roi=mm_roi,
                subtitle=f"Previa Ghost ({ref.file}) | Clique novamente para fechar",
            )
            self.btn_ghost_preview.configure(text="Fechar Ghost")
            self.append_log(
                f"Ghost exibido ({ref.file}) | click-through={info['clickthrough_ok']} | "
                f"oculto_captura={info['excluded_from_capture']}"
            )
        except Exception as exc:
            self.append_log(f"ERRO ao abrir previa Ghost: {exc}")

    def open_sessions_folder(self) -> None:
        self.sessions_root.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(self.sessions_root))  # type: ignore[attr-defined]
        except Exception as exc:
            self.append_log(f"Nao foi possivel abrir pasta: {exc}")

    def toggle_record(self) -> None:
        if self._replayer is not None and self._replayer.is_running:
            self.append_log("Pare o replay antes de gravar.")
            return

        if self._recorder is not None and self._recorder.is_running:
            self.append_log("Encerrando gravacao...")
            res = self._recorder.stop()
            self._recorder = None
            self.btn_record.configure(text="Gravar (F7)", bg=RED)
            self._set_state_badge("PRONTO", GREEN)
            self.refresh_sessions()
            if res.get("status") == "error":
                self.append_log(f"Falha na gravacao: {res.get('reason')}")
            return

        w = self._get_selected_window()
        if w is None:
            messagebox.showwarning("EPHS", "Selecione uma janela alvo antes de gravar.")
            return

        self._persist_options()
        cfg = RecorderConfig(
            target_hwnd=w.hwnd,
            sessions_root=self.sessions_root,
            session_name=self.var_session_name.get().strip() or "gta5_rota",
            profile=self.var_profile.get(),
            backend=self.var_backend.get(),
            fps=int(self.var_fps.get()),
            image_format=self.var_format.get(),
            roi=self._current_roi(),
            temp_disable_epp=bool(self.var_temp_disable_epp.get()),
        )
        self._recorder = RecorderEngine(
            cfg,
            on_log=lambda m: self._ui_queue.put(("log", m)),
            on_stats=lambda s: self._ui_queue.put(("rec_stats", s)),
        )
        try:
            self._recorder.start()
            self.btn_record.configure(text="Parar Gravação (F7)", bg="#b91c1c")
            self._set_state_badge("GRAVANDO", RED)
        except Exception as exc:
            self._recorder = None
            self.append_log(f"Erro ao iniciar gravacao: {exc}")

    def mark_checkpoint(self) -> None:
        if self._recorder is not None and self._recorder.is_running:
            self._recorder.mark_checkpoint()
        else:
            self.append_log("Checkpoint visual disponivel apenas durante gravacao.")

    def toggle_replay(self) -> None:
        if self._recorder is not None and self._recorder.is_running:
            self.append_log("Pare a gravacao antes de iniciar replay.")
            return

        if self._replayer is not None and self._replayer.is_running:
            self._replayer.abort()
            self.append_log("Solicitado abort do replay...")
            return

        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("EPHS", "Selecione uma sessao na lista para reproduzir.")
            return
        idx = int(sel[0])
        if not (0 <= idx < len(self._sessions)):
            return
        session_path = Path(str(self._sessions[idx]["_path"]))

        dry_run = bool(self.var_dry_run.get())
        w = self._get_selected_window()
        if not dry_run and w is None:
            messagebox.showwarning("EPHS", "Selecione uma janela alvo (ou ative Dry-Run).")
            return

        self._ghost.hide()
        self.btn_ghost_preview.configure(text="Prévia Ghost")
        self._persist_options()
        thresh = float(self.var_threshold.get())
        zncc_w = float(self._config.get("zncc_weight", 0.5))
        cp_thresh = float(self._config.get("checkpoint_threshold", max(0.5, thresh - 0.03)))
        cfg = ReplayConfig(
            session_dir=session_path,
            target_hwnd=w.hwnd if w is not None else None,
            backend=self.var_backend.get(),
            speed=float(self.var_speed.get()),
            loops=1,
            dry_run=dry_run,
            use_start_gate=bool(self.var_start_gate.get()),
            start_threshold=thresh,
            start_timeout_s=float(self._config.get("start_timeout_s", 60.0)),
            start_hold_steady_s=float(self._config.get("start_hold_steady_s", 0.4)),
            use_minimap_check=bool(self.var_minimap_check.get()),
            minimap_threshold=float(self._config.get("minimap_threshold", 0.78)),
            show_ghost_overlay=bool(self._config.get("show_ghost_overlay", True)),
            ghost_opacity=float(self.var_ghost_opacity.get()),
            use_checkpoints=bool(self.var_checkpoints.get()),
            checkpoint_threshold=min(thresh, cp_thresh),
            roi=self._current_roi(),
            zncc_weight=zncc_w,
            click_canvas_for_pointer_lock=bool(self.var_pointer_lock.get()),
            pointer_lock_delay_ms=int(self._config.get("pointer_lock_delay_ms", 250)),
            temp_disable_epp=bool(self.var_temp_disable_epp.get()),
            trim_leading_idle=bool(self.var_trim_idle.get()),
        )
        self._replayer = ReplayEngine(
            cfg,
            on_log=lambda m: self._ui_queue.put(("log", m)),
            on_similarity=lambda s, p: self._ui_queue.put(("sim", (s, p))),
            on_alignment=lambda st: self._ui_queue.put(("align", st)),
            on_ghost=lambda act, payload: self._ui_queue.put(("ghost", (act, payload))),
        )
        self.btn_replay.configure(text="Abortar Replay (F8)", bg=AMBER)
        self._set_state_badge("REPLAY (DRY-RUN)" if dry_run else "REPRODUZINDO", AMBER)

        def _worker() -> None:
            assert self._replayer is not None
            res = self._replayer.run()
            self._ui_queue.put(("replay_done", res))

        self._replay_thread = threading.Thread(target=_worker, name="ephs-replay-ui", daemon=True)
        self._replay_thread.start()

    def emergency_stop(self) -> None:
        stopped = False
        self._ghost.hide()
        self.btn_ghost_preview.configure(text="Prévia Ghost")
        if self._replayer is not None and self._replayer.is_running:
            self._replayer.abort()
            stopped = True
        if self._recorder is not None and self._recorder.is_running:
            self.toggle_record()
            stopped = True
        if stopped:
            self.append_log("PARADA DE EMERGENCIA acionada (F10).")
        else:
            self.append_log("Nada em execucao.")

    def _drain_ui_queue(self) -> None:
        if self._closing:
            return
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "log":
                    self.append_log(str(payload))
                elif kind == "rec_stats" and isinstance(payload, dict):
                    self.lbl_rec_stats.configure(
                        text=(
                            f"Tempo: {payload.get('elapsed_s', 0):.2f}s | "
                            f"Eventos: {payload.get('events', 0)} | "
                            f"Frames: {payload.get('frames', 0)} | "
                            f"Drop: {payload.get('dropped_frames', 0)} | "
                            f"CP: {payload.get('checkpoints', 0)}"
                        )
                    )
                elif kind == "sim" and isinstance(payload, tuple):
                    score, phase = payload
                    pct = max(0.0, min(100.0, float(score) * 100.0))
                    self.var_sim_pct.set(pct)
                    self.lbl_sim.configure(text=f"{pct:.1f}% ({phase})")
                elif kind == "align" and isinstance(payload, StartAlignmentStatus):
                    pct = max(0.0, min(100.0, payload.scene_score * 100.0))
                    mm_pct = (
                        max(0.0, min(100.0, payload.minimap_score * 100.0))
                        if payload.minimap_score is not None
                        else None
                    )
                    self.var_sim_pct.set(pct)
                    self.lbl_sim.configure(text=f"{pct:.1f}% (align)")
                    self._ghost.update_status(
                        scene_pct=pct,
                        minimap_pct=mm_pct,
                        threshold_pct=payload.threshold * 100.0,
                        hint=payload.hint,
                        aligned=payload.aligned,
                    )
                elif kind == "ghost" and isinstance(payload, tuple):
                    action, data = payload
                    if action == "show" and isinstance(data, dict):
                        try:
                            info = self._ghost.show(
                                data["image_path"],  # type: ignore[arg-type]
                                tuple(data["rect"]),  # type: ignore[arg-type]
                                opacity=float(data.get("opacity", 0.35)),
                                minimap_roi=data.get("minimap_roi"),  # type: ignore[arg-type]
                                subtitle=str(data.get("subtitle", "")),
                            )
                            self.btn_ghost_preview.configure(text="Fechar Ghost")
                            self.append_log(
                                f"Ghost ativo | click-through={info['clickthrough_ok']} | "
                                f"oculto_captura={info['excluded_from_capture']}"
                            )
                        except Exception as exc:
                            self.append_log(f"AVISO: falha ao exibir Ghost Overlay: {exc}")
                    elif action == "hide":
                        self._ghost.hide()
                        self.btn_ghost_preview.configure(text="Prévia Ghost")
                elif kind == "replay_done":
                    self._ghost.hide()
                    self.btn_ghost_preview.configure(text="Prévia Ghost")
                    self._replayer = None
                    self._replay_thread = None
                    self.btn_replay.configure(text="Reproduzir (F8)", bg=GREEN)
                    self._set_state_badge("PRONTO", GREEN)
                elif kind == "hk_record":
                    self.toggle_record()
                elif kind == "hk_replay":
                    self.toggle_replay()
                elif kind == "hk_checkpoint":
                    self.mark_checkpoint()
                elif kind == "hk_abort":
                    self.emergency_stop()
        except queue.Empty:
            pass
        self._poll_job = self.root.after(60, self._drain_ui_queue)

    def on_close(self) -> None:
        self._closing = True
        self._ghost.hide()
        if self._poll_job:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
        if self._replayer is not None and self._replayer.is_running:
            self._replayer.abort()
        if self._replay_thread is not None:
            self._replay_thread.join(timeout=3.0)
        if self._recorder is not None and self._recorder.is_running:
            self._recorder.stop(timeout_s=5.0)
        if self._hotkeys is not None:
            self._hotkeys.stop()
        self.root.destroy()


def run_gui(sessions_root: Path, config_path: Path = DEFAULT_CONFIG_PATH) -> int:
    enable_dpi_awareness()
    root = tk.Tk()
    ReplayerApp(root, sessions_root=sessions_root, config_path=config_path, register_hotkeys=True)
    root.mainloop()
    return 0
