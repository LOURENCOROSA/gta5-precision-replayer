from __future__ import annotations

import os
import sys
from pathlib import Path


def _guard_windowed_stdio() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


def _bootstrap() -> None:
    _guard_windowed_stdio()
    if not getattr(sys, "frozen", False):
        src_dir = Path(__file__).resolve().parent / "src"
        if str(src_dir) not in sys.path:
            sys.path.insert(0, str(src_dir))


if __name__ == "__main__":
    _bootstrap()
    from gta5_replayer.cli import main

    raise SystemExit(main())
