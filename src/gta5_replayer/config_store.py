from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_app_data_dir() -> Path:
    if is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        probe = exe_dir / ".ephs_write_test"
        try:
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return exe_dir
        except Exception:
            fallback = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "EPHS-GTA5-Replayer"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
    return Path(__file__).resolve().parents[2]


def get_resource_path(rel_path: str) -> Path:
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / rel_path  # type: ignore[attr-defined]
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parents[2] / rel_path


DEFAULT_CONFIG_PATH = get_app_data_dir() / "config.json"

ROI_MODES: dict[str, tuple[float, float, float, float] | None] = {
    "opera_windowed": (0.04, 0.10, 1.0, 1.0),
    "fullscreen": None,
}

PROFILES: dict[str, dict[str, object]] = {
    "opera_cloud": {
        "profile": "opera_cloud",
        "target_preference": "opera",
        "backend": "auto",
        "fps": 30,
        "image_format": "jpg",
        "roi_mode": "fullscreen",
        "custom_roi": None,
        "start_threshold": 0.82,
        "start_timeout_s": 60.0,
        "start_hold_steady_s": 0.4,
        "use_minimap_check": True,
        "minimap_threshold": 0.78,
        "show_ghost_overlay": True,
        "ghost_opacity": 0.35,
        "checkpoint_threshold": 0.80,
        "zncc_weight": 0.65,
        "click_canvas_for_pointer_lock": True,
        "pointer_lock_delay_ms": 250,
        "temp_disable_epp": False,
        "use_start_gate": True,
        "use_checkpoints": True,
        "trim_leading_idle": True,
    },
    "native_gta5": {
        "profile": "native_gta5",
        "target_preference": "gta5",
        "backend": "auto",
        "fps": 30,
        "image_format": "jpg",
        "roi_mode": "fullscreen",
        "custom_roi": None,
        "start_threshold": 0.88,
        "start_timeout_s": 60.0,
        "start_hold_steady_s": 0.4,
        "use_minimap_check": True,
        "minimap_threshold": 0.82,
        "show_ghost_overlay": True,
        "ghost_opacity": 0.35,
        "checkpoint_threshold": 0.85,
        "zncc_weight": 0.50,
        "click_canvas_for_pointer_lock": False,
        "pointer_lock_delay_ms": 150,
        "temp_disable_epp": False,
        "use_start_gate": True,
        "use_checkpoints": True,
        "trim_leading_idle": True,
    },
}


def default_config(profile: str = "opera_cloud") -> dict[str, object]:
    if profile not in PROFILES:
        raise ValueError(f"Perfil invalido: {profile!r}. Opcoes: {sorted(PROFILES)}")
    return deepcopy(PROFILES[profile])


def roi_from_mode(
    roi_mode: str,
    custom_roi: list[float] | tuple[float, float, float, float] | None = None,
) -> tuple[float, float, float, float] | None:
    if roi_mode == "custom" and custom_roi is not None:
        if len(custom_roi) != 4:
            raise ValueError(f"custom_roi precisa ter 4 valores: {custom_roi!r}")
        return (float(custom_roi[0]), float(custom_roi[1]), float(custom_roi[2]), float(custom_roi[3]))
    if roi_mode == "fullscreen":
        return None
    if roi_mode in ROI_MODES:
        return ROI_MODES[roi_mode]
    raise ValueError(f"roi_mode invalido: {roi_mode!r}")


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, object]:
    p = Path(path)
    if not p.is_file():
        return default_config("opera_cloud")
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("config.json invalido: raiz nao e um objeto JSON.")
    profile_name = str(raw.get("profile", "opera_cloud"))
    if profile_name not in PROFILES:
        profile_name = "opera_cloud"
    merged = default_config(profile_name)
    merged.update(raw)
    merged["profile"] = profile_name
    return merged


def save_config(path: str | Path, data: dict[str, object]) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return p
