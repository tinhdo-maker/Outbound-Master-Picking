"""Tự cập nhật qua GitHub: đọc version.json (repo công khai), tải .exe từ GitHub Releases, thay file bằng apply_update.bat."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

from . import VERSION, VERSION_URL


def parse_version(v: str) -> tuple:
    out = []
    for p in str(v).strip().lstrip("vV").split("."):
        digits = "".join(c for c in p if c.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def is_newer(remote: str, current: str = VERSION) -> bool:
    a, b = parse_version(remote), parse_version(current)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def fetch_version_info(url: str = VERSION_URL, timeout: int = 10):
    req = urllib.request.Request(f"{url}?t={int(time.time())}", headers={"Cache-Control": "no-cache", "User-Agent": "MasterPickMonitor"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        info = json.loads(r.read().decode("utf-8"))
    if not info.get("version") or not str(info.get("download_url", "")).startswith("https://"):
        raise ValueError("version.json không hợp lệ")
    return info


def check_update():
    """Trả info nếu có bản mới hơn, ngược lại None. Lỗi mạng -> None (không làm phiền người dùng)."""
    try:
        info = fetch_version_info()
        return info if is_newer(info["version"]) else None
    except Exception:
        return None


def download(url: str, dest: str, progress=lambda done, total: None, sha256: str = "") -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "MasterPickMonitor"})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            progress(done, total)
    if sha256 and h.hexdigest().lower() != sha256.lower():
        os.remove(dest)
        raise ValueError("Sai mã SHA-256 — file tải về bị lỗi hoặc bị thay đổi")


def bat_content(new_exe: str, target_exe: str, pid: int) -> str:
    return (
        "@echo off\r\n"
        "setlocal\r\n"
        f'set "NEW={new_exe}"\r\nset "TARGET={target_exe}"\r\nset /a TRIES=0\r\n'
        ":wait\r\n"
        f'tasklist /FI "PID eq {pid}" 2>NUL | find "{pid}" >NUL\r\n'
        "if not errorlevel 1 ( timeout /t 1 /nobreak >NUL & goto wait )\r\n"
        ":move\r\n"
        'move /Y "%NEW%" "%TARGET%" >NUL 2>&1\r\n'
        "if errorlevel 1 ( set /a TRIES+=1 & if %TRIES% LSS 20 ( timeout /t 1 /nobreak >NUL & goto move ) else exit /b 1 )\r\n"
        'start "" "%TARGET%"\r\n'
        '(goto) 2>NUL & del "%~f0"\r\n'
    )


def apply_update(new_exe: str) -> None:
    """Chỉ dùng khi chạy từ .exe (PyInstaller). Tạo và chạy apply_update.bat rồi thoát app."""
    target = sys.executable
    bat = os.path.join(tempfile.gettempdir(), "mpm_apply_update.bat")
    with open(bat, "w", encoding="utf-8", newline="") as f:
        f.write(bat_content(new_exe, target, os.getpid()))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True)
