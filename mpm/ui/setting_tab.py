"""Tab Setting: chung, nhóm (ngưỡng, COT, Wave setting), xuất/nhập file."""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QColorDialog)

from .. import cot as cotlib
from .. import settings as st

THEMES = [("Theo máy", "system"), ("Sáng", "light"), ("Tối", "dark")]


def ids_text(v) -> str:
    return ", ".join(str(x) for x in v)


def parse_ids(t: str) -> list:
    return list(dict.fromkeys(x.strip() for x in t.replace(";", ",").replace("\n", ",").split(",") if x.strip()))


class SyncDialog(QDialog):
    """Chọn Flow Group / Dynamic Group từ danh sách vừa Sync từ WMS."""

    def __init__(self, parent, result: dict, flow_sel: list, dyn_sel: list):
        super().__init__(parent)
        self.setWindowTitle("Chọn group cho nhóm (kết quả Sync từ WMS)")
        self.resize(640, 460)
        lay = QVBoxLayout(self)
        box = QHBoxLayout()
        lay.addLayout(box)
        self.lists = {}
        for key, title, sel in (("flow", "Flow Pick Group", flow_sel), ("dyn", "Dynamic Wave Group", dyn_sel)):
            col = QVBoxLayout()
            col.addWidget(QLabel(title))
            lw = QListWidget()
            names = dict(result.get(key, {}))
            for gid in [str(x) for x in sel if str(x) not in names]:
                names[gid] = "(không có trong kết quả Sync)"
            for gid, name in sorted(names.items(), key=lambda kv: kv[1].lower()):
                it = QListWidgetItem(f"{gid} — {name}")
                it.setData(Qt.ItemDataRole.UserRole, gid)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if gid in [str(x) for x in sel] else Qt.CheckState.Unchecked)
                lw.addItem(it)
            col.addWidget(lw)
            box.addLayout(col)
            self.lists[key] = lw
        ok = QPushButton("Áp dụng cho nhóm")
        ok.setProperty("primary", True)
        ok.clicked.connect(self.accept)
        lay.addWidget(ok)

    def selected(self, key: str) -> list:
        lw = self.lists[key]
        out = []
        for i in range(lw.count()):
            it = lw.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out


class SettingTab(QWidget):
    changed = Signal(object)      # Settings đã lưu
    syncRequested = Signal()

    def __init__(self):
        super().__init__()
        self.s = st.default_settings(None)
        self._cur = -1
        self._loading = False
        self.kho = None
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll, 1)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)

        # ---- chung ----
        gb = QGroupBox("Chung")
        f = QFormLayout(gb)
        f.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.theme = QComboBox()
        for label, _ in THEMES:
            self.theme.addItem(label)
        self.refresh = self._spin(30, 3600)
        self.cooldown = self._spin(5, 600)
        self.weight = QDoubleSpinBox()
        self.weight.setRange(1, 1000)
        self.weight.setDecimals(1)
        self.cache = self._spin(1, 240)
        self.merge = self._spin(0, 59)
        self.email = QLineEdit()
        self.email.setPlaceholderText("email đăng nhập WMS — cần cho dữ liệu Picker")
        self.csrf = QLineEdit()
        self.browser = QLineEdit()
        self.browser.setPlaceholderText(r"tuỳ chọn, ví dụ C:\Program Files\Google\Chrome\Application\chrome.exe")
        self.gap = self._spin(100, 5000)
        f.addRow("Giao diện", self.theme)
        f.addRow("Tự làm mới (giây)", self.refresh)
        f.addRow("Chờ tối thiểu giữa 2 lần Force Refresh (giây)", self.cooldown)
        f.addRow("Hệ số Flow trong risk = (Flow/hệ số + Dynamics)/Picker", self.weight)
        f.addRow("Giữ cache zone gán của picker (phút)", self.cache)
        f.addRow("Gộp cả giờ trước khi giờ hiện tại < X phút (0 = tắt)", self.merge)
        f.addRow("Email đăng nhập WMS", self.email)
        f.addRow("Tên cookie CSRF", self.csrf)
        f.addRow("Đường dẫn Chrome/Edge (để trống = tự tìm)", self.browser)
        f.addRow("Giãn cách tối thiểu giữa 2 request (ms)", self.gap)
        lay.addWidget(gb)

        # ---- nhóm ----
        gg = QGroupBox("Nhóm (thanh bên trái của Picker Manager) và Wave setting")
        row = QHBoxLayout(gg)
        left = QVBoxLayout()
        self.glist = QListWidget()
        self.glist.setFixedWidth(130)
        self.glist.currentRowChanged.connect(self._on_select)
        add, rm = QPushButton("Thêm nhóm"), QPushButton("Xoá nhóm")
        add.clicked.connect(self._add_group)
        rm.clicked.connect(self._del_group)
        left.addWidget(self.glist, 1)
        left.addWidget(add)
        left.addWidget(rm)
        row.addLayout(left)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.g_name = QLineEdit()
        self.g_color = QPushButton("Màu")
        self.g_color.clicked.connect(self._pick_color)
        self._color = "#6CABDD"
        self.g_flow, self.g_dyn, self.g_ch = QLineEdit(), QLineEdit(), QLineEdit()
        self.g_flow.setPlaceholderText("VNNFPOG0068, ...")
        self.g_dyn.setPlaceholderText("2125, 2126, ...")
        self.g_ch.setPlaceholderText("50021, 50057 (Preferred 3PL dùng cho panel Assign)")
        self.t_flow, self.t_dyn = self._dspin(), self._dspin()
        self.urgent = self._spin(1, 720)
        sync = QPushButton("Sync group từ WMS…")
        sync.clicked.connect(self.syncRequested.emit)
        form.addRow("Tên nhóm", self.g_name)
        form.addRow("Màu", self.g_color)
        form.addRow("Flow Pick Group", self.g_flow)
        form.addRow("Dynamic Wave Group", self.g_dyn)
        form.addRow("Preferred 3PL (channel)", self.g_ch)
        form.addRow("", sync)
        form.addRow("Xanh khi Flow/Picker ≥ (0 = tắt)", self.t_flow)
        form.addRow("Xanh khi Dynamics/Picker ≥ (0 = tắt)", self.t_dyn)
        form.addRow("Nhãn COT 'urgent' khi còn dưới (phút)", self.urgent)
        self.cots = QTableWidget(0, 2)
        self.cots.setHorizontalHeaderLabels(["Mốc COT (HH:MM hoặc HH:MM:SS)", "Ngừng báo lúc (HH:MM)"])
        self.cots.horizontalHeader().setStretchLastSection(True)
        self.cots.setMinimumHeight(110)
        cb = QHBoxLayout()
        ca, cr = QPushButton("+ COT"), QPushButton("− COT")
        ca.clicked.connect(lambda: self._add_cot_row("", ""))
        cr.clicked.connect(lambda: self.cots.removeRow(self.cots.currentRow()))
        cb.addWidget(ca)
        cb.addWidget(cr)
        cb.addStretch(1)
        form.addRow("COT của nhóm", self.cots)
        form.addRow("", cb)
        row.addLayout(form, 1)
        lay.addWidget(gg)

        # ---- nút ----
        bar = QHBoxLayout()
        save = QPushButton("Lưu và áp dụng")
        save.setProperty("primary", True)
        save.clicked.connect(self.save)
        exp, imp, rst = QPushButton("Xuất file…"), QPushButton("Nhập file…"), QPushButton("Khôi phục mặc định")
        exp.clicked.connect(self._export)
        imp.clicked.connect(self._import)
        rst.clicked.connect(self._reset)
        for b in (save, exp, imp, rst):
            bar.addWidget(b)
        bar.addStretch(1)
        outer.addLayout(bar)

    @staticmethod
    def _spin(lo, hi):
        s = QSpinBox()
        s.setRange(lo, hi)
        return s

    @staticmethod
    def _dspin():
        s = QDoubleSpinBox()
        s.setRange(0, 100000)
        s.setDecimals(1)
        return s

    # ---- nạp / lưu ----
    def load(self, settings):
        self.s = copy.deepcopy(settings)
        g = self.s.general
        self._loading = True
        self.theme.setCurrentIndex(next((i for i, (_, v) in enumerate(THEMES) if v == g.theme), 0))
        self.refresh.setValue(g.refresh_seconds)
        self.cooldown.setValue(g.force_cooldown_seconds)
        self.weight.setValue(g.flow_weight)
        self.cache.setValue(g.picker_cache_minutes)
        self.merge.setValue(g.merge_prev_hour_minutes)
        self.email.setText(g.user_email)
        self.csrf.setText(g.csrf_cookie)
        self.browser.setText(g.browser_path)
        self.gap.setValue(g.min_gap_ms)
        self._cur = -1
        self.glist.clear()
        for grp in self.s.groups:
            self.glist.addItem(grp.name)
        self._loading = False
        self.glist.setCurrentRow(0)
        self._on_select(0)

    def _fill_group(self, grp):
        self._loading = True
        self.g_name.setText(grp.name)
        self._set_color(grp.color)
        self.g_flow.setText(ids_text(grp.flow_ids))
        self.g_dyn.setText(ids_text(grp.dyn_ids))
        self.g_ch.setText(ids_text(grp.channel_ids))
        self.t_flow.setValue(grp.thr_flow)
        self.t_dyn.setValue(grp.thr_dyn)
        self.urgent.setValue(grp.urgent_min)
        self.cots.setRowCount(0)
        for c in grp.cots:
            self._add_cot_row(c.time, c.stop)
        for w in (self.g_flow, self.g_dyn, self.g_ch, self.cots):
            w.setEnabled(not grp.total)  # Total = tổng các nhóm, không có rule/COT riêng
        self._loading = False

    def _commit_group(self) -> bool:
        if not (0 <= self._cur < len(self.s.groups)):
            return True
        grp = self.s.groups[self._cur]
        name = self.g_name.text().strip()
        if not name or any(g.name == name for i, g in enumerate(self.s.groups) if i != self._cur):
            QMessageBox.warning(self, "Tên nhóm", "Tên nhóm phải khác rỗng và không trùng.")
            return False
        cots = []
        if not grp.total:
            for r in range(self.cots.rowCount()):
                t = (self.cots.item(r, 0).text() if self.cots.item(r, 0) else "").strip()
                sp = (self.cots.item(r, 1).text() if self.cots.item(r, 1) else "").strip()
                try:
                    cotlib.parse_hms(t)
                    if sp:
                        cotlib.parse_hms(sp)
                except Exception:
                    QMessageBox.warning(self, "COT", f"Dòng {r + 1}: giờ không hợp lệ ('{t}' / '{sp}').")
                    return False
                cots.append(st.CotSlot(t, sp))
            grp.flow_ids, grp.dyn_ids = parse_ids(self.g_flow.text()), parse_ids(self.g_dyn.text())
            grp.channel_ids = parse_ids(self.g_ch.text())
            grp.cots = cots
        grp.name, grp.color = name, self._color
        grp.thr_flow, grp.thr_dyn, grp.urgent_min = self.t_flow.value(), self.t_dyn.value(), self.urgent.value()
        self.glist.item(self._cur).setText(name)
        return True

    def _on_select(self, row: int):
        if self._loading or row < 0:
            return
        if self._cur != row and not self._commit_group():
            self._loading = True
            self.glist.setCurrentRow(self._cur)
            self._loading = False
            return
        self._cur = row
        self._fill_group(self.s.groups[row])

    def save(self):
        if not self._commit_group():
            return
        g = self.s.general
        g.theme = THEMES[self.theme.currentIndex()][1]
        g.refresh_seconds, g.force_cooldown_seconds = self.refresh.value(), self.cooldown.value()
        g.flow_weight, g.picker_cache_minutes = self.weight.value(), self.cache.value()
        g.merge_prev_hour_minutes, g.user_email = self.merge.value(), self.email.text().strip()
        g.csrf_cookie, g.min_gap_ms = self.csrf.text().strip() or "csrftoken", self.gap.value()
        g.browser_path = self.browser.text().strip().strip('"')
        self.changed.emit(copy.deepcopy(self.s))

    # ---- thao tác nhóm ----
    def _add_group(self):
        if not self._commit_group():
            return
        n = 1
        while any(g.name == f"Nhóm {n}" for g in self.s.groups):
            n += 1
        used = {g.color for g in self.s.groups}
        color = next((c for c in st.GROUP_COLORS if c not in used), st.GROUP_COLORS[0])
        self.s.groups.append(st.Group(name=f"Nhóm {n}", color=color))
        self.glist.addItem(self.s.groups[-1].name)
        self.glist.setCurrentRow(len(self.s.groups) - 1)

    def _del_group(self):
        i = self.glist.currentRow()
        if i < 0 or self.s.groups[i].total:
            QMessageBox.information(self, "Xoá nhóm", "Không xoá được nhóm Total.")
            return
        self._loading = True
        self.s.groups.pop(i)
        self.glist.takeItem(i)
        self._cur = -1
        self._loading = False
        self.glist.setCurrentRow(0)
        self._on_select(0)

    def _add_cot_row(self, t: str, stop: str):
        r = self.cots.rowCount()
        self.cots.insertRow(r)
        self.cots.setItem(r, 0, QTableWidgetItem(t))
        self.cots.setItem(r, 1, QTableWidgetItem(stop))

    def _set_color(self, color: str):
        self._color = color
        self.g_color.setStyleSheet(f"background: {color}; color: #FFFFFF; border: 1px solid #888; border-radius: 6px; padding: 6px 12px;")
        self.g_color.setText(color)

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self._color), self, "Chọn màu nhóm")
        if c.isValid():
            self._set_color(c.name())

    # ---- sync ----
    def apply_sync(self, result: dict):
        """Gọi từ cửa sổ chính sau khi Sync xong: chọn group cho nhóm đang sửa, cập nhật danh sách zone."""
        if result.get("zones"):
            self.s.zones = result["zones"]
        grp = self.s.groups[self._cur] if 0 <= self._cur < len(self.s.groups) else None
        if not grp or grp.total:
            QMessageBox.information(self, "Sync", "Đã cập nhật danh sách zone. Chọn 1 nhóm (không phải Total) để gán group.")
            return
        d = SyncDialog(self, result, parse_ids(self.g_flow.text()), parse_ids(self.g_dyn.text()))
        if d.exec():
            self.g_flow.setText(ids_text(d.selected("flow")))
            self.g_dyn.setText(ids_text(d.selected("dyn")))

    # ---- file ----
    def _export(self):
        if not self._commit_group():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Xuất cấu hình", "master_pick_monitor_settings.json", "JSON (*.json)")
        if path:
            st.export_settings(self.s, path)

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Nhập cấu hình", "", "JSON (*.json)")
        if path:
            try:
                self.load(st.import_settings(path))
                self.save()
            except Exception as e:
                QMessageBox.warning(self, "Nhập cấu hình", f"File không hợp lệ: {e}")

    def _reset(self):
        if QMessageBox.question(self, "Khôi phục mặc định", "Đưa toàn bộ cài đặt (nhóm, COT, ngưỡng) về mặc định?") == QMessageBox.StandardButton.Yes:
            self.load(st.default_settings(self.kho))
            self.save()
