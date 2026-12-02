"""Panel Assign (ẩn/hiện bên phải): gán Zone + Flow Pick + Dynamic Wave cho picker theo Ops ID/Email. Đây là phần DUY NHẤT ghi lên WMS."""
from __future__ import annotations

import html
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QTextEdit, QVBoxLayout, QWidget)

from .. import assign

LOG_COLORS = {"ok": "#2FBF71", "err": "#F0605F", "warn": "#E0A100", "info": ""}


class AssignPanel(QWidget):
    logLine = Signal(str, str)
    finished = Signal()

    def __init__(self, get_transport):
        super().__init__()
        self.get_transport, self.settings, self._busy = get_transport, None, False
        self.setMinimumWidth(290)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        title = QLabel("Assign Picker")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        lay.addWidget(title)
        lay.addWidget(QLabel("Zone (tick nhiều zone)"))
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Lọc zone...")
        self.filter.textChanged.connect(self._apply_filter)
        lay.addWidget(self.filter)
        self.zones = QListWidget()
        self.zones.setMinimumHeight(150)
        lay.addWidget(self.zones, 1)
        lay.addWidget(QLabel("Type đơn"))
        self.type = QComboBox()
        for k, v in assign.TYPES.items():
            self.type.addItem(v, k)
        lay.addWidget(self.type)
        lay.addWidget(QLabel("Wave (nhóm)"))
        self.wave = QComboBox()
        lay.addWidget(self.wave)
        lay.addWidget(QLabel("Ops ID hoặc Email — mỗi dòng 1 mục hoặc cách nhau dấu phẩy (có thể trộn)"))
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("624416\nten@wms-vn-bpo.com")
        self.input.setFixedHeight(90)
        lay.addWidget(self.input)
        self.run_btn = QPushButton("Set rule")
        self.run_btn.setProperty("primary", True)
        self.run_btn.clicked.connect(self._on_run)
        lay.addWidget(self.run_btn)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(140)
        lay.addWidget(self.log, 1)
        self.logLine.connect(self._append)
        self.finished.connect(self._on_finished)

    def set_context(self, settings):
        self.settings = settings
        checked = {self.zones.item(i).text() for i in range(self.zones.count()) if self.zones.item(i).checkState() == Qt.CheckState.Checked}
        self.zones.clear()
        for z in settings.zones:
            it = QListWidgetItem(z)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if z in checked else Qt.CheckState.Unchecked)
            self.zones.addItem(it)
        cur = self.wave.currentText()
        self.wave.clear()
        for g in settings.groups:
            if not g.total:
                self.wave.addItem(g.name)
        i = self.wave.findText(cur)
        if i >= 0:
            self.wave.setCurrentIndex(i)
        self._apply_filter(self.filter.text())

    def _apply_filter(self, text):
        t = text.strip().lower()
        for i in range(self.zones.count()):
            self.zones.item(i).setHidden(bool(t) and t not in self.zones.item(i).text().lower())

    def _selected_zones(self):
        return [self.zones.item(i).text() for i in range(self.zones.count()) if self.zones.item(i).checkState() == Qt.CheckState.Checked]

    def _append(self, level, msg):
        color = LOG_COLORS.get(level, "")
        text = html.escape(msg).replace(" ", "&nbsp;")
        self.log.append(f'<span style="color:{color}">{text}</span>' if color else text)

    def _on_run(self):
        if self._busy or not self.settings:
            return
        tr = self.get_transport()
        if tr is None:
            self._append("err", "Chưa kết nối WMS — đăng nhập và chọn kho trước.")
            return
        group = self.settings.group(self.wave.currentText())
        zones, t, raw = self._selected_zones(), self.type.currentData(), self.input.toPlainText()
        if group is None:
            self._append("err", "Chưa có nhóm (Wave) nào để gán.")
            return
        n = len(assign.parse_ops_ids(raw)) + len(assign.parse_emails(raw))
        msg = (f"Ghi lên WMS cho {n} mục (Ops ID/Email):\n\nZone: {', '.join(zones) or '(chưa chọn)'}\nWave: {group.name}\n"
               f"Type: {assign.TYPES[t]}\n\nTiếp tục?")
        if QMessageBox.question(self, "Xác nhận Set rule", msg) != QMessageBox.StandardButton.Yes:
            return
        self._busy = True
        self.run_btn.setEnabled(False)
        threading.Thread(target=self._work, args=(tr, zones, t, group, raw), daemon=True).start()

    def _work(self, tr, zones, t, group, raw):
        try:
            assign.AssignService(tr, lambda lvl, msg: self.logLine.emit(lvl, msg)).run(zones, t, group, raw)
        except Exception as e:  # noqa: BLE001
            self.logLine.emit("err", f"Lỗi: {e}")
        finally:
            self.finished.emit()

    def _on_finished(self):
        self._busy = False
        self.run_btn.setEnabled(True)
