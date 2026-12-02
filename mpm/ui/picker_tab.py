"""Tab Picker Manager: thanh nhóm bên trái (nhãn COT), dòng top 5 zone của COT, lưới ô zone. Bố cục co giãn theo cỡ cửa sổ."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import compute
from .. import cot as cotlib

CARD_W = 190
CHIP_W = 170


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
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(3)
        self.title = QLabel(name)
        self.badge = QLabel("")
        lay.addWidget(self.title)
        lay.addWidget(self.badge)
        self.badge.hide()
        self._restyle()

    def _restyle(self):
        if self._sel:
            self.setStyleSheet(f"QFrame#GroupBtn {{ background: {self.color}; border-radius: 8px; }}")
            self.title.setStyleSheet("font-weight: 700; font-size: 14px; color: #FFFFFF; background: transparent;")
        else:
            self.setStyleSheet(f"QFrame#GroupBtn {{ background: transparent; border-left: 6px solid {self.color}; border-radius: 4px; }}")
            self.title.setStyleSheet("font-weight: 700; font-size: 14px; background: transparent;")

    def set_selected(self, sel: bool):
        self._sel = sel
        self._restyle()

    def set_cot(self, ci):
        """Nhãn trắng chữ đỏ (2 dòng gọn): COT + còn bao lâu / số đơn pending; quá COT thì nền đỏ chữ trắng."""
        if ci is None:
            self.badge.hide()
            return
        left = "quá COT" if ci.overdue else f"còn {cotlib.fmt_left(ci.minutes_left)}"
        self.badge.setText(f"COT {ci.time[:5]} · {left}\n{ci.pending} đơn pending")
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
        self.setFixedWidth(CARD_W)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 6, 9, 6)
        lay.setSpacing(2)
        head = QHBoxLayout()
        name = QLabel(row.zone + ("  ★" if row.in_top else ""))
        name.setStyleSheet("font-size: 16px; font-weight: 700;")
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
        self.selected, self.cards, self.chips = None, [], []
        self.buttons: dict[str, GroupButton] = {}

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(178)
        self.side_lay = QVBoxLayout(self.sidebar)
        self.side_lay.setContentsMargins(6, 8, 6, 8)
        self.side_lay.setSpacing(6)
        self.side_lay.addStretch(1)
        root.addWidget(self.sidebar)

        right = QVBoxLayout()
        right.setContentsMargins(10, 8, 10, 8)
        right.setSpacing(6)
        root.addLayout(right, 1)
        self.cot_head = QLabel("")
        self.cot_head.setStyleSheet("font-weight: 600;")
        self.cot_head.setWordWrap(True)
        right.addWidget(self.cot_head)
        self.chip_host = QWidget()
        self.chip_grid = QGridLayout(self.chip_host)
        self.chip_grid.setContentsMargins(0, 0, 0, 0)
        self.chip_grid.setSpacing(6)
        self.chip_grid.setAlignment(Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.chip_host)
        bar = QHBoxLayout()
        self.only_cot = QCheckBox("Chỉ zone có đơn của COT đang báo")
        self.only_cot.toggled.connect(lambda _: self._render())
        self.multi_btn = QPushButton("Picker gán nhiều zone")
        self.multi_btn.clicked.connect(self._show_multi)
        bar.addWidget(self.only_cot)
        bar.addStretch(1)
        bar.addWidget(self.multi_btn)
        right.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.grid.setSpacing(8)
        self.scroll.setWidget(self.grid_host)
        right.addWidget(self.scroll, 1)
        self.empty = QLabel("Chưa có dữ liệu — đăng nhập WMS, chọn kho rồi bấm Làm mới.")
        self.empty.setObjectName("Muted")
        self.empty.setWordWrap(True)
        right.addWidget(self.empty)
        self.legend = QLabel("")
        self.legend.setObjectName("Muted")
        self.legend.setWordWrap(True)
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
    def _clear(self, layout, items):
        for w in items:
            w.setParent(None)
        while layout.count():
            layout.takeAt(0)

    def _render(self):
        self._clear(self.grid, self.cards)
        self._clear(self.chip_grid, self.chips)
        self.cards, self.chips = [], []
        v = self._view()
        if v is None:
            self.empty.show()
            return
        ci = v.cot
        if ci:
            self.cot_head.setText(f"COT {ci.time[:5]} pending tại zone (top 5 theo tải quy đổi):" if v.top
                                  else f"COT {ci.time[:5]}: chưa có dữ liệu zone cho mốc này")
            for z, f, d in v.top:
                chip = QLabel(f"{z} · {f} đơn" + (f" · {d} task" if d else ""))
                chip.setObjectName("Chip")
                chip.setToolTip(f"Flow {f} đơn · Dynamics {d} task")
                self.chips.append(chip)
        else:
            self.cot_head.setText("")
        rows = v.rows
        if self.only_cot.isChecked() and ci:
            rows = [r for r in rows if r.zone in v.cot_zones]
        self.cards = [ZoneCard(r, self._show_people) for r in rows]
        if rows:
            self.empty.hide()
        else:
            self.empty.setText(self._empty_text())
            self.empty.show()
        n_red = sum(1 for r in rows if r.status == "red")
        self.legend.setText(f"{len(rows)} zone · {n_red} đỏ (ít việc/nhiều picker, cần điều người) · "
                            f"sắp theo risk = (Flow/{self._w():g} + Dynamics) / Picker, thấp lên trước")
        self._relayout()

    def _empty_text(self) -> str:
        g = self.settings.group(self.selected) if self.settings else None
        text = "Nhóm này chưa có zone nào có dữ liệu."
        if self.only_cot.isChecked():
            text += " (Đang bật lọc 'Chỉ zone có đơn của COT đang báo' — thử tắt.)"
        lines = compute.group_diag(self.settings, g, self.snap) if g and self.snap else []
        if lines:
            text += " Kết quả theo rule của nhóm: " + "; ".join(lines[:8]) + (" …" if len(lines) > 8 else "") + \
                ". Nếu toàn số 0, ID group trong Setting có thể đã cũ — vào Setting → Nhóm, bấm 'Sync group từ WMS'."
        else:
            text += " Nhóm chưa có Flow/Dynamics group nào — vào Setting → Nhóm, bấm 'Sync group từ WMS'."
        return text

    def _w(self):
        return self.settings.general.flow_weight if self.settings else 20

    def _relayout(self):
        for layout in (self.grid, self.chip_grid):
            while layout.count():
                layout.takeAt(0)
        cols = max(1, (self.scroll.viewport().width() - 8) // (CARD_W + 8))
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, i // cols, i % cols)
        ccols = max(1, (self.chip_host.width() or self.scroll.viewport().width()) // (CHIP_W + 6))
        for i, c in enumerate(self.chips):
            self.chip_grid.addWidget(c, i // ccols, i % ccols)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()

    # ---- hộp thoại ----
    def _show_people(self, row):
        rows = [(e, f"{w:.2f}") for e, w in row.people] or [("(chưa có picker)", "")]
        PickerListDialog(self, f"Picker zone {row.zone}", rows, ["Email", "Tỷ trọng (1/số zone được gán)"]).exec()

    def _show_multi(self):
        if not self.snap:
            return
        rows = [(p["email"], len(p["zones"]), ", ".join(p["zones"])) for p in self.snap.pickers if len(p.get("zones") or []) > 1]
        rows.sort(key=lambda r: -r[1])
        PickerListDialog(self, "Picker gán nhiều zone", rows or [("(không có)", "", "")], ["Email", "Số zone", "Zone"]).exec()
