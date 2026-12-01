"""Dữ liệu giả để xem giao diện / chạy test khi chưa đăng nhập WMS (python main.py --mock). Không chứa dữ liệu thật."""
from __future__ import annotations

import random
import re
import urllib.parse
from concurrent.futures import Future

from . import cot as cotlib
from .settings import default_settings
from .wms_api import COT_PATH, PROD_PATH

ZONES = ["A1", "A2", "A3", "B1", "C1", "C3", "D1", "E1", "CF", "LC1"]


class MockSession:
    """Thay WmsSession khi --mock."""

    def __init__(self, settings=None):
        self.transport = MockTransport(settings)

    def connect(self):
        return None

    def status(self):
        return {"connected": True, "logged_in": True, "kho": "MOCK"}

    def status_async(self):
        f = Future()
        f.set_result(self.status())
        return f

    def submit(self, fn):
        f = Future()
        f.set_result(fn())
        return f

    def close(self):
        return None


class MockTransport:
    def __init__(self, settings=None, seed=7):
        self.rnd = random.Random(seed)
        self.settings = settings or default_settings("VNN")
        self.now = cotlib.now_vn()
        self.emails = [f"picker{i:02d}@example.com" for i in range(1, 19)]
        self.skill = {}
        for i, e in enumerate(self.emails):
            zs = self.rnd.sample(ZONES, self.rnd.choice([1, 1, 1, 2, 3]))
            grp = self.rnd.choice([g for g in self.settings.groups if not g.total])
            self.skill[str(100000 + i)] = {"email": e, "zones": zs, "flow": list(map(str, grp.flow_ids)),
                                           "dyn": list(map(str, grp.dyn_ids))}
        self.rules = {}  # trạng thái giả cho panel Assign
        self.gid_cot = {}
        for g in self.settings.groups:
            n = cotlib.nearest(g.cots, self.now) if not g.total else None
            for gid in g.dyn_ids:
                self.gid_cot[str(gid)] = cotlib.epoch(n[1]) if n else 0
        self.calls = 0

    # ---- giao diện Transport ----
    def get(self, path):
        self.calls += 1
        q = urllib.parse.urlparse(path)
        params = urllib.parse.parse_qs(q.query)
        if "get_progress_monitoring_stats" in path:
            return self._flow(params["group_id"][0])
        if "search_staff_activity" in path:
            email = params["staff_email"][0]
            ops = next((k for k, v in self.skill.items() if v["email"] == email), None)
            return {"list": [{"wms_user_id": int(ops)}] if ops else []}
        if "search_dynamic_wave_rule_group_list" in path:
            return {"list": [{"id": i, "group_name": f"Dynamic group {i}"} for g in self.settings.groups for i in g.dyn_ids]}
        if "select_flow_pick_group_id" in path:
            return {"setting_list": [{"group_rule_id": i, "group_rule_name": f"Flow group {i}"} for g in self.settings.groups for i in g.flow_ids]}
        raise KeyError(path)

    def post(self, path, body):
        self.calls += 1
        if "search_sales_sub_picking_task" in path:
            return self._dyn(body)
        if path == COT_PATH:
            return self._cot_table()
        if "search_created_flow_pick_order_detail" in path:
            return self._flow_cot(body)
        if path == PROD_PATH:
            return self._prod(body)
        if "search_picker_skill" in path:
            return self._skill(body["user_id_email"])
        if "search_mass_adjust_staff_picking_rule" in path:
            return {"list": [self._staff(u) for u in body["user_id_list"] if str(u) in self.skill]}
        if path.endswith("/mass_adjust_staff_picking_rule"):
            for sid in body["staff_id_list"]:
                self.rules[sid] = body
            return {}
        if "picking_zone_dropdown" in path:
            return {"picking_zone_list": [{"sector_list": [{"zone_cluster": [{"zone": [{"zone_id": z} for z in ZONES]}]}]}]}
        raise KeyError(path)

    # ---- sinh dữ liệu ----
    def _flow(self, gid):
        r = random.Random(hash(gid) & 0xFFFF)
        rows = [{"is_total": 1, "area_name": None, "order_qty": 0}]
        for z in ZONES:
            rows.append({"is_total": 0, "area_name": z, "order_qty": r.choice([0, 12, 45, 120, 260, 390])})
        return {"area_stat_list": rows}

    def _dyn(self, body):
        gid = str(body["dynamic_wave_order_group_id_list"][0])
        r = random.Random(int(gid) if gid.isdigit() else 1)
        base = self.gid_cot.get(gid) or cotlib.epoch(self.now)
        tasks = []
        for i in range(r.randint(8, 26)):
            cut = base if r.random() < 0.7 else base + 3 * 3600
            if i == 0:
                cut = base - 86400  # task cũ còn tồn
            tasks.append({"zone_list": r.choice(ZONES), "cut_off_time": cut, "order_qty": r.randint(3, 12), "task_status": 0})
        page, size = body["pageno"], body["count"]
        return {"total": len(tasks), "list": tasks[(page - 1) * size: page * size]}

    def _cot_table(self):
        keys = {cotlib.key_hhmm(s.time) for g in self.settings.groups for s in g.cots}
        return {"list": [{"cut_off_time": k, "created_count": self.rnd.randint(40, 900),
                          "completion": round(self.rnd.random(), 4), "pending_pick_count": 30, "picking_count": 8,
                          "time_left": "01:10"} for k in sorted(keys) if k != "23:50"]}  # 23:50 chưa có đơn -> chưa hiện

    def _flow_cot(self, body):
        r = random.Random(body["start_cut_off_time"])
        zones = r.sample(ZONES, 6)
        res = [{"pre_allocate_loc": z, "order_num": r.randint(5, 80)} for z in zones] + [{"pre_allocate_loc": "None", "order_num": 3}]
        return {"total": sum(x["order_num"] for x in res), "pre_allocate_loc_results": res}

    def _prod(self, body):
        page, size = body["pageno"], body["count"]
        rows = [{"staff_email": e} for e in self.emails]
        return {"total": len(rows), "list": rows[(page - 1) * size: page * size]}

    def _skill(self, ops):
        s = self.skill.get(str(ops))
        if not s:
            return {"list": []}
        return {"list": [{"user_id": int(ops), "zones": ",".join(s["zones"]), "setting_group_id_list": s["flow"],
                          "dynamic_wave_group_list": [{"group_id": int(i)} for i in s["dyn"]],
                          "working_zone_detail_list": [{"cluster_name": "c", "zone_list": s["zones"]}]}]}

    def _staff(self, uid):
        rule = self.rules.get(int(uid))
        s = {"staff_id": int(uid), "user_id": int(uid), "local_staff_name": f"NV {uid}", "flow_pick_order_group_id_list": [],
             "flow_pick_working_zone_list": [], "dynamic_wave_order_group_list": [], "channel_id_list": [], "zone_id_list": []}
        if rule:
            s["flow_pick_order_group_id_list"] = rule.get("flow_pick_order_group_id_list", [])
            s["flow_pick_working_zone_list"] = [{"cluster_name": "c", "zone_list": rule.get("flow_pick_working_zone_list", [])}]
            s["dynamic_wave_order_group_list"] = [{"group_id": g} for g in rule.get("dynamic_wave_order_group_id_list", [])]
            s["channel_id_list"] = rule.get("channel_id_list", [])
            s["zone_id_list"] = rule.get("zone_id_list", [])
        return s
