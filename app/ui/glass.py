"""
The Liquid Glass look: a background picture, and panels that show a softened copy of it with a tint, a bright edge and a shadow.

Everything is drawn by the processor with QPainter from pictures that are made once per window size, so nothing is
rendered while the application is idle, and no particular graphics card is needed. Where Windows 11 supports it, the
title bar uses the system's own Mica material as well.
"""

import ctypes
import weakref
from typing import Any, Dict, Optional

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QWidget

from app.services import host
from app.ui import theme

# name: (dark, light), each (top, bottom, [(x, y, radius, colour)]) in parts of the window
SCENES = {
    "midnight": (("#0B1736", "#050A18", [(.12, .1, .55, "#2650B8"), (.88, .25, .5, "#143C8C"), (.6, 1.0, .6, "#1B2F7A")]),
                 ("#DCE8FB", "#F1F5FD", [(.1, .1, .5, "#A9C6FA"), (.9, .2, .5, "#C9D8FF"), (.6, 1, .6, "#B9D2F6")])),
    "ocean": (("#04263A", "#03101C", [(.1, .2, .55, "#0C6C8C"), (.9, .1, .45, "#0A4C7A"), (.7, 1, .6, "#0B5B76")]),
              ("#D5EEF6", "#EEF8FB", [(.1, .2, .5, "#93D5E8"), (.9, .1, .5, "#A9CDEF"), (.7, 1, .6, "#B2E3EA")])),
    "aurora": (("#1A1038", "#090614", [(.1, .15, .5, "#5B2BB0"), (.9, .2, .5, "#2C4FB8"), (.55, 1, .55, "#7A2C8E")]),
               ("#EBE3FB", "#F7F3FE", [(.1, .15, .5, "#CDB5F8"), (.9, .2, .5, "#B9CBFB"), (.55, 1, .55, "#EBC2EE")])),
    "silver": (("#2A313C", "#12161C", [(.1, .1, .5, "#5B6B80"), (.9, .3, .5, "#3F4B5C"), (.5, 1, .5, "#4A5668")]),
               ("#E9EDF2", "#F8FAFC", [(.1, .1, .5, "#CBD6E3"), (.9, .3, .5, "#DDE4EC"), (.5, 1, .5, "#C6D0DC")])),
    "graphite": (("#1D1F23", "#0C0D0F", [(.15, .1, .5, "#3A3F47"), (.9, .3, .5, "#2B3038"), (.5, 1, .5, "#33383F")]),
                 ("#E4E6E9", "#F5F6F7", [(.15, .1, .5, "#CDD1D6"), (.9, .3, .5, "#D8DBDF"), (.5, 1, .5, "#C9CDD2")])),
}
SMALL = {"low": 240, "balanced": 420, "high": 720}   # width of the picture that is stretched to the window


def soften(img: QImage, radius: int) -> QImage:
    """Blur by shrinking and stretching. radius is in pixels of a 1280 wide window."""
    if radius <= 0:
        return img
    w = max(6, round(1280 / (radius * 1.4 + 1)))
    if w >= img.width():
        return img
    size, out = img.size(), img
    while out.width() > w * 2:    # by halves, so that no detail is skipped
        out = out.scaled(max(1, out.width() // 2), max(1, out.height() // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    out = out.scaled(w, max(3, round(w * size.height() / size.width())), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    while out.width() * 2 < size.width():
        out = out.scaled(out.width() * 2, out.height() * 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return out.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def scene(prefs: Dict[str, Any], dark: bool, w: int, h: int) -> QImage:
    img = QImage(max(8, w), max(8, h), QImage.Format_RGB32)
    top, bottom, blobs = SCENES[prefs["glass_background"]][0 if dark else 1]
    p = QPainter(img)
    g = QLinearGradient(0, 0, w * .3, h)
    g.setColorAt(0, QColor(top)), g.setColorAt(1, QColor(bottom))
    p.fillRect(img.rect(), g)
    for x, y, r, colour in blobs:
        rg, c = QRadialGradient(x * w, y * h, r * w), QColor(colour)
        for stop, alpha in ((0, .8), (.35, .5), (.7, .14), (1, 0)):
            c.setAlphaF(alpha)
            rg.setColorAt(stop, c)
        p.fillRect(img.rect(), rg)
    p.end()
    return img


def picture(path: str, w: int, h: int) -> Optional[QImage]:
    """The user's own picture, cut to the shape of the window. Never read at full size: photos can be very large."""
    r = QImageReader(path)
    r.setAutoTransform(True)
    size = r.size()
    if not size.isValid():
        return None
    r.setScaledSize(size.scaled(w, h, Qt.KeepAspectRatioByExpanding))
    img = r.read()
    if img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_RGB32)
    if img.width() < w or img.height() < h:   # turned by its EXIF data
        img = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    return img.copy((img.width() - w) // 2, (img.height() - h) // 2, w, h)


class Renderer:
    """Makes and keeps the two pictures of one window: the background, and the softened copy the panels show."""

    def __init__(self):
        self.key, self.base, self.frost, self.problem = None, QPixmap(), QPixmap(), ""

    def prepare(self, w: int, h: int):
        m, p = theme.manager, theme.manager.prefs
        key = (w, h, m.dark, m.quality, theme.C["accent"], theme.C["card"]) + tuple(p[k] for k in (
            "glass_background", "glass_image", "glass_blur", "glass_brightness", "glass_material", "glass_tint", "glass_opacity"))
        if key == self.key or w < 2 or h < 2:
            return
        self.key, self.problem = key, ""
        sw = min(w, SMALL[m.quality])
        sh = max(8, round(sw * h / w))
        img = None
        if p["glass_image"]:
            img = picture(p["glass_image"], *((w, h) if m.quality == "high" else (min(w, 960), round(min(w, 960) * h / w))))
            if img is None:
                self.problem = "The background picture could not be read, so the built-in background is shown."
        own = img is not None
        img = img or scene(p, m.dark, sw, sh)
        light = p["glass_brightness"] * (.55 if own and m.dark else 1)
        q = QPainter(img)
        if light != 1:
            shade = QColor(0, 0, 0) if light < 1 else QColor(255, 255, 255)
            shade.setAlphaF(min(.75, abs(1 - light)))
            q.fillRect(img.rect(), shade)
        elif own and not m.dark:
            q.fillRect(img.rect(), QColor(255, 255, 255, 110))
        q.end()
        small = img.scaled(sw, sh, Qt.IgnoreAspectRatio, Qt.SmoothTransformation) if own else img
        frost = small if p["glass_material"] == "clear" else soften(small, p["glass_blur"])
        frost = frost.copy()
        q = QPainter(frost)
        fill = QColor(theme.C["card"])
        alpha = p["glass_opacity"] * (.72 if p["glass_material"] == "clear" else .86)
        fill.setAlphaF(max(alpha, .74) if own else alpha)      # a picture can have any colour, so text needs more cover
        q.fillRect(frost.rect(), fill)
        if p["glass_material"] == "tinted" or p["glass_tint"]:
            c = QColor(theme.C["accent"])
            c.setAlphaF(p["glass_tint"] * (.34 if p["glass_material"] == "tinted" else .1))
            q.fillRect(frost.rect(), c)
        q.end()
        fit = lambda i: QPixmap.fromImage(i.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        self.base, self.frost = fit(img), fit(frost)

    def bytes_used(self) -> int:
        return sum(x.width() * x.height() * 4 for x in (self.base, self.frost))


class Backdrop(QWidget):
    """The window's root: paints the background picture once and lets the panels cut their piece out of the softened copy."""

    def __init__(self):
        super().__init__()
        self.setObjectName("workspace")
        self.renderer, self._wait = Renderer(), QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(120)
        self._wait.timeout.connect(self._sharp)
        theme.bind(self, self._sharp)

    def _sharp(self):
        if theme.T["glass"]:
            self.renderer.prepare(self.width(), self.height())
        else:
            self.renderer = Renderer()     # gives the memory back
        self.update()
        for w in self.findChildren(GlassFrame):
            w.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if theme.T["glass"]:
            if self.renderer.key is None:
                self._sharp()
            else:
                self._wait.start()   # while the window is being resized the old picture is stretched

    def paintEvent(self, e):
        p = QPainter(self)
        if theme.T["glass"] and not self.renderer.base.isNull():
            p.drawPixmap(self.rect(), self.renderer.base)
        else:
            p.fillRect(e.rect(), QColor(theme.C["bg"]))


class GlassFrame(QFrame):
    """A panel. In the other styles it is an ordinary frame drawn by the style sheet."""
    shadow = True

    def _root(self) -> Optional[Backdrop]:
        ref = getattr(self, "_backdrop", None)
        root = ref() if ref else None
        if root is None or not root.isAncestorOf(self):
            root = self.parentWidget()
            while root is not None and not isinstance(root, Backdrop):
                root = root.parentWidget()
            self._backdrop = weakref.ref(root) if root else None
        return root

    def paintEvent(self, e):
        t = theme.T
        if not t["glass"] or t["quality"] == "low":
            return super().paintEvent(e)
        p, prefs = QPainter(self), theme.manager.prefs
        p.setRenderHint(QPainter.Antialiasing)
        drop = 5 if self.shadow and prefs["glass_shadow"] else 0
        r = QRectF(self.rect()).adjusted(.5 + drop / 2, .5, -.5 - drop / 2, -.5 - drop)
        radius = min(float(t["r_card"]), r.height() / 2)
        if drop:
            c = QColor("#000000" if theme.manager.dark else "#1E3A6E")
            steps = 5 if t["quality"] == "high" else 3
            p.setPen(Qt.NoPen)
            for i in range(steps):
                c.setAlphaF(prefs["glass_shadow"] * (.2 if theme.manager.dark else .1) / (i + 1))
                p.setBrush(c)
                g = drop * (steps - i) / steps
                p.drawRoundedRect(r.adjusted(-g / 2, g, g / 2, g), radius, radius)
        shape = QPainterPath()
        shape.addRoundedRect(r, radius, radius)
        root = self._root()
        if root and not root.renderer.frost.isNull():
            frost, at = root.renderer.frost, self.mapTo(root, QPoint(0, 0))
            brush = QBrush(frost)
            tr = brush.transform()
            tr.translate(-at.x(), -at.y())
            tr.scale(root.width() / frost.width(), root.height() / frost.height())
            brush.setTransform(tr)
            p.fillPath(shape, brush)
        else:
            p.fillPath(shape, QColor(theme.C["card"]))
        shine = prefs["glass_reflection"]
        if shine:
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            for stop, a in ((0, .15), (min(.4, 46 / max(r.height(), 1)), .03), (1, .0)):
                g.setColorAt(stop, QColor(255, 255, 255, round(255 * a * shine * (1 if theme.manager.dark else 2.4))))
            p.fillPath(shape, g)
        edge, dark = QLinearGradient(r.topLeft(), r.bottomRight()), theme.manager.dark
        for stop, a in ((0, .55), (.35, .12), (.7, .08), (1, .3)):
            c = QColor(255, 255, 255) if dark else QColor(theme.C["border"])
            c.setAlphaF(min(1, (a * shine + .04) if dark else .35 + a * .6))
            edge.setColorAt(stop, c)
        p.setPen(QPen(QBrush(edge), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(shape)


class WindowsEffects:
    """The few effects Windows itself offers to an ordinary window. Each call is skipped where Windows does not support it."""
    DARK_TITLE, BACKDROP = 20, 38      # DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_SYSTEMBACKDROP_TYPE

    @staticmethod
    def _set(hwnd: int, what: int, value: int) -> bool:
        try:
            v = ctypes.c_int(value)
            return ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), what, ctypes.byref(v), ctypes.sizeof(v)) == 0
        except (AttributeError, OSError):
            return False

    @classmethod
    def apply(cls, window) -> str:
        """Match the title bar to the look. Returns the name of the native effect in use, or ''."""
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.platformName() != "windows" or host.api.build() < 19041:
            return ""
        hwnd = int(window.winId())
        cls._set(hwnd, cls.DARK_TITLE, int(theme.manager.dark))
        if host.api.build() < 22621:
            return ""
        mica = theme.T["glass"] and theme.T["quality"] != "low"
        return "Mica title bar" if cls._set(hwnd, cls.BACKDROP, 2 if mica else 1) and mica else ""


def backend(native: str) -> str:
    """Honest description for the Appearance page."""
    if not theme.T["glass"]:
        return "Not used by this style"
    if theme.T["quality"] == "low":
        return "Flat translucent colours, without blur or shadows"
    return "Drawn by TUFU DB Tools (processor)" + (f" + Windows {native}" if native else "; native window effects are not available here")
