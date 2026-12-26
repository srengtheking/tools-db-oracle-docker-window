"""Colours, style sheet and line icons."""

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

from app.utils import get_resource_dir

DARK = dict(bg="#0B1120", side="#101929", card="#152136", input="#0F1A2C", primary="#2563EB", hover="#1D4ED8", accent="#60A5FA",
            text="#F1F5F9", muted="#94A3B8", border="#334155", warning="#F59E0B", error="#EF4444", ok="#34D399", sel="#1E3A6E", line="#22304A", off="#5B6B84")
LIGHT = dict(bg="#F4F6FA", side="#FFFFFF", card="#FFFFFF", input="#FFFFFF", primary="#2563EB", hover="#1D4ED8", accent="#1D4ED8",
             text="#0F172A", muted="#526077", border="#CBD5E1", warning="#B45309", error="#DC2626", ok="#047857", sel="#DBEAFE", line="#E2E8F0", off="#94A3B8")
C = dict(DARK)   # the active palette; pages read colours from here


def use(name: str):
    C.clear()
    C.update(LIGHT if name == "light" else DARK)
    _cache.clear()


# 24x24 stroke icons
ICONS = {
    "eye": "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
    "dashboard": "M3 3h8v10H3z M13 3h8v6h-8z M13 11h8v10h-8z M3 15h8v6H3z",
    "container": "M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10",
    "add": "M12 5v14 M5 12h14",
    "image": "M12 3l9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5",
    "import": "M12 3v12 M7 10l5 5 5-5 M4 17v4h16v-4",
    "download": "M7 18a5 5 0 01-1-9.9A7 7 0 0119.5 10 4 4 0 0118 18 M12 11v9 M9 17l3 3 3-3",
    "volume": "M3 5h18v6H3z M3 13h18v6H3z M7 8h.01 M7 16h.01",
    "network": "M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4",
    "settings": "M4 7h10 M18 7h2 M4 17h2 M10 17h10 M16 5v4 M8 15v4",
    "plug": "M9 2v6 M15 2v6 M6 8h12v3a6 6 0 01-12 0z M12 17v5",
    "tree": "M4 4h6v4H4z M12 10h8v4h-8z M12 17h8v4h-8z M7 8v11h5 M7 12h5",
    "users": "M9 11a4 4 0 100-8 4 4 0 000 8z M2 21v-2a5 5 0 015-5h4a5 5 0 015 5v2 M16 3.5a4 4 0 010 7.5 M18 14.5a5 5 0 014 4.5v2",
    "database": "M4 5c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3z M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5 M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
    "sql": "M4 17l6-5-6-5 M12 19h8",
    "health": "M3 12h4l3-8 4 16 3-8h4",
    "text": "M4 6V4h16v2 M12 4v16 M9 20h6",
    "backup": "M12 15V3 M7 8l5-5 5 5 M4 15v6h16v-6",
    "restore": "M3 12a9 9 0 109-9 9 9 0 00-7 3.4L3 9 M3 3v6h6 M12 7v5l3 3",
    "file": "M14 2H6v20h12V6z M14 2v4h4 M9 13h6 M9 17h6",
    "migrate": "M3 8h14 M13 4l4 4-4 4 M21 16H7 M11 12l-4 4 4 4",
    "clock": "M12 21a9 9 0 100-18 9 9 0 000 18z M12 7v5l3 2",
    "history": "M4 6h16 M4 12h16 M4 18h10",
    "chart": "M4 20V10 M10 20V4 M16 20v-7 M21 20H3",
    "session": "M3 4h18v12H3z M8 21h8 M12 16v5",
    "archive": "M3 4h18v5H3z M5 9v11h14V9 M10 13h4",
    "speed": "M4 18a9 9 0 1116 0 M12 14l4-5",
    "log": "M5 3h14v18H5z M9 8h6 M9 12h6 M9 16h4",
    "alert": "M12 3l10 18H2z M12 10v5 M12 18h.01",
    "bell": "M6 9a6 6 0 0112 0c0 6 2 7 2 7H4s2-1 2-7 M10 20a2 2 0 004 0",
    "info": "M12 21a9 9 0 100-18 9 9 0 000 18z M12 11v6 M12 7h.01",
    "right": "M9 6l6 6-6 6", "down": "M6 9l6 6 6-6",
    "menu": "M4 6h16 M4 12h16 M4 18h16",
    "sun": "M12 16a4 4 0 100-8 4 4 0 000 8z M12 2v2 M12 20v2 M2 12h2 M20 12h2 M5 5l1.4 1.4 M17.6 17.6L19 19 M5 19l1.4-1.4 M17.6 6.4L19 5",
    "refresh": "M20 11a8 8 0 00-14-5L3 9 M3 4v5h5 M4 13a8 8 0 0014 5l3-3 M21 20v-5h-5",
    "play": "M7 4l13 8-13 8z", "stop": "M6 6h12v12H6z", "trash": "M4 7h16 M9 7V4h6v3 M6 7l1 14h10l1-14",
    "folder": "M3 5h6l2 3h10v11H3z", "search": "M11 18a7 7 0 100-14 7 7 0 000 14z M16 16l5 5", "check": "M4 12l6 6L20 6",
}
_cache = {}


def icon(name: str, color: str = "", size: int = 20) -> QIcon:
    color = color or C["muted"]
    key = (name, color, size)
    if key not in _cache:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" '
               f'stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS.get(name, ICONS["info"])}"/></svg>')
        pm = QPixmap(QSize(size * 3, size * 3))
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        QSvgRenderer(QByteArray(svg.encode())).render(p)
        p.end()
        pm.setDevicePixelRatio(3)
        _cache[key] = QIcon(pm)
    return _cache[key]


def status_color(state: str) -> str:
    s = (state or "").lower()
    if s in ("ok", "running", "healthy", "completed", "open", "active", "valid", "read write", "success"):
        return C["ok"]
    if s in ("fail", "failed", "error", "unhealthy", "dead", "invalid") or s.startswith("failed"):
        return C["error"]
    if s in ("warning", "paused", "starting", "completed with warnings", "interrupted", "waiting", "validating", "restarting", "pending"):
        return C["warning"]
    return C["muted"]


def palette() -> QPalette:
    p = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "text"), (QPalette.Base, "input"), (QPalette.AlternateBase, "card"),
                      (QPalette.Text, "text"), (QPalette.Button, "card"), (QPalette.ButtonText, "text"), (QPalette.Highlight, "primary"),
                      (QPalette.ToolTipBase, "card"), (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"), (QPalette.Link, "accent")):
        p.setColor(role, QColor(C[key]))
    p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, QColor(C["off"]))
    return p


def stylesheet() -> str:
    css = """
* { font-family: "Segoe UI", "Khmer UI", "Leelawadee UI"; font-size: 13px; }
QWidget { color: @text; } QMainWindow, QDialog, #page, #workspace { background: @bg; }
QLabel { background: transparent; } QLabel[role="title"] { font-size: 21px; font-weight: 600; } QLabel[role="heading"] { font-size: 15px; font-weight: 600; }
QLabel[role="muted"] { color: @muted; } QLabel[role="value"] { font-size: 20px; font-weight: 600; }
QLabel[role="warning"] { color: @warning; } QLabel[role="error"] { color: @error; }
#header { background: @side; border-bottom: 1px solid @line; } #sidebar { background: @side; border-right: 1px solid @line; }
#statusbar { background: @side; border-top: 1px solid @line; } #statusbar QLabel { color: @muted; font-size: 12px; }
#brand { font-size: 15px; font-weight: 700; } 
#card { background: @card; border: 1px solid @line; border-radius: 10px; }
#card QTableWidget, #card QListWidget { border: none; border-radius: 0; }
#section { background: transparent; border: none; padding: 2px 0; font-size: 14px; font-weight: 600; text-align: left; } #section:hover { background: transparent; color: @accent; }
#nav { background: transparent; border: none; outline: 0; } #nav::item { padding: 8px 8px; border-radius: 6px; color: @muted; }
#nav::item:hover { background: @card; color: @text; } #nav::item:selected { background: @sel; color: @text; }
#nav::branch { background: transparent; }
QPushButton { background: @card; border: 1px solid @border; border-radius: 6px; padding: 6px 14px; min-height: 18px; }
QPushButton:hover { border-color: @accent; } QPushButton:pressed { background: @sel; } QPushButton:focus { border-color: @accent; }
QPushButton:disabled { color: @off; border-color: @line; background: transparent; }
QPushButton::menu-indicator { image: url($IMG/ui-down.svg); width: 12px; height: 12px; subcontrol-position: right center; right: 9px; } QPushButton[kind="menu"] { padding-right: 28px; }
QPushButton[kind="tile"] { background: @card; border: 1px solid @line; border-radius: 10px; padding: 0; min-height: 66px; } QPushButton[kind="tile"]:hover { border-color: @accent; }
QPushButton[kind="primary"] { background: @primary; border-color: @primary; color: white; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: @hover; } QPushButton[kind="primary"]:disabled { background: @line; border-color: @line; color: @off; }
QPushButton[kind="danger"] { background: transparent; border-color: @border; color: @error; } QPushButton[kind="danger"]:hover { background: @error; color: white; }
QPushButton[kind="danger"]:disabled { border-color: @line; color: @off; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px; } QToolButton:hover { background: @card; border-color: @border; }
QToolButton::menu-indicator { image: none; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser, QTimeEdit { background: @input; border: 1px solid @border; border-radius: 6px; padding: 5px 8px; selection-background-color: @primary; selection-color: white; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTimeEdit:focus { border-color: @accent; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: @muted; background: @bg; }
QComboBox::drop-down { border: none; width: 24px; } QComboBox::down-arrow { image: url($IMG/ui-down.svg); width: 14px; height: 14px; }
QSpinBox, QDoubleSpinBox, QTimeEdit { padding-right: 22px; } QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { border: none; background: transparent; width: 20px; }
QAbstractSpinBox::up-arrow { image: url($IMG/ui-up.svg); width: 10px; height: 10px; } QAbstractSpinBox::down-arrow { image: url($IMG/ui-down.svg); width: 10px; height: 10px; }
 QComboBox QAbstractItemView { background: @card; border: 1px solid @border; selection-background-color: @sel; selection-color: @text; outline: 0; }
QPlainTextEdit[mono="true"] { font-family: "Cascadia Mono", "Consolas", "Khmer UI"; font-size: 12px; }
QTableWidget, QTreeWidget, QListWidget { background: @card; border: 1px solid @line; border-radius: 10px; gridline-color: @border; outline: 0; alternate-background-color: @card; }
QTableWidget::item { padding: 4px 8px; border-bottom: 1px solid @line; } QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected { background: @sel; color: @text; }
QTreeWidget::item, QListWidget::item { padding: 4px; }
QHeaderView::section { background: @card; color: @muted; border: none; border-bottom: 1px solid @line; padding: 9px 8px; font-weight: 600; font-size: 12px; }
QTableCornerButton::section { background: @card; border: none; }
QTabWidget::pane { border: none; } QTabBar::tab { background: transparent; color: @muted; padding: 8px 16px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: @text; border-bottom-color: @accent; } QTabBar::tab:hover { color: @text; }
QTabBar::close-button { image: url($IMG/ui-close.svg); width: 12px; height: 12px; } QTabBar::close-button:hover { background: @line; border-radius: 4px; }
QProgressBar { background: @input; border: 1px solid @border; border-radius: 5px; height: 10px; text-align: center; font-size: 10px; } QProgressBar::chunk { background: @primary; border-radius: 4px; }
QScrollArea { border: none; background: transparent; } #scrollbody { background: transparent; }
QScrollBar:vertical { background: transparent; width: 11px; margin: 0; } QScrollBar::handle:vertical { background: @border; border-radius: 4px; min-height: 30px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 0; } QScrollBar::handle:horizontal { background: @border; border-radius: 4px; min-width: 30px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; } QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QCheckBox, QRadioButton { spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; border: 1px solid @muted; background: @input; border-radius: 4px; } QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:checked, QRadioButton::indicator:checked { background: @primary; border-color: @accent; } QCheckBox::indicator:checked { image: url($IMG/ui-check.svg); } QRadioButton::indicator:checked { image: url($IMG/ui-dot.svg); }
QCheckBox::indicator:focus, QRadioButton::indicator:focus { border-color: @accent; }
QMenu { background: @card; border: 1px solid @border; padding: 4px; } QMenu::item { padding: 6px 22px; border-radius: 4px; } QMenu::item:selected { background: @sel; } QMenu::item:disabled { color: @off; }
QMenu::separator { height: 1px; background: @line; margin: 4px; }
QToolTip { background: @card; color: @text; border: 1px solid @border; padding: 4px; }
QSplitter::handle { background: transparent; } QSplitter::handle:hover { background: @border; }
#toast { background: @card; border: 1px solid @accent; border-radius: 8px; }
"""
    for key in sorted(C, key=len, reverse=True):
        css = css.replace("@" + key, C[key])
    return css.replace("$IMG", (get_resource_dir() / "assets" / "image").as_posix())
