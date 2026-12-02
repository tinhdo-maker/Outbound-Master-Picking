"""Theme xanh Manchester City: light = xanh + trắng, dark = xanh + đen."""
SKY = "#6CABDD"
NAVY = "#1C2C5B"

LIGHT = dict(bg="#FFFFFF", surface="#F2F8FD", border="#C7DCEE", text=NAVY, muted="#5F7396", primary="#2F7DBE",
             primary_text="#FFFFFF", top="#1C2C5B", top_text="#FFFFFF", input="#FFFFFF",
             green="#1E8E4E", green_bg="#E2F5EA", red="#C62828", red_bg="#FDE8E8", sel="#D6E9F8")
DARK = dict(bg="#0B1220", surface="#121C33", border="#26395E", text="#E8F1FA", muted="#8FA6C8", primary="#6CABDD",
            primary_text="#0B1220", top="#0A1A3A", top_text="#E8F1FA", input="#0E1730",
            green="#2FBF71", green_bg="#11332A", red="#F0605F", red_bg="#3A1719", sel="#1B2D52")


def is_system_dark(app) -> bool:
    try:
        from PySide6.QtCore import Qt
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return app.palette().window().color().lightness() < 128


def resolve_dark(app, mode: str) -> bool:
    return is_system_dark(app) if mode == "system" else mode == "dark"


def palette(dark: bool) -> dict:
    return DARK if dark else LIGHT


def build_qss(dark: bool) -> str:
    c = palette(dark)
    return f"""
* {{ font-family: 'Segoe UI', 'Noto Sans', sans-serif; font-size: 13px; }}
QWidget {{ background: {c['bg']}; color: {c['text']}; }}
QLabel {{ background: transparent; }}
QFrame#TopBar {{ background: {c['top']}; border-bottom: 2px solid {SKY}; }}
QFrame#TopBar QLabel {{ color: {c['top_text']}; background: transparent; }}
QPushButton {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 5px 10px; }}
QPushButton:hover {{ border-color: {SKY}; }}
QPushButton:disabled {{ color: {c['muted']}; }}
QPushButton[primary="true"] {{ background: {c['primary']}; color: {c['primary_text']}; border: none; font-weight: 600; }}
QPushButton[link="true"] {{ border: none; background: transparent; color: {c['primary']}; text-decoration: underline; padding: 0; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; top: -1px; }}
QTabBar::tab {{ background: {c['surface']}; padding: 6px 14px; border: 1px solid {c['border']}; border-bottom: none;
               border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }}
QTabBar::tab:selected {{ background: {c['bg']}; border-top: 3px solid {SKY}; font-weight: 600; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTableWidget {{
    background: {c['input']}; border: 1px solid {c['border']}; border-radius: 5px; padding: 3px; selection-background-color: {c['sel']};
    selection-color: {c['text']}; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: 8px; margin-top: 14px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c['muted']}; }}
QHeaderView::section {{ background: {c['surface']}; border: none; border-bottom: 1px solid {c['border']}; padding: 4px; }}
QScrollArea {{ border: none; }}
QFrame#Sidebar {{ background: {c['surface']}; border-right: 1px solid {c['border']}; }}
QFrame#ZoneCard {{ border-radius: 8px; }}
QFrame#ZoneCard[status="green"] {{ border: 2px solid {c['green']}; background: {c['green_bg']}; }}
QFrame#ZoneCard[status="red"] {{ border: 2px solid {c['red']}; background: {c['red_bg']}; }}
QFrame#ZoneCard QLabel, QFrame#ZoneCard QPushButton {{ background: transparent; }}
QLabel#Banner {{ background: {c['red_bg']}; color: {c['red']}; border: 1px solid {c['red']}; border-radius: 6px; padding: 6px 10px; }}
QLabel#Chip {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 2px 10px; }}
QLabel#Muted {{ color: {c['muted']}; }}
QLabel#NoPicker {{ color: {c['red']}; border: 1px solid {c['red']}; border-radius: 6px; padding: 0 6px; font-size: 11px; }}
QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; }}
"""


def apply_theme(app, mode: str) -> bool:
    dark = resolve_dark(app, mode)
    app.setStyle("Fusion")
    app.setStyleSheet(build_qss(dark))
    return dark
