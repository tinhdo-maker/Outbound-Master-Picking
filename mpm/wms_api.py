"""Gọi API WMS (qua Transport) và gom thành Snapshot. Mỗi chu kỳ: lấy 1 bộ dữ liệu chung, chia nhóm trong app."""
from __future__ import annotations

import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import timedelta

from . import cot as cotlib
from . import parsers
from .settings import Settings
from .transport import RateLimited

APPS = "/api/v2/apps"
COT_PATH = "/mgmt/api/wms_pc/forward_wms_be/api/v2/openapi/mgmt/cot_backlog_order/data_wms__warehouse_operation_whs__outbound_backlog_order__ri"
PROD_PATH = "/mgmt/api/wms_pc/forward_wms_be/api/v2/openapi/mgmt/workspace/pc/data_wms__warehouse_operation_whs__outbound_productivity_info_ri"

_FLOW_COT_BASE = {
    "region": [], "pcot_range_type": [], "shop_id_list": [], "shop_filter_type": 1, "channel_id_list": [],
    "category_id_list": [], "category_filter_type": 1, "sku_id_list": [], "sku_filter_type": 1,
    "order_no_list": [], "order_filter_type": 1, "cut_off_time_period_list": [], "urgent_flag_list": [],
    "order_structure_list": [], "fulfillment_chain_id_list": [], "flow_pick_mode_list": [], "sku_size_list": [],
    "flow_pick_group_id_list": [], "swop_flag_list": [], "pre_allocate_park_list": [], "assigner_list": [],
    "zone_id_list": [], "order_status_list": [], "order_size_list": [], "consumable_id_list": [],
    "consumable_id_filter_type": 1, "outer_consumable_filter_type": 1, "outer_consumable_subject_list": [],
    "outer_consumable_subject_type": 0, "pre_allocate_loc_list": [],
}


@dataclass
class Snapshot:
    ts: float = 0.0
    flow: dict = field(default_factory=dict)        # flow_group_id -> {zone: orders}
    dyn: list = field(default_factory=list)         # tasks: {gid, zone, cut_off, orders, status}
    cot_table: dict = field(default_factory=dict)   # "HH:MM" -> {created, completion, ...}
    cot_detail: dict = field(default_factory=dict)  # group name -> {slot, flow_total, flow_zones}
    pickers: list = field(default_factory=list)     # {email, ops, zones, groups}
    warnings: list = field(default_factory=list)


def flow_stats(tr, gid: str) -> dict:
    q = f"group_id={urllib.parse.quote(str(gid))}&area_dimension_type=1&efficiency_ratio=1"
    return parsers.parse_flow_stats(tr.get(f"{APPS}/process/flowpicking/get_progress_monitoring_stats?{q}"))


def dyn_tasks(tr, gid: str, page_size: int, max_pages: int) -> list:
    out, page, total = [], 1, None
    while page <= max_pages:
        try:
            gid_val = int(gid)
        except ValueError:
            gid_val = gid
        body = {"dynamic_wave_order_group_id_list": [gid_val], "fulfillment_chain_dest_zone_list": [],
                "pageno": page, "count": page_size}
        rows, total = parsers.parse_dyn_page(tr.post(f"{APPS}/process/taskcenter/virtual_pickingtask/search_sales_sub_picking_task", body), gid)
        out += rows
        if not rows or len(out) >= (total or 0):
            break
        page += 1
    return out


def cot_table(tr, day) -> dict:
    return parsers.parse_cot_table(tr.post(COT_PATH, {"data_type": 1, "time_type": 2, "date": day.isoformat()}))


def flow_cot(tr, cot_dt, page_size: int):
    """Đếm đơn Flow của 1 COT: lọc cut_off_time từ 1 phút trước đến 1 phút sau mốc COT."""
    e = cotlib.epoch(cot_dt)
    midnight = cot_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    body = dict(_FLOW_COT_BASE, start_cut_off_time=e - 60, end_cut_off_time=e + 60,
                production_cut_off_time=cotlib.epoch(midnight), pageno=1, count=page_size)
    return parsers.parse_flow_cot(tr.post(f"{APPS}/process/outbound/salesorder/search_created_flow_pick_order_detail", body))


def productivity_emails(tr, start, now, user_email: str) -> list:
    emails, page = [], 1
    to_time = int(now.replace(minute=0, second=0, microsecond=0).timestamp()) + 3599
    while page <= 30:
        body = {"from_time": int(start.timestamp()), "to_time": to_time, "task_type": 40, "dim_type": "individual",
                "query_column": "item_count", "order_by_column_key": "", "order_type": "desc", "staff_email": "",
                "time_interval": 3600, "pageno": page, "count": 20, "user_email": user_email}
        rows, total = parsers.parse_productivity(tr.post(PROD_PATH, body))
        emails += rows
        if not rows or len(emails) >= total:
            break
        page += 1
    return list(dict.fromkeys(emails))


def lookup_picker(tr, email: str):
    """email -> Ops ID (search_staff_activity) -> zone + group (search_picker_skill)."""
    ops = parsers.parse_activity_ops(
        tr.get(f"{APPS}/labor/staffrecord/search_staff_activity?staff_email={urllib.parse.quote(email)}&pageno=1&count=20"))
    if len(ops) != 1:
        return None
    ops_id = next(iter(ops))
    info = parsers.parse_picker_skill(
        tr.post(f"{APPS}/process/outbound/pickerskill/search_picker_skill", {"user_id_email": str(ops_id), "pageno": 1, "count": 20}))
    if info:
        info["ops"] = ops_id
    return info


def sync_lists(tr, whs: str) -> dict:
    """Nút Sync: tên Dynamic Wave Group, Flow Pick Group và danh sách zone (theo spec Assign Picker Pro)."""
    dw = tr.get(f"{APPS}/config/waverule/search_dynamic_wave_rule_group_list?whs_id={urllib.parse.quote(whs)}")
    fp = tr.get(f"{APPS}/process/outbound/flowpicking/select_flow_pick_group_id")
    zd = tr.post(f"{APPS}/process/outbound/pickingrule/picking_zone_dropdown", {"activity_type_list": [2, 6, 12]})
    zones = []
    for park in zd.get("picking_zone_list") or []:
        for sector in park.get("sector_list") or []:
            for cl in sector.get("zone_cluster") or []:
                zones += [z.get("zone_id") for z in cl.get("zone") or [] if z.get("zone_id")]
    return {
        "dyn": {str(i["id"]): i.get("group_name", "") for i in (dw.get("list") or [])},
        "flow": {str(i["group_rule_id"]): i.get("group_rule_name", "") for i in (fp.get("setting_list") or [])},
        "zones": sorted(set(zones)),
    }


def fetch_snapshot(tr, settings: Settings, now, picker_cache: dict, progress=lambda msg: None) -> Snapshot:
    g = settings.general
    snap = Snapshot(ts=time.time())
    real = [x for x in settings.groups if not x.total]

    def safe(label, fn, default):
        try:
            return fn()
        except RateLimited:
            raise
        except Exception as e:  # lỗi 1 phần không làm hỏng cả chu kỳ
            snap.warnings.append(f"{label}: {e}")
            return default

    flow_ids = list(dict.fromkeys(str(i) for x in real for i in x.flow_ids))
    dyn_ids = list(dict.fromkeys(str(i) for x in real for i in x.dyn_ids))
    for i, gid in enumerate(flow_ids, 1):
        progress(f"Flow {i}/{len(flow_ids)}")
        snap.flow[gid] = safe(f"Flow {gid}", lambda gid=gid: flow_stats(tr, gid), {})
    for i, gid in enumerate(dyn_ids, 1):
        progress(f"Dynamics {i}/{len(dyn_ids)}")
        snap.dyn += safe(f"Dynamics {gid}", lambda gid=gid: dyn_tasks(tr, gid, g.dyn_page_size, g.dyn_max_pages), [])

    progress("Bảng COT")
    snap.cot_table = safe("Bảng COT", lambda: cot_table(tr, now.date()), {})

    for grp in real:  # chỉ gọi API COT cho mốc đang báo của mỗi nhóm
        n = cotlib.nearest(grp.cots, now)
        if not n:
            continue
        slot, cot_dt, _ = n
        res = safe(f"COT {grp.name} {slot.time}", lambda cot_dt=cot_dt: flow_cot(tr, cot_dt, g.flow_cot_page_size), None)
        if res:
            snap.cot_detail[grp.name] = {"slot": slot.time, "flow_total": res[0], "flow_zones": res[1]}

    if g.user_email:
        progress("Picker")
        start = now.replace(minute=0, second=0, microsecond=0)
        if g.merge_prev_hour_minutes and now.minute < g.merge_prev_hour_minutes:
            start -= timedelta(hours=1)
        emails = safe("Picker hoạt động", lambda: productivity_emails(tr, start, now, g.user_email), [])
        budget, miss = g.picker_lookup_batch, 0
        ttl = g.picker_cache_minutes * 60
        for email in emails:
            c = picker_cache.get(email)
            if not c or time.time() - c["ts"] > ttl:
                if budget <= 0:
                    if c:  # hết lượt tra: dùng bản cũ
                        snap.pickers.append(dict(c["info"] or {"zones": [], "groups": set()}, email=email))
                    miss += 1
                    continue
                budget -= 1
                info = safe(f"Picker {email}", lambda email=email: lookup_picker(tr, email), None)
                c = picker_cache[email] = {"ts": time.time(), "info": info}
            info = c["info"]
            snap.pickers.append(dict(info or {"zones": [], "groups": set()}, email=email))
        unknown = sum(1 for p in snap.pickers if not p.get("zones"))
        if miss:
            snap.warnings.append(f"{miss} picker chưa tra zone (sẽ tra ở lần làm mới sau)")
        if unknown:
            snap.warnings.append(f"{unknown} picker không tra được zone gán")
    else:
        snap.warnings.append("Chưa có dữ liệu Picker: vào Setting → Chung, nhập Email đăng nhập WMS rồi bấm Lưu và áp dụng")
    return snap
