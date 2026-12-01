"""Tab Picker Manager: thanh nhóm bên trái (nhãn COT), dòng top 5 zone của COT, lưới ô zone."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import cot as cotlib
from . import theme


def fmt_n(x: float) -> str:
    return str(int(x)) if abs(x - round(x)) < 1e-9 else f"{x:.1f}"


class GroupButton(QFrame):
    clicked = Signal(str)

    def __init__(self, name: str, color: str):
        super().__init__()
        self.name, self.color, self._sel = name, color, False
        self.setObjectName("GroupBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(4)
        self.title = QLabel(name)
        self.title.setStyleSheet("font-weight: 700; font-size: 15px;")
        self.badge = QLabel("")
        self.badge.setWordWrap(True)
        lay.addWidget(self.title)
        lay.addWidget(self.badge)
        self.badge.hide()
        self._restyle()

    def _restyle(self):
        if self._sel:
            self.setStyleSheet(f"QFrame#GroupBtn {{ background: {self.color}; border-radius: 8px; }}")
            self.title.setStyleSheet("font-weight: 700; font-size: 15px; color: #FFFFFF; background: transparent;")
        else:
            self.setStyleSheet(f"QFrame#GroupBtn {{ background: transparent; border-left: 6px solid {self.color}; border-radius: 4px; }}")
            self.title.setStyleSheet("font-weight: 700; font-size: 15px; background: transparent;")

    def set_selected(self, sel: bool):
        self._sel = sel
        self._restyle()

    def set_cot(self, ci):
        """Nhãn trắng chữ đỏ: COT sắp tới + số đơn pending; quá COT thì nền đỏ chữ trắng."""
        if ci is None:
            self.badge.hide()
            return
        left = "quá COT" if ci.overdue else f"còn {cotlib.fmt_left(ci.minutes_left)}"
        self.badge.setText(f"COT {ci.time[:5]} · {left} · {ci.pending} đơn")
        if ci.overdue:
            style = "background:#C62828; color:#FFFFFF; border:1px solid #C62828;"
        else:
            style = "background:#FFFFFF; color:#C62828; border:%s solid #C62828;" % ("2px" if ci.urgent else "1px")
        self.badge.setStyleSheet(style + " border-radius: 8px; padding: 2px 8px; font-weight: 600; font-size: 12px;")
        tip = f"Bảng COT: {ci.pending} đơn chưa pick"
        if ci.completion is not None:
            tip += f" · hoàn thành {float(ci.completion) * 100:.0f}%"
        if ci.flow_total is not None:
            tip += f"\nFlow (API COT): {ci.flow_total} đơn"
        if ci.source:
            tip += f"\nNhóm: {ci.source}"
        self.badge.setToolTip(tip)
        self.badge.show()

    def mousePressEvent(self, e):
        self.clicked.emit(self.name)


class PickerListDialog(QDialog):
    def __init__(self, parent, title: str, rows: list, headers=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(460, 340)
        lay = QVBoxLayout(self)
        t = QTableWidget(len(rows), len(rows[0]) if rows else 1)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for i, row in enumerate(rows):
            for j, val in enumerate(row):
                t.setItem(i, j, QTableWidgetItem(str(val)))
        if headers:
            t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setStretchLastSection(True)
        t.resizeColumnsToContents()
        lay.addWidget(t)
        b = QPushButton("Đóng")
        b.clicked.connect(self.accept)
        lay.addWidget(b)


class ZoneCard(QFrame):
    def __init__(self, row, show_people):
        super().__init__()
        self.setObjectName("ZoneCard")
        self.setProperty("status", row.status)
        self.setFixedWidth(210)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(3)
        head = QHBoxLayout()
        name = QLabel(row.zone + ("  ★" if row.in_top else ""))
        name.setStyleSheet("font-size: 17px; font-weight: 700;")
        name.setToolTip("★ = zone nằm trong top 5 của COT đang báo" if row.in_top else "")
        head.addWidget(name)
        head.addStretch(1)
        score = QLabel("—" if row.no_picker else f"risk {row.score:.1f}")
        score.setObjectName("Muted")
        head.addWidget(score)
        lay.addLayout(head)
        lay.addWidget(QLabel(f"Flowpick: {row.flow} đơn"))
        lay.addWidget(QLabel(f"Dynamics: {row.dyn} task"))
        pk = QPushButton(f"Picker: {fmt_n(row.pickers)}")
        pk.setProperty("link", True)
        pk.setCursor(Qt.CursorShape.PointingHandCursor)
        pk.clicked.connect(lambda: show_people(row))
        lay.addWidget(pk, alignment=Qt.AlignmentFlag.AlignLeft)
        if row.no_picker:
            tag = QLabel("Chưa có picker")
            tag.setObjectName("NoPicker")
            lay.addWidget(tag, alignment=Qt.AlignmentFlag.AlignLeft)


class PickerTab(QWidget):
    def __init__(self):
        super().__init__()
        self.views, self.snap, self.settings = [], None, None
        self.selected, self.cards = None, []
        self.buttons: dict[str, GroupButton] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(230)
        self.side_lay = QVBoxLayout(self.sidebar)
        self.side_lay.setContentsMargins(8, 10, 8, 10)
        self.side_lay.setSpacing(8)
        self.side_lay.addStretch(1)
        root.addWidget(self.sidebar)

        right = QVBoxLayout()
        right.setContentsMargins(12, 10, 12, 10)
        root.addLayout(right, 1)
        self.cot_line = QHBoxLayout()
        self.cot_host = QWidget()
        self.cot_host.setLayout(self.cot_line)
        right.addWidget(self.cot_host)
        bar = QHBoxLayout()
        self.only_cot = QCheckBox("Chỉ zone có đơn của COT đang báo")
        self.only_cot.toggled.connect(lambda _: self._render())
        self.multi_btn = QPushButton("Picker gán nhiều zone")
        self.multi_btn.clicked.connect(self._show_multi)
        self.legend = QLabel("")
        self.legend.setObjectName("Muted")
        bar.addWidget(self.only_cot)
        bar.addStretch(1)
        bar.addWidget(self.multi_btn)
        right.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.grid.setSpacing(10)
        self.scroll.setWidget(self.grid_host)
        right.addWidget(self.scroll, 1)
        self.empty = QLabel("Chưa có dữ liệu — đăng nhập WMS, chọn kho rồi bấm Làm mới.")
        self.empty.setObjectName("Muted")
        right.addWidget(self.empty)
        right.addWidget(self.legend)

    # ---- dữ liệu ----
    def set_settings(self, settings):
        self.settings = settings

    def set_data(self, views, snap):
        self.views, self.snap = views, snap
        names = [v.name for v in views]
        if list(self.buttons) != names:  # nhóm đổi (thêm/xoá/đổi tên) -> dựng lại sidebar
            for b in self.buttons.values():
                b.setParent(None)
            self.buttons = {}
            for v in views:
                b = GroupButton(v.name, v.color)
                b.clicked.connect(self._select)
                self.side_lay.insertWidget(self.side_lay.count() - 1, b)
                self.buttons[v.name] = b
            if self.selected not in self.buttons:
                self.selected = names[0] if names else None
        for v in views:
            self.buttons[v.name].color = v.color
            self.buttons[v.name].set_cot(v.cot)
        self._select(self.selected)

    def update_badges(self, views):
        """Chạy mỗi vài giây: cập nhật nhãn COT; chỉ dựng lại lưới khi mốc COT của nhóm đang xem đổi."""
        sig = lambda vs: [(v.name, v.cot.time if v.cot else None, v.cot.overdue if v.cot else None) for v in vs]  # noqa: E731
        changed = sig(views) != sig(self.views)
        self.views = views
        for v in views:
            if v.name in self.buttons:
                self.buttons[v.name].set_cot(v.cot)
        if changed:
            self._render()

    def _select(self, name):
        self.selected = name
        for n, b in self.buttons.items():
            b.set_selected(n == name)
        self._render()

    def _view(self):
        return next((v for v in self.views if v.name == self.selected), None)

    # ---- vẽ ----
    def _render(self):
        for c in self.cards:
            c.setParent(None)
        self.cards = []
        while self.cot_line.count():
            it = self.cot_line.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
        v = self._view()
        if v is None:
            self.empty.show()
            return
        ci = v.cot
        if ci:
            head = QLabel(f"COT {ci.time[:5]} pending tại zone (top 5):")
            head.setStyleSheet("font-weight: 600;")
            self.cot_line.addWidget(head)
            if v.top:
                for z, f, d in v.top:
                    chip = QLabel(f"{z} · {f} đơn Flow · {d} task Dyn")
                    chip.setObjectName("Chip")
                    self.cot_line.addWidget(chip)
            else:
                self.cot_line.addWidget(QLabel("chưa có dữ liệu zone cho mốc này"))
            self.cot_line.addStretch(1)
        rows = v.rows
        if self.only_cot.isChecked() and ci:
            rows = [r for r in rows if r.zone in v.cot_zones]
        for r in rows:
            self.cards.append(ZoneCard(r, self._show_people))
        self.empty.setVisible(not rows)
        n_red = sum(1 for r in rows if r.status == "red")
        self.legend.setText(f"{len(rows)} zone · {n_red} đỏ (ít việc/nhiều picker, cần điều người) · sắp theo risk = (Flow/{self._w():g} + Dynamics) / Picker, thấp lên trước")
        self._relayout()

    def _w(self):
        return self.settings.general.flow_weight if self.settings else 20

    def _relayout(self):
        while self.grid.count():
            self.grid.takeAt(0)
        cols = max(1, (self.scroll.viewport().width() - 10) // 222)
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, i // cols, i % cols)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()

    # ---- hộp thoại ----
    def _show_people(self, row):
        rows = [(e, f"{w:.2f}") for e, w in row.people] or [("(chưa có picker)", "")]
        d = PickerListDialog(self, f"Picker zone {row.zone}", rows, ["Email", "Tỷ trọng (1/số zone được gán)"])
        d.exec()

    def _show_multi(self):
        if not self.snap:
            return
        rows = [(p["email"], len(p["zones"]), ", ".join(p["zones"])) for p in self.snap.pickers if len(p.get("zones") or []) > 1]
        rows.sort(key=lambda r: -r[1])
        d = PickerListDialog(self, "Picker gán nhiều zone", rows or [("(không có)", "", "")], ["Email", "Số zone", "Zone"])
        d.exec()
