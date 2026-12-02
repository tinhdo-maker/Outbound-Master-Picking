"""Cửa sổ chính: thanh trên (đăng nhập, trạng thái, làm mới), tab Picker Manager / Setting, panel Assign ẩn/hiện bên phải."""
from __future__ import annotations

import copy
import os
import random
import re
import sys
import tempfile
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QProgressDialog,
                               QPushButton, QSplitter, QTabWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, VERSION, compute, cot as cotlib, paths, settings as st, updater, wms_api
from ..mock import MockSession
from ..transport import PageTransport, RateLimited, WmsSession
from . import theme
from .assign_panel import AssignPanel
from .picker_tab import PickerTab
from .setting_tab import SettingTab


class MainWindow(QMainWindow):
    statusReady = Signal(object)
    refreshDone = Signal(object)
    refreshFailed = Signal(str, bool)
    progressMsg = Signal(str)
    syncDone = Signal(object)
    updateFound = Signal(object)
    dlProgress = Signal(int, int)
    dlDone = Signal(object)
    infoMsg = Signal(str)
    loginDone = Signal()

    def __init__(self, mock: bool = False):
        super().__init__()
        self.mock, self.kho = mock, None
        self.settings = st.default_settings("VNN") if mock else st.load_settings(None)
        if mock:
            self.settings.general.user_email = "mock@example.com"
        g = self.settings.general
        if mock:
            self.session = MockSession(self.settings)
            self.transport = self.session.transport
        else:
            self.session = WmsSession(paths.profile_dir(), g.csrf_cookie, g.min_gap_ms, g.jitter_ms, g.browser_path)
            self.transport = PageTransport(self.session)
        self.snapshot, self.picker_cache = None, {}
        self.logged_in, self.busy, self._status_inflight = False, False, False
        self.last_refresh, self.next_refresh, self.blocked_until, self.last_forced = 0.0, 0.0, 0.0, 0.0
        self.dark = False

        self.setWindowTitle(f"{APP_NAME} v{VERSION}" + (" [DỮ LIỆU GIẢ]" if mock else ""))
        self.setWindowIcon(QIcon(paths.resource_path("assets/icon.png")))
        scr = QApplication.primaryScreen()
        if scr:
            geo = scr.availableGeometry()
            self.resize(int(geo.width() * 0.94), int(geo.height() * 0.92))
        else:
            self.resize(1180, 700)
        self.setMinimumSize(820, 480)
        self._build_ui()
        self._wire()
        self._apply_settings_to_ui()
        self.on_status({"connected": mock, "logged_in": mock, "kho": "MOCK" if mock else None})

        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self._tick)
        self.tick_timer.start(1000)
        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self._poll_status)
        self.status_timer.start(2000)
        if mock:
            QTimer.singleShot(300, lambda: self.refresh(forced=False))  # xem thử giao diện bằng dữ liệu giả
        else:
            threading.Thread(target=lambda: self.updateFound.emit(updater.check_update()), daemon=True).start()

    # ---------- dựng giao diện ----------
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("TopBar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 8, 12, 8)
        self.login_btn = QPushButton("Đăng nhập WMS")
        self.login_btn.setProperty("primary", True)
        self.dot = QLabel("●")
        self.status_lbl = QLabel("Chưa kết nối Chrome WMS")
        self.update_lbl = QLabel("")
        self.refresh_btn = QPushButton("Làm mới")
        self.refresh_btn.setToolTip("Force refresh dữ liệu từ WMS")
        self.assign_btn = QPushButton("Assign ▸")
        for w in (self.login_btn, self.dot, self.status_lbl):
            h.addWidget(w)
        h.addStretch(1)
        for w in (self.update_lbl, self.refresh_btn, self.assign_btn):
            h.addWidget(w)
        v.addWidget(bar)
        self.banner = QLabel("")
        self.banner.setObjectName("Banner")
        self.banner.setWordWrap(True)
        self.banner.hide()
        v.addWidget(self.banner)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.tabs = QTabWidget()
        self.picker_tab, self.setting_tab = PickerTab(), SettingTab()
        self.tabs.addTab(self.picker_tab, "Picker Manager")
        self.tabs.addTab(self.setting_tab, "Setting")
        self.assign_panel = AssignPanel(lambda: self.transport if self.logged_in else None)
        self.splitter.addWidget(self.tabs)
        self.splitter.addWidget(self.assign_panel)
        self.splitter.setStretchFactor(0, 1)
        self.assign_panel.hide()
        v.addWidget(self.splitter, 1)

    def _wire(self):
        self.login_btn.clicked.connect(self._login)
        self.refresh_btn.clicked.connect(lambda: self.refresh(forced=True))
        self.assign_btn.clicked.connect(self._toggle_assign)
        self.statusReady.connect(self.on_status)
        self.refreshDone.connect(self.on_refresh_done)
        self.refreshFailed.connect(self.on_refresh_failed)
        self.progressMsg.connect(self._set_progress)
        self.setting_tab.changed.connect(self.on_settings_changed)
        self.setting_tab.syncRequested.connect(self._sync)
        self.syncDone.connect(self._on_sync_done)
        self.updateFound.connect(self._on_update)
        self.dlProgress.connect(self._on_dl_progress)
        self.dlDone.connect(self._on_dl_done)
        self.infoMsg.connect(self._warn)
        self.loginDone.connect(self._enable_login)

    def _apply_settings_to_ui(self):
        self.dark = theme.apply_theme(QApplication.instance(), self.settings.general.theme)
        self.picker_tab.set_settings(self.settings)
        self.setting_tab.kho = self.kho
        self.setting_tab.load(self.settings)
        self.assign_panel.set_context(self.settings)
        if not self.mock:
            g = self.settings.general
            self.session.csrf_cookie, self.session.min_gap, self.session.jitter = g.csrf_cookie, g.min_gap_ms / 1000, g.jitter_ms / 1000
            self.session.browser_path = g.browser_path

    # Slot của tín hiệu phát từ thread nền phải là method của QObject (để Qt chuyển về thread giao diện)
    def _set_progress(self, m):
        self.refresh_btn.setText(f"Đang lấy: {m}")

    def _warn(self, m):
        QMessageBox.warning(self, APP_NAME, m)

    def _enable_login(self):
        self.login_btn.setEnabled(True)

    def _toggle_assign(self):
        show = not self.assign_panel.isVisible()
        self.assign_panel.setVisible(show)
        self.assign_btn.setText("Assign ◂" if show else "Assign ▸")
        if show:
            self.splitter.setSizes([max(400, self.width() - 340), 340])

    # ---------- đăng nhập / trạng thái ----------
    def _login(self):
        if self.mock:
            return
        self.login_btn.setEnabled(False)
        self.status_lbl.setText("Đang mở Chrome...")

        def job():
            try:
                self.session.connect()
            except Exception as e:  # noqa: BLE001
                self.infoMsg.emit(f"Không mở được Chrome WMS: {e}")
            finally:
                self.loginDone.emit()

        threading.Thread(target=job, daemon=True).start()

    def _poll_status(self):
        if self._status_inflight or self.mock:
            return
        self._status_inflight = True
        fut = self.session.status_async()

        def done(f):
            self._status_inflight = False
            try:
                self.statusReady.emit(f.result())
            except Exception:
                self.statusReady.emit({"connected": False, "logged_in": False, "kho": None})

        fut.add_done_callback(done)

    def on_status(self, s: dict):
        self.logged_in = bool(s.get("logged_in"))
        color = "#2FBF71" if self.logged_in else ("#E0A100" if s.get("connected") else "#8FA6C8")
        self.dot.setStyleSheet(f"color: {color}; background: transparent;")
        if self.logged_in:
            self.status_lbl.setText(f"Đã kết nối · Kho: {s.get('kho')}")
            if s.get("kho") != self.kho:
                self._on_kho(s.get("kho"))
        elif s.get("connected"):
            self.status_lbl.setText("Đã mở Chrome — hãy đăng nhập WMS và chọn kho")
        else:
            self.status_lbl.setText("Chưa kết nối Chrome WMS")
        self.refresh_btn.setEnabled(self.logged_in and not self.busy)

    def _on_kho(self, kho):
        """Mỗi kho 1 file cài đặt; kho mới lần đầu thì mượn phần Chung của cài đặt hiện tại (email, theme...)."""
        self.kho = kho
        if self.mock:
            return
        is_new = not paths.settings_path(kho).exists()
        new = st.load_settings(kho)
        if is_new:
            new.general = copy.deepcopy(self.settings.general)
            st.save_settings(new, kho)
        self.settings = new
        self.snapshot, self.picker_cache = None, {}
        self._apply_settings_to_ui()
        self.refresh(forced=False)

    # ---------- làm mới ----------
    def refresh(self, forced: bool = False):
        if self.busy or not self.logged_in:
            return
        now = time.time()
        if now < self.blocked_until:
            self._show_banner(f"Đang tạm dừng sau lỗi chặn của WMS, thử lại sau {int(self.blocked_until - now)} giây.")
            return
        cd = self.settings.general.force_cooldown_seconds
        if forced and now - self.last_forced < cd:
            self._show_banner(f"Vừa làm mới xong, đợi thêm {int(cd - (now - self.last_forced))} giây để tránh gọi dồn dập.", error=False)
            return
        if forced:
            self.last_forced = now
            self.picker_cache = {k: dict(v, ts=0) for k, v in self.picker_cache.items()}  # Force Refresh: tra lại zone picker
        self.busy = True
        self.refresh_btn.setEnabled(False)
        settings = copy.deepcopy(self.settings)

        def job():
            try:
                snap = wms_api.fetch_snapshot(self.transport, settings, cotlib.now_vn(), self.picker_cache, self.progressMsg.emit)
                self.refreshDone.emit(snap)
            except RateLimited as e:
                self.refreshFailed.emit(str(e), True)
            except Exception as e:  # noqa: BLE001
                self.refreshFailed.emit(str(e), False)

        threading.Thread(target=job, daemon=True).start()

    def _schedule_next(self):
        g = self.settings.general
        self.next_refresh = time.time() + g.refresh_seconds + random.uniform(-g.refresh_jitter_seconds, g.refresh_jitter_seconds)

    def on_refresh_done(self, snap):
        self.busy = False
        self.snapshot, self.last_refresh = snap, time.time()
        self.refresh_btn.setText("Làm mới")
        self.refresh_btn.setEnabled(self.logged_in)
        self._schedule_next()
        self._render()
        if snap.warnings:
            self._show_banner("Lưu ý: " + " · ".join(snap.warnings[:3]) + (f" (+{len(snap.warnings) - 3})" if len(snap.warnings) > 3 else ""), error=False)
        else:
            self.banner.hide()

    def on_refresh_failed(self, msg: str, rate_limited: bool):
        self.busy = False
        self.refresh_btn.setText("Làm mới")
        self.refresh_btn.setEnabled(self.logged_in)
        self._schedule_next()
        if rate_limited:
            self.blocked_until = time.time() + 600  # dừng tự làm mới 10 phút, không tự gọi lại
        self._show_banner(msg + (" — tự làm mới tạm dừng 10 phút." if rate_limited else ""))

    def _render(self):
        if not self.snapshot:
            return
        views = compute.build_views(self.settings, self.snapshot, cotlib.now_vn())
        self.picker_tab.set_settings(self.settings)
        self.picker_tab.set_data(views, self.snapshot)

    def _show_banner(self, text: str, error: bool = True):
        """Lỗi = đỏ; lưu ý (không ảnh hưởng chạy) = vàng."""
        if error:
            bg, fg, bd = ("#3A1719", "#F0605F", "#F0605F") if self.dark else ("#FDE8E8", "#C62828", "#C62828")
        else:
            bg, fg, bd = ("#3A2F10", "#E8C766", "#C9A227") if self.dark else ("#FFF4D6", "#7A5B00", "#C9A227")
        self.banner.setStyleSheet(f"background: {bg}; color: {fg}; border: 1px solid {bd}; border-radius: 6px; padding: 5px 10px;")
        self.banner.setText(text)
        self.banner.show()

    def _tick(self):
        now = time.time()
        if self.snapshot:
            left = max(0, int(self.next_refresh - now))
            self.update_lbl.setText(f"{time.strftime('%H:%M:%S', time.localtime(self.last_refresh))} · sau {left // 60:02d}:{left % 60:02d}")
            self.update_lbl.setToolTip("Giờ lấy dữ liệu gần nhất · thời gian tới lần tự làm mới kế tiếp")
            if int(now) % 15 == 0:
                views = compute.build_views(self.settings, self.snapshot, cotlib.now_vn())
                self.picker_tab.update_badges(views)  # nhãn COT "còn x phút" chạy theo thời gian
        if self.logged_in and not self.busy and self.next_refresh and now >= self.next_refresh and now >= self.blocked_until:
            self.refresh(forced=False)
        if self.logged_in and not self.next_refresh:
            self._schedule_next()

    # ---------- cài đặt ----------
    def on_settings_changed(self, new):
        ids = lambda s: [(g.name, g.flow_ids, g.dyn_ids, [c.time for c in g.cots]) for g in s.groups]  # noqa: E731
        need_fetch = ids(new) != ids(self.settings) or new.general.user_email != self.settings.general.user_email
        self.settings = new
        if not self.mock:
            st.save_settings(new, self.kho)
        self.dark = theme.apply_theme(QApplication.instance(), new.general.theme)
        self.picker_tab.set_settings(new)
        self.assign_panel.set_context(new)
        g = new.general
        if not self.mock:
            self.session.csrf_cookie, self.session.min_gap, self.session.jitter = g.csrf_cookie, g.min_gap_ms / 1000, g.jitter_ms / 1000
            self.session.browser_path = g.browser_path
        self._render()
        if need_fetch and self.logged_in:
            self.refresh(forced=False)

    def _sync(self):
        if not self.logged_in:
            QMessageBox.information(self, "Sync", "Cần đăng nhập WMS trước.")
            return
        whs = (re.match(r"[A-Za-z0-9]+", self.kho or "") or re.match(r"VNN", "VNN")).group(0)

        def job():
            try:
                self.syncDone.emit(wms_api.sync_lists(self.transport, whs))
            except Exception as e:  # noqa: BLE001
                self.syncDone.emit(e)

        threading.Thread(target=job, daemon=True).start()

    def _on_sync_done(self, res):
        if isinstance(res, Exception):
            QMessageBox.warning(self, "Sync", f"Sync thất bại: {res}")
        else:
            self.setting_tab.apply_sync(res)

    # ---------- cập nhật ----------
    def _on_update(self, info):
        if not info:
            return
        text = (f"Đã có phiên bản mới: v{info['version']}\n\nNội dung nâng cấp:\n{info.get('changelog', '')}\n\n"
                "Bạn có muốn cập nhật ngay không?")
        if QMessageBox.question(self, "Phát hiện bản cập nhật mới", text) != QMessageBox.StandardButton.Yes:
            return
        if not getattr(sys, "frozen", False):
            QMessageBox.information(self, "Cập nhật", f"Đang chạy từ mã nguồn — tải thủ công tại:\n{info['download_url']}")
            return
        self.dl = QProgressDialog("Đang tải bản cập nhật...", "Hủy", 0, 100, self)
        self.dl.setCancelButton(None)
        self.dl.setWindowModality(Qt.WindowModality.WindowModal)
        self.dl.setAutoClose(False)
        self.dl.show()
        dest = os.path.join(tempfile.gettempdir(), "MasterPickMonitor_new.exe")

        def job():
            try:
                updater.download(info["download_url"], dest, lambda d, t: self.dlProgress.emit(d, t), info.get("sha256", ""))
                self.dlDone.emit(dest)
            except Exception as e:  # noqa: BLE001
                self.dlDone.emit(e)

        threading.Thread(target=job, daemon=True).start()

    def _on_dl_progress(self, done, total):
        self.dl.setValue(int(done * 100 / total) if total else 0)

    def _on_dl_done(self, res):
        self.dl.close()
        if isinstance(res, Exception):
            QMessageBox.warning(self, "Cập nhật", f"Tải bản cập nhật thất bại: {res}")
            return
        updater.apply_update(res)
        QApplication.quit()

    def closeEvent(self, e):
        try:
            self.session.close()
        finally:
            super().closeEvent(e)
