"""
Colours, sizes, style sheet and line icons, and the manager that changes them while the application runs.

C  = colours of the active look, as plain hex values. Painting code and labels read them.
T  = sizes, radiuses and (for Liquid Glass) translucent fills. Only the style sheet and layouts use them.
A change never creates widgets again. Whatever keeps a colour of its own registers with bind() or tint().
"""

from typing import Any, Callable, Dict, Tuple

from PySide6.QtCore import QByteArray, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QToolTip

from app import system
from app.core import appearance as ap
from app.services import host
from app.utils import get_resource_dir

DARK = dict(bg="#0B1120", side="#101929", card="#152136", input="#0F1A2C", primary="#2563EB", hover="#1D4ED8", accent="#60A5FA",
            text="#F1F5F9", muted="#94A3B8", border="#334155", warning="#F59E0B", error="#EF4444", ok="#34D399", sel="#1E3A6E", line="#22304A", off="#5B6B84")
LIGHT = dict(bg="#F4F6FA", side="#FFFFFF", card="#FFFFFF", input="#FFFFFF", primary="#2563EB", hover="#1D4ED8", accent="#1D4ED8",
             text="#0F172A", muted="#526077", border="#CBD5E1", warning="#B45309", error="#DC2626", ok="#047857", sel="#DBEAFE", line="#E2E8F0", off="#94A3B8")
CLASSIC_DARK = dict(DARK, bg="#2B2D30", side="#323438", card="#36393E", input="#26282B", text="#F0F0F0", muted="#B4B8BF", border="#5A5E66", line="#474B52", off="#7D828A",
                    error="#FB8A8A")
CLASSIC_LIGHT = dict(LIGHT, bg="#F0F0F0", side="#E6E8EB", card="#FAFAFA", text="#111111", muted="#4A5058", border="#A6ABB3", line="#CDD1D6", off="#8D939B")
GLASS_DARK = dict(DARK, bg="#0A1428", side="#13203A", card="#182743", input="#0E1930", border="#3D4F70", line="#2A3B5A", off="#6B7C98", error="#F87171")
GLASS_LIGHT = dict(LIGHT, bg="#E6EDF8", side="#F5F8FD", card="#F8FAFE", line="#D5DEEC", border="#B9C6D9", muted="#4A5870")
C: Dict[str, str] = dict(DARK)
T: Dict[str, Any] = {}


# ---- colour arithmetic -------------------------------------------------

def _rgb(c: str) -> Tuple[int, int, int]:
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def mix(a: str, b: str, part: float) -> str:
    """a with this part of b"""
    return "#" + "".join(f"{round(x + (y - x) * part):02X}" for x, y in zip(_rgb(a), _rgb(b)))


def rgba(c: str, alpha: float) -> str:
    return "rgba({}, {}, {}, {})".format(*_rgb(c), round(255 * max(0.0, min(1.0, alpha))))


def contrast(a: str, b: str) -> float:
    """WCAG contrast of two colours: 1 to 21. Normal text needs 4.5."""
    def lum(c):
        v = [x / 255 for x in _rgb(c)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def _until(color: str, against: str, toward: str, wanted: float = 4.5) -> str:
    for i in range(21):
        c = mix(color, toward, i / 20)
        if contrast(c, against) >= wanted:
            return c
    return toward


# ---- tokens ------------------------------------------------------------

def is_dark(prefs: Dict[str, Any]) -> bool:
    return host.system_uses_dark() if prefs["color_mode"] == "system" else prefs["color_mode"] == "dark"


def colours(prefs: Dict[str, Any], dark: bool) -> Dict[str, str]:
    c = dict({"solid": (LIGHT, DARK), "glass": (GLASS_LIGHT, GLASS_DARK), "classic": (CLASSIC_LIGHT, CLASSIC_DARK)}[prefs["style"]][dark])
    if prefs["accent_color"] != "blue" or prefs["style"] != "solid":
        base = ap.ACCENTS[prefs["accent_color"]][1] if prefs["accent_color"] in ap.ACCENTS else prefs["accent_color"].upper()
        c["primary"] = _until(base, "#FFFFFF", "#000000")           # white text on it stays readable
        c["hover"] = mix(c["primary"], "#000000", 0.18)
        c["accent"] = _until(base, c["card"], "#FFFFFF" if dark else "#000000", 4.8)
        c["sel"] = mix(c["card"], base, 0.38 if dark else 0.16)
        while contrast(c["sel"], c["text"]) < 4.5:
            c["sel"] = mix(c["sel"], c["card"], 0.25)
    return c


def sizes(prefs: Dict[str, Any], dark: bool, c: Dict[str, str], quality: str) -> Dict[str, Any]:
    style, glass = prefs["style"], prefs["style"] == "glass"
    d = {"compact": 0, "comfortable": 1, "spacious": 2}[prefs["density"]]
    f = prefs["font_size"]
    r = prefs["glass_radius"] if glass else {"solid": 10, "classic": 2}[style]
    ctl = {"solid": 6, "classic": 2, "glass": 9}[style]
    y, x = (3, 6, 8)[d], (10, 14, 18)[d]
    t = dict(style=style, dark=dark, glass=glass, quality=quality, r_card=r, r_ctl=ctl, r_nav=min(r, 11) if glass else (6 if style == "solid" else 0),
             r_pill=min(15, (18 + 2 * y) // 2) if glass else ctl, r_small=min(12, 9 + d) if glass else ctl,
             pad_btn=f"{y}px {x}px", pad_small=f"{max(2, y - 2)}px {x - 4}px", pad_in=f"{(3, 5, 7)[d]}px 8px", pad_nav=f"{(3, 5, 8)[d]}px 8px", pad_tab=f"{(5, 8, 10)[d]}px 16px",
             pad_head=f"{(5, 9, 12)[d]}px 8px", row=max((28, 38, 46)[d], f + 14), page=((16, 12, 16, 10), (28, 22, 28, 20), (36, 28, 36, 26))[d], gap=(10, 16, 20)[d],
             card_pad=((12, 10, 12, 10), (18, 16, 18, 16), (22, 20, 22, 20))[d], f=f, f_small=f - 1, f_head=f + 2, f_title=f + 8, f_value=f + 7,
             family=", ".join(f'"{n}"' for n in ([prefs["font"]] if prefs["font"] else []) + system.current.fonts),
             mono=", ".join(f'"{n}"' for n in system.current.mono), arrow="" if dark else "-light", grid=style == "classic")
    t.update(panel=c["card"], panel_line=c["line"], side_fill=c["side"], bar_line=c["line"], field=c["input"], table=c["card"], tile=c["card"], btn=c["card"], nav_sel=c["sel"], nav_hover=c["card"],
             popup=c["card"], page_fill=c["bg"], seg="transparent", seg_sel="transparent", seg_line=c["accent"])
    if glass:
        a = prefs["glass_opacity"]
        white = "#FFFFFF"
        t.update(page_fill="transparent", side_fill="transparent", panel="transparent", panel_line="transparent", bar_line="transparent",
                 btn=rgba(white, 0.08 if dark else 0.62), tile=rgba(c["card"], a), field=rgba(c["input"], max(0.86, a)), table=rgba(c["card"], max(0.9, a)),
                 nav_sel=rgba(c["accent"], 0.24), nav_hover=rgba(white if dark else c["text"], 0.07), seg=rgba(white if dark else c["text"], 0.06),
                 seg_sel=rgba(c["accent"], 0.28 if dark else 0.2), seg_line="transparent",
                 thumb=rgba(white if dark else c["text"], 0.22), popup=mix(c["card"], c["input"], 0.3))
        if quality == "low":
            t.update(side_fill=rgba(c["side"], 0.94), panel=rgba(c["card"], 0.94), panel_line=c["line"], bar_line=c["line"])
    return t


# ---- the active look ---------------------------------------------------

class ThemeManager(QObject):
    """Applies preferences to the running application. Knows nothing about jobs, sessions or pages."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.prefs, self.dark, self.applied, self.css = ap.clean({}), True, None, ""
        self.quality, self.reason, self._listening, self.performance = "balanced", "", False, "Balanced"

    def apply(self, prefs: Dict[str, Any], performance: str = "") -> bool:
        """True when something changed."""
        self.performance = performance or self.performance
        prefs = ap.clean(prefs)
        dark = is_dark(prefs)
        quality, reason = choose_quality(prefs, self.performance)
        c = colours(prefs, dark)
        t = sizes(prefs, dark, c, quality)
        self.prefs, self.dark, self.quality, self.reason = prefs, dark, quality, reason
        now = (c, t, {k: v for k, v in prefs.items() if k.startswith("glass_") or k in ("animations", "reduced_motion", "sidebar_width")})
        app = QApplication.instance()
        if app and not self._listening:
            self._listening = True
            QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _: self.system_changed())
        if now == self.applied:
            return False
        restyle = self.applied is None or (c, t) != self.applied[:2]
        self.applied = now
        C.clear(), C.update(c), T.clear(), T.update(t)
        if app:
            if restyle:
                _cache.clear()
                app.setPalette(palette())
                font = QFont(prefs["font"] or system.current.fonts[0])
                font.setPixelSize(t["f"])
                app.setFont(font)
                QToolTip.setPalette(tooltip_palette())
                self.css = stylesheet()
            for w in app.allWidgets():
                if getattr(w, "_css", None) is not None and (w.isVisible() or not w._lazy):
                    dress(w, w._lazy)
                for fn in getattr(w, "_restyle", ()):
                    fn()
            self.changed.emit()
            for w in app.topLevelWidgets():
                w.update()
        return True

    def system_changed(self):
        """Windows changed between light and dark, or its transparency setting."""
        self.apply(self.prefs)

    @property
    def animated(self) -> bool:
        return self.prefs["animations"] and not self.prefs["reduced_motion"] and host.api.animations()


def choose_quality(prefs: Dict[str, Any], performance: str = "Balanced") -> Tuple[str, str]:
    """(quality in use, why). The panels are drawn by the processor, so no special graphics card is needed."""
    want = prefs["glass_quality"]
    if want != "auto":
        return want, "Chosen by you."
    g = host.graphics()
    if g["remote"]:
        return "low", "Low: this is a remote desktop session."
    if not g["transparency"]:
        return "low", f"Low: transparency effects are turned off in {system.current.name}."
    if performance == "Low Resource":
        return "low", "Low: the performance mode is Low Resource."
    ram = g["ram_total"]
    if ram is None:
        return "balanced", "Balanced: the memory of this computer could not be measured."
    gb = ram / 1024 ** 3
    if gb < 7:
        return "low", f"Low: this computer has {gb:.0f} GB of memory."
    if gb > 24 and g["modern"]:
        return "high", f"High: this computer has {gb:.0f} GB of memory."
    return "balanced", f"Balanced: a good choice for {gb:.0f} GB of memory."


manager = ThemeManager()


def dress(widget, lazy: bool = False):
    """
    Give a page, bar or dialog the style sheet. One sheet for the whole application would take seconds to change,
    because Qt then works through every widget of every page. lazy = when hidden, it is done the next time it is shown.
    """
    widget._lazy = lazy
    if getattr(widget, "_css", None) != manager.css:
        widget._css = manager.css
        widget.setStyleSheet(manager.css)


def bind(owner, fn: Callable[[], None]):
    """Run fn now and after every change of the look, for as long as the widget 'owner' exists."""
    if not hasattr(owner, "_restyle"):
        owner._restyle = []
    owner._restyle.append(fn)
    fn()


def tint(widget, key: str = "", css: str = "color: {};"):
    """Give a widget one of the colours in C by name. '' = the normal colour. It follows later changes of the look."""
    first = not hasattr(widget, "_tint")
    widget._tint = (key, css)
    if first:
        bind(widget, lambda: widget.setStyleSheet(widget._tint[1].format(C[widget._tint[0]]) if widget._tint[0] else ""))
    else:
        widget.setStyleSheet(css.format(C[key]) if key else "")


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
    "book": "M4 5a2 2 0 012-2h14v16H6a2 2 0 00-2 2z M4 21a2 2 0 002 0h14v-2 M8 7h8 M8 11h6", "flag": "M5 21V4 M5 4h13l-3 4.500 3 4.500H5",
    "help": "M12 21a9 9 0 100-18 9 9 0 000 18z M9.500 9.500a2.500 2.500 0 115 0c0 1.700-2.500 2-2.500 3.700 M12 16.800h.01", "keyboard": "M3 6h18v12H3z M7 10h.01 M11 10h.01 M15 10h.01 M17 14h.01 M7 14h.01 M10 14h4",
    "bookmark": "M6 3h12v18l-6-4.500L6 21z",
    "alert": "M12 3l10 18H2z M12 10v5 M12 18h.01",
    "bell": "M6 9a6 6 0 0112 0c0 6 2 7 2 7H4s2-1 2-7 M10 20a2 2 0 004 0",
    "info": "M12 21a9 9 0 100-18 9 9 0 000 18z M12 11v6 M12 7h.01",
    "right": "M9 6l6 6-6 6", "down": "M6 9l6 6 6-6",
    "menu": "M4 6h16 M4 12h16 M4 18h16",
    "palette": "M12 3a9 9 0 100 18c1.5 0 2-1 1.6-2.2-.5-1.6.6-2.8 2.2-2.8H18a3 3 0 003-3c0-5.500-4-10-9-10z M7.500 11h.01 M10.500 7.500h.01 M15 8h.01",
    "sun": "M12 16a4 4 0 100-8 4 4 0 000 8z M12 2v2 M12 20v2 M2 12h2 M20 12h2 M5 5l1.4 1.4 M17.6 17.6L19 19 M5 19l1.4-1.4 M17.6 6.4L19 5",
    "refresh": "M20 11a8 8 0 00-14-5L3 9 M3 4v5h5 M4 13a8 8 0 0014 5l3-3 M21 20v-5h-5",
    "play": "M7 4l13 8-13 8z", "stop": "M6 6h12v12H6z", "trash": "M4 7h16 M9 7V4h6v3 M6 7l1 14h10l1-14",
    "folder": "M3 5h6l2 3h10v11H3z", "search": "M11 18a7 7 0 100-14 7 7 0 000 14z M16 16l5 5", "check": "M4 12l6 6L20 6",
}
_cache = {}


def icon(name: str, color: str = "", size: int = 20) -> QIcon:
    """color: a name in C, or a hex value. An icon keeps its colour: use bind() where it must follow the look."""
    color = C.get(color or "muted", color)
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


def nav_icon(name: str) -> QIcon:
    """With its own colour on the selected line, which is blue in the Classic style."""
    out = QIcon(icon(name))
    chosen = icon(name, "#FFFFFF" if T["style"] == "classic" else "accent").pixmap(60, 60)
    chosen.setDevicePixelRatio(3)
    out.addPixmap(chosen, QIcon.Selected)
    return out


def status_key(state: str) -> str:
    """Name of the colour in C that belongs to a state."""
    s = (state or "").lower()
    if s in ("ok", "running", "healthy", "completed", "open", "active", "valid", "read write", "success"):
        return "ok"
    if s in ("fail", "failed", "error", "unhealthy", "dead", "invalid", "missing", "program moved") or s.startswith("failed"):
        return "error"
    if s in ("warning", "paused", "starting", "completed with warnings", "interrupted", "waiting", "validating", "restarting", "pending", "differs"):
        return "warning"
    return "muted"


def status_color(state: str) -> str:
    return C[status_key(state)]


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


def plain_selection() -> QPalette:
    """For lists whose selection is drawn by the style sheet only."""
    p = palette()
    for group in (QPalette.Active, QPalette.Inactive):
        p.setColor(group, QPalette.Highlight, QColor(0, 0, 0, 0))
    return p


def tooltip_palette() -> QPalette:
    p = QPalette()
    p.setColor(QPalette.ToolTipBase, QColor(C["card"])), p.setColor(QPalette.ToolTipText, QColor(C["text"]))
    return p


def stylesheet() -> str:
    css = """
* { font-family: @family; font-size: @fpx; }
QWidget { color: @text; } QMainWindow, QDialog { background: @bg; } #page, #workspace { background: @page_fill; }
QLabel { background: transparent; } QLabel[role="title"] { font-size: @f_titlepx; font-weight: 600; } QLabel[role="heading"] { font-size: @f_headpx; font-weight: 600; }
QLabel[role="muted"] { color: @muted; } QLabel[role="value"] { font-size: @f_valuepx; font-weight: 600; }
QLabel[role="warning"] { color: @warning; } QLabel[role="error"] { color: @error; }
#header { background: @side_fill; border-bottom: 1px solid @bar_line; } #sidebar { background: @side_fill; border-right: 1px solid @bar_line; }
#statusbar { background: @side_fill; border-top: 1px solid @bar_line; } #statusbar QLabel { color: @muted; font-size: @f_smallpx; }
#brand { font-size: @f_headpx; font-weight: 700; } 
#card { background: @panel; border: 1px solid @panel_line; border-radius: @r_cardpx; }
#card QTableWidget, #card QListWidget { border: none; border-radius: 0; } #badge { border: 1px solid @border; border-radius: @r_ctlpx; padding: 3px 9px; font-size: @f_smallpx; font-weight: 600; }
#section { background: transparent; border: none; padding: 2px 0; font-size: @f_headpx; font-weight: 600; text-align: left; } #section:hover { background: transparent; color: @accent; }
#nav { background: transparent; border: none; outline: 0; } #nav::item { padding: @pad_nav; border-radius: @r_navpx; color: @muted; }
#nav::item:hover { background: @nav_hover; color: @text; } #nav::item:selected { background: @nav_sel; color: @text; }
#nav { show-decoration-selected: 0; } #nav::branch, #nav::branch:selected { background: transparent; }
QPushButton { background: @btn; border: 1px solid @border; border-radius: @r_pillpx; padding: @pad_btn; min-height: 18px; }
QPushButton:hover { border-color: @accent; } QPushButton:pressed { background: @sel; } QPushButton:focus { border-color: @accent; }
QPushButton:disabled { color: @off; border-color: @line; background: transparent; }
QPushButton[small="true"] { padding: @pad_small; border-radius: @r_smallpx; }
QPushButton[kind="tile"] { background: @tile; border: 1px solid @line; border-radius: @r_cardpx; padding: 0; min-height: 66px; } QPushButton[kind="tile"]:hover { border-color: @accent; }
QPushButton[kind="primary"] { background: @primary; border-color: @primary; color: white; font-weight: 600; }
QPushButton[kind="primary"]:hover { background: @hover; } QPushButton[kind="primary"]:disabled { background: @line; border-color: @line; color: @off; }
QPushButton[kind="danger"] { background: transparent; border-color: @border; color: @error; } QPushButton[kind="danger"]:hover { background: @error; color: white; }
QPushButton[kind="danger"]:disabled { border-color: @line; color: @off; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: @r_ctlpx; padding: 5px; } QToolButton:hover { background: @btn; border-color: @border; }
QToolButton::menu-indicator { image: none; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser, QTimeEdit, QDateEdit { background: @field; border: 1px solid @border; border-radius: @r_ctlpx; padding: @pad_in; selection-background-color: @primary; selection-color: white; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTimeEdit:focus, QDateEdit:focus { border-color: @accent; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { color: @muted; background: @bg; }
QComboBox::drop-down { border: none; width: 24px; } QComboBox::down-arrow { image: url($IMG/ui-down@arrow.svg); width: 14px; height: 14px; }
QSpinBox, QDoubleSpinBox, QTimeEdit, QDateEdit { padding-right: 22px; } QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { border: none; background: transparent; width: 20px; }
QAbstractSpinBox::up-arrow { image: url($IMG/ui-up@arrow.svg); width: 10px; height: 10px; } QAbstractSpinBox::down-arrow { image: url($IMG/ui-down@arrow.svg); width: 10px; height: 10px; }
 QComboBox QAbstractItemView { background: @popup; border: 1px solid @border; selection-background-color: @sel; selection-color: @text; outline: 0; }
QPlainTextEdit[mono="true"] { font-family: @mono; font-size: @f_smallpx; }
QTableWidget, QTreeWidget, QListWidget { background: @table; border: 1px solid @line; border-radius: @r_cardpx; gridline-color: @line; outline: 0; alternate-background-color: @card; }
QTableWidget::item { padding: 4px 8px; border-bottom: 1px solid @line; } QTableWidget::item:selected, QTreeWidget::item:selected, QListWidget::item:selected { background: @sel; color: @text; }
QTreeWidget::item, QListWidget::item { padding: 4px; }
QHeaderView::section { background: @card; color: @muted; border: none; border-bottom: 1px solid @line; padding: 9px 8px; font-weight: 600; font-size: @f_smallpx; }
QTableCornerButton::section { background: @card; border: none; }
QTabWidget::pane { border: none; } QTabBar::tab { background: @seg; color: @muted; padding: @pad_tab; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: @text; background: @seg_sel; border-bottom-color: @seg_line; } QTabBar::tab:hover { color: @text; }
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
QMenu { background: @popup; border: 1px solid @border; padding: 4px; } QMenu::item { padding: 6px 22px; border-radius: 4px; } QMenu::item:selected { background: @sel; } QMenu::item:disabled { color: @off; }
QMenu::separator { height: 1px; background: @line; margin: 4px; }
QToolTip { background: @popup; color: @text; border: 1px solid @border; padding: 4px; }
QSplitter::handle { background: transparent; } QSplitter::handle:hover { background: @border; }
#toast { background: @popup; border: 1px solid @accent; border-radius: @r_ctlpx; }
QSlider::groove:horizontal { height: 4px; background: @border; border-radius: 2px; } QSlider::sub-page:horizontal { background: @primary; border-radius: 2px; }
QSlider::handle:horizontal { background: @accent; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; } QSlider::handle:horizontal:disabled, QSlider::sub-page:horizontal:disabled { background: @off; }
"""
    if T["glass"]:
        css += """
QTabBar::tab { border: none; border-radius: @r_navpx; margin: 2px; } QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: @thumb; }
QHeaderView::section, QHeaderView { background: transparent; } QTableCornerButton::section { background: transparent; }
"""
    if T["style"] == "classic":
        css += """
QTabBar::tab { border: 1px solid @line; background: @side; margin-right: 2px; } QTabBar::tab:selected { background: @card; border-color: @border; border-bottom: 2px solid @accent; }
QHeaderView::section { background: @side; border-right: 1px solid @line; } #nav::item:selected { background: @primary; color: white; } QProgressBar, QProgressBar::chunk { border-radius: 0; }
QCheckBox::indicator { border-radius: 1px; } QScrollBar::handle:vertical, QScrollBar::handle:horizontal { border-radius: 0; } QMenu::item { border-radius: 0; }
"""
    values = {**C, **{k: str(v) for k, v in T.items()}}
    for key in sorted(values, key=len, reverse=True):
        css = css.replace("@" + key, values[key])
    return css.replace("$IMG", (get_resource_dir() / "assets" / "image").as_posix())


T.update(sizes(manager.prefs, True, C, "balanced"))
