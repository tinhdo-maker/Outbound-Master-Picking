"""Tính mốc COT: chọn COT sắp tới gần nhất, bỏ COT đã qua giờ ngừng báo."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))  # các kho VN, không có DST


def now_vn() -> datetime:
    return datetime.now(VN_TZ)


def parse_hms(s: str) -> tuple[int, int, int]:
    p = [int(x) for x in s.strip().split(":")]
    p += [0] * (3 - len(p))
    return p[0], p[1], p[2]


def key_hhmm(s: str) -> str:
    h, m, _ = parse_hms(s)
    return f"{h:02d}:{m:02d}"


def occurrence(day: date, t: str) -> datetime:
    h, m, sec = parse_hms(t)
    return datetime(day.year, day.month, day.day, h, m, sec, tzinfo=VN_TZ)


def stop_dt(cot_dt: datetime, t: str, stop: str) -> datetime:
    """Giờ ngừng báo là giờ trong ngày, luôn nằm sau COT (có thể sang hôm sau)."""
    h, m, _ = parse_hms(t)
    sh, sm, _ = parse_hms(stop)
    delta = ((sh * 60 + sm) - (h * 60 + m)) % 1440
    return cot_dt.replace(second=0) + timedelta(minutes=delta)


def nearest(slots: list, now: datetime):
    """Trả (slot, cot_dt, stop_dt) của COT chưa quá giờ ngừng báo và gần nhất; None nếu không có slot."""
    best = None
    for slot in slots:
        cands = []
        for off in (-1, 0, 1):
            c = occurrence(now.date() + timedelta(days=off), slot.time)
            s = stop_dt(c, slot.time, slot.stop)
            if now < s:
                cands.append((c, s))
        if not cands:
            continue
        c, s = min(cands, key=lambda x: x[0])
        if best is None or c < best[1]:
            best = (slot, c, s)
    return best


def epoch(dt: datetime) -> int:
    return int(dt.timestamp())


def fmt_left(minutes: float) -> str:
    sign = "-" if minutes < 0 else ""
    m = int(abs(minutes))
    return f"{sign}{m // 60}h{m % 60:02d}" if m >= 60 else f"{sign}{m}'"
