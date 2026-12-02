"""Tính dữ liệu hiển thị: ô zone (xanh/đỏ, risk), nhãn COT, top 5 zone của COT."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from . import cot as cotlib
from .settings import Group, Settings


@dataclass
class ZoneRow:
    zone: str
    flow: int
    dyn: int
    pickers: float
    people: list          # [(email, weight)]
    score: float          # (flow/W + dyn) / picker; thấp = nguy hiểm; inf nếu chưa có picker
    status: str           # "red" | "green"
    no_picker: bool
    in_top: bool = False


@dataclass
class CotInfo:
    time: str
    cot_dt: object
    overdue: bool
    minutes_left: float
    urgent: bool
    pending: int
    completion: float | None
    flow_total: int | None
    source: str           # nhóm cung cấp mốc COT (khác tên nhóm khi xem Total)


@dataclass
class GroupView:
    name: str
    color: str
    rows: list = field(default_factory=list)
    cot: CotInfo | None = None
    top: list = field(default_factory=list)       # [(zone, flow_orders, dyn_tasks)]
    cot_zones: set = field(default_factory=set)


def ids_for(settings: Settings, g: Group) -> tuple[list, list]:
    if g.total:
        flow = list(dict.fromkeys(str(i) for x in settings.groups if not x.total for i in x.flow_ids))
        dyn = list(dict.fromkeys(str(i) for x in settings.groups if not x.total for i in x.dyn_ids))
        return flow, dyn
    return [str(i) for i in g.flow_ids], [str(i) for i in g.dyn_ids]


def group_diag(settings: Settings, g: Group, snap) -> list:
    """Mỗi rule của nhóm trả về bao nhiêu (để biết ID group trong Setting có đúng/còn dữ liệu không)."""
    flow_ids, dyn_ids = ids_for(settings, g)
    cnt = defaultdict(int)
    for t in snap.dyn:
        cnt[t["gid"]] += 1
    return [f"Flow {i}: {sum(snap.flow.get(i, {}).values())} đơn" for i in flow_ids] + \
           [f"Dynamics {i}: {cnt.get(i, 0)} task" for i in dyn_ids]


def zone_rows(settings: Settings, g: Group, snap) -> list:
    W = settings.general.flow_weight or 20.0
    flow_ids, dyn_ids = ids_for(settings, g)
    all_ids = set(flow_ids) | set(dyn_ids)
    flow, dyn, people = defaultdict(int), defaultdict(int), defaultdict(list)
    for gid in flow_ids:
        for z, n in snap.flow.get(gid, {}).items():
            flow[z] += n
    dset = set(dyn_ids)
    for t in snap.dyn:
        if t["gid"] in dset:
            dyn[t["zone"]] += 1
    for p in snap.pickers:
        zones = p.get("zones") or []
        if not zones:
            continue
        if not g.total and not (set(p.get("groups") or ()) & all_ids):
            continue
        w = 1.0 / len(zones)
        for z in zones:
            people[z].append((p["email"], w))

    use_flow, use_dyn = bool(flow_ids), bool(dyn_ids)
    rows = []
    for z in set(flow) | set(dyn) | set(people):
        f, d = flow[z], dyn[z]
        pk = sum(w for _, w in people[z])
        if f == 0 and d == 0 and pk == 0:
            continue
        if pk <= 0:
            score, status, nop = float("inf"), "green", True
        else:
            ok_f = (not use_flow) or g.thr_flow <= 0 or f / pk >= g.thr_flow
            ok_d = (not use_dyn) or g.thr_dyn <= 0 or d / pk >= g.thr_dyn
            score, status, nop = (f / W + d) / pk, ("green" if ok_f and ok_d else "red"), False
        rows.append(ZoneRow(z, f, d, pk, sorted(people[z]), score, status, nop))
    rows.sort(key=lambda r: (r.score, r.zone))  # thấp (nguy hiểm) lên trước, chưa có picker xuống cuối
    return rows


def cot_info(settings: Settings, g: Group, snap, now) -> CotInfo | None:
    n = cotlib.nearest(g.cots, now)
    if not n:
        return None
    slot, cot_dt, _ = n
    row = snap.cot_table.get(cotlib.key_hhmm(slot.time), {})
    left = (cot_dt - now).total_seconds() / 60
    det = snap.cot_detail.get(g.name)
    return CotInfo(
        time=slot.time, cot_dt=cot_dt, overdue=left < 0, minutes_left=left,
        urgent=0 <= left <= g.urgent_min, pending=row.get("created", 0), completion=row.get("completion"),
        flow_total=det["flow_total"] if det and det["slot"] == slot.time else None, source=g.name)


def top_zones(settings: Settings, src: Group, snap, ci: CotInfo):
    """Top 5 zone đang tồn nhiều của COT: Flow (đơn) theo pre_allocate_loc + Dynamics (task) có cut_off đúng mốc."""
    W = settings.general.flow_weight or 20.0
    det = snap.cot_detail.get(src.name)
    flow = dict(det["flow_zones"]) if det and det["slot"] == ci.time else {}
    e, dset = cotlib.epoch(ci.cot_dt), set(ids_for(settings, src)[1])
    dyn: dict[str, int] = defaultdict(int)
    for t in snap.dyn:
        if t["gid"] in dset and abs(t["cut_off"] - e) <= 60:
            dyn[t["zone"]] += 1
    zones = set(flow) | set(dyn)
    ranked = sorted(zones, key=lambda z: -(flow.get(z, 0) / W + dyn.get(z, 0)))
    return [(z, flow.get(z, 0), dyn.get(z, 0)) for z in ranked[:5]], zones


def build_views(settings: Settings, snap, now) -> list:
    views, cots = {}, {}
    for g in settings.groups:
        v = GroupView(g.name, g.color, rows=zone_rows(settings, g, snap))
        if not g.total:
            ci = cot_info(settings, g, snap, now)
            if ci:
                v.cot = ci
                cots[g.name] = ci
                v.top, v.cot_zones = top_zones(settings, g, snap, ci)
        views[g.name] = v
    for g in settings.groups:
        if g.total and cots:  # Total lấy mốc COT gần nhất trong các nhóm
            src_name = min(cots, key=lambda n: cots[n].cot_dt)
            v, src = views[g.name], settings.group(src_name)
            c = cots[src_name]
            v.cot = CotInfo(**{**c.__dict__, "urgent": c.urgent})
            v.top, v.cot_zones = views[src_name].top, views[src_name].cot_zones
    for v in views.values():
        top = {z for z, _, _ in v.top}
        for r in v.rows:
            r.in_top = r.zone in top
    return [views[g.name] for g in settings.groups]
