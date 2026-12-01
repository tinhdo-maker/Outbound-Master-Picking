import os
import re
import sys
from pathlib import Path


def resource_path(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent.parent
    return str(Path(base) / rel)


def data_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    p = Path(root) / "MasterPickMonitor"
    p.mkdir(parents=True, exist_ok=True)
    return p


def profile_dir() -> Path:
    p = data_dir() / "chrome-profile"
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings_path(kho: str | None) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", (kho or "default").strip()) or "default"
    return data_dir() / f"settings_{safe}.json"
