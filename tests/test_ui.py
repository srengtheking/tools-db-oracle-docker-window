"""The interface starts, opens every page and protects dangerous actions. Runs without a visible window."""

import helpers  # first: isolates settings and credentials
import time
import unittest
from unittest import mock

from PySide6.QtWidgets import QApplication

from app.core.context import AppContext
from app.core.jobs import JobFailed
from app.ui import i18n
from app.ui.main_window import NAV, PAGES, MainWindow
from helpers import FakeDocker


class TestInterface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.ctx = AppContext(legacy_config=__import__("pathlib").Path("no-such-file"))
        cls.ctx.docker = FakeDocker()
        cls.ctx.register_profile("Test", {"container": "none", "service": "ORCL", "username": "system", "password": "", "port": 1, "environment": "Local"})
        cls.ctx.config.set_active_profile_name("Test")
        cls.win = MainWindow(cls.ctx)
        cls.win.show()

    @classmethod
    def tearDownClass(cls):
        cls.win.close()
        cls.ctx.store.close()

    def spin(self, seconds=0.2, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            self.app.processEvents()
            time.sleep(0.005)

    def test_every_page_opens(self):
        for key in PAGES:
            with self.subTest(key):
                self.win.go(key)
                self.spin(0.02)
                self.assertIs(self.win.stack.currentWidget(), self.win.pages[key])

    def test_navigation_is_complete(self):
        self.assertEqual({i[2] for _, items in NAV for i in items}, set(PAGES))

    def test_themes_and_khmer(self):
        try:
            for theme, lang in (("light", "km"), ("dark", "en")):
                self.ctx.settings.set("theme", theme)
                self.ctx.settings.set("language", lang)
                self.win.rebuild(True)
                self.win.go("backup")
                self.spin(0.05)
            self.assertEqual(i18n.t("Dashboard"), "Dashboard")
        finally:
            self.ctx.settings.set("language", "en")

    def test_failed_job_is_reported(self):
        def bad(job):
            raise JobFailed("it broke")
        n = len(self.win.notifications)
        self.ctx.jobs.submit("bad job", "test", bad)
        self.spin(3, lambda: len(self.win.notifications) > n)
        self.assertIn("it broke", self.win.notifications[-1]["text"])

    def test_restore_defaults_are_safe(self):
        self.win.go("restore")
        r = self.win.pages["restore"]
        o = r._options()
        self.assertEqual((o["table_exists_action"], o["drop_schema_before_restore"], o["new_user_dba"]), ("SKIP", False, False))

    def test_restore_with_drop_needs_the_typed_name(self):
        self.win.go("restore")
        r = self.win.pages["restore"]
        r.actions_["DROP"].setChecked(True)
        r.schemas["A.DMP"] = ["HR"]
        try:
            with mock.patch.object(r, "_file", return_value="A.DMP"), mock.patch("app.ui.pages.backup_pages.confirm_typed", return_value=False) as c, \
                    mock.patch.object(self.ctx.jobs, "submit") as submit:
                r._start()
            c.assert_called_once()
            self.assertIn("HR", c.call_args[0])
            submit.assert_not_called()
        finally:
            r.actions_["SKIP"].setChecked(True)

    def test_restore_refuses_a_schema_that_is_not_in_the_dump(self):
        self.win.go("restore")
        r = self.win.pages["restore"]
        r.schemas["B.DMP"] = ["HR"]
        r.mode.setCurrentIndex(1)
        r.names.setText("SALES")
        try:
            with mock.patch.object(r, "_file", return_value="B.DMP"), mock.patch("app.ui.pages.backup_pages.show_error") as e, mock.patch.object(self.ctx.jobs, "submit") as submit:
                r._start()
            self.assertIn("SALES", e.call_args[0][1])
            submit.assert_not_called()
        finally:
            r.mode.setCurrentIndex(0)
            r.names.clear()


if __name__ == "__main__":
    unittest.main()
