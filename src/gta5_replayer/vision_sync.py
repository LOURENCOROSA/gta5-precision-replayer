from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image


GTA5_MINIMAP_ROI: tuple[float, float, float, float] = (0.015, 0.805, 0.156, 0.960)


@dataclass(frozen=True)
class SimilarityResult:
    score: float
    mae_sim: float
    zncc_sim: float


@dataclass(frozen=True)
class ShiftEstimate:
    dx: float
    dy: float
    confidence: float


def to_fingerprint(
    frame_rgb: np.ndarray,
    size: tuple[int, int] = (160, 90),
    roi: tuple[float, float, float, float] | None = None,
) -> np.ndarray:
    """Converts an RGB uint8 image into a normalized float32 luminance fingerprint [0, 1]."""
    if not isinstance(frame_rgb, np.ndarray):
        raise TypeError("frame_rgb precisa ser numpy.ndarray.")
    if frame_rgb.ndim != 3 or frame_rgb.shape[2] < 3:
        raise ValueError(f"Shape de frame invalido: {frame_rgb.shape}")
    h, w = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
    if w <= 0 or h <= 0:
        raise ValueError("Dimensoes do frame precisam ser positivas.")

    target_w, target_h = int(size[0]), int(size[1])
    if target_w <= 0 or target_h <= 0:
        raise ValueError("Tamanho do fingerprint precisa ser positivo.")

    rgb = frame_rgb[:, :, :3]
    if roi is not None:
        x0, y0, x1, y1 = roi
        x0 = max(0.0, min(1.0, float(x0)))
        y0 = max(0.0, min(1.0, float(y0)))
        x1 = max(0.0, min(1.0, float(x1)))
        y1 = max(0.0, min(1.0, float(y1)))
        if x1 <= x0 or y1 <= y0:
            raise ValueError(f"ROI invalida: {roi}")
        px0 = max(0, min(w - 1, int(round(x0 * w))))
        py0 = max(0, min(h - 1, int(round(y0 * h))))
        px1 = max(px0 + 1, min(w, int(round(x1 * w))))
        py1 = max(py0 + 1, min(h, int(round(y1 * h))))
        rgb = rgb[py0:py1, px0:px1]

    if rgb.dtype != np.uint8:
        rgb = np.clip(rgb, 0, 255).astype(np.uint8)

    pil_img = Image.fromarray(rgb, mode="RGB").resize(
        (target_w, target_h),
        resample=Image.Resampling.BILINEAR,
    )
    arr = np.asarray(pil_img, dtype=np.float32)
    luma = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]) / 255.0
    return np.clip(luma, 0.0, 1.0).astype(np.float32, copy=False)


def compute_similarity(
    fp_a: np.ndarray,
    fp_b: np.ndarray,
    zncc_weight: float = 0.5,
) -> SimilarityResult:
    """Computes combined MAE + ZNCC similarity in [0.0, 1.0], robust to flat frames."""
    if fp_a.shape != fp_b.shape:
        raise ValueError(f"Shapes de fingerprint incompativeis: {fp_a.shape} vs {fp_b.shape}")
    if fp_a.size == 0:
        raise ValueError("Fingerprints vazios.")

    a = np.asarray(fp_a, dtype=np.float32)
    b = np.asarray(fp_b, dtype=np.float32)
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        raise ValueError("Fingerprint contem valores NaN ou Inf.")

    mae_sim = float(np.clip(1.0 - float(np.mean(np.abs(a - b))), 0.0, 1.0))

    std_a = float(np.std(a))
    std_b = float(np.std(b))
    if std_a < 1e-4 or std_b < 1e-4:
        # Solid/loading screens: avoid division by zero and fall back to MAE similarity
        zncc_sim = mae_sim
    else:
        a_norm = (a - float(np.mean(a))) / std_a
        b_norm = (b - float(np.mean(b))) / std_b
        zncc = float(np.mean(a_norm * b_norm))
        zncc_sim = float(np.clip((zncc + 1.0) * 0.5, 0.0, 1.0))

    w = max(0.0, min(1.0, float(zncc_weight)))
    score = float(np.clip((1.0 - w) * mae_sim + w * zncc_sim, 0.0, 1.0))
    return SimilarityResult(score=score, mae_sim=mae_sim, zncc_sim=zncc_sim)


def load_image_rgb(path: str) -> np.ndarray:
    with Image.open(path) as img:
        return np.asarray(img.convert("RGB"), dtype=np.uint8)


def compute_drift_summary(samples: list[tuple[int, float]]) -> dict[str, int | float | None]:
    if not samples:
        return {
            "sample_count": 0,
            "mean_similarity": None,
            "min_similarity": None,
            "p10_similarity": None,
            "worst_t_us": None,
        }
    scores = np.array([s[1] for s in samples], dtype=np.float64)
    worst_idx = int(np.argmin(scores))
    return {
        "sample_count": int(len(samples)),
        "mean_similarity": round(float(np.mean(scores)), 4),
        "min_similarity": round(float(scores[worst_idx]), 4),
        "p10_similarity": round(float(np.percentile(scores, 10)), 4),
        "worst_t_us": int(samples[worst_idx][0]),
    }


def estimate_shift_2d(fp_live: np.ndarray, fp_ref: np.ndarray) -> ShiftEstimate:
    """Estimates 2D translation (dx, dy) between fp_live and fp_ref via FFT phase correlation.

    Sign convention: dx > 0 means a landmark in fp_ref sits further RIGHT than in fp_live
    (so the live camera is aimed too far RIGHT -> turn LEFT). dy > 0 means landmark in fp_ref
    sits further DOWN than in fp_live (live camera aimed too far DOWN -> look UP).
    """
    if fp_live.shape != fp_ref.shape:
        raise ValueError(f"Shapes incompativeis para phase correlation: {fp_live.shape} vs {fp_ref.shape}")
    if fp_live.ndim != 2 or fp_live.size == 0:
        raise ValueError(f"Fingerprint 2D invalido: {fp_live.shape}")

    a = np.asarray(fp_live, dtype=np.float32)
    b = np.asarray(fp_ref, dtype=np.float32)
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        raise ValueError("Fingerprint contem valores NaN ou Inf.")

    if float(np.std(a)) < 1e-4 or float(np.std(b)) < 1e-4:
        return ShiftEstimate(dx=0.0, dy=0.0, confidence=0.0)

    h, w = int(a.shape[0]), int(a.shape[1])
    window = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    w_live = (a - float(np.mean(a))) * window
    w_ref = (b - float(np.mean(b))) * window

    f_live = np.fft.rfft2(w_live)
    f_ref = np.fft.rfft2(w_ref)
    cross = f_ref * np.conj(f_live)
    cross /= np.abs(cross) + 1e-8
    corr = np.fft.irfft2(cross, s=(h, w))

    flat_idx = int(np.argmax(corr))
    py, px = divmod(flat_idx, w)
    conf = float(corr[py, px])
    dy = float(py if py <= h // 2 else py - h)
    dx = float(px if px <= w // 2 else px - w)
    return ShiftEstimate(dx=dx, dy=dy, confidence=conf)


def build_alignment_hint(
    shift: ShiftEstimate,
    aligned: bool,
    steady_remaining_s: float,
) -> str:
    if aligned and steady_remaining_s <= 0.0:
        return "ALINHADO! Iniciando replay..."
    if aligned:
        return f"ALINHADO! Mantenha parado ({steady_remaining_s:.1f}s)..."
    if shift.confidence < 0.08:
        return "Volte para a area/camera inicial (encaixe no Ghost)"

    parts: list[str] = []
    if abs(shift.dx) >= 2.5:
        parts.append("← VIRE ESQUERDA" if shift.dx > 0 else "VIRE DIREITA →")
    if abs(shift.dy) >= 2.5:
        parts.append("↑ OLHE CIMA" if shift.dy > 0 else "↓ OLHE BAIXO")
    if not parts:
        return "Ajuste fino de posicao/camera..."
    return "  |  ".join(parts)
