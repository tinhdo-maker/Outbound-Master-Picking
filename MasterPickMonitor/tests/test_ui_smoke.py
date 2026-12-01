import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import PySide6  # noqa: F401
    REAL_QT = True   # có PySide6 thật: bỏ qua bài test dùng stub (cần QApplication thật để dựng widget)
except ImportError:
    import qt_stub
    qt_stub.install()
    REAL_QT = False

from mpm import compute, cot, settings as st, wms_api  # noqa: E402
from mpm.mock import MockTransport  # noqa: E402


@unittest.skipIf(REAL_QT, "chỉ chạy với PySide6 giả lập")
class UiSmoke(unittest.TestCase):
    def test_import_all_ui_modules(self):
        import mpm.ui.theme, mpm.ui.picker_tab, mpm.ui.setting_tab, mpm.ui.assign_panel, mpm.ui.main_window  # noqa: F401,E401

    def test_theme_qss_both_modes(self):
        from mpm.ui import theme
        for dark in (False, True):
            q = theme.build_qss(dark)
            self.assertIn("ZoneCard", q)
            self.assertNotIn("{c[", q)  # không sót placeholder f-string

    def test_picker_tab_renders_every_group(self):
        from mpm.ui.picker_tab import PickerTab
        s = st.default_settings("VNN")
        s.general.user_email = "x@example.com"
        tr = MockTransport(s)
        now = cot.now_vn()
        snap = wms_api.fetch_snapshot(tr, s, now, {})
        views = compute.build_views(s, snap, now)
        tab = PickerTab()
        tab.set_settings(s)
        tab.set_data(views, snap)
        for v in views:
            tab._select(v.name)
        self.assertEqual(len(tab.cards), len(views[-1].rows))
        tab.update_badges(compute.build_views(s, snap, now))
        tab._show_multi()

    def test_group_button_badge_text(self):
        from mpm.ui.picker_tab import GroupButton
        s = st.default_settings("VNN")
        tr = MockTransport(s)
        now = cot.now_vn()
        snap = wms_api.fetch_snapshot(tr, s, now, {})
        v = [x for x in compute.build_views(s, snap, now) if x.name == "SDD"][0]
        b = GroupButton("SDD", v.color)
        b.set_cot(v.cot)
        self.assertIn("COT", b.badge.text())
        self.assertIn("đơn", b.badge.text())

    def test_setting_tab_roundtrip(self):
        from mpm.ui.setting_tab import SettingTab, ids_text, parse_ids
        self.assertEqual(parse_ids("A, B;C\nA"), ["A", "B", "C"])
        self.assertEqual(ids_text([1, 2]), "1, 2")
        tab = SettingTab()
        tab.load(st.default_settings("VNN"))
        got = []
        tab.changed.connect(got.append)
        tab.save()
        self.assertTrue(got)  # luồng lưu chạy hết, phát tín hiệu changed

    def test_main_window_mock_flow(self):
        from mpm.ui.main_window import MainWindow
        w = MainWindow(mock=True)
        w.busy = False
        w.refresh(forced=False)  # chạy luồng nền thật với MockTransport
        import time
        for _ in range(100):
            if w.snapshot is not None:
                break
            time.sleep(0.05)
        self.assertIsNotNone(w.snapshot)
        w._tick()


if __name__ == "__main__":
    unittest.main(verbosity=2)
