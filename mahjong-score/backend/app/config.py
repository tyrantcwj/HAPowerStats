from __future__ import annotations

import os
from pathlib import Path


MAX_PLAYERS = 4
NICKNAME_MAX_LEN = 12
EXPIRE_HOURS = int(os.environ.get("EXPIRE_HOURS", "24"))
SEAT_WINDS = ("东", "南", "西", "北")


def sqlite_path(override: str | None = None) -> str:
    path = override or os.environ.get("SQLITE_PATH", "data/mahjong.db")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


def static_dir() -> Path | None:
    raw = os.environ.get("STATIC_DIR", "").strip()
    if not raw:
        default = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        path = default
    else:
        path = Path(raw)
    if path.is_dir() and (path / "index.html").exists():
        return path
    return None
