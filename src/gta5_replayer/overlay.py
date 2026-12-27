from __future__ import annotations

import tkinter as tk
from pathlib import Path

from PIL import Image, ImageTk

from .vision_sync import GTA5_MINIMAP_ROI
from .win32_api import configure_clickthrough_overlay


class GhostOverlayWindow:
    """Click-through, capture-excluded translucent reference frame overlay for alignment."""

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        self._win: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._hud_bg: int | None = None
        self._hud_score: int | None = None
        self._hud_hint: int | None = None
        self._minimap_box: int | None = None
        self._minimap_label: int | None = None

    @property
    def is_visible(self) -> bool:
        return self._win is not None

    def show(
        self,
        image_path: str | Path,
        rect: tuple[int, int, int, int],
        opacity: float = 0.35,
        minimap_roi: tuple[float, float, float, float] | None = GTA5_MINIMAP_ROI,
        subtitle: str = "Encaixe a cena no Ghost | F10 = Abortar",
    ) -> dict[str, int | bool]:
        self.hide()
        left, top, right, bottom = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        w = max(160, right - left)
        h = max(90, bottom - top)
        alpha = max(0.10, min(0.75, float(opacity)))

        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        try:
            win.attributes("-alpha", alpha)
        except tk.TclError:
            pass
        win.geometry(f"{w}x{h}+{left}+{top}")
        win.configure(bg="#000000")

        canvas = tk.Canvas(win, width=w, height=h, highlightthickness=0, bd=0, bg="#000000")
        canvas.pack(fill="both", expand=True)

        img = Image.open(image_path).convert("RGB").resize((w, h), resample=Image.Resampling.BILINEAR)
        photo = ImageTk.PhotoImage(img, master=win)
        canvas.create_image(0, 0, anchor="nw", image=photo)

        self._minimap_box = None
        self._minimap_label = None
        if minimap_roi is not None:
            x0, y0, x1, y1 = minimap_roi
            mx0 = int(round(x0 * w))
            my0 = int(round(y0 * h))
            mx1 = int(round(x1 * w))
            my1 = int(round(y1 * h))
            self._minimap_box = canvas.create_rectangle(mx0, my0, mx1, my1, outline="#f59e0b", width=3)
            self._minimap_label = canvas.create_text(
                mx0,
                max(14, my0 - 10),
                anchor="sw",
                text="MINIMAPA ALVO",
                fill="#f59e0b",
                font=("Segoe UI Semibold", 10),
            )

        hud_w = min(w - 40, 680)
        hx0 = (w - hud_w) // 2
        hx1 = hx0 + hud_w
        self._hud_bg = canvas.create_rectangle(hx0, 14, hx1, 86, fill="#0e1014", outline="#f59e0b", width=2)
        self._hud_score = canvas.create_text(
            w // 2,
            34,
            text="Aguardando comparacao visual...",
            fill="#e6e9ef",
            font=("Segoe UI Semibold", 13),
        )
        self._hud_hint = canvas.create_text(
            w // 2,
            64,
            text=subtitle,
            fill="#f59e0b",
            font=("Segoe UI Semibold", 12),
        )

        self._win = win
        self._canvas = canvas
        self._photo = photo

        win.update_idletasks()
        return configure_clickthrough_overlay(win.winfo_id(), exclude_from_capture=True)

    def update_status(
        self,
        scene_pct: float,
        minimap_pct: float | None,
        threshold_pct: float,
        hint: str,
        aligned: bool,
    ) -> None:
        if self._canvas is None or self._win is None:
            return
        if aligned:
            color = "#22c55e"
        elif scene_pct >= max(0.0, threshold_pct - 12.0):
            color = "#f59e0b"
        else:
            color = "#ef4444"

        if minimap_pct is not None:
            score_txt = f"CENA: {scene_pct:.1f}% (alvo {threshold_pct:.0f}%)  |  MINIMAPA: {minimap_pct:.1f}%"
        else:
            score_txt = f"CENA: {scene_pct:.1f}% (alvo {threshold_pct:.0f}%)"

        if self._hud_bg is not None:
            self._canvas.itemconfigure(self._hud_bg, outline=color)
        if self._hud_score is not None:
            self._canvas.itemconfigure(self._hud_score, text=score_txt)
        if self._hud_hint is not None:
            self._canvas.itemconfigure(self._hud_hint, text=hint, fill=color)
        if self._minimap_box is not None:
            self._canvas.itemconfigure(self._minimap_box, outline=color)
        if self._minimap_label is not None:
            self._canvas.itemconfigure(self._minimap_label, fill=color)

    def hide(self) -> None:
        win = self._win
        self._win = None
        self._canvas = None
        self._photo = None
        self._hud_bg = None
        self._hud_score = None
        self._hud_hint = None
        self._minimap_box = None
        self._minimap_label = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
