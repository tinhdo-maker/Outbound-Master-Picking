"""Chuyển response WMS thành cấu trúc đơn giản. Chỉ đọc đúng các field đã thấy trong response mẫu."""
from __future__ import annotations


def parse_flow_stats(data: dict) -> dict:
    """get_progress_monitoring_stats -> {zone: order_qty} (bỏ dòng is_total)."""
    out: dict[str, int] = {}
    for row in (data or {}).get("area_stat_list") or []:
        zone = row.get("area_name")
        if row.get("is_total") or not zone:
            continue
        out[zone] = out.get(zone, 0) + int(row.get("order_qty") or 0)
    return out


def parse_dyn_page(data: dict, gid: str) -> tuple[list, int]:
    """search_sales_sub_picking_task -> (tasks, total). Mỗi task đếm 1, theo zone_list."""
    tasks = []
    for r in (data or {}).get("list") or []:
        tasks.append({
            "gid": str(gid),
            "zone": str(r.get("zone_list") or "").strip() or "?",
            "cut_off": int(r.get("cut_off_time") or 0),
            "orders": int(r.get("order_qty") or 0),
            "status": r.get("task_status"),
        })
    return tasks, int((data or {}).get("total") or 0)


def parse_cot_table(data: dict) -> dict:
    """cot_backlog_order -> {"HH:MM": {created, completion, pending_pick, picking, time_left}}."""
    out = {}
    for r in (data or {}).get("list") or []:
        k = str(r.get("cut_off_time") or "")[:5]
        if not k:
            continue
        out[k] = {
            "created": int(r.get("created_count") or 0),
            "completion": r.get("completion"),
            "pending_pick": int(r.get("pending_pick_count") or 0),
            "picking": int(r.get("picking_count") or 0),
            "time_left": r.get("time_left") or "",
        }
    return out


def parse_flow_cot(data: dict) -> tuple[int, dict]:
    """search_created_flow_pick_order_detail -> (total, {zone: orders}) theo pre_allocate_loc_results."""
    zones: dict[str, int] = {}
    for r in (data or {}).get("pre_allocate_loc_results") or []:
        z = str(r.get("pre_allocate_loc") or "")
        if not z or z == "None" or z.upper().startswith("OOS"):
            continue
        zones[z] = zones.get(z, 0) + int(r.get("order_num") or 0)
    return int((data or {}).get("total") or 0), zones


def parse_productivity(data: dict) -> tuple[list, int]:
    emails = []
    for r in (data or {}).get("list") or []:
        e = (r.get("staff_email") or "").strip().lower()
        if e:
            emails.append(e)
    return emails, int((data or {}).get("total") or 0)


def parse_activity_ops(data: dict) -> set:
    return {x.get("wms_user_id") for x in (data or {}).get("list") or [] if x.get("wms_user_id")}


def parse_picker_skill(data: dict):
    """search_picker_skill -> {ops, zones, groups} hoặc None. groups = Flow Group + Dynamic Group được gán."""
    rows = (data or {}).get("list") or []
    if not rows:
        return None
    r = rows[0]
    zones: list[str] = []
    for c in r.get("working_zone_detail_list") or []:
        zones += [str(z) for z in c.get("zone_list") or []]
    if not zones:
        zones = [z.strip() for z in str(r.get("zones") or "").split(",") if z.strip()]
    groups = {str(x) for x in r.get("setting_group_id_list") or []}
    groups |= {str(g.get("group_id")) for g in r.get("dynamic_wave_group_list") or [] if g.get("group_id")}
    groups |= {x.strip() for x in str(r.get("dynamic_wave_order_group") or "").split(",") if x.strip()}
    return {"ops": r.get("user_id"), "zones": list(dict.fromkeys(zones)), "groups": groups}
