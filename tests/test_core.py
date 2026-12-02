import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mpm import assign, compute, cot, parsers, settings, updater, wms_api  # noqa: E402
from mpm.mock import MockTransport  # noqa: E402
from mpm.wms_api import Snapshot  # noqa: E402


def vn(h, m, s=0, day=1):
    return datetime(2026, 12, day, h, m, s, tzinfo=cot.VN_TZ)


class CotTests(unittest.TestCase):
    def setUp(self):
        self.s = settings.default_settings("VNN")

    def pick(self, name, now):
        n = cot.nearest(self.s.group(name).cots, now)
        return n[0].time, n[1]

    def test_nearest_per_group(self):
        now = vn(14, 0)
        self.assertEqual(self.pick("Intra", now)[0], "20:00")
        self.assertEqual(self.pick("SDD", now)[0], "14:45")
        self.assertEqual(self.pick("Normal", now)[0], "23:59:59")

    def test_overdue_until_stop_then_skip(self):
        self.assertEqual(self.pick("SDD", vn(15, 0))[0], "14:45")      # đã quá COT nhưng chưa tới giờ ngừng báo (15:15)
        t, dt = self.pick("SDD", vn(15, 20))                           # qua giờ ngừng báo -> COT kế tiếp (10:15 hôm sau)
        self.assertEqual((t, dt.day, dt.hour), ("10:15", 2, 10))

    def test_midnight_crossing(self):
        t, dt = self.pick("Normal", vn(0, 10, day=2))                  # 23:59:59 hôm qua, stop 00:29
        self.assertEqual((t, dt.day), ("23:59:59", 1))
        t, dt = self.pick("Normal", vn(0, 40, day=2))
        self.assertEqual(dt.day, 2)

    def test_per_cot_stop_time(self):
        slots = [settings.CotSlot("03:00", "03:10"), settings.CotSlot("06:00", "07:00")]
        self.assertEqual(cot.nearest(slots, vn(3, 20))[0].time, "06:00")

    def test_key_and_epoch(self):
        self.assertEqual(cot.key_hhmm("23:59:59"), "23:59")
        self.assertEqual(cot.key_hhmm("3:00"), "03:00")
        self.assertEqual(cot.epoch(vn(14, 45)), 1796111100)             # khớp request Flow COT mẫu


class ParserTests(unittest.TestCase):
    def test_flow_stats_skips_total(self):
        d = {"area_stat_list": [{"is_total": 1, "area_name": None, "order_qty": 1422},
                                {"is_total": 0, "area_name": "C1", "order_qty": 392},
                                {"is_total": 0, "area_name": "A1", "order_qty": 176}]}
        self.assertEqual(parsers.parse_flow_stats(d), {"C1": 392, "A1": 176})

    def test_dyn_page(self):
        d = {"total": 8, "list": [{"zone_list": "A2", "cut_off_time": 1796144399, "order_qty": 8, "task_status": 0}]}
        tasks, total = parsers.parse_dyn_page(d, 5080)
        self.assertEqual((total, tasks[0]["zone"], tasks[0]["gid"]), (8, "A2", "5080"))

    def test_cot_table_key(self):
        d = {"list": [{"cut_off_time": "14:45", "created_count": 615, "completion": 0.4047}]}
        self.assertEqual(parsers.parse_cot_table(d)["14:45"]["created"], 615)

    def test_flow_cot_total_and_zones(self):
        d = {"total": 289, "pre_allocate_loc_results": [
            {"pre_allocate_loc": "FA", "order_num": 73}, {"pre_allocate_loc": "None", "order_num": 23},
            {"pre_allocate_loc": "OOS in WHS", "order_num": 5}]}
        self.assertEqual(parsers.parse_flow_cot(d), (289, {"FA": 73}))

    def test_picker_skill(self):
        d = {"list": [{"user_id": 486680, "zones": "C1", "setting_group_id_list": ["VNNFPOG0068"],
                       "dynamic_wave_group_list": [{"group_id": 5080}], "dynamic_wave_order_group": "5080,5081",
                       "working_zone_detail_list": [{"cluster_name": "c", "zone_list": ["C1"]}]}]}
        p = parsers.parse_picker_skill(d)
        self.assertEqual(p["zones"], ["C1"])
        self.assertEqual(p["groups"], {"VNNFPOG0068", "5080", "5081"})


def make_group(**kw):
    base = dict(name="G", flow_ids=["F1"], dyn_ids=["1"], thr_flow=20, thr_dyn=1)
    base.update(kw)
    return settings.Group(**base)


class ComputeTests(unittest.TestCase):
    def snap(self):
        s = Snapshot()
        s.flow = {"F1": {"A1": 100, "A2": 10, "B1": 400}}
        s.dyn = [{"gid": "1", "zone": "A1", "cut_off": 0, "orders": 5, "status": 0}] * 6 + \
                [{"gid": "1", "zone": "B1", "cut_off": 0, "orders": 5, "status": 0}] * 2
        s.pickers = [{"email": "a@x", "zones": ["A1"], "groups": {"F1"}}, {"email": "b@x", "zones": ["A1"], "groups": {"F1"}},
                     {"email": "c@x", "zones": ["A2", "B3"], "groups": {"F1"}}, {"email": "d@x", "zones": ["A2"], "groups": {"OTHER"}}]
        return s

    def test_status_score_order_and_fractional_pickers(self):
        st = settings.Settings(groups=[make_group()])
        rows = {r.zone: r for r in compute.zone_rows(st, st.groups[0], self.snap())}
        self.assertAlmostEqual(rows["A2"].pickers, 0.5)                 # picker gán 2 zone tính 1/2; picker nhóm khác bị loại
        self.assertEqual(rows["A1"].pickers, 2)
        self.assertEqual(rows["A1"].status, "green")                    # Flow/Picker=50>=20 và Dyn/Picker=3>=1
        self.assertEqual(rows["A2"].status, "red")                      # Flow/Picker=20>=20 nhưng Dyn/Picker=0<1
        self.assertEqual(rows["B1"].status, "green")
        self.assertTrue(rows["B1"].no_picker)

    def test_overstaffed_is_red_and_first(self):
        st = settings.Settings(groups=[make_group(thr_flow=100, thr_dyn=5)])
        rows = compute.zone_rows(st, st.groups[0], self.snap())
        self.assertEqual(rows[0].status, "red")
        self.assertEqual(rows[-1].zone, "B1")                           # chưa có picker -> cuối bảng, không đỏ
        self.assertEqual(rows[-1].status, "green")
        scores = [r.score for r in rows]
        self.assertEqual(scores, sorted(scores))

    def test_threshold_zero_disables_and_missing_kind_ignored(self):
        st = settings.Settings(groups=[make_group(dyn_ids=[], thr_flow=0)])
        rows = compute.zone_rows(st, st.groups[0], self.snap())
        self.assertTrue(all(r.status == "green" for r in rows))

    def test_total_unions_without_double_count(self):
        a, b = make_group(name="A"), make_group(name="B")               # cùng rule -> Total không nhân đôi
        t = settings.Group(name="Total", total=True)
        st = settings.Settings(groups=[t, a, b])
        rows = {r.zone: r for r in compute.zone_rows(st, t, self.snap())}
        self.assertEqual(rows["A1"].flow, 100)
        self.assertEqual(rows["A1"].dyn, 6)

    def test_top_zones_uses_flow_weight(self):
        st = settings.Settings(groups=[make_group(cots=[settings.CotSlot("14:45")])])
        s = self.snap()
        now = vn(14, 0)
        e = cot.epoch(vn(14, 45))
        s.dyn = [{"gid": "1", "zone": "X", "cut_off": e, "orders": 1, "status": 0}] * 3
        s.cot_detail = {"G": {"slot": "14:45", "flow_total": 100, "flow_zones": {"Y": 100, "Z": 10}}}
        ci = compute.cot_info(st, st.groups[0], s, now)
        top, zones = compute.top_zones(st, st.groups[0], s, ci)
        self.assertEqual([t[0] for t in top], ["Y", "X", "Z"])          # Y: 100/20=5 > X: 3 > Z: 0.5
        self.assertEqual(ci.flow_total, 100)


class DiagTests(unittest.TestCase):
    def test_group_diag_counts_per_rule(self):
        st = settings.Settings(groups=[make_group(flow_ids=["F1", "F9"], dyn_ids=["1", "2"])])
        snap = Snapshot()
        snap.flow = {"F1": {"A1": 5, "A2": 7}, "F9": {}}
        snap.dyn = [{"gid": "1", "zone": "A1", "cut_off": 0, "orders": 1, "status": 0}] * 3
        d = compute.group_diag(st, st.groups[0], snap)
        self.assertEqual(d, ["Flow F1: 12 đơn", "Flow F9: 0 đơn", "Dynamics 1: 3 task", "Dynamics 2: 0 task"])


class AssignTests(unittest.TestCase):
    def test_bits(self):
        self.assertEqual((assign.compute_bits("both"), assign.compute_bits("dynamic"), assign.compute_bits("flow")), (61, 37, 28))

    def test_payload_fields_per_type(self):
        both = assign.build_payload(["A1"], "both", [1], ["F"], ["50021"], [9])
        self.assertIn("zone_id_list", both)
        self.assertIn("flow_pick_working_zone_list", both)
        self.assertIn("dynamic_wave_order_group_id_list", both)
        flow = assign.build_payload(["A1"], "flow", [1], ["F"], [], [9])
        self.assertNotIn("zone_id_list", flow)
        self.assertNotIn("dynamic_wave_order_group_id_list", flow)
        self.assertEqual(flow["zone_hard_restrict"], 0)
        dyn = assign.build_payload(["A1"], "dynamic", [1], ["F"], [], [9])
        self.assertNotIn("flow_pick_order_group_id_list", dyn)

    def test_parse_inputs(self):
        raw = "624416, abc@x.com\n624417;ABC@x.com  789"
        self.assertEqual(assign.parse_ops_ids(raw), [624416])           # tách theo , và xuống dòng như spec
        self.assertEqual(assign.parse_emails(raw), ["abc@x.com"])

    def test_service_end_to_end_with_mock(self):
        st = settings.default_settings("VNN")
        tr = MockTransport(st)
        logs = []
        svc = assign.AssignService(tr, lambda lvl, msg: logs.append((lvl, msg)), sleep=lambda s: None)
        g = st.group("Intra")
        email = tr.skill["100001"]["email"]
        res = svc.run(["A1", "A2"], "both", g, f"100000\n{email}\n999999")
        self.assertTrue(res.sent)
        self.assertEqual(res.ok, 2)
        self.assertEqual(res.not_found, [999999])
        self.assertFalse(res.mismatched)

    def test_verify_detects_mismatch(self):
        s = {"flow_pick_order_group_id_list": [], "flow_pick_working_zone_list": [], "dynamic_wave_order_group_list": [{"group_id": 1}],
             "channel_id_list": ["50021"], "zone_id_list": ["A1"]}
        d = assign.diff_staff(s, ["A1"], "both", [1], ["F1"], ["50021"])
        self.assertTrue(any("Flow Pick Group" in x for x in d))
        self.assertTrue(any("Working Zone" in x for x in d))


class UpdaterTests(unittest.TestCase):
    def test_numeric_version_compare(self):
        self.assertTrue(updater.is_newer("1.10.0", "1.9.0"))            # so theo số, không theo chuỗi
        self.assertFalse(updater.is_newer("1.0.0", "1.0.0"))
        self.assertTrue(updater.is_newer("v1.0.1", "1.0"))
        self.assertFalse(updater.is_newer("0.9.9", "1.0.0"))

    def test_bat(self):
        b = updater.bat_content(r"C:\t\new.exe", r"C:\app\MasterPickMonitor.exe", 4242)
        for part in ("4242", r"C:\t\new.exe", r"C:\app\MasterPickMonitor.exe", "move /Y", 'start ""'):
            self.assertIn(part, b)


class SettingsTests(unittest.TestCase):
    def test_roundtrip_and_other_kho_empty_ids(self):
        s = settings.default_settings("VNN")
        s2 = settings.from_dict(settings.to_dict(s))
        self.assertEqual([g.name for g in s2.groups], ["Total", "SDD", "Intra", "Normal"])
        self.assertEqual([c.time for c in s2.group("Intra").cots], ["03:00", "06:00", "20:00", "23:50"])
        self.assertEqual([c.time for c in s2.group("Normal").cots], ["23:59:59"])
        other = settings.default_settings("HCM1")
        self.assertEqual(other.group("Intra").dyn_ids, [])

    def test_default_stop_is_cot_plus_30(self):
        self.assertEqual(settings.CotSlot("23:50").stop, "00:20")


class EndToEndTests(unittest.TestCase):
    def test_snapshot_and_views_with_mock(self):
        st = settings.default_settings("VNN")
        st.general.user_email = "me@example.com"
        tr = MockTransport(st)
        now = cot.now_vn()
        snap = wms_api.fetch_snapshot(tr, st, now, {})
        self.assertTrue(snap.flow and snap.dyn and snap.pickers)
        views = compute.build_views(st, snap, now)
        self.assertEqual([v.name for v in views], ["Total", "SDD", "Intra", "Normal"])
        for v in views:
            self.assertTrue(v.rows, v.name)
            self.assertIsNotNone(v.cot, v.name)
        total = views[0]
        self.assertEqual(total.cot.source, min((v for v in views[1:]), key=lambda v: v.cot.cot_dt).name)
        calls_first = tr.calls
        wms_api.fetch_snapshot(tr, st, now, {})                          # picker cache chưa dùng vì dict mới; kiểm tra số request hợp lý
        self.assertLess(calls_first, 200)

    def test_picker_cache_limits_lookups(self):
        st = settings.default_settings("VNN")
        st.general.user_email = "me@example.com"
        st.general.picker_lookup_batch = 5
        tr = MockTransport(st)
        cache = {}
        snap = wms_api.fetch_snapshot(tr, st, cot.now_vn(), cache)
        self.assertEqual(len(cache), 5)
        self.assertTrue(any("chưa tra zone" in w for w in snap.warnings))

    def test_missing_cot_row_shows_zero(self):                           # Intra 23:50 chưa có dòng trong bảng COT
        st = settings.default_settings("VNN")
        g = st.group("Intra")
        g.cots = [settings.CotSlot("23:50")]
        ci = compute.cot_info(st, g, Snapshot(), vn(22, 0))
        self.assertEqual((ci.time, ci.pending), ("23:50", 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
