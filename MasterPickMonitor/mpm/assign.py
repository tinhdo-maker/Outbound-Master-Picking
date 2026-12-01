"""Panel Assign: gán Zone / Flow Pick / Dynamic Wave cho picker theo Ops ID hoặc Email (port từ Assign Picker Pro v2.3.2).
Bản này chưa gồm: tự sửa lỗi Flow Pick qua create_picker_skill và fallback picker ngoài WHS base."""
from __future__ import annotations

import re
import time
import urllib.parse
from dataclasses import dataclass, field

from . import parsers
from .wms_api import APPS

BIT_AREA, BIT_3PL, BIT_FLOW_ZONE, BIT_FLOW_GROUP, BIT_DYN = 1, 4, 8, 16, 32
TYPES = {"both": "Both (Dynamic + Flow)", "dynamic": "Only Dynamic", "flow": "Only Flow"}


def compute_bits(t: str) -> int:
    bits = BIT_3PL
    if t != "flow":
        bits += BIT_AREA + BIT_DYN
    if t != "dynamic":
        bits += BIT_FLOW_ZONE + BIT_FLOW_GROUP
    return bits


def parse_ops_ids(raw: str) -> list:
    out = []
    for x in re.split(r"[\n,]+", raw or ""):
        x = x.strip()
        if x and "@" not in x and x.isdigit():
            out.append(int(x))
    return list(dict.fromkeys(out))


def parse_emails(raw: str) -> list:
    seen, out = set(), []
    for x in re.split(r"[\n,;\s]+", raw or ""):
        x = x.strip()
        if "@" in x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def build_payload(zones, t, dyn_ids, flow_ids, channels, staff_ids) -> dict:
    area = t != "flow"
    p = {
        "checkbox_bit_set": compute_bits(t),
        "zone_hard_restrict": 1 if area else 0, "zone_hard_restrict_apply_urgent": 1 if area else 0,
        "channel_id_list": list(channels or []), "channel_hard_restrict": 0, "channel_hard_restrict_apply_urgent": 0,
        "shop_id_list": [], "shop_hard_restrict": 0, "shop_hard_restrict_apply_urgent": 0,
        "staff_id_list": list(staff_ids),
    }
    if area:
        p.update(zone_id_list=list(zones), cross_zone_level=0, cross_zone_control=0, preferred_area_level=0)
    if t != "dynamic":
        p.update(flow_pick_working_zone_list=list(zones), flow_pick_order_group_id_list=list(flow_ids))
    if t != "flow":
        p["dynamic_wave_order_group_id_list"] = list(dyn_ids)
    return p


def _flat_zones(v) -> set:
    out = set()
    for x in v or []:
        if isinstance(x, dict):
            out |= {str(z) for z in x.get("zone_list") or []}
        else:
            out.add(str(x))
    return out


def diff_staff(s: dict, zones, t, dyn_ids, flow_ids, channels) -> list:
    """So sánh cấu hình thực tế của 1 NV với cấu hình vừa gán (theo tập, không phân biệt thứ tự)."""
    d = []

    def cmp(label, actual, expect):
        if set(actual) != set(expect):
            d.append(f"{label}: thực tế {sorted(actual)} ≠ mong muốn {sorted(expect)}")

    if t != "dynamic":
        cmp("Flow Pick Group", {str(x) for x in s.get("flow_pick_order_group_id_list") or []}, {str(x) for x in flow_ids})
        cmp("Flow Pick Working Zone", _flat_zones(s.get("flow_pick_working_zone_list")), {str(z) for z in zones})
    if t != "flow":
        cmp("Dynamic Wave Group", {str((g or {}).get("group_id", g)) for g in s.get("dynamic_wave_order_group_list") or []},
            {str(x) for x in dyn_ids})
        cmp("Preferred Area", {str(z) for z in s.get("zone_id_list") or []}, {str(z) for z in zones})
    cmp("Preferred 3PL", {str(x) for x in s.get("channel_id_list") or []}, {str(x) for x in channels})
    return d


@dataclass
class AssignResult:
    ok: int = 0
    mismatched: list = field(default_factory=list)
    not_found: list = field(default_factory=list)
    sent: bool = False


class AssignService:
    def __init__(self, transport, log, sleep=time.sleep):
        self.tr, self.log, self.sleep = transport, log, sleep

    def emails_to_ops(self, emails) -> list:
        ids = []
        self.log("info", f"Tra cứu Ops ID cho {len(emails)} Email...")
        for e in emails:
            data = self.tr.get(f"{APPS}/labor/staffrecord/search_staff_activity?staff_email={urllib.parse.quote(e)}&pageno=1&count=20")
            found = parsers.parse_activity_ops(data)
            if len(found) == 1:
                ops = next(iter(found))
                ids.append(ops)
                self.log("ok", f"   {e} → Ops ID {ops}")
            elif found:
                self.log("warn", f"   {e}: nhiều Ops ID khác nhau, bỏ qua")
            else:
                self.log("warn", f"   {e}: không tìm thấy (NV chưa có bản ghi hoạt động) — hãy nhập Ops ID")
        return ids

    def search_staff(self, ids):
        data = self.tr.post(f"{APPS}/process/outbound/pickingrule/search_mass_adjust_staff_picking_rule",
                            {"user_id_list": ids, "select_flow_picker": 0, "pageno": 1, "count": max(len(ids), 20)})
        return (data or {}).get("list") or []

    def run(self, zones, t, group, raw_input) -> AssignResult:
        res = AssignResult()
        dyn, flow, ch = list(group.dyn_ids), list(group.flow_ids), list(group.channel_ids)
        if not zones:
            self.log("err", "Chưa chọn Zone.")
            return res
        if t != "flow" and not dyn or t != "dynamic" and not flow:
            self.log("err", "Nhóm chưa đủ Dynamic/Flow group cho Type này — kiểm tra Setting → Nhóm.")
            return res
        ids = parse_ops_ids(raw_input)
        emails = parse_emails(raw_input)
        if emails:
            ids = list(dict.fromkeys(ids + self.emails_to_ops(emails)))
        if not ids:
            self.log("err", "Chưa có Ops ID hợp lệ.")
            return res
        self.log("info", f"Tra cứu staff_id cho {len(ids)} Ops ID...")
        staff = self.search_staff(ids)
        found = {s.get("user_id") for s in staff}
        res.not_found = [i for i in ids if i not in found]
        for i in res.not_found:
            self.log("warn", f"   Ops ID {i}: không thuộc WHS base hiện tại — bản này chưa hỗ trợ, bỏ qua")
        if not staff:
            return res
        self.tr.post(f"{APPS}/process/outbound/pickingrule/mass_adjust_staff_picking_rule",
                     build_payload(zones, t, dyn, flow, ch, [s["staff_id"] for s in staff]))
        res.sent = True
        self.log("ok", f"Set thành công: Zone={','.join(zones)} · Wave={group.name} · {TYPES[t]} · {len(staff)} NV")
        self.sleep(0.8)
        for s in self.search_staff([s["user_id"] for s in staff]):
            d = diff_staff(s, zones, t, dyn, flow, ch)
            name = s.get("local_staff_name") or s.get("user_id")
            if d:
                res.mismatched.append(s.get("user_id"))
                self.log("err", f"{name} ({s.get('user_id')}): LỆCH")
                for line in d:
                    self.log("err", f"      {line}")
            else:
                res.ok += 1
                self.log("ok", f"{name} ({s.get('user_id')}): khớp đúng")
        if res.mismatched and t != "dynamic":
            self.log("warn", "Flow Pick bị lệch: WMS đôi khi set rỗng dù payload đúng. Bản này chưa tự sửa — gán lại hoặc sửa tay trên WMS.")
        return res
