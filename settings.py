"""Cấu hình app — lưu riêng từng máy, từng kho (JSON). Có xuất/nhập file để chép sang máy khác."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields

from . import paths

# Seed zone lấy từ spec Assign Picker Pro (kho VNN, 15/10/2026). Bấm Sync để cập nhật theo kho thật.
DEFAULT_ZONES = [
    "A1", "A2", "A3", "A4", "B1", "B2", "B3", "C1", "C2", "C3", "CF", "CP", "D1", "E1", "H",
    "LC1", "LC2", "POB", "PP", "PPAQ", "PPHR", "PPHV", "PR", "PT", "R", "S", "SA1", "SA2",
    "SA3", "SC2", "SD1", "SE1", "SIB", "SIV", "SK4", "SMTO", "SOC", "SRP",
]
GROUP_COLORS = ["#6CABDD", "#F28C28", "#8E6BD8", "#14A3B8", "#E0559A", "#C9A227", "#5B7DB1", "#7A8B99"]


def add_minutes(hhmm: str, minutes: int) -> str:
    parts = hhmm.split(":")
    t = (int(parts[0]) * 60 + int(parts[1]) + minutes) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"


@dataclass
class CotSlot:
    time: str = "00:00"      # mốc COT: HH:MM hoặc HH:MM:SS
    stop: str = ""           # giờ ngừng báo (HH:MM); mặc định = COT + 30 phút

    def __post_init__(self):
        if not self.stop:
            self.stop = add_minutes(self.time, 30)


@dataclass
class Group:
    name: str
    color: str = "#6CABDD"
    total: bool = False
    flow_ids: list = field(default_factory=list)     # Flow Pick Order Group (VNNFPOG...)
    dyn_ids: list = field(default_factory=list)      # Dynamic Wave Order Group (số)
    channel_ids: list = field(default_factory=list)  # Preferred 3PL (dùng cho panel Assign)
    thr_flow: float = 20.0   # xanh khi Flow/Picker >= ngưỡng (0 = tắt)
    thr_dyn: float = 1.0     # xanh khi Dynamics/Picker >= ngưỡng (0 = tắt)
    urgent_min: int = 60     # nhãn COT chuyển "urgent" khi còn dưới X phút
    cots: list = field(default_factory=list)         # list[CotSlot]


@dataclass
class General:
    theme: str = "system"            # system | light | dark
    refresh_seconds: int = 300
    refresh_jitter_seconds: int = 30
    force_cooldown_seconds: int = 30
    flow_weight: float = 20.0        # risk = (Flow/flow_weight + Dynamics) / Picker
    picker_cache_minutes: int = 20
    picker_lookup_batch: int = 40    # tối đa số picker tra mới mỗi lần làm mới
    merge_prev_hour_minutes: int = 0  # >0: nếu giờ hiện tại < X phút thì gộp cả giờ trước
    user_email: str = ""             # email đăng nhập WMS (API productivity cần)
    csrf_cookie: str = "csrftoken"
    browser_path: str = ""           # đường dẫn chrome.exe/msedge.exe (tuỳ chọn, để trống = tự tìm)
    min_gap_ms: int = 350
    jitter_ms: int = 250
    dyn_page_size: int = 20
    dyn_max_pages: int = 40
    flow_cot_page_size: int = 20


@dataclass
class Settings:
    general: General = field(default_factory=General)
    groups: list = field(default_factory=list)       # list[Group]
    zones: list = field(default_factory=lambda: list(DEFAULT_ZONES))

    def group(self, name: str):
        return next((g for g in self.groups if g.name == name), None)


def _slots(times):
    return [CotSlot(t) for t in times]


def default_settings(kho: str | None = None) -> Settings:
    vnn = (kho or "").upper().startswith("VNN") or kho is None
    # ID mẫu từ spec Assign Picker Pro (VNN, 14/10/2026) — cần kiểm tra lại bằng nút Sync nếu WMS đã đổi group.
    seeds = {
        "SDD": dict(color="#F28C28", dyn=[4010, 4011, 4012], flow=["VNNFPOG0331"], ch=["50051"], cots=["10:15", "14:45"]),
        "Intra": dict(color="#8E6BD8", dyn=[3806, 3808, 3833], flow=["VNNFPOG0324"], ch=["50021", "50057"],
                      cots=["03:00", "06:00", "20:00", "23:50"]),
        "Normal": dict(color="#14A3B8", dyn=[2125, 2126, 2127, 2480, 3855], flow=["VNNFPOG0068"],
                       ch=["50011", "50021", "50025", "50032", "50039", "50052", "50053", "50057"], cots=["23:59:59"]),
    }
    groups = [Group(name="Total", color="#6CABDD", total=True)]
    for name, s in seeds.items():
        groups.append(Group(
            name=name, color=s["color"],
            flow_ids=list(s["flow"]) if vnn else [], dyn_ids=list(s["dyn"]) if vnn else [],
            channel_ids=list(s["ch"]) if vnn else [], cots=_slots(s["cots"]),
        ))
    return Settings(groups=groups)


def _filter(cls, d: dict) -> dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in d.items() if k in names}


def from_dict(d: dict) -> Settings:
    s = Settings(general=General(**_filter(General, d.get("general", {}))))
    s.zones = list(d.get("zones") or DEFAULT_ZONES)
    for gd in d.get("groups", []):
        gd = dict(gd)
        cots = [CotSlot(**_filter(CotSlot, c)) for c in gd.pop("cots", [])]
        s.groups.append(Group(**_filter(Group, gd), cots=cots))
    if not any(g.total for g in s.groups):
        s.groups.insert(0, Group(name="Total", total=True))
    return s


def to_dict(s: Settings) -> dict:
    return asdict(s)


def load_settings(kho: str | None) -> Settings:
    p = paths.settings_path(kho)
    if p.exists():
        try:
            return from_dict(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    return default_settings(kho)


def save_settings(s: Settings, kho: str | None) -> None:
    paths.settings_path(kho).write_text(json.dumps(to_dict(s), ensure_ascii=False, indent=2), encoding="utf-8")


def export_settings(s: Settings, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(to_dict(s), f, ensure_ascii=False, indent=2)


def import_settings(path: str) -> Settings:
    with open(path, encoding="utf-8") as f:
        return from_dict(json.load(f))
