"""Appearance: style, light or dark, accent, sizes and the Liquid Glass material. Every change is shown at once."""

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QCheckBox, QColorDialog, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

from app import system
from app.core import appearance as ap
from app.ui import glass, theme
from app.ui.i18n import t
from app.ui.widgets import Card, Page, PathEdit, button, combo, confirm, form, label, with_actions


class ThemePreview(QAbstractButton):
    """A small drawing of the window in one style, with the current mode and accent."""

    def __init__(self, style):
        super().__init__()
        self.style_, self.cache = style, None
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(ap.STYLES[style])
        self.setMinimumSize(190, 150)
        theme.bind(self, self._again)

    def _again(self):
        self.cache = None
        self.update()

    def sizeHint(self):
        return QSize(250, 162)

    def _draw(self, w, h):
        prefs = {**theme.manager.prefs, "style": self.style_, "glass_image": ""}
        dark = theme.manager.dark
        c = theme.colours(prefs, dark)
        ratio = self.devicePixelRatioF()
        pm = QPixmap(round(w * ratio), round(h * ratio))
        pm.setDevicePixelRatio(ratio)
        pm.fill(QColor(c["bg"]))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        isglass, r = self.style_ == "glass", {"solid": 5, "glass": 9, "classic": 1}[self.style_]
        if isglass:
            p.drawImage(QRectF(0, 0, w, h), glass.scene(prefs, dark, 160, 100))
        gap = 6 if isglass else 0

        def panel(x, y, ww, hh, key, radius):
            fill, line = QColor(c[key]), QColor(c["line"])
            if isglass:
                fill.setAlphaF(.62)
                edge = QLinearGradient(x, y, x + ww, y + hh)
                edge.setColorAt(0, QColor(255, 255, 255, 130 if dark else 230)), edge.setColorAt(.5, QColor(255, 255, 255, 25)), edge.setColorAt(1, QColor(255, 255, 255, 70))
                line = edge
            path = QPainterPath()
            path.addRoundedRect(QRectF(x + .5, y + .5, ww - 1, hh - 1), radius, radius)
            p.fillPath(path, fill)
            p.setPen(QPen(line, 1)), p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        bar = 18
        panel(gap, gap, w - 2 * gap, bar, "side", r if isglass else 0)
        side_y = gap + bar + (gap or 0)
        panel(gap, side_y, 50, h - side_y - gap, "side", r if isglass else 0)
        p.setPen(Qt.NoPen)
        for i in range(5):
            y = side_y + 9 + i * 13
            if i == 1:
                p.setBrush(QColor(c["primary"] if self.style_ == "classic" else c["sel"]))
                p.drawRoundedRect(QRectF(gap + 4, y - 4, 42, 12), 4 if isglass else min(r, 3), 4 if isglass else min(r, 3))
            p.setBrush(QColor(c["text"] if i == 1 else c["muted"]))
            p.drawRoundedRect(QRectF(gap + 9, y, 26, 3), 1.5, 1.5)
        x0, y0 = gap + 50 + (gap or 0) + 8, side_y + (0 if isglass else 8)
        half = (w - x0 - 8 - gap - 6) / 2
        for i in range(2):
            panel(x0 + i * (half + 6), y0, half, 34, "card", r)
            p.setPen(Qt.NoPen), p.setBrush(QColor(c["text"]))
            p.drawRoundedRect(QRectF(x0 + i * (half + 6) + 7, y0 + 9, half * .5, 4), 2, 2)
            p.setBrush(QColor(c["muted"]))
            p.drawRoundedRect(QRectF(x0 + i * (half + 6) + 7, y0 + 19, half * .7, 3), 1.5, 1.5)
        y1 = y0 + 41
        panel(x0, y1, 2 * half + 6, max(20, h - y1 - gap - 8), "card", r)
        p.setPen(Qt.NoPen), p.setBrush(QColor(c["primary"]))
        rr = 7 if isglass else min(r, 3)
        p.drawRoundedRect(QRectF(x0 + 8, y1 + 9, 40, 14), rr, rr)
        p.setBrush(QColor(c["accent"]))
        p.drawRoundedRect(QRectF(x0 + 56, y1 + 14, max(20, half - 10), 3), 1.5, 1.5)
        p.end()
        return pm

    def paintEvent(self, _):
        p, c = QPainter(self), theme.C
        p.setRenderHint(QPainter.Antialiasing)
        area = self.rect().adjusted(3, 3, -3, -28)
        if self.cache is None or self.cache.deviceIndependentSize().toSize() != area.size():
            self.cache = self._draw(area.width(), area.height())
        path = QPainterPath()
        path.addRoundedRect(QRectF(area), 8, 8)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(area.topLeft(), self.cache)
        p.restore()
        on = self.isChecked()
        p.setPen(QPen(QColor(c["accent"] if on or self.hasFocus() or self.underMouse() else c["border"]), 2.4 if on else 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setPen(QColor(c["text"] if on else c["muted"]))
        f = p.font()
        f.setBold(on)
        p.setFont(f)
        p.drawText(self.rect().adjusted(0, self.height() - 24, 0, 0), Qt.AlignCenter, ("✓  " if on else "") + t(ap.STYLES[self.style_]))

    def enterEvent(self, e):
        self.update()

    leaveEvent = focusInEvent = focusOutEvent = enterEvent


class Swatch(QAbstractButton):
    def __init__(self, name, colour):
        super().__init__()
        self.colour = colour
        self.setCheckable(True)
        self.setFixedSize(34, 34)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(t(name)), self.setAccessibleName(name)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(QColor(theme.C["text"]), 2))
            p.drawEllipse(2, 2, 30, 30)
        p.setPen(Qt.NoPen), p.setBrush(QColor(self.colour))
        p.drawEllipse(6, 6, 22, 22)


class Range(QWidget):
    """A slider with its value."""
    changed = Signal(object)

    def __init__(self, key, unit="", steps=100):
        super().__init__()
        self.low, self.high = ap.RANGES[key]
        self.whole, self.unit = isinstance(self.low, int), unit
        self.steps = self.high - self.low if self.whole else steps
        self.slider, self.text = QSlider(Qt.Horizontal), QLabel()
        self.slider.setRange(0, self.steps)
        self.text.setMinimumWidth(52)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.slider, 1), h.addWidget(self.text)
        self.slider.valueChanged.connect(lambda _: (self._show(), self.changed.emit(self.value())))

    def value(self):
        v = self.low + (self.high - self.low) * self.slider.value() / self.steps
        return int(round(v)) if self.whole else round(v, 3)

    def _show(self):
        self.text.setText(f"{self.value()}{self.unit}" if self.whole else f"{self.value() * 100:.0f}%")

    def set(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(round((v - self.low) / (self.high - self.low) * self.steps))
        self.slider.blockSignals(False)
        self._show()


class AppearancePage(Page):
    title, subtitle = "Appearance", "Changes apply at once. Open SQL sessions, running jobs and forms are not affected."

    def build(self):
        self.action("Reset to defaults", self._reset, icon_name="refresh")
        self.waiting, self.loading = {}, False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True), self.timer.setInterval(90)
        self.timer.timeout.connect(self._apply)
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(14)
        self.add(with_actions(inner), 1)

        c = Card("Style")
        self.styles, h = {}, QHBoxLayout()
        h.setSpacing(14)
        group = QButtonGroup(self)
        for k in ap.STYLES:
            self.styles[k] = w = ThemePreview(k)
            group.addButton(w), h.addWidget(w, 1)
            w.clicked.connect(lambda *_, k=k: self.change(style=k))
        c.add(h)
        self.modes, modes, m = {}, QButtonGroup(self), QHBoxLayout()
        m.setSpacing(8)
        m.addWidget(label("Colour mode", "muted"))
        for k, name in ap.MODES.items():
            self.modes[k] = b = button(name, lambda k=k: self.change(color_mode=k))
            b.setCheckable(True), modes.addButton(b), m.addWidget(b)
        self.modes["system"].setToolTip(t("Follows the Windows setting, also when it changes later"))
        m.addStretch(1)
        c.add(m)
        self.swatches, a, accents = {}, QHBoxLayout(), QButtonGroup(self)
        a.setSpacing(6)
        a.addWidget(label("Accent colour", "muted"))
        for k, (name, colour) in ap.ACCENTS.items():
            self.swatches[k] = s = Swatch(name, colour)
            accents.addButton(s), a.addWidget(s)
            s.clicked.connect(lambda *_, k=k: self.change(accent_color=k))
        self.custom = Swatch("Your own colour", "#2563EB")
        accents.addButton(self.custom), a.addWidget(self.custom)
        self.custom.clicked.connect(self._pick)
        a.addWidget(button("Choose…", self._pick)), a.addStretch(1)
        c.add(a)
        box.addWidget(c)

        g = self.glass_card = Card("Liquid Glass")
        self.glass_note = g.add(label("", "muted", True))
        self.quality = combo([(t(v), k) for k, v in ap.QUALITIES.items()])
        self.material = combo([(t(v), k) for k, v in ap.MATERIALS.items()])
        self.scene = combo([(t(v), k) for k, v in ap.BACKGROUNDS.items()])
        self.image = PathEdit("", "open", "Pictures (*.png *.jpg *.jpeg *.bmp *.webp)", "Optional: your own picture")
        clear = button("Remove picture", lambda: self.image.setText(""))
        pic = QWidget()
        ph = QHBoxLayout(pic)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.addWidget(self.image, 1), ph.addWidget(clear)
        self.ranges = {"glass_opacity": Range("glass_opacity"), "glass_blur": Range("glass_blur"), "glass_tint": Range("glass_tint"), "glass_reflection": Range("glass_reflection"),
                       "glass_shadow": Range("glass_shadow"), "glass_radius": Range("glass_radius", " px"), "glass_brightness": Range("glass_brightness")}
        self.glass_form = form(("Quality", self.quality), ("Background", self.scene), ("Background picture", pic), ("Material", self.material), ("Panel opacity", self.ranges["glass_opacity"]),
                               ("Blur", self.ranges["glass_blur"]), ("Tint", self.ranges["glass_tint"]), ("Edge reflection", self.ranges["glass_reflection"]), ("Shadow", self.ranges["glass_shadow"]),
                               ("Corner radius", self.ranges["glass_radius"]), ("Background brightness", self.ranges["glass_brightness"]))
        g.add(self.glass_form)
        for w, k in ((self.quality, "glass_quality"), (self.material, "glass_material"), (self.scene, "glass_background")):
            w.currentIndexChanged.connect(lambda _, w=w, k=k: self.change(**{k: w.currentData()}))
        for k, w in self.ranges.items():
            w.changed.connect(lambda v, k=k: self.change(**{k: v}))
        self.image.changed.connect(lambda x: self.change(glass_image=x))
        self.not_low = [self.material, self.ranges["glass_opacity"], self.ranges["glass_blur"], self.ranges["glass_tint"], self.ranges["glass_reflection"], self.ranges["glass_shadow"]]
        box.addWidget(g)

        d = Card("Text and layout")
        families = [f for f in QFontDatabase.families() if QFontDatabase.isSmoothlyScalable(f) and not f.startswith("@")]
        self.font_ = combo([("System font" if system.current.fonts[0].startswith(".") else f"{system.current.fonts[0]} (default)", "")] + [(f, f) for f in families])
        self.size, self.width_ = Range("font_size", " px"), Range("sidebar_width", " px")
        self.density = combo([(t(v), k) for k, v in ap.DENSITIES.items()])
        self.animate, self.reduced = QCheckBox(t("Short animations for the sidebar and messages")), QCheckBox(t("Reduce motion (turns all animations off)"))
        d.add(form(("Font", self.font_), ("Font size", self.size), ("Density", self.density), ("Sidebar width", self.width_), ("Motion", self.reduced), ("", self.animate)))
        d.add(label("Khmer text always uses the Khmer fonts of Windows, also when another font is chosen.", "muted", True))
        self.font_.currentIndexChanged.connect(lambda _: self.change(font=self.font_.currentData()))
        self.density.currentIndexChanged.connect(lambda _: self.change(density=self.density.currentData()))
        self.size.changed.connect(lambda v: self.change(font_size=v)), self.width_.changed.connect(lambda v: self.change(sidebar_width=v))
        self.animate.toggled.connect(lambda v: self.change(animations=v)), self.reduced.toggled.connect(lambda v: self.change(reduced_motion=v))
        box.addWidget(d)
        box.addStretch(1)
        theme.bind(self, self._load)

    def on_show(self, **kw):
        self._load()

    def _load(self):
        """Show the values in use. Also runs when the look is changed somewhere else, for example in the header."""
        p, self.loading = {**theme.manager.prefs, **self.waiting}, True
        self.styles[p["style"]].setChecked(True), self.modes[p["color_mode"]].setChecked(True)
        self._mark(p["color_mode"])
        own = p["accent_color"] not in ap.ACCENTS
        self.custom.colour = p["accent_color"] if own else self.custom.colour
        (self.custom if own else self.swatches[p["accent_color"]]).setChecked(True)
        self.custom.setVisible(own)
        self.custom.update()
        for w, k in ((self.quality, "glass_quality"), (self.material, "glass_material"), (self.scene, "glass_background"), (self.font_, "font"), (self.density, "density")):
            w.setCurrentIndex(max(0, w.findData(p[k])))
        for k, w in self.ranges.items():
            w.set(p[k])
        self.size.set(p["font_size"]), self.width_.set(p["sidebar_width"])
        if self.image.text() != p["glass_image"]:
            self.image.setText(p["glass_image"])
        self.animate.setChecked(p["animations"]), self.reduced.setChecked(p["reduced_motion"])
        self.animate.setEnabled(not p["reduced_motion"])
        glassy, low = p["style"] == "glass", theme.manager.quality == "low"
        self.glass_card.setVisible(glassy)
        for w in self.not_low:
            w.setEnabled(not low)
            w.setToolTip(t("Not used at Low quality") if low else "")
        self.scene.setEnabled(not p["glass_image"])
        self.scene.setToolTip(t("Your own picture is used instead") if p["glass_image"] else "")
        problem = self.win.root.renderer.problem if hasattr(self.win, "root") else ""
        self.glass_note.setText(f"{t('In use now')}: {t(ap.QUALITIES[theme.manager.quality])}. {theme.manager.reason if p['glass_quality'] == 'auto' else ''}\n"
                                f"{glass.backend(getattr(self.win, 'native', ''))}." + (f"\n⚠ {problem}" if problem else ""))
        self.loading = False

    def _mark(self, mode):
        for k, b in self.modes.items():
            b.setProperty("kind", "primary" if k == mode else "")
            b.style().unpolish(b), b.style().polish(b)

    def change(self, **values):
        """Collect quick changes, for example while a slider moves, and apply them together."""
        if not self.loading:
            self.waiting.update(values)
            self.timer.start()

    def _apply(self):
        values, self.waiting = self.waiting, {}
        self.win.set_look(**values)

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.custom.colour), self.window(), t("Accent colour"))
        if c.isValid():
            self.change(accent_color=c.name().upper())
        else:
            self._load()

    def _reset(self):
        if confirm(self, "Reset the appearance?", "Style, colours, sizes and the background picture go back to Solid Dark. Nothing else is changed.", "Reset"):
            self.waiting = {}
            self.win.set_look(**ap.DEFAULTS)
