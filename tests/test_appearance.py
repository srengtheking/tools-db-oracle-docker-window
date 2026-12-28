"""The look changes while the application runs, and nothing the user has open is lost."""

import helpers  # first: isolates settings and credentials
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QPushButton

from app.core import appearance as ap
from app.core.context import AppContext
from app.core.settings import Settings
from app.services import host
from app.ui import glass, i18n, theme
from app.ui.main_window import PAGES, MainWindow
from helpers import FakeDocker

GB = 1024 ** 3


class TestPreferences(unittest.TestCase):
    def load(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "settings.json"
            p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
            s = Settings(p)
            s.set("page_size", 100)
            return s, json.loads(p.read_text(encoding="utf-8")), [f.name for f in Path(d).iterdir()]

    def test_new_install_is_solid_dark(self):
        a = Settings(Path(tempfile.gettempdir()) / "tufu-no-such-settings.json")["appearance"]
        self.assertEqual((a["style"], a["color_mode"], a["version"]), ("solid", "dark", ap.VERSION))

    def test_old_settings_keep_their_mode_and_everything_else(self):
        for old, mode in (("light", "light"), ("dark", "dark"), ("strange", "dark")):
            s, saved, _ = self.load({"theme": old, "language": "km", "dump_folders": ["C:\\x"]})
            self.assertEqual((s["appearance"]["color_mode"], s["appearance"]["style"]), (mode, "solid"))
            self.assertEqual((saved["language"], saved["dump_folders"], saved["appearance"]["color_mode"]), ("km", ["C:\\x"], mode))

    def test_bad_values_become_defaults(self):
        a = ap.clean({"style": "x", "color_mode": [], "accent_color": "red; }", "font": 'a"; }', "font_size": 99, "glass_opacity": "1", "glass_blur": -5, "animations": 1, "extra": 1})
        self.assertEqual(a, {**ap.DEFAULTS, "font_size": 18, "glass_blur": 0})
        self.assertEqual(ap.clean(None), ap.DEFAULTS)
        self.assertEqual(ap.clean({"accent_color": "#a1b2c3"})["accent_color"], "#a1b2c3")

    def test_damaged_file_is_kept(self):
        s, _, files = self.load("{not json")
        self.assertEqual(s["appearance"], ap.DEFAULTS)
        self.assertIn("settings.damaged", files)


class TestColours(unittest.TestCase):
    def test_text_is_readable_in_every_look(self):
        for style in ap.STYLES:
            for dark in (True, False):
                for accent in [*ap.ACCENTS, "#FFFF00", "#000000", "#FFFFFF"]:
                    c = theme.colours({**ap.DEFAULTS, "style": style, "accent_color": accent}, dark)
                    for a, b in (("text", "bg"), ("text", "card"), ("text", "input"), ("text", "sel"), ("muted", "card"), ("muted", "side"), ("accent", "card"), ("error", "card"), ("warning", "card"), ("ok", "card")):
                        self.assertGreaterEqual(theme.contrast(c[a], c[b]), {"ok": 4.4, "error": 4.2}.get(a, 4.5), (style, dark, accent, a, b))
                    self.assertGreaterEqual(theme.contrast("#FFFFFF", c["primary"]), 4.5, (style, dark, accent))

    def test_automatic_quality(self):
        base = {"build": 26100, "windows11": True, "native_backdrop": True, "remote": False, "ram_total": 16 * GB, "transparency": True, "animations": True}
        for change, want in (({}, "balanced"), ({"remote": True}, "low"), ({"transparency": False}, "low"), ({"ram_total": 4 * GB}, "low"), ({"ram_total": 64 * GB}, "high"), ({"ram_total": None}, "balanced")):
            with mock.patch.object(host, "graphics", return_value={**base, **change}):
                self.assertEqual(theme.choose_quality(ap.DEFAULTS)[0], want, change)
                self.assertEqual(theme.choose_quality({**ap.DEFAULTS, "glass_quality": "high"})[0], "high")
        with mock.patch.object(host, "graphics", return_value=base):
            self.assertEqual(theme.choose_quality(ap.DEFAULTS, "Low Resource")[0], "low")


class TestSwitching(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.ctx = AppContext(legacy_config=Path("no-such-file"))
        cls.ctx.docker = FakeDocker()
        cls.ctx.register_profile("Look", {"container": "none", "service": "ORCL", "username": "system", "password": "", "port": 1, "environment": "Local"})
        cls.ctx.config.set_active_profile_name("Look")
        cls.win = MainWindow(cls.ctx)
        cls.win.show()

    @classmethod
    def tearDownClass(cls):
        cls.win.set_look(**ap.DEFAULTS)
        cls.win.close()
        cls.ctx.store.close()

    def spin(self, seconds=0.05, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(0.005)

    def test_nine_combinations(self):
        for style in ap.STYLES:
            for mode in ap.MODES:
                with self.subTest(style=style, mode=mode), mock.patch.object(host, "windows_uses_dark", return_value=False):
                    self.win.set_look(style=style, color_mode=mode)
                    self.assertEqual((theme.T["style"], theme.manager.dark), (style, mode == "dark"))
                    self.assertNotRegex(theme.stylesheet().split("url(")[0], r"@[a-z]")
                    img = self.win.grab().toImage()
                    self.assertFalse(img.isNull())
                    middle = img.pixelColor(img.width() - 30, img.height() // 2).lightness()
                    self.assertTrue(middle < 128 if mode == "dark" else middle > 128, (style, mode, middle))

    def test_system_mode_follows_windows(self):
        with mock.patch.object(host, "windows_uses_dark", return_value=True) as dark:
            self.win.set_look(style="solid", color_mode="system")
            self.assertTrue(theme.manager.dark)
            dark.return_value = False
            theme.manager.system_changed()
            self.assertFalse(theme.manager.dark)
        self.win.set_look(color_mode="dark")

    def test_nothing_is_lost(self):
        """Pages, SQL text and session, results, forms, wizard, a running job and the selected connection."""
        w = self.win
        for key in PAGES:
            w.go(key)
        w.go("sql")
        sql = w.pages["sql"]
        tab = sql.new_tab("select 'x' from dual -- mine")
        tab.editor.document().setModified(True)
        tab.ws = ws = mock.MagicMock(in_transaction=True, read_only=False)
        tab.ws_name, tab.ws_prof = "Look", self.ctx.profile("Look")
        tab._show([("select 1", {"kind": "query", "columns": ["A"], "rows": [(7,)], "more": False, "count": 1, "output": "", "warning": "", "seconds": 0.1}, "")])
        create = w.pages["create"]
        create.name.setText("my-db"), create.password.setText("Typed_Pass1"), create.port.setValue(15555)
        create._show(4), create._mode(False)
        stop, seen = threading.Event(), []
        job = self.ctx.jobs.submit("long", "test", lambda j: (j.log("a"), stop.wait(20), "result")[2], on_done=lambda j: seen.append(j.result))
        pages, jobs, grid = dict(w.pages), self.ctx.jobs, tab.grid
        w.go("sql")
        try:
            for look in ({"style": "glass"}, {"color_mode": "light"}, {"style": "classic", "density": "compact"}, {"accent_color": "#AA5500", "font_size": 15}, {"style": "solid", "color_mode": "dark", "font_size": 13, "density": "comfortable"}):
                w.set_look(**look)
                self.spin(0.02)
            w.set_language("km"), w.set_language("en")
            self.assertEqual(w.pages, pages)
            self.assertIs(self.ctx.jobs, jobs)
            self.assertIs(w.stack.currentWidget(), sql)
            self.assertIs(sql.tab(), tab)
            self.assertEqual(tab.editor.toPlainText(), "select 'x' from dual -- mine")
            self.assertTrue(tab.editor.document().isModified())
            self.assertIs(tab.ws, ws)
            for name in ("close", "commit", "rollback", "cancel"):
                getattr(ws, name).assert_not_called()
            self.assertIs(tab.grid, grid)
            self.assertEqual(grid.table.item(0, 0).text(), "7")
            self.assertEqual((create.name.text(), create.password.text(), create.port.value(), create.stack.currentIndex(), create.is_quick), ("my-db", "Typed_Pass1", 15555, 4, False))
            self.assertEqual(self.ctx.active_name, "Look")
            self.assertTrue(job.active)
        finally:
            stop.set()
            tab.ws = None
        self.spin(5, lambda: seen)
        self.assertEqual((job.state, seen), ("Completed", ["result"]))

    def test_colours_and_icons_follow(self):
        self.win.set_look(style="solid", color_mode="dark")
        self.win.go("sql")
        editor = self.win.pages["sql"].tab().editor
        b = next(x for x in self.win.findChildren(QPushButton) if not x.icon().isNull() and not x.property("kind"))
        nav, key = self.win.nav_pages[0], b.icon().cacheKey()
        nav_key = nav.icon(0).cacheKey()
        self.win.set_docker_status({"running": True, "version": "1"})
        self.assertIn(theme.C["ok"], self.win.s_docker.styleSheet())
        string = editor.high.string.foreground().color().name()
        self.win.set_look(color_mode="light")
        self.assertNotEqual((b.icon().cacheKey(), nav.icon(0).cacheKey()), (key, nav_key))
        self.assertIn(theme.C["ok"], self.win.s_docker.styleSheet())
        self.assertNotEqual(editor.high.string.foreground().color().name(), string)
        self.win.set_look(color_mode="dark")

    def test_choice_is_saved_without_touching_other_settings(self):
        self.ctx.settings.set("page_size", 123)
        self.win.set_look(style="glass", glass_background="ocean")
        saved = Settings()
        self.assertEqual((saved["appearance"]["style"], saved["appearance"]["glass_background"], saved["page_size"]), ("glass", "ocean", 123))
        self.win.set_look(style="solid")

    def test_glass_needs_no_redraw_while_idle(self):
        self.win.set_look(style="glass", glass_quality="balanced")
        self.win.go("about")
        self.spin(0.5)
        root = self.win.root
        self.assertFalse(root.renderer.base.isNull())
        with mock.patch.object(glass, "scene", side_effect=AssertionError("made again")), mock.patch.object(glass.GlassFrame, "paintEvent") as paint:
            self.spin(0.6)
            self.assertLessEqual(paint.call_count, 2)
        self.win.set_look(style="solid")
        self.assertTrue(self.win.root.renderer.base.isNull())   # the memory is given back

    def test_unreadable_picture_falls_back(self):
        self.win.set_look(style="glass", glass_image="C:\\no\\such.png", glass_quality="balanced")
        self.assertIn("could not be read", self.win.root.renderer.problem)
        self.assertFalse(self.win.root.renderer.base.isNull())
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d) / "a.png")
            img = QImage(300, 100, QImage.Format_RGB32)
            img.fill(QColor("#FFFFFF"))
            img.save(p)
            self.win.set_look(glass_image=p)
            self.assertEqual(self.win.root.renderer.problem, "")
            # even a white picture leaves dark panels in dark mode
            self.assertLess(self.win.root.renderer.frost.toImage().pixelColor(50, 50).lightness(), 90)
        self.win.set_look(style="solid", glass_image="")

    def test_appearance_page(self):
        self.win.go("appearance")
        p = self.win.pages["appearance"]
        self.win.set_look(style="solid", color_mode="dark", accent_color="blue")
        self.assertTrue(p.styles["solid"].isChecked() and p.glass_card.isHidden())
        p.styles["glass"].click()
        self.spin(1, lambda: theme.T["style"] == "glass")
        self.assertEqual(self.ctx.settings["appearance"]["style"], "glass")
        self.assertFalse(p.glass_card.isHidden())
        p.quality.setCurrentIndex(p.quality.findData("low"))
        self.spin(1, lambda: theme.manager.quality == "low")
        self.assertFalse(p.ranges["glass_blur"].isEnabled())
        self.assertIn("Low", p.ranges["glass_blur"].toolTip())
        p.ranges["glass_radius"].slider.setValue(0)
        p.swatches["purple"].click()
        self.spin(1, lambda: theme.manager.prefs["accent_color"] == "purple")
        self.assertEqual(theme.manager.prefs["glass_radius"], 4)
        with mock.patch("app.ui.pages.appearance_page.confirm", return_value=True):
            p._reset()
        self.assertEqual(self.ctx.settings["appearance"], ap.DEFAULTS)

    def test_language_changes_in_place(self):
        self.win.go("backup")
        nav = next(i for i in self.win.nav_pages if i.text(0) == "Dashboard")
        self.win.set_language("km")
        try:
            self.assertEqual(nav.text(0), i18n.KM["Dashboard"])
        finally:
            self.win.set_language("en")
        self.assertEqual(nav.text(0), "Dashboard")

    def test_missing_windows_task_is_reported(self):
        from app.services import scheduler
        s = {**scheduler.new_schedule(profile="Look"), "name": "Nightly", "enabled": True}
        with mock.patch.object(self.ctx.store, "schedules", return_value=[s, {**s, "id": "x", "name": "Paused", "enabled": False}]), \
                mock.patch.object(scheduler, "windows_tasks", return_value={}), mock.patch.object(self.win, "notify") as n:
            self.win.check_schedules()
            self.spin(5, lambda: n.called)
        self.assertIn("Nightly", n.call_args[0][0])
        self.assertNotIn("Paused", n.call_args[0][0])

    def test_pages_opened_in_khmer_are_translated(self):
        page = self.win.pages.pop("logs", None)
        if page:
            self.win.stack.removeWidget(page)
        self.win.set_language("km")
        try:
            self.win.go("logs")
            texts = [b.text() for b in self.win.pages["logs"].findChildren(QPushButton)]
            self.assertIn(i18n.KM["Open log folder"], texts)
        finally:
            self.win.set_language("en")
        self.assertIn("Open log folder", [b.text() for b in self.win.pages["logs"].findChildren(QPushButton)])

    def test_dropdowns_have_arrows_and_lists_in_every_style(self):
        for style in ap.STYLES:
            for mode in ("dark", "light"):
                self.win.set_look(style=style, color_mode=mode)
                css = theme.stylesheet()
                for f in set(x.split(")")[0] for x in css.split("url(")[1:]):
                    self.assertTrue(Path(f).is_file(), f)
                self.assertIn("QComboBox QAbstractItemView { background: #", css)    # opaque list
        self.win.set_look(style="solid", color_mode="dark")


if __name__ == "__main__":
    unittest.main()
