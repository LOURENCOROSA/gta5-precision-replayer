from __future__ import annotations

import json
import re
import shutil
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1
VALID_EVENT_KINDS = frozenset({"key", "mouse_move", "mouse_btn", "mouse_wheel"})
VALID_MOUSE_BUTTONS = frozenset({"left", "right", "middle", "x1", "x2"})


def make_slug(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return cleaned[:48] or "sessao"


def create_session_dir(sessions_root: Path, name: str) -> Path:
    sessions_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    slug = make_slug(name)
    base = sessions_root / f"{stamp}_{slug}"
    candidate = base
    idx = 1
    while candidate.exists():
        candidate = sessions_root / f"{stamp}_{slug}_{idx}"
        idx += 1
    (candidate / "frames").mkdir(parents=True, exist_ok=True)
    (candidate / "replay_reports").mkdir(parents=True, exist_ok=True)
    return candidate


@dataclass
class FrameRecord:
    index: int
    t_us: int
    file: str
    is_checkpoint: bool = False
    label: str = ""
    held_keys: list[list[int | bool]] = field(default_factory=list)
    held_buttons: list[str] = field(default_factory=list)
    dx: int = 0
    dy: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "t_us": self.t_us,
            "file": self.file,
            "is_checkpoint": self.is_checkpoint,
            "label": self.label,
            "held_keys": self.held_keys,
            "held_buttons": self.held_buttons,
            "dx": self.dx,
            "dy": self.dy,
        }


@dataclass
class LoadedSession:
    session_dir: Path
    metadata: dict[str, object]
    events: list[dict[str, object]]
    frames: list[FrameRecord]
    warnings: list[str] = field(default_factory=list)

    @property
    def checkpoints(self) -> list[FrameRecord]:
        return [f for f in self.frames if f.is_checkpoint]

    def frame_path(self, frame: FrameRecord) -> Path:
        return self.session_dir / "frames" / frame.file


class SessionWriter:
    """Thread-safe JSONL writer for a recording session."""

    def __init__(self, session_dir: Path, initial_metadata: dict[str, object]) -> None:
        self.session_dir = Path(session_dir)
        self.frames_dir = self.session_dir / "frames"
        self.reports_dir = self.session_dir / "replay_reports"
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._events_fp = (self.session_dir / "events.jsonl").open("w", encoding="utf-8")
        self._frames_fp = (self.session_dir / "frames.jsonl").open("w", encoding="utf-8")
        self._closed = False
        self._event_count = 0
        self._frame_count = 0
        self._metadata = dict(initial_metadata)
        self._metadata["schema_version"] = SCHEMA_VERSION
        self._write_metadata()

    @property
    def event_count(self) -> int:
        with self._lock:
            return self._event_count

    @property
    def frame_count(self) -> int:
        with self._lock:
            return self._frame_count

    def write_event(self, event_dict: dict[str, object]) -> None:
        line = json.dumps(event_dict, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            if self._closed:
                return
            self._events_fp.write(line + "\n")
            self._event_count += 1

    def write_frame(self, frame: FrameRecord) -> None:
        line = json.dumps(frame.to_dict(), ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            if self._closed:
                return
            self._frames_fp.write(line + "\n")
            self._frame_count += 1

    def _write_metadata(self) -> None:
        meta_path = self.session_dir / "session.json"
        meta_path.write_text(json.dumps(self._metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    def finalize(self, extra_metadata: dict[str, object] | None = None) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._events_fp.flush()
            self._frames_fp.flush()
            self._events_fp.close()
            self._frames_fp.close()
            if extra_metadata:
                self._metadata.update(extra_metadata)
            self._metadata["event_count"] = self._event_count
            self._metadata["frame_count"] = self._frame_count
            self._write_metadata()


def load_session(session_dir: str | Path) -> LoadedSession:
    path = Path(session_dir).resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"Diretorio de sessao nao encontrado: {path}")

    meta_path = path / "session.json"
    events_path = path / "events.jsonl"
    frames_path = path / "frames.jsonl"
    if not meta_path.is_file():
        raise FileNotFoundError(f"session.json ausente em: {path}")

    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict):
        raise ValueError("session.json invalido: raiz nao e um objeto JSON.")
    if int(metadata.get("schema_version", 0)) != SCHEMA_VERSION:
        raise ValueError(f"schema_version nao suportado: {metadata.get('schema_version')!r}")

    warnings: list[str] = []
    events: list[dict[str, object]] = []
    last_t = 0
    if events_path.is_file():
        with events_path.open("r", encoding="utf-8") as fp:
            for lineno, raw_line in enumerate(fp, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"events.jsonl linha {lineno} corrompida: {exc}") from exc
                if not isinstance(ev, dict):
                    raise ValueError(f"events.jsonl linha {lineno} nao e objeto JSON.")
                kind = ev.get("kind")
                if kind not in VALID_EVENT_KINDS:
                    raise ValueError(f"events.jsonl linha {lineno} kind invalido: {kind!r}")
                t_us = ev.get("t_us")
                if not isinstance(t_us, (int, float)) or t_us < 0:
                    raise ValueError(f"events.jsonl linha {lineno} t_us invalido: {t_us!r}")
                t_int = int(t_us)
                if t_int < last_t:
                    warnings.append(f"events.jsonl linha {lineno}: t_us fora de ordem ({t_int} < {last_t}); ajustado.")
                    t_int = last_t
                last_t = t_int
                ev["t_us"] = t_int

                if kind == "mouse_btn" and ev.get("button") not in VALID_MOUSE_BUTTONS:
                    raise ValueError(f"events.jsonl linha {lineno} botao invalido: {ev.get('button')!r}")
                events.append(ev)

    frames: list[FrameRecord] = []
    if frames_path.is_file():
        with frames_path.open("r", encoding="utf-8") as fp:
            for lineno, raw_line in enumerate(fp, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    fr = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"frames.jsonl linha {lineno} corrompida: {exc}") from exc
                if not isinstance(fr, dict):
                    raise ValueError(f"frames.jsonl linha {lineno} nao e objeto JSON.")
                file_name = str(fr.get("file", ""))
                if not file_name or ".." in file_name or "/" in file_name or "\\" in file_name:
                    raise ValueError(f"frames.jsonl linha {lineno} nome de arquivo invalido: {file_name!r}")
                frames.append(
                    FrameRecord(
                        index=int(fr.get("index", len(frames))),
                        t_us=max(0, int(fr.get("t_us", 0))),
                        file=file_name,
                        is_checkpoint=bool(fr.get("is_checkpoint", False)),
                        label=str(fr.get("label", "")),
                        held_keys=list(fr.get("held_keys", [])),
                        held_buttons=list(fr.get("held_buttons", [])),
                        dx=int(fr.get("dx", 0)),
                        dy=int(fr.get("dy", 0)),
                    )
                )

    return LoadedSession(
        session_dir=path,
        metadata=metadata,
        events=events,
        frames=frames,
        warnings=warnings,
    )


def save_replay_report(session_dir: Path, report: dict[str, object]) -> Path:
    reports_dir = Path(session_dir) / "replay_reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = reports_dir / f"replay_{stamp}.json"
    idx = 1
    while out.exists():
        out = reports_dir / f"replay_{stamp}_{idx}.json"
        idx += 1
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def list_sessions(sessions_root: Path) -> list[dict[str, object]]:
    if not sessions_root.is_dir():
        return []
    result: list[dict[str, object]] = []
    for entry in sorted(sessions_root.iterdir(), reverse=True):
        meta_path = entry / "session.json"
        if not entry.is_dir() or not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(meta, dict):
            continue
        meta["_path"] = str(entry)
        meta["_name"] = entry.name
        result.append(meta)
    return result


def delete_session(sessions_root: Path, session_dir: Path) -> bool:
    """Safely deletes a single session directory strictly inside sessions_root."""
    root_resolved = Path(sessions_root).resolve()
    target_resolved = Path(session_dir).resolve()
    if target_resolved.parent != root_resolved:
        raise ValueError(f"Caminho fora do diretorio de sessoes: {target_resolved}")
    if not target_resolved.is_dir() or not (target_resolved / "session.json").is_file():
        return False
    shutil.rmtree(target_resolved)
    return True


def clear_all_sessions(sessions_root: Path) -> int:
    """Deletes all valid session folders under sessions_root and returns count deleted."""
    root_resolved = Path(sessions_root).resolve()
    if not root_resolved.is_dir():
        return 0
    deleted = 0
    for entry in list(root_resolved.iterdir()):
        if entry.is_dir() and (entry / "session.json").is_file():
            if delete_session(root_resolved, entry):
                deleted += 1
    return deleted


def select_start_reference_frame(session: LoadedSession) -> FrameRecord | None:
    """Picks the clean start reference frame (skipping pre-focus frames on older recordings)."""
    if not session.frames:
        return None
    ref = session.frames[0]
    if session.events:
        first_ev_t = int(session.events[0]["t_us"])
        if first_ev_t - ref.t_us > 400_000:
            clean = next((fr for fr in session.frames if fr.t_us >= first_ev_t), None)
            if clean is not None:
                return clean
    return ref
